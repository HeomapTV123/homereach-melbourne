"""Capture a combined native search and serialize both supported journey sizes."""
from __future__ import annotations

from contextlib import ExitStack
from datetime import datetime, timedelta
import json
from pathlib import Path
import sys
import traceback
import warnings

if __name__ == "__main__":
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import _routing_transfer_final_walk_worker as accepted
import routing_direct_transfer_adapter as adapter
import routing_direct_transfer_fixture as fixture


base, native, scopes = accepted.base, accepted.native, accepted.scopes
WORKSPACE_PREFIX = "homereach-direct-transfer-"


def _request(engine, network, case):
    mode = engine.r5py.TransportMode
    target = case["destination_lon"], 0.018
    request = engine.RegionalTask(network,
        origin=engine.Point(*fixture.ORIGIN),
        destinations=base._points(engine, target, native.smoke.DESTINATION_ID),
        departure=datetime.fromisoformat(case["civil_departure"]),
        departure_time_window=timedelta(seconds=fixture.QUERY_WINDOW_SECONDS),
        transport_modes=[mode.BUS], access_modes=[mode.WALK], egress_modes=[mode.WALK],
        max_time=timedelta(minutes=fixture.MAX_TRIP_DURATION_MINUTES),
        max_time_walking=timedelta(seconds=fixture.MAX_WALKING_SECONDS),
        max_public_transport_rides=2, speed_walking=native.smoke.WALK_SPEED_KMH)
    request._regional_task.toLon, request._regional_task.toLat = target
    return request


def _capture_passenger(engine, network, case, report, planner_class, classes, graph):
    query = dict(id=case["id"], projection_key=case["projection_key"],
        departure=case["civil_departure"], destination_lon=case["destination_lon"],
        departure_time_window_seconds=fixture.QUERY_WINDOW_SECONDS,
        max_time_seconds=fixture.MAX_TRIP_DURATION_MINUTES * 60,
        max_time_walking_seconds=fixture.MAX_WALKING_SECONDS, max_public_transport_rides=2,
        transport_modes=["BUS"], geometry_crs="EPSG:4326", walking_controls=[], walking_index=graph)
    report["queries"].append(query)
    with accepted._network_evidence(engine, network, query):
        for walking in accepted._controls(case["destination_lon"]):
            report["walking_queries_attempted"] += 1
            query["walking_controls"].append(base._walking_control(
                engine, network, walking, case["civil_departure"]))
        request = _request(engine, network, case)
        query["clock_alignment"] = scopes.align_request(
            request, engine.RegionalTask, network, case["destination_lon"])
        planner = planner_class(network, request)
        planner.MAX_ACCESS_TIME = timedelta(seconds=fixture.ACCESS_SEARCH_SECONDS)
        planner.MAX_EGRESS_TIME = timedelta(seconds=fixture.EGRESS_SEARCH_SECONDS)
        query["walking_limits"] = dict(scope="planner_instance",
                                       before=accepted._walking_settings(planner, request))
        query["walks_before"] = scopes.prior.base._endpoint_walks(planner)
        try:
            base._native_control(engine, network, request, planner, query, report)
            query.update(adapter.materialize(planner, classes, engine.r5py.TransportMode, query))
            if "transit_paths" in vars(planner):
                raise ValueError("Candidate completion triggered an extra native transit search.")
        finally:
            scopes.prior.clock_base._capture_exit(request, query["clock_alignment"])
            query["walks_after"] = scopes.prior.base._endpoint_walks(planner)
            query["walking_limits"]["after"] = accepted._walking_settings(planner, request)
        if (query["walks_before"] != query["walks_after"]
                or query["walking_limits"]["before"] != query["walking_limits"]["after"]
                or not query["clock_alignment"]["request_unchanged_after_routing"]):
            raise ValueError("The comparison changed passenger clocks, bounds or cached walks.")


def execute(work, report):
    native.verify_engine_inputs(work)
    report["projections"] = fixture.verify_inputs(work)
    engine = native.initialize_engine(work, report)
    planner_class, request_class, classes, hashes, bindings = accepted._verified_runtime(engine.r5py)
    if request_class is not engine.RegionalTask:
        raise ValueError("Unexpected regional request implementation.")
    report["serializer_source_sha256"] = hashes
    report["transfer_source_sha256"] = base.verify_transfer_serializer(engine.r5py)
    with ExitStack() as stack:
        report["itinerary_adapter"] = stack.enter_context(base.isolate_cached_legs(engine.r5py))
        origin = stack.enter_context(base.correct_street_origins(
            engine.r5py, work, work / native.smoke.ENGINE_NAME))
        geometry = stack.enter_context(base.correct_street_geometries(engine.r5py))
        report["walking_correction"] = dict(origin=origin, geometry=geometry)
        for source in fixture.SOURCE_FIXTURES:
            report["networks_attempted"] += 1
            network = engine.r5py.TransportNetwork(
                work / "streets.osm.pbf", [work / source["projected_name"]], allow_errors=False)
            with scopes.corrected_index(network) as graph:
                for case in fixture.QUERY_CASES:
                    if case["projection_key"] == source["key"]:
                        _capture_passenger(engine, network, case, report, planner_class, classes, graph)
    if any(getattr(owner, name) is not original for owner, name, original in bindings):
        raise ValueError("An upstream serializer or planner binding was not restored.")
    report["status"] = "completed"


def main():
    work = Path.cwd().resolve()
    if not work.name.startswith(WORKSPACE_PREFIX) or work.is_relative_to(native.smoke.ROOT):
        raise ValueError("Launch with run_routing_direct_transfer_test.py in an external temporary workspace.")
    report = dict(status="failed", queries=[], native_queries_attempted=0, networks_attempted=0,
        walking_queries_attempted=0, scenario_copies_attempted=0, controls_read=0,
        fallback_queries_attempted=0, native_transit_router_modified=False,
        fixed_artificial_access_egress_costs=False, explicit_egress_pad_seconds=60,
        interstop_transfer_model="unchanged_native_street_transfers",
        physical_transfer_model="interstop_B_IN_to_B_OUT_native_street_walk",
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
