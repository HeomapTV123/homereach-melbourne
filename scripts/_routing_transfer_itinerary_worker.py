"""Run the bounded three-stop experiment in a fresh, disposable native process."""
from __future__ import annotations

from contextlib import ExitStack
import datetime
import json
from pathlib import Path
import sys
import traceback
import warnings

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from _routing_smoke_worker import records
from _routing_service_day_anchor_worker import native_catalog
from routing_leg_isolation import isolate_cached_legs
import routing_native_transit_worker as native
import routing_service_day_projection as projection
import routing_service_day_transfer as transfer
from routing_street_geometry_correction import correct_street_geometries
from routing_street_origin_correction import correct_street_origins
from routing_transfer_itinerary_adapter import (
    align_transfer_projected_requests, bounded_transfer_walk_searches,
    correct_transfer_fixture_index,
)
import routing_transfer_itinerary_fixture as fixture


def verify_inputs(work: Path) -> dict:
    """Rebuild all ledgers before importing or starting any native runtime."""
    native.verify_engine_inputs(work)
    retained = fixture.read_sidecar(work)
    expected = {}
    for item in fixture.SOURCE_FIXTURES:
        tables, audit = projection.prepare_projection(
            work / item["source_name"], fixture_kind="transfer", case_id=item["case_id"])
        projected = work / item["projected_name"]
        if native.smoke.sha256(projected) != audit["projected_sha256"]:
            raise ValueError("Transfer itinerary timetable differs from its verified source projection.")
        native.verify_timetable(projected, tables, "Transfer itinerary")
        expected[item["key"]] = audit
    if fixture.sidecar_bytes(retained) != fixture.sidecar_bytes(expected):
        raise ValueError("Transfer itinerary sidecar differs from the verified complete ledgers.")
    return expected


def _points(engine, coordinate, identifier):
    return engine.gpd.GeoDataFrame({"id": [identifier]},
        geometry=[engine.Point(*coordinate)], crs="EPSG:4326")


def _query(engine, network, origin, destination, departure, *, walking=False):
    return engine.r5py.DetailedItineraries(
        network,
        origins=_points(engine, origin, native.smoke.ORIGIN_ID),
        destinations=_points(engine, destination, native.smoke.DESTINATION_ID),
        departure=datetime.datetime.fromisoformat(departure),
        departure_time_window=datetime.timedelta(seconds=360),
        transport_modes=[engine.r5py.TransportMode.WALK if walking else engine.r5py.TransportMode.BUS],
        access_modes=[engine.r5py.TransportMode.WALK], egress_modes=[engine.r5py.TransportMode.WALK],
        snap_to_network=False, max_time=datetime.timedelta(minutes=90 if walking else 30),
        max_time_walking=datetime.timedelta(minutes=90 if walking else 5),
        max_public_transport_rides=2, speed_walking=native.smoke.WALK_SPEED_KMH,
    )


def _walking_control(engine, network, control, departure):
    observed = {
        "id": control["id"], "origin": list(control["origin"]),
        "destination": list(control["destination"]), "departure": departure,
        "departure_time_window_seconds": 360, "max_time_seconds": 5400,
        "max_time_walking_seconds": 5400, "transport_modes": ["WALK"],
    }
    frame = _query(engine, network, control["origin"], control["destination"], departure, walking=True)
    observed.update(rows=records(frame, include_geometry=True), geometry_crs=str(frame.crs))
    return observed


def _observe_case(engine, work: Path, report: dict, case: dict, timetable_name: str) -> dict:
    observed = {
        "id": case["id"], "departure": case["civil_departure"],
        "departure_time_window_seconds": 360, "max_time_seconds": 1800,
        "max_time_walking_seconds": 300, "max_public_transport_rides": 2,
        "transport_modes": ["BUS"], "walking_controls": [],
    }
    report["networks_attempted"] += 1
    try:
        network = engine.r5py.TransportNetwork(
            work / "streets.osm.pbf", [work / timetable_name], allow_errors=False)
        observed["network_timezone"] = str(network.timezone)
        if observed["network_timezone"] != transfer.TIMEZONE:
            raise ValueError("Transfer itinerary network timezone differs from the frozen fixture.")
        transit = network.transit_layer._transit_layer
        observed["native_catalog_before"] = native_catalog(transit)
        observed["street_transfers_before"] = native.transfer_inventory(transit)
        active = transit.getActiveServicesForDate(engine.LocalDate.parse(projection.ANCHOR_DATE))
        observed["active_service_bits"] = [i for i in range(len(transit.services)) if active.get(i)]
        if active.nextSetBit(len(transit.services)) != -1:
            raise ValueError("Active service bits exceed the native service inventory.")
        try:
            with correct_transfer_fixture_index(network) as index_audit:
                observed["walking_index"] = index_audit
                for control in fixture.WALKING_CONTROLS:
                    report["walking_queries_attempted"] += 1
                    observed["walking_controls"].append(_walking_control(
                        engine, network, control, case["civil_departure"]))
                with bounded_transfer_walk_searches(engine.r5py) as limit_audit:
                    observed["walking_limits"] = limit_audit
                    with align_transfer_projected_requests(
                            engine.r5py, network, case["civil_departure"]) as clock_audit:
                        observed["clock_alignment"] = clock_audit
                        report["queries_attempted"] += 1
                        frame = _query(engine, network, transfer.ORIGIN, transfer.DESTINATION,
                                       case["civil_departure"])
                        observed.update(rows=records(frame, include_geometry=True), geometry_crs=str(frame.crs))
        finally:
            observed["native_catalog_after"] = native_catalog(transit)
            observed["street_transfers_after"] = native.transfer_inventory(transit)
    except Exception as error:
        observed["error"] = f"{type(error).__name__}: {error}"
        traceback.print_exc()
    return observed


def execute(work: Path, report: dict) -> None:
    report["projections"] = verify_inputs(work)
    engine = native.initialize_engine(work, report)
    archives = {item["key"]: item["projected_name"] for item in fixture.SOURCE_FIXTURES}
    with ExitStack() as contexts:
        report["itinerary_adapter"] = contexts.enter_context(isolate_cached_legs(engine.r5py))
        correction = report["walking_correction"] = {}
        correction["origin"] = contexts.enter_context(correct_street_origins(
            engine.r5py, work, work / native.smoke.ENGINE_NAME))
        correction["geometry"] = contexts.enter_context(correct_street_geometries(engine.r5py))
        for case in fixture.CASES:
            report["queries"].append(_observe_case(
                engine, work, report, case, archives[case["projection_key"]]))
    report["status"] = "completed"


def main() -> int:
    work = Path.cwd().resolve()
    if not work.name.startswith("homereach-transfer-itinerary-") or work.is_relative_to(native.smoke.ROOT):
        raise ValueError("Use run_routing_transfer_itinerary_test.py to launch this worker.")
    report = {
        "status": "failed", "networks_attempted": 0, "queries_attempted": 0,
        "walking_queries_attempted": 0, "queries": [], "itinerary_mode": "isolated_legs",
        "transit_itinerary_serialization_used": True, "native_transit_router_modified": False,
        "fixed_artificial_access_egress_costs": False,
        "interstop_transfer_model": "unchanged_native_street_transfers",
        "physical_transfer_model": "same_stop_B_zero_distance",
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
