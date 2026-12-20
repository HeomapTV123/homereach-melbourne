"""Capture unmodified native paths and materialize permission-eligible journeys."""
from __future__ import annotations

from contextlib import contextmanager, ExitStack
from datetime import timedelta
import json
from pathlib import Path
import sys
import traceback
import warnings

if __name__ == "__main__":
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import _routing_transfer_positions_worker as previous
import routing_stop_permissions_adapter as adapter
import routing_stop_permissions_fixture as fixture


base, native, scopes, accepted = previous.base, previous.native, previous.scopes, previous.accepted
WORKSPACE_PREFIX = "homereach-stop-permissions-"


def _stop_permissions(network):
    layer = network.transit_layer
    result = []
    for index, pattern in enumerate(layer.trip_patterns):
        indices = [int(stop) for stop in pattern.stops]
        result.append(dict(pattern_index=index, route_id=str(layer.routes[pattern.routeIndex].route_id),
            stop_indices=indices, stop_ids=[str(layer.get_stop_id_from_index(stop)).split(":", 1)[-1] for stop in indices],
            pickups=[str(value.name()) for value in pattern.pickups],
            dropoffs=[str(value.name()) for value in pattern.dropoffs]))
    return result


@contextmanager
def _pattern_evidence(network, query):
    readers = {"native_hops": previous._native_hops, "stop_permissions": _stop_permissions}
    for field, read in readers.items():
        query[field + "_before"] = read(network)
    try:
        yield
    finally:
        for field, read in readers.items():
            query[field + "_after"] = read(network)
    if any(query[field + "_before"] != query[field + "_after"] for field in readers):
        raise ValueError("Passenger routing changed complete pattern hops or stop permissions.")


@contextmanager
def _passenger_evidence(planner, request, query, alignment):
    endpoint_walks = scopes.prior.base._endpoint_walks
    limits = query["walking_limits"] = dict(scope="planner_instance",
        before=accepted._walking_settings(planner, request))
    query["walks_before"] = endpoint_walks(planner)
    try:
        yield
    finally:
        scopes.prior.clock_base._capture_exit(request, alignment)
        query["walks_after"] = endpoint_walks(planner)
        limits["after"] = accepted._walking_settings(planner, request)
    if (query["walks_before"] != query["walks_after"] or limits["before"] != limits["after"]
            or not alignment["request_unchanged_after_routing"]):
        raise ValueError("Passenger clocks, walking bounds or cached endpoint paths changed.")


def _capture_passenger(engine, network, case, report, planner_class, classes, graph):
    query = {field: case[field] for field in ("id", "projection_key", "family", "permission_variant")}
    query.update(departure=case["civil_departure"], origin_lon=fixture.ORIGIN[0],
        destination_lon=case["destination_lon"], departure_time_window_seconds=360,
        max_time_seconds=2400, max_time_walking_seconds=1200, max_public_transport_rides=2,
        transport_modes=["BUS"], geometry_crs="EPSG:4326", walking_controls=[], walking_index=graph)
    report["queries"].append(query)
    with accepted._network_evidence(engine, network, query), _pattern_evidence(network, query):
        for control in accepted._controls(case["destination_lon"]):
            report["walking_queries_attempted"] += 1
            query["walking_controls"].append(base._walking_control(engine, network, control, case["civil_departure"]))
        request = previous._request(engine, network, case)
        alignment = query["clock_alignment"] = scopes.align_request(
            request, engine.RegionalTask, network, case["destination_lon"])
        planner = planner_class(network, request)
        planner.MAX_ACCESS_TIME = timedelta(seconds=300)
        planner.MAX_EGRESS_TIME = timedelta(seconds=420)
        with _passenger_evidence(planner, request, query, alignment):
            base._native_control(engine, network, request, planner, query, report)
            query.update(adapter.materialize(planner, classes, engine.r5py.TransportMode, query))
            if "transit_paths" in vars(planner):
                raise ValueError("Permission filtering triggered an additional transit search.")


def execute(work, report):
    native.verify_engine_inputs(work)
    report["projections"] = fixture.verify_inputs(work)
    engine = native.initialize_engine(work, report)
    planner, request, classes, hashes, bindings = accepted._verified_runtime(engine.r5py)
    if request is not engine.RegionalTask:
        raise ValueError("The regional request differs from the verified runtime binding.")
    report["serializer_source_sha256"] = hashes
    report["transfer_source_sha256"] = base.verify_transfer_serializer(engine.r5py)
    with ExitStack() as stack:
        report["itinerary_adapter"] = stack.enter_context(base.isolate_cached_legs(engine.r5py))
        origin = stack.enter_context(base.correct_street_origins(engine.r5py, work, work / native.smoke.ENGINE_NAME))
        geometry = stack.enter_context(base.correct_street_geometries(engine.r5py))
        report["walking_correction"] = dict(origin=origin, geometry=geometry)
        for source, case in zip(fixture.SOURCE_FIXTURES, fixture.QUERY_CASES, strict=True):
            if source["key"] != case["projection_key"]:
                raise ValueError("The permission query is not bound to its own complete feed.")
            report["networks_attempted"] += 1
            network = engine.r5py.TransportNetwork(
                work / "streets.osm.pbf", [work / source["projected_name"]], allow_errors=False)
            with scopes.corrected_index(network) as graph:
                _capture_passenger(engine, network, case, report, planner, classes, graph)
    if any(getattr(owner, name) is not original for owner, name, original in bindings):
        raise ValueError("An upstream planner or serializer binding was not restored.")
    report["status"] = "completed"


def main():
    work = Path.cwd().resolve()
    if not work.name.startswith(WORKSPACE_PREFIX) or work.is_relative_to(native.smoke.ROOT):
        raise ValueError("Use run_routing_stop_permissions_test.py and its external temporary workspace.")
    report = dict(status="failed", queries=[], native_queries_attempted=0, networks_attempted=0,
        walking_queries_attempted=0, scenario_copies_attempted=0, controls_read=0,
        fallback_queries_attempted=0, native_transit_router_modified=False,
        fixed_artificial_access_egress_costs=False, explicit_egress_pad_seconds=60,
        interstop_transfer_model="unchanged_native_street_transfers",
        physical_transfer_model="interstop_B_IN_to_B_OUT_native_street_walk",
        permission_policy="scheduled_pickup_and_dropoff_at_used_positions",
        selection_policy=list(adapter.SELECTION_POLICY))
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        try:
            execute(work, report)
        except Exception as error:
            report["error"] = f"{type(error).__name__}: {error}"
            traceback.print_exc()
        report["warnings"] = sorted({str(item.message) for item in caught})
    with (work / "worker-result.json").open("x", encoding="utf-8") as output:
        json.dump(report, output, ensure_ascii=False, allow_nan=False)
    return int(report["status"] != "completed")


if __name__ == "__main__":
    raise SystemExit(main())
