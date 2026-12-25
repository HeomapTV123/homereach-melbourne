"""Search each projected network once and build every feasible two-bus pair."""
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

import _routing_valid_alternatives_worker as prior
import routing_transfer_candidates_adapter as candidate
from run_routing_transfer_candidates_test import WORKSPACE_PREFIX

base, native, fixture = prior.base, prior.native, prior.fixture


def _observe(engine, network, report, case, planner_type, classes):
    query = dict(id=case["id"], departure=case["civil_departure"], departure_time_window_seconds=360,
                 max_time_seconds=1800, max_time_walking_seconds=900, max_public_transport_rides=2,
                 transport_modes=["BUS"], walking_controls=[], geometry_crs="EPSG:4326")
    with ExitStack() as stack:
        scope = stack.enter_context
        scope(prior.mixed.boundary.prior._network_evidence(engine, network, query))
        query["walking_index"] = scope(base.correct_interstop_fixture_index(network))
        for control in prior.mixed.fixture.WALKING_CONTROLS:
            report["walking_queries_attempted"] += 1
            query["walking_controls"].append(base._walking_control(engine, network, control, query["departure"]))
        query["walking_limits"] = scope(base.bounded_interstop_walk_searches(engine.r5py))
        query["clock_alignment"] = scope(base.align_interstop_projected_requests(
            engine.r5py, network, query["departure"], native_observer=lambda request, planner:
            base._native_control(engine, network, request, planner, query, report)))
        modes = engine.r5py.TransportMode
        origin, destination = prior.mixed.fixture.ORIGIN, prior.mixed.fixture.DESTINATION
        task = engine.RegionalTask(
            network, origin=engine.Point(*origin),
            destinations=base._points(engine, destination, native.smoke.DESTINATION_ID),
            departure=datetime.fromisoformat(query["departure"]),
            departure_time_window=timedelta(seconds=query["departure_time_window_seconds"]),
            transport_modes=[modes.BUS], access_modes=[modes.WALK], egress_modes=[modes.WALK],
            max_time=timedelta(seconds=query["max_time_seconds"]),
            max_time_walking=timedelta(seconds=query["max_time_walking_seconds"]),
            max_public_transport_rides=2, speed_walking=native.smoke.WALK_SPEED_KMH)
        task._regional_task.toLon, task._regional_task.toLat = destination
        planner = planner_type(network, task)
        query.update(candidate.materialize(planner, classes, modes, query))
        if "transit_paths" in vars(planner):
            raise ValueError("Unexpected extra transit search in the Python planner.")
    return query


def execute(work, report):
    native.verify_engine_inputs(work)
    report["projections"] = fixture.verify_inputs(work)
    engine = native.initialize_engine(work, report)
    chronology = prior.mixed.chronology
    planner, request, classes, hashes, bindings = chronology._verified_runtime(engine.r5py)
    if request is not engine.RegionalTask:
        raise ValueError("Unexpected regional request class.")
    report["serializer_source_sha256"] = hashes
    report["transfer_source_sha256"] = base.verify_transfer_serializer(engine.r5py)
    with ExitStack() as stack:
        scope = stack.enter_context
        report["itinerary_adapter"] = scope(base.isolate_cached_legs(engine.r5py))
        report["walking_correction"] = dict(
            origin=scope(base.correct_street_origins(engine.r5py, work, work / native.smoke.ENGINE_NAME)),
            geometry=scope(base.correct_street_geometries(engine.r5py)))
        for case, files in zip(fixture.CASES, fixture.SOURCE_FIXTURES, strict=True):
            report["networks_attempted"] += 1
            network = engine.r5py.TransportNetwork(work / "streets.osm.pbf",
                                                   [work / files["projected_name"]], allow_errors=False)
            report["queries"].append(_observe(engine, network, report, case, planner, classes))
    if any(getattr(owner, name) is not original for owner, name, original in bindings):
        raise ValueError("Upstream runtime bindings changed.")
    report["status"] = "completed"


def main():
    work = Path.cwd().resolve()
    if not work.name.startswith(WORKSPACE_PREFIX) or work.is_relative_to(native.smoke.ROOT):
        raise ValueError("Launch through run_routing_transfer_candidates_test.py.")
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
        report["warnings"] = sorted({str(w.message) for w in caught})
    with (work / "worker-result.json").open("x", encoding="utf-8") as handle:
        json.dump(report, handle, ensure_ascii=False, allow_nan=False)
    return int(report["status"] != "completed")


if __name__ == "__main__":
    raise SystemExit(main())
