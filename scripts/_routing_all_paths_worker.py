"""Run a combined-calendar search and serialize every native alternative."""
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

import _routing_final_walk_worker as baseline
from routing_all_paths_adapter import PAD_SECONDS, materialize
from run_routing_all_paths_test import FEED, WORKSPACE_PREFIX, verify_feed

base, native = baseline.base, baseline.native


def _query(engine, network, item, report, planner_type, classes, longitude):
    modes = engine.r5py.TransportMode
    point = (longitude, 0.018)
    task = engine.RegionalTask(
        network, origin=engine.Point(0.0299, point[1]),
        destinations=base._points(engine, point, native.smoke.DESTINATION_ID),
        departure=datetime(2026, 10, 13, 8), departure_time_window=timedelta(seconds=360),
        transport_modes=[modes.BUS], access_modes=[modes.WALK], egress_modes=[modes.WALK],
        max_public_transport_rides=1, speed_walking=native.smoke.WALK_SPEED_KMH,
        max_time=timedelta(minutes=30), max_time_walking=timedelta(minutes=15))
    task._regional_task.toLon, task._regional_task.toLat = point
    planner = planner_type(network, task)
    planner.MAX_ACCESS_TIME, planner.MAX_EGRESS_TIME = timedelta(minutes=5), timedelta(minutes=7)
    query = dict(destination_lon=longitude, walks_before=baseline.walking._endpoint_walks(planner),
                 access_limit_seconds=int(planner.MAX_ACCESS_TIME.total_seconds()),
                 egress_limit_seconds=int(planner.MAX_EGRESS_TIME.total_seconds()))
    # The native observer is the sole transit search. Its original chains are the input.
    base._native_control(engine, network, task, planner, query, report)
    query.update(materialize(planner, classes, modes, query["native_control"]["samples"],
                             item["native_catalog_before"]["schedules"]))
    if "transit_paths" in vars(planner):
        raise ValueError("Unexpected upstream transit search.")
    query["walks_after"] = baseline.walking._endpoint_walks(planner)
    return query


def execute(work, report):
    native.verify_engine_inputs(work)
    verify_feed(work)
    engine = native.initialize_engine(work, report)
    planner, request, classes, hashes, bindings = baseline.adapter._verified_runtime(engine.r5py)
    if request is not engine.RegionalTask:
        raise ValueError("Incorrect regional task binding.")
    report["serializer_source_sha256"] = hashes
    item = dict(id="both", queries=[])
    report["networks"] = [item]
    with ExitStack() as stack:
        scope = stack.enter_context
        report["itinerary_adapter"] = scope(base.isolate_cached_legs(engine.r5py))
        report["walking_correction"] = dict(
            origin=scope(base.correct_street_origins(engine.r5py, work, work / native.smoke.ENGINE_NAME)),
            geometry=scope(base.correct_street_geometries(engine.r5py)))
        network = engine.r5py.TransportNetwork(work / "streets.osm.pbf", [work / FEED], allow_errors=False)
        scope(baseline.chronology._network_evidence(engine, network, item))
        item["walking_index"] = scope(base.correct_interstop_fixture_index(network))
        for longitude in baseline.DESTINATIONS:
            item["queries"].append(_query(engine, network, item, report, planner, classes, longitude))
    if any(getattr(owner, name) is not original for owner, name, original in bindings):
        raise ValueError("An upstream serializer or planner binding changed.")
    report["status"] = "completed"


def main():
    work = Path.cwd().resolve()
    if not work.name.startswith(WORKSPACE_PREFIX) or work.is_relative_to(native.smoke.ROOT):
        raise ValueError("Use run_routing_all_paths_test.py to create an isolated workspace.")
    result = dict(status="failed", native_queries_attempted=0, single_service_searches=0,
                  native_transit_router_modified=False, fixed_artificial_access_egress_costs=False,
                  explicit_egress_pad_seconds=PAD_SECONDS)
    with warnings.catch_warnings(record=True) as messages:
        warnings.simplefilter("always")
        try:
            execute(work, result)
        except Exception as exc:
            result["error"] = f"{type(exc).__name__}: {exc}"
            traceback.print_exc()
        result["warnings"] = sorted({str(entry.message) for entry in messages})
    with (work / "worker-result.json").open("x", encoding="utf-8") as output:
        json.dump(result, output, ensure_ascii=False, allow_nan=False)
    return int(result["status"] != "completed")


if __name__ == "__main__":
    raise SystemExit(main())
