"""Measure mixed transfer feasibility on original and private synthetic R5 networks."""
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

import _routing_query_isolation_worker as isolation
import routing_mixed_feasibility_fixture as fixture
import routing_mixed_feasibility_selection as selection
import run_routing_mixed_feasibility_test as runner

base, native, boundary = isolation.base, isolation.native, isolation.boundary
chronology = boundary.chronology


def verify_inputs(work):
    native.verify_engine_inputs(work)
    ledgers = fixture.read_sidecar(work)
    for item in fixture.SOURCE_FIXTURES:
        key = item["case_id"]
        tables, ledger = fixture.prepare_projection(work / item["source_name"], case_id=key)
        path = work / item["projected_name"]
        if ledger != ledgers[key] or native.smoke.sha256(path) != ledger["projected_sha256"]:
            raise ValueError("Unverified timetable or ledger for " + key)
        native.verify_timetable(path, tables, key)
    return ledgers


def _observe(engine, network, report, case):
    """Use the unchanged native control and five-leg assessment on either network."""
    observed = {"id": case["id"], "departure": case["civil_departure"],
                "departure_time_window_seconds": 360, "max_time_seconds": 1800,
                "max_time_walking_seconds": 900, "max_public_transport_rides": 2,
                "transport_modes": ["BUS"], "walking_controls": []}
    with boundary.prior._network_evidence(engine, network, observed):
        with base.correct_interstop_fixture_index(network) as graph:
            observed["walking_index"] = graph
            for control in fixture.WALKING_CONTROLS:
                report["walking_queries_attempted"] += 1
                observed["walking_controls"].append(
                    base._walking_control(engine, network, control, observed["departure"]))
            _observe_transit(engine, network, report, observed)
    return observed


def _assess(trips, classes, transfers, rows):
    """Run the frozen guard on each Trip. Preserve the raw-to-corrected mapping."""
    if type(trips) is not list or len(trips) > 60:
        raise ValueError("Expected a bounded list of completed trips.")
    before, extras = chronology._snapshot(trips)
    if before != rows:
        raise ValueError("The original planner cache and serialized table disagree.")
    # Obtain the same fixed transfer cost and empty inventory for a no-path retry.
    result = boundary._assess([], classes, transfers, [])
    result.update(raw_options=len(trips), raw_leg_extras=extras, accepted_indices=[])
    for i, trip in enumerate(trips):
        single = [dict(row, option=0) for row in rows[i * 5:i * 5 + 5]]
        audit = boundary._assess([trip], classes, transfers, single)
        if audit["outcome"] == "rejected":
            rejection, = audit["rejections"]
            result["rejections"].append(dict(rejection, option=i))
        else:
            change, = audit["modifications"]
            result["modifications"].append(dict(change, option=i))
            index = len(result["accepted_indices"])
            result["accepted_indices"].append(i)
            for key in ("corrected_rows", "corrected_leg_extras"):
                result[key].extend(dict(row, option=index) for row in audit[key])
    if chronology._snapshot(trips) != [before, extras]:
        raise ValueError("The partial assessment changed the planner cache.")
    if result["accepted_indices"]:
        result["outcome"] = "mixed" if result["rejections"] else "accepted"
    elif trips:
        result["outcome"] = "rejected"
    return result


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


def _retry(engine, network, report, case, first, excluded):
    original = network._transport_network
    report["scenario_copies_attempted"] += 1
    view = isolation._scenario(engine, network, excluded)
    checks = isolation._sharing(engine, network, view, excluded)
    if not all(checks.values()):
        raise ValueError("The private scenario has unexpected sharing.")
    retry = _observe(engine, view, report, case)
    if checks != isolation._sharing(engine, network, view, excluded):
        raise ValueError("Scenario references changed while routing.")
    checks["base_network_retained"] = isolation._same(engine, original, network._transport_network)
    for role, wrapper, observation in (("base", network, first), ("private", view, retry)):
        layer = wrapper._transport_network.transitLayer
        checks[role + "_catalog_unchanged"] = (
            base.native_catalog(layer) == observation["native_catalog_before"] == observation["native_catalog_after"])
        checks[role + "_transfers_unchanged"] = (
            native.transfer_inventory(layer) == observation["street_transfers_before"]
            == observation["street_transfers_after"])
    if not all(checks.values()):
        raise ValueError("A live timetable or transfer inventory changed.")
    return {"id": case["id"], "excluded_scoped_trip_id": excluded, "query": retry, "isolation": checks}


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
            report["networks_attempted"] += 1
            network = engine.r5py.TransportNetwork(
                work / "streets.osm.pbf", [work / item["projected_name"]], allow_errors=False)
            first = _observe(engine, network, report, case)
            report["queries"].append(first)
            rejected_trip = selection.exclusion(first)
            retry = None
            if rejected_trip is not None:
                private = _retry(engine, network, report, case, first, rejected_trip)
                report["retries"].append(private)
                retry = private["query"]
            report["merged"].append(selection.merge(first, retry))
    report["status"] = "completed"


def main():
    work = Path.cwd().resolve()
    if not work.name.startswith(runner.WORKSPACE_PREFIX) or work.is_relative_to(native.smoke.ROOT):
        raise ValueError("Launch through run_routing_mixed_feasibility_test.py.")
    report = {
        "status": "failed", "networks_attempted": 0, "queries_attempted": 0,
        "native_queries_attempted": 0, "walking_queries_attempted": 0, "queries": [], "retries": [],
        "merged": [], "control_queries_attempted": 0, "scenario_copies_attempted": 0,
        "itinerary_mode": "isolated_legs", "transit_itinerary_serialization_used": True,
        "native_transit_router_modified": False, "fixed_artificial_access_egress_costs": False,
        "interstop_transfer_model": "unchanged_native_street_transfers",
        "physical_transfer_model": "interstop_B_IN_to_B_OUT_native_street_walk",
        "boarding_model": "post_serialization_per_option", "explicit_egress_pad_seconds": 60,
        "retry_model": "private_r5_remove_trips_scenario_copy",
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
