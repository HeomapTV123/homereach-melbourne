"""Observe the pinned native router and apply the frozen boarding check to every real Trip.

The frame remains the uncorrected output of DetailedItineraries. Inspect the
planner's completed cache without invoking the router a third time. Preserve
both a physical rejection and the entire upstream inventory that led to it.
"""
from __future__ import annotations

from contextlib import ExitStack
import hashlib
import json
from pathlib import Path
import sys
import traceback
import warnings

if __name__ == "__main__":
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import _routing_interstop_chronology_worker as prior
import routing_boarding_boundary_fixture as fixture
import routing_interstop_chronology_adapter as chronology

base = prior.baseline
native = base.native
SLACK_ERROR = ("Physical transfer violates strict 60-second boarding slack"
               "; no itinerary is filtered or rescheduled.")


def verify_inputs(work):
    native.verify_engine_inputs(work)
    rebuilt = {}
    for item in fixture.SOURCE_FIXTURES:
        tables, audit = fixture.prepare_projection(work / item["source_name"], case_id=item["case_id"])
        projected = work / item["projected_name"]
        if native.smoke.sha256(projected) != audit["projected_sha256"]:
            raise ValueError("Boarding boundary projected archive differs from its source projection.")
        native.verify_timetable(projected, tables, "Boarding boundary")
        rebuilt[item["key"]] = audit
    if (fixture.sidecar_bytes(fixture.read_sidecar(work)) != fixture.sidecar_bytes(rebuilt)
            or (work / fixture.SIDECAR_NAME).read_bytes() != fixture.sidecar_bytes(rebuilt)):
        raise ValueError("Boarding boundary ledger differs from the complete rebuilt projections.")
    return rebuilt


def _assess(trips, classes, transfers, rows):
    """Probe all options. An insufficient connection can never produce a partial result."""
    if type(trips) is not list or len(trips) > 60:
        raise ValueError("Missing or unbounded completed transit cache.")
    distances = [e["distance_mm"] for src in transfers if src["stop_id"] == "INTERSTOP_B_IN"
                 for e in src["transfers"] if e["to_stop_id"] == "INTERSTOP_B_OUT"]
    if len(distances) != 1 or type(distances[0]) is not int or distances[0] <= 0:
        raise ValueError("Missing unique positive integer transfer distance.")
    native_seconds = distances[0] // 1000
    before, extras = chronology._snapshot(trips)
    if before != rows:
        raise ValueError("The cache and unmodified DetailedItineraries table disagree.")
    copies, modifications, rejected = [], [], []
    for i, trip in enumerate(trips):
        try:
            clone, change = chronology._correct_trip(trip, classes, native_seconds, i)
        except RuntimeError as error:
            # Only the frozen, exact boarding guard is a measurable rejection.
            # The independent oracle also checks every rejected raw leg.
            if str(error) != SLACK_ERROR:
                raise
            rejected.append({"option": i, "reason": str(error)})
        else:
            copies.append(clone)
            modifications.append(change)
    if rejected and copies:
        raise ValueError("Mixed physical outcomes within one fixed connection.")
    if len({id(leg) for trip in copies for leg in trip.legs}) != 5 * len(copies):
        raise ValueError("Corrected boarding alternatives share leg objects.")
    corrected, corrected_extras = chronology._snapshot(copies)
    if chronology._snapshot(trips) != [before, extras]:
        raise ValueError("Physical assessment changed the original trip observations.")
    return {
        "outcome": "no_native_path" if not trips else "rejected" if rejected else "accepted",
        "native_transfer_seconds": native_seconds, "raw_options": len(trips),
        "raw_leg_extras": extras, "rejections": rejected, "modifications": modifications,
        "corrected_rows": corrected, "corrected_leg_extras": corrected_extras,
        "original_trips_unchanged": True, "serialized_rows_match_cache": True,
    }


def _observe_transit(engine, network, report, observed):
    capture = []

    def observe(request, planner):
        base._native_control(engine, network, request, planner, observed, report)
        capture.append(planner)

    with base.bounded_interstop_walk_searches(engine.r5py) as limits:
        observed["walking_limits"] = limits
        with base.align_interstop_projected_requests(
                engine.r5py, network, observed["departure"], native_observer=observe) as clock:
            observed["clock_alignment"] = clock
            planner_type, request_type, classes, hashes, bindings = chronology._verified_runtime(engine.r5py)
            columns = [(cls, tuple(cls.COLUMNS)) for cls in classes.values()]
            report["queries_attempted"] += 1
            frame = base._query(engine, network, fixture.ORIGIN, fixture.DESTINATION, observed["departure"])
            # Normalize Shapely tuples exactly as the final JSON writer does.
            rows = json.loads(json.dumps(base.records(frame, include_geometry=True), allow_nan=False))
            observed.update(rows=rows, geometry_crs=str(frame.crs))
            if len(capture) != 1 or type(capture[0]) is not planner_type:
                raise ValueError("Expected one observed planner.")
            planner = capture[0]
            before = chronology._request_snapshot(planner, request_type, network)
            trips = vars(planner).get("transit_paths")
            audit = _assess(trips, classes, observed["street_transfers_before"], rows)
            if (vars(planner).get("transit_paths") is not trips
                    or chronology._request_snapshot(planner, request_type, network) != before
                    or any(type(cls.COLUMNS) is not list or tuple(cls.COLUMNS) != expected
                           for cls, expected in columns)
                    or any(getattr(owner, name, None) is not obj for owner, name, obj in bindings)):
                raise ValueError("Planner bindings, transit cache or request changed during assessment.")
            audit.update(case_id=observed["id"], upstream_source_sha256=hashes,
                         chronology_source_sha256=hashlib.sha256(
                             Path(chronology.__file__).read_bytes().replace(b"\r\n", b"\n")).hexdigest(),
                         planner_bindings_unchanged=True, request_unchanged=True)
            observed["boarding_assessment"] = audit


def _observe_case(engine, work, report, case, archive):
    observed = {"id": case["id"], "departure": case["civil_departure"],
                "departure_time_window_seconds": 360, "max_time_seconds": 1800,
                "max_time_walking_seconds": 900, "max_public_transport_rides": 2,
                "transport_modes": ["BUS"], "walking_controls": []}
    report["networks_attempted"] += 1
    try:
        network = engine.r5py.TransportNetwork(work / "streets.osm.pbf", [work / archive], allow_errors=False)
        with prior._network_evidence(engine, network, observed):
            with base.correct_interstop_fixture_index(network) as graph:
                observed["walking_index"] = graph
                for control in fixture.WALKING_CONTROLS:
                    report["walking_queries_attempted"] += 1
                    observed["walking_controls"].append(
                        base._walking_control(engine, network, control, observed["departure"]))
                _observe_transit(engine, network, report, observed)
    except Exception as error:
        observed["error"] = f"{type(error).__name__}: {error}"
        traceback.print_exc()
    return observed


def execute(work, report):
    report["projections"] = verify_inputs(work)
    engine = native.initialize_engine(work, report)
    report["transfer_source_sha256"] = base.verify_transfer_serializer(engine.r5py)
    with ExitStack() as scopes:
        report["itinerary_adapter"] = scopes.enter_context(base.isolate_cached_legs(engine.r5py))
        correction = report["walking_correction"] = {}
        correction["origin"] = scopes.enter_context(base.correct_street_origins(
            engine.r5py, work, work / native.smoke.ENGINE_NAME))
        correction["geometry"] = scopes.enter_context(base.correct_street_geometries(engine.r5py))
        for case, item in zip(fixture.CASES, fixture.SOURCE_FIXTURES, strict=True):
            report["queries"].append(_observe_case(engine, work, report, case, item["projected_name"]))
    report["status"] = "completed"


def main():
    work = Path.cwd().resolve()
    if not work.name.startswith("homereach-boarding-boundary-") or work.is_relative_to(native.smoke.ROOT):
        raise ValueError("Use run_routing_boarding_boundary_test.py to launch this worker.")
    report = {
        "status": "failed", "networks_attempted": 0, "queries_attempted": 0,
        "native_queries_attempted": 0, "walking_queries_attempted": 0, "queries": [],
        "itinerary_mode": "isolated_legs", "transit_itinerary_serialization_used": True,
        "native_transit_router_modified": False, "fixed_artificial_access_egress_costs": False,
        "interstop_transfer_model": "unchanged_native_street_transfers",
        "physical_transfer_model": "interstop_B_IN_to_B_OUT_native_street_walk",
        "boarding_model": "post_serialization_whole_query", "explicit_egress_pad_seconds": 60,
    }
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        try:
            execute(work, report)
        except Exception as error:
            report["error"] = f"{type(error).__name__}: {error}"
            traceback.print_exc()
        report["warnings"] = sorted({str(w.message) for w in caught})
    with (work / "worker-result.json").open("x", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2, ensure_ascii=False, allow_nan=False)
    return 0 if report["status"] == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
