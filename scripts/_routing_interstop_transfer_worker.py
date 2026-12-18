"""Capture native walking-transfer states and unchanged Python itinerary rows."""
from __future__ import annotations

from contextlib import ExitStack
import datetime
import hashlib
import importlib
import json
from pathlib import Path
import sys
import traceback
import warnings

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from _routing_smoke_worker import records
from _routing_service_day_anchor_worker import native_catalog, native_costs, native_request_fields
from routing_leg_isolation import isolate_cached_legs
import routing_native_transit_worker as native
import routing_interstop_transfer_fixture as fixture
from routing_interstop_transfer_adapter import (
    align_interstop_projected_requests, bounded_interstop_walk_searches,
    correct_interstop_fixture_index,
)
import routing_itinerary_projection_adapter as clock_base
from routing_street_geometry_correction import correct_street_geometries
from routing_street_origin_correction import correct_street_origins


TRANSFER_SOURCE_SHA256 = {
    "r5/transfer_leg.py": "36516659d0defcce9f4e59716efa2214e770d75438a020dfc751113432d16ee1",
    "r5/direct_leg.py": "8b25383a67eec7434d37931a2ef5055a03cc21aa6b9d191ffdadaeb6950bad1e",
    "r5/transport_network.py": "bf830fcbec6325e61421449337d2a7d581bb13641bfbf92e841b4f481b2069a1",
}


def verify_inputs(work):
    native.verify_engine_inputs(work)
    audits = {}
    for item in fixture.SOURCE_FIXTURES:
        tables, audit = fixture.prepare_projection(work / item["source_name"], case_id=item["case_id"])
        projected = work / item["projected_name"]
        if native.smoke.sha256(projected) != audit["projected_sha256"]:
            raise ValueError("Four-stop projection differs from its independently staged timetable.")
        native.verify_timetable(projected, tables, "Four-stop interstop")
        audits[item["key"]] = audit
    if fixture.sidecar_bytes(fixture.read_sidecar(work)) != fixture.sidecar_bytes(audits):
        raise ValueError("Four-stop sidecar differs from the complete rebuilt projection ledgers.")
    return audits


def verify_transfer_serializer(r5py):
    """Pin the newly exercised transfer class, its parent and network constructor."""
    package = Path(r5py.__file__).resolve().parent
    modules, hashes = {}, {}
    for relative, expected in TRANSFER_SOURCE_SHA256.items():
        actual = hashlib.sha256((package / relative).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
        if actual != expected:
            raise ValueError("Four-stop transfer runtime source mismatch: " + relative)
        module = importlib.import_module("r5py." + relative[:-3].replace("/", "."))
        if Path(module.__file__).resolve() != package / relative:
            raise ValueError("Four-stop transfer runtime module path differs from its pinned source.")
        hashes[relative], modules[Path(relative).stem] = actual, module
    planner = importlib.import_module("r5py.r5.trip_planner")
    clock_base._verified_method(planner, package, "r5/trip_planner.py", "TripPlanner", "_transit_transfer_path")
    clock_base._verified_method(modules["direct_leg"], package, "r5/direct_leg.py", "DirectLeg", "__init__")
    clock_base._verified_method(modules["transport_network"], package, "r5/transport_network.py", "TransportNetwork", "__init__")
    transfer, direct = modules["transfer_leg"].TransferLeg, modules["direct_leg"].DirectLeg
    if (transfer.__bases__ != (direct,) or transfer.__init__ is not direct.__init__
            or planner.TransferLeg is not transfer
            or r5py.TransportNetwork is not modules["transport_network"].TransportNetwork):
        raise ValueError("Four-stop transfer serializer class bindings were replaced.")
    return hashes


def _points(engine, coordinate, identifier):
    return engine.gpd.GeoDataFrame({"id": [identifier]}, geometry=[engine.Point(*coordinate)], crs="EPSG:4326")


def _query(engine, network, origin, destination, departure, *, walking=False):
    return engine.r5py.DetailedItineraries(
        network, origins=_points(engine, origin, native.smoke.ORIGIN_ID),
        destinations=_points(engine, destination, native.smoke.DESTINATION_ID),
        departure=datetime.datetime.fromisoformat(departure),
        departure_time_window=datetime.timedelta(seconds=360),
        transport_modes=[engine.r5py.TransportMode.WALK if walking else engine.r5py.TransportMode.BUS],
        access_modes=[engine.r5py.TransportMode.WALK], egress_modes=[engine.r5py.TransportMode.WALK],
        snap_to_network=False, max_time=datetime.timedelta(minutes=90 if walking else 30),
        max_time_walking=datetime.timedelta(minutes=90 if walking else 15),
        max_public_transport_rides=2, speed_walking=native.smoke.WALK_SPEED_KMH,
    )


def _walking_control(engine, network, control, departure):
    frame = _query(engine, network, control["origin"], control["destination"], departure, walking=True)
    return {"id": control["id"], "origin": list(control["origin"]), "destination": list(control["destination"]),
            "departure": departure, "departure_time_window_seconds": 360, "max_time_seconds": 5400,
            "max_time_walking_seconds": 5400, "transport_modes": ["WALK"],
            "rows": records(frame, include_geometry=True), "geometry_crs": str(frame.crs)}


def _native_control(engine, network, request, planner, observed, report):
    """Use exactly the aligned planner request and its real cached endpoint maps."""
    task = request._regional_task
    transit = network.transit_layer._transit_layer
    access, egress = planner._transit_access_times, planner._transit_egress_times
    control = observed["native_control"] = {
        "request": native_request_fields(task), "costs_before": native_costs(access, egress, transit)}
    report["native_queries_attempted"] += 1

    def list_supplier(_departure):
        return engine.DominatingList(max(int(task.suboptimalMinutes), 0))

    try:
        router = engine.NativeRouter(network._transport_network, task, access, egress, list_supplier, None, True)
        control["active_services"] = native.active_service_bits(router, len(transit.services))
        router.route()
        control["samples"] = native._native_samples(router, task)
    finally:
        control["request_after"] = native_request_fields(task)
        control["costs_after"] = native_costs(access, egress, transit)


def _observe_case(engine, work, report, case, timetable_name):
    observed = {"id": case["id"], "departure": case["civil_departure"],
                "departure_time_window_seconds": 360, "max_time_seconds": 1800,
                "max_time_walking_seconds": 900, "max_public_transport_rides": 2,
                "transport_modes": ["BUS"], "walking_controls": []}
    report["networks_attempted"] += 1
    try:
        network = engine.r5py.TransportNetwork(work / "streets.osm.pbf", [work / timetable_name], allow_errors=False)
        observed["network_timezone"] = str(network.timezone)
        if observed["network_timezone"] != "Australia/Melbourne":
            raise ValueError("Four-stop network timezone changed.")
        transit = network.transit_layer._transit_layer
        observed["native_catalog_before"] = native_catalog(transit)
        observed["street_transfers_before"] = native.transfer_inventory(transit)
        active = transit.getActiveServicesForDate(engine.LocalDate.parse("2026-10-13"))
        observed["active_service_bits"] = [i for i in range(len(transit.services)) if active.get(i)]
        if active.nextSetBit(len(transit.services)) != -1:
            raise ValueError("Four-stop active services exceed the native catalog.")
        try:
            with correct_interstop_fixture_index(network) as index_audit:
                observed["walking_index"] = index_audit
                for control in fixture.WALKING_CONTROLS:
                    report["walking_queries_attempted"] += 1
                    observed["walking_controls"].append(_walking_control(engine, network, control, case["civil_departure"]))
                with bounded_interstop_walk_searches(engine.r5py) as bounds_audit:
                    observed["walking_limits"] = bounds_audit
                    with align_interstop_projected_requests(
                            engine.r5py, network, case["civil_departure"],
                            native_observer=lambda request, planner: _native_control(
                                engine, network, request, planner, observed, report)) as clock_audit:
                        observed["clock_alignment"] = clock_audit
                        report["queries_attempted"] += 1
                        frame = _query(engine, network, fixture.ORIGIN, fixture.DESTINATION, case["civil_departure"])
                        observed.update(rows=records(frame, include_geometry=True), geometry_crs=str(frame.crs))
        finally:
            observed["native_catalog_after"] = native_catalog(transit)
            observed["street_transfers_after"] = native.transfer_inventory(transit)
    except Exception as error:
        observed["error"] = f"{type(error).__name__}: {error}"
        traceback.print_exc()
    return observed


def execute(work, report):
    report["projections"] = verify_inputs(work)
    engine = native.initialize_engine(work, report)
    report["transfer_source_sha256"] = verify_transfer_serializer(engine.r5py)
    archives = {item["key"]: item["projected_name"] for item in fixture.SOURCE_FIXTURES}
    with ExitStack() as contexts:
        report["itinerary_adapter"] = contexts.enter_context(isolate_cached_legs(engine.r5py))
        correction = report["walking_correction"] = {}
        correction["origin"] = contexts.enter_context(correct_street_origins(engine.r5py, work, work / native.smoke.ENGINE_NAME))
        correction["geometry"] = contexts.enter_context(correct_street_geometries(engine.r5py))
        for case in fixture.CASES:
            report["queries"].append(_observe_case(engine, work, report, case, archives[case["projection_key"]]))
    report["status"] = "completed"


def main():
    work = Path.cwd().resolve()
    if not work.name.startswith("homereach-interstop-transfer-") or work.is_relative_to(native.smoke.ROOT):
        raise ValueError("Use run_routing_interstop_transfer_test.py to launch this worker.")
    report = {"status": "failed", "networks_attempted": 0, "queries_attempted": 0,
              "native_queries_attempted": 0, "walking_queries_attempted": 0, "queries": [],
              "itinerary_mode": "isolated_legs", "transit_itinerary_serialization_used": True,
              "native_transit_router_modified": False, "fixed_artificial_access_egress_costs": False,
              "interstop_transfer_model": "unchanged_native_street_transfers",
              "physical_transfer_model": "interstop_B_IN_to_B_OUT_native_street_walk"}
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
