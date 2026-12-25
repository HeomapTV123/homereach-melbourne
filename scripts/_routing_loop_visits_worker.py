"""Observe every native repeated-stop path and materialize position-bound rides."""
from __future__ import annotations

from contextlib import ExitStack
from datetime import timedelta
import json
from pathlib import Path
import sys
import traceback
import warnings

if __name__ == "__main__":
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import _routing_stop_permissions_worker as capture
import routing_loop_visits_adapter as adapter
import routing_loop_visits_fixture as fixture


base, native, scopes, accepted = capture.base, capture.native, capture.scopes, capture.accepted
WORKSPACE_PREFIX = "homereach-loop-visits-"
_request = capture.previous._request


def _capture_passenger(engine, network, case, report, planner_class, classes, graph):
    query = {key: case[key] for key in ("id", "projection_key", "family", "permission_variant")}
    query.update(departure=case["civil_departure"], origin_lon=fixture.ORIGIN[0],
        destination_lon=case["destination_lon"], geometry_crs="EPSG:4326",
        departure_time_window_seconds=fixture.QUERY_WINDOW_SECONDS,
        max_time_seconds=fixture.MAX_TRIP_DURATION_MINUTES * 60,
        max_time_walking_seconds=fixture.MAX_WALKING_SECONDS,
        max_public_transport_rides=fixture.MAX_PUBLIC_TRANSPORT_RIDES,
        transport_modes=["BUS"], walking_index=graph, walking_controls=[])
    report["queries"].append(query)
    with accepted._network_evidence(engine, network, query), capture._pattern_evidence(network, query):
        for control in accepted._controls(case["destination_lon"]):
            report["walking_queries_attempted"] += 1
            observed = base._walking_control(engine, network, control, case["civil_departure"])
            query["walking_controls"].append(observed)
        request = _request(engine, network, case)
        query["clock_alignment"] = scopes.align_request(
            request, engine.RegionalTask, network, case["destination_lon"])
        planner = planner_class(network, request)
        planner.MAX_ACCESS_TIME = timedelta(seconds=fixture.ACCESS_SEARCH_SECONDS)
        planner.MAX_EGRESS_TIME = timedelta(seconds=fixture.EGRESS_SEARCH_SECONDS)
        with capture._passenger_evidence(planner, request, query, query["clock_alignment"]):
            base._native_control(engine, network, request, planner, query, report)
            query.update(adapter.materialize(planner, classes, engine.r5py.TransportMode, query))
            if "transit_paths" in vars(planner):
                raise ValueError("Loop-visit materialization triggered an additional transit search.")


def execute(work, report):
    native.verify_engine_inputs(work)
    report["projections"] = fixture.verify_inputs(work)
    engine = native.initialize_engine(work, report)
    planner, request, classes, hashes, bindings = accepted._verified_runtime(engine.r5py)
    if request is not engine.RegionalTask:
        raise ValueError("The loop-visit request differs from the verified runtime binding.")
    report["serializer_source_sha256"] = hashes
    report["transfer_source_sha256"] = base.verify_transfer_serializer(engine.r5py)
    with ExitStack() as stack:
        report["itinerary_adapter"] = stack.enter_context(base.isolate_cached_legs(engine.r5py))
        report["walking_correction"] = {}
        corrections = (
            ("origin", base.correct_street_origins(engine.r5py, work, work / native.smoke.ENGINE_NAME)),
            ("geometry", base.correct_street_geometries(engine.r5py)),
        )
        for name, manager in corrections:
            report["walking_correction"][name] = stack.enter_context(manager)
        for files, case in zip(fixture.SOURCE_FIXTURES, fixture.QUERY_CASES, strict=True):
            if files["key"] != case["projection_key"]:
                raise ValueError("A loop-visit query is not bound to its own complete feed.")
            report["networks_attempted"] += 1
            network = engine.r5py.TransportNetwork(work / "streets.osm.pbf",
                [work / files["projected_name"]], allow_errors=False)
            with scopes.corrected_index(network) as graph:
                _capture_passenger(engine, network, case, report, planner, classes, graph)
    if any(getattr(owner, name) is not original for owner, name, original in bindings):
        raise ValueError("A runtime binding was not restored after repeated-stop routing.")
    report["status"] = "completed"


def _initial_report():
    counts = {key: 0 for key in ("native_queries_attempted", "networks_attempted",
        "walking_queries_attempted", "scenario_copies_attempted", "controls_read", "fallback_queries_attempted")}
    return dict(counts, status="failed", queries=[], native_transit_router_modified=False,
        fixed_artificial_access_egress_costs=False, explicit_egress_pad_seconds=60,
        interstop_transfer_model="unchanged_native_street_transfers",
        physical_transfer_model="interstop_B_IN_to_B_OUT_native_street_walk",
        permission_policy="scheduled_pickup_and_dropoff_at_used_positions",
        selection_policy=list(adapter.SELECTION_POLICY))


def main():
    work, report = Path.cwd().resolve(), _initial_report()
    external = work.name.startswith(WORKSPACE_PREFIX) and not work.is_relative_to(native.smoke.ROOT)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        try:
            if not external:
                raise ValueError("Use run_routing_loop_visits_test.py and its external temporary workspace.")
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
        # A misplaced invocation must leave the protected checkout untouched.
        print(payload)
    return int(report["status"] != "completed")


if __name__ == "__main__":
    raise SystemExit(main())
