"""Run the four-stop chronology candidate beside its untouched upstream output."""
from __future__ import annotations

from contextlib import ExitStack, contextmanager
import json
from pathlib import Path
import sys
import traceback
import warnings

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

import _routing_interstop_transfer_worker as baseline
import routing_interstop_transfer_fixture as fixture
from routing_interstop_chronology_adapter import correct_interstop_chronology


native = baseline.native


@contextmanager
def _network_evidence(engine, network, observed):
    """Record full native catalog and generated transfers around both outputs."""
    observed["network_timezone"] = str(network.timezone)
    if observed["network_timezone"] != "Australia/Melbourne":
        raise ValueError("Chronology candidate requires the reviewed network timezone.")
    transit = network.transit_layer._transit_layer
    observed.update(native_catalog_before=baseline.native_catalog(transit),
                    street_transfers_before=native.transfer_inventory(transit))
    active = transit.getActiveServicesForDate(engine.LocalDate.parse("2026-10-13"))
    observed["active_service_bits"] = [index for index in range(len(transit.services)) if active.get(index)]
    if active.nextSetBit(len(transit.services)) != -1:
        raise ValueError("Chronology candidate active services exceed its catalog.")
    try:
        yield
    finally:
        observed.update(native_catalog_after=baseline.native_catalog(transit),
                        street_transfers_after=native.transfer_inventory(transit))


def _transit_observation(engine, network, report, case, observed):
    """Enter the frozen guards before applying the separately pinned adapter."""
    with ExitStack() as scopes:
        observed["walking_limits"] = scopes.enter_context(baseline.bounded_interstop_walk_searches(engine.r5py))
        observed["clock_alignment"] = scopes.enter_context(baseline.align_interstop_projected_requests(
            engine.r5py, network, case["civil_departure"],
            native_observer=lambda request, planner: baseline._native_control(
                engine, network, request, planner, observed, report),
        ))
        observed["chronology_correction"] = scopes.enter_context(
            correct_interstop_chronology(engine.r5py, network, case["id"]))
        report["queries_attempted"] += 1
        frame = baseline._query(engine, network, fixture.ORIGIN, fixture.DESTINATION, case["civil_departure"])
        observed.update(rows=baseline.records(frame, include_geometry=True), geometry_crs=str(frame.crs))


def _observe_case(engine, work, report, case, timetable_name):
    observed = {
        "id": case["id"], "departure": case["civil_departure"],
        "departure_time_window_seconds": 360, "max_time_seconds": 1800,
        "max_time_walking_seconds": 900, "max_public_transport_rides": 2,
        "transport_modes": ["BUS"], "walking_controls": [],
    }
    report["networks_attempted"] += 1
    try:
        network = engine.r5py.TransportNetwork(
            work / "streets.osm.pbf", [work / timetable_name], allow_errors=False)
        with _network_evidence(engine, network, observed):
            with baseline.correct_interstop_fixture_index(network) as graph_audit:
                observed["walking_index"] = graph_audit
                for control in fixture.WALKING_CONTROLS:
                    report["walking_queries_attempted"] += 1
                    observed["walking_controls"].append(
                        baseline._walking_control(engine, network, control, case["civil_departure"]))
                _transit_observation(engine, network, report, case, observed)
    except Exception as error:
        observed["error"] = f"{type(error).__name__}: {error}"
        traceback.print_exc()
    return observed


def execute(work, report):
    report["projections"] = baseline.verify_inputs(work)
    engine = native.initialize_engine(work, report)
    report["transfer_source_sha256"] = baseline.verify_transfer_serializer(engine.r5py)
    archives = {item["key"]: item["projected_name"] for item in fixture.SOURCE_FIXTURES}
    with ExitStack() as scopes:
        report["itinerary_adapter"] = scopes.enter_context(baseline.isolate_cached_legs(engine.r5py))
        correction = report["walking_correction"] = {}
        correction["origin"] = scopes.enter_context(baseline.correct_street_origins(
            engine.r5py, work, work / native.smoke.ENGINE_NAME))
        correction["geometry"] = scopes.enter_context(baseline.correct_street_geometries(engine.r5py))
        for case in fixture.CASES:
            report["queries"].append(_observe_case(engine, work, report, case, archives[case["projection_key"]]))
    report["status"] = "completed"


def main():
    work = Path.cwd().resolve()
    if not work.name.startswith("homereach-interstop-chronology-") or work.is_relative_to(native.smoke.ROOT):
        raise ValueError("Use run_routing_interstop_chronology_test.py to launch this worker.")
    report = {
        "status": "failed", "networks_attempted": 0, "queries_attempted": 0,
        "native_queries_attempted": 0, "walking_queries_attempted": 0, "queries": [],
        "itinerary_mode": "isolated_legs", "transit_itinerary_serialization_used": True,
        "native_transit_router_modified": False, "fixed_artificial_access_egress_costs": False,
        "interstop_transfer_model": "unchanged_native_street_transfers",
        "physical_transfer_model": "interstop_B_IN_to_B_OUT_native_street_walk",
        "chronology_correction_used": True, "original_serialization_retained": True,
        "egress_padding_policy": "preserved_explicit_60_seconds",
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
