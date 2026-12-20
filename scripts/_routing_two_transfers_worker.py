"""Capture three native rides and serialize two distinct walking transfers."""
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

import _routing_stop_permissions_worker as capture
import routing_loop_visits_adapter as frozen
import routing_two_transfers_fixture as fixture
import routing_two_transfers_scopes as scopes


base, native, accepted = capture.base, capture.native, capture.accepted
WORKSPACE_PREFIX = "homereach-two-transfers-"


def _controls():
    return tuple(dict(id=name, origin=origin, destination=destination) for name, origin, destination in (
        ("access", (.0061, .018), (.006, .018)),
        ("egress", (.036, .018), (.0359, .018)),
        ("transfer_first", (.012, .018), (.018, .018)),
        ("transfer_second", (.024, .018), (.030, .018)),
        ("direct", (.0061, .018), (.0359, .018)),
    ))


def _request(engine, network, case):
    mode = engine.r5py.TransportMode
    request = engine.RegionalTask(network, origin=engine.Point(*fixture.ORIGIN),
        destinations=base._points(engine, fixture.DESTINATION, native.smoke.DESTINATION_ID),
        departure=datetime.fromisoformat(case["civil_departure"]),
        departure_time_window=timedelta(seconds=fixture.QUERY_WINDOW_SECONDS),
        transport_modes=[mode.BUS], access_modes=[mode.WALK], egress_modes=[mode.WALK],
        max_time=timedelta(minutes=fixture.MAX_TRIP_DURATION_MINUTES),
        max_time_walking=timedelta(seconds=fixture.MAX_WALKING_SECONDS),
        max_public_transport_rides=case["max_public_transport_rides"],
        speed_walking=native.smoke.WALK_SPEED_KMH)
    request._regional_task.toLon, request._regional_task.toLat = fixture.DESTINATION
    return request


def _capture_passenger(engine, network, case, report, planner_class, classes, graph, materialize):
    query = {key: case[key] for key in ("id", "projection_key", "family", "variant", "max_public_transport_rides")}
    query.update(departure=case["civil_departure"], origin_lon=fixture.ORIGIN[0],
        destination_lon=fixture.DESTINATION[0], geometry_crs="EPSG:4326",
        departure_time_window_seconds=fixture.QUERY_WINDOW_SECONDS,
        max_time_seconds=fixture.MAX_TRIP_DURATION_MINUTES * 60,
        max_time_walking_seconds=fixture.MAX_WALKING_SECONDS,
        transport_modes=["BUS"], walking_index=graph, walking_controls=[])
    report["queries"].append(query)
    with accepted._network_evidence(engine, network, query), capture._pattern_evidence(network, query):
        for control in _controls():
            report["walking_queries_attempted"] += 1
            query["walking_controls"].append(base._walking_control(engine, network, control, query["departure"]))
        request = _request(engine, network, case)
        query["clock_alignment"] = scopes.align_request(
            request, engine.RegionalTask, network, case["max_public_transport_rides"])
        planner = planner_class(network, request)
        planner.MAX_ACCESS_TIME = timedelta(seconds=fixture.ACCESS_SEARCH_SECONDS)
        planner.MAX_EGRESS_TIME = timedelta(seconds=fixture.EGRESS_SEARCH_SECONDS)
        with capture._passenger_evidence(planner, request, query, query["clock_alignment"]):
            base._native_control(engine, network, request, planner, query, report)
            query.update(materialize(planner, classes, engine.r5py.TransportMode, query))
            if "transit_paths" in vars(planner):
                raise ValueError("Two-transfer materialization triggered another transit search.")


def execute(work, report, *, materialize=None):
    if materialize is None:
        from routing_two_transfers_adapter import materialize

    native.verify_engine_inputs(work)
    report["projections"] = fixture.verify_inputs(work)
    engine = native.initialize_engine(work, report)
    planner, request, classes, hashes, bindings = accepted._verified_runtime(engine.r5py)
    if request is not engine.RegionalTask:
        raise ValueError("The three-ride request differs from the verified runtime binding.")
    report["serializer_source_sha256"] = hashes
    report["transfer_source_sha256"] = base.verify_transfer_serializer(engine.r5py)
    files = {item["key"]: item for item in fixture.SOURCE_FIXTURES}
    networks = {}
    with ExitStack() as stack:
        report["itinerary_adapter"] = stack.enter_context(base.isolate_cached_legs(engine.r5py))
        report["walking_correction"] = dict(
            origin=stack.enter_context(base.correct_street_origins(engine.r5py, work, work / native.smoke.ENGINE_NAME)),
            geometry=stack.enter_context(base.correct_street_geometries(engine.r5py)))
        for case in fixture.QUERY_CASES:
            key = case["projection_key"]
            if key not in networks:
                report["networks_attempted"] += 1
                networks[key] = engine.r5py.TransportNetwork(work / "streets.osm.pbf",
                    [work / files[key]["projected_name"]], allow_errors=False)
            with scopes.corrected_index(networks[key]) as graph:
                _capture_passenger(engine, networks[key], case, report, planner, classes, graph, materialize)
    if any(getattr(owner, name) is not original for owner, name, original in bindings):
        raise ValueError("A runtime binding was not restored after the three-ride query.")
    report["status"] = "completed"


def _initial_report():
    counts = {key: 0 for key in ("native_queries_attempted", "networks_attempted",
        "walking_queries_attempted", "scenario_copies_attempted", "controls_read", "fallback_queries_attempted")}
    return dict(counts, status="failed", queries=[], native_transit_router_modified=False,
        fixed_artificial_access_egress_costs=False, explicit_egress_pad_seconds=60,
        interstop_transfer_model="unchanged_native_street_transfers",
        physical_transfer_model="two_distinct_native_street_walks",
        permission_policy="scheduled_pickup_and_dropoff_at_used_positions",
        selection_policy=list(frozen.SELECTION_POLICY))


def main():
    work, report = Path.cwd().resolve(), _initial_report()
    external = work.name.startswith(WORKSPACE_PREFIX) and not work.is_relative_to(native.smoke.ROOT)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        try:
            if not external:
                raise ValueError("Use run_routing_two_transfers_test.py with its external temporary workspace.")
            execute(work, report)
        except Exception as error:
            report["error"] = f"{type(error).__name__}: {error}"
            traceback.print_exc()
        report["warnings"] = sorted({str(item.message) for item in caught})
    payload = json.dumps(report, ensure_ascii=False, allow_nan=False)
    if external:
        try:
            with (work / "worker-result.json").open("x", encoding="utf-8") as output:
                output.write(payload)
        except OSError as error:
            report.update(status="failed", report_write_error=f"{type(error).__name__}: {error}")
            print(json.dumps(report, ensure_ascii=False, allow_nan=False))
    else:
        print(payload)
    return int(report["status"] != "completed")


if __name__ == "__main__":
    raise SystemExit(main())
