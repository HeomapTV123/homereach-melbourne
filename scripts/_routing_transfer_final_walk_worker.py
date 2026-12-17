"""Observe one native search per passenger with two distinct terminal walks."""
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

import _routing_interstop_transfer_worker as base
from _routing_interstop_chronology_worker import _network_evidence
from routing_interstop_chronology_adapter import _verified_runtime
import routing_transfer_final_walk_adapter as adapter
import routing_transfer_final_walk_fixture as fixture
import routing_transfer_final_walk_scopes as scopes


native = base.native
WORKSPACE_PREFIX = "homereach-transfer-final-walk-"


def _controls(longitude):
    destination = (longitude, 0.018)
    return (
        dict(id="access", origin=fixture.ORIGIN, destination=(0.006, 0.018)),
        dict(id="egress_D", origin=(0.024, 0.018), destination=destination),
        dict(id="egress_C", origin=(0.030, 0.018), destination=destination),
        dict(id="transfer", origin=(0.012, 0.018), destination=(0.018, 0.018)),
        dict(id="direct", origin=fixture.ORIGIN, destination=destination),
    )


def _walking_settings(planner, request):
    return dict(access_limit_seconds=int(planner.MAX_ACCESS_TIME.total_seconds()),
                egress_limit_seconds=int(planner.MAX_EGRESS_TIME.total_seconds()),
                native_walking=scopes.prior.base._native_walking(request))


def _observe(engine, network, report, case, planner_type, classes, graph):
    query = dict(id=case["id"], projection_key=case["projection_key"], departure=case["civil_departure"],
                 destination_lon=case["destination_lon"], departure_time_window_seconds=360,
                 max_time_seconds=2400, max_time_walking_seconds=1200, max_public_transport_rides=2,
                 transport_modes=["BUS"], geometry_crs="EPSG:4326", walking_controls=[], walking_index=graph)
    report["queries"].append(query)
    with _network_evidence(engine, network, query):
        for control in _controls(query["destination_lon"]):
            report["walking_queries_attempted"] += 1
            query["walking_controls"].append(base._walking_control(engine, network, control, query["departure"]))
        modes = engine.r5py.TransportMode
        destination = query["destination_lon"], 0.018
        request = engine.RegionalTask(
            network, origin=engine.Point(*fixture.ORIGIN),
            destinations=base._points(engine, destination, native.smoke.DESTINATION_ID),
            departure=datetime.fromisoformat(query["departure"]), departure_time_window=timedelta(seconds=360),
            transport_modes=[modes.BUS], access_modes=[modes.WALK], egress_modes=[modes.WALK],
            max_time=timedelta(seconds=2400), max_time_walking=timedelta(seconds=1200),
            max_public_transport_rides=2, speed_walking=native.smoke.WALK_SPEED_KMH)
        request._regional_task.toLon, request._regional_task.toLat = destination
        alignment = query["clock_alignment"] = scopes.align_request(request, engine.RegionalTask,
                                                                     network, destination[0])
        planner = planner_type(network, request)
        planner.MAX_ACCESS_TIME = timedelta(seconds=300)
        planner.MAX_EGRESS_TIME = timedelta(seconds=420)
        limits = query["walking_limits"] = dict(scope="planner_instance",
                                               before=_walking_settings(planner, request))
        query["walks_before"] = scopes.prior.base._endpoint_walks(planner)
        try:
            base._native_control(engine, network, request, planner, query, report)
            query.update(adapter.materialize(planner, classes, modes, query))
            if "transit_paths" in vars(planner):
                raise ValueError("An extra Python transit search was performed.")
        finally:
            scopes.prior.clock_base._capture_exit(request, alignment)
            query["walks_after"] = scopes.prior.base._endpoint_walks(planner)
            limits["after"] = _walking_settings(planner, request)
        if (not alignment["request_unchanged_after_routing"] or query["walks_before"] != query["walks_after"]
                or limits["before"] != limits["after"]):
            raise ValueError("Routing changed this passenger's request or cached walking paths.")


def execute(work, report):
    native.verify_engine_inputs(work)
    report["projections"] = fixture.verify_inputs(work)
    engine = native.initialize_engine(work, report)
    planner, request, classes, hashes, bindings = _verified_runtime(engine.r5py)
    if request is not engine.RegionalTask:
        raise ValueError("The regional request binding differs from the verified runtime.")
    report["serializer_source_sha256"] = hashes
    report["transfer_source_sha256"] = base.verify_transfer_serializer(engine.r5py)
    with ExitStack() as stack:
        report["itinerary_adapter"] = stack.enter_context(base.isolate_cached_legs(engine.r5py))
        report["walking_correction"] = dict(origin=stack.enter_context(
            base.correct_street_origins(engine.r5py, work, work / native.smoke.ENGINE_NAME)),
            geometry=stack.enter_context(base.correct_street_geometries(engine.r5py)))
        for files in fixture.SOURCE_FIXTURES:
            report["networks_attempted"] += 1
            network = engine.r5py.TransportNetwork(work / "streets.osm.pbf",
                [work / files["projected_name"]], allow_errors=False)
            with scopes.corrected_index(network) as graph:
                for case in fixture.QUERY_CASES:
                    if case["projection_key"] == files["key"]:
                        _observe(engine, network, report, case, planner, classes, graph)
    if any(getattr(owner, name) is not original for owner, name, original in bindings):
        raise ValueError("An upstream runtime binding changed.")
    report["status"] = "completed"


def main():
    work = Path.cwd().resolve()
    if not work.name.startswith(WORKSPACE_PREFIX) or work.is_relative_to(native.smoke.ROOT):
        raise ValueError("Launch through run_routing_transfer_final_walk_test.py.")
    report = dict(status="failed", queries=[], native_queries_attempted=0, networks_attempted=0,
                  walking_queries_attempted=0, scenario_copies_attempted=0, controls_read=0,
                  fallback_queries_attempted=0, native_transit_router_modified=False,
                  fixed_artificial_access_egress_costs=False, explicit_egress_pad_seconds=60,
                  interstop_transfer_model="unchanged_native_street_transfers",
                  physical_transfer_model="interstop_B_IN_to_B_OUT_native_street_walk")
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
