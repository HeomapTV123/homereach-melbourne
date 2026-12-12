"""Observe both routes and each service alone with real, unequal final walks."""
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

import _routing_interstop_chronology_worker as chronology
import routing_final_walk_fixture as fixture
import routing_interstop_chronology_adapter as adapter
import routing_transfer_itinerary_adapter as walking

base, native = chronology.baseline, chronology.native
DESTINATIONS = (0.009266, 0.00927, 0.009275)
PREFIX = "homereach-final-walk-"


def _observe(engine, network, report, longitude):
    from r5py.r5.trip_planner import TripPlanner

    destination = (longitude, 0.018)
    request = engine.RegionalTask(
        network, origin=engine.Point(0.0299, 0.018),
        destinations=base._points(engine, destination, native.smoke.DESTINATION_ID),
        departure=datetime(2026, 10, 13, 8), departure_time_window=timedelta(minutes=6),
        transport_modes=[engine.r5py.TransportMode.BUS], access_modes=[engine.r5py.TransportMode.WALK],
        egress_modes=[engine.r5py.TransportMode.WALK], max_time=timedelta(minutes=30),
        max_time_walking=timedelta(minutes=15), max_public_transport_rides=1,
        speed_walking=native.smoke.WALK_SPEED_KMH)
    request._regional_task.toLon, request._regional_task.toLat = destination
    planner = TripPlanner(network, request)
    # Scope both limits to this passenger. The destination lies between two stops.
    planner.MAX_ACCESS_TIME = timedelta(minutes=5)
    planner.MAX_EGRESS_TIME = timedelta(minutes=7)
    observed = {"destination_lon": longitude, "walks_before": walking._endpoint_walks(planner),
                "access_limit_seconds": int(planner.MAX_ACCESS_TIME.total_seconds()),
                "egress_limit_seconds": int(planner.MAX_EGRESS_TIME.total_seconds())}
    base._native_control(engine, network, request, planner, observed, report)
    observed["rows"], _ = adapter._snapshot(planner.transit_paths)
    observed["walks_after"] = walking._endpoint_walks(planner)
    return observed


def _rank(samples, catalog):
    """Rank every native chain before the upstream table can collapse alternatives."""
    services = {(s["pattern_index"], s["trip_index"]): s["scoped_trip_id"] for s in catalog["schedules"]}
    decisions = []
    for sample in samples:
        choices = []
        for access, bus, egress in sample["chains"]:
            service = services[bus["pattern"], bus["trip"]]
            if bus["board_time"] <= access["time"] + 60 or egress["time"] <= bus["time"]:
                raise ValueError("Invalid boarding or missing final walk.")
            choices.append((egress["time"], bus["board_time"], service, bus["time"]))
        best = min(choices, default=None)
        by_stop = min(choices, key=lambda x: (x[3], x[1], x[2]), default=None)
        # Native end times exclude the separate, common 60 s itinerary pad.
        decisions.append({"departure_seconds": sample["departure_seconds"],
                          "by_stop": by_stop[2] if by_stop else None,
                          "by_destination": best[2] if best else None,
                          "arrival_with_pad": best[0] + 60 if best else None})
    return decisions


def execute(work, report):
    native.verify_engine_inputs(work)
    fixture.verify_inputs(work)
    engine = native.initialize_engine(work, report)
    with ExitStack() as scopes:
        report["itinerary_adapter"] = scopes.enter_context(base.isolate_cached_legs(engine.r5py))
        correction = report["walking_correction"] = {}
        correction["origin"] = scopes.enter_context(base.correct_street_origins(
            engine.r5py, work, work / native.smoke.ENGINE_NAME))
        correction["geometry"] = scopes.enter_context(base.correct_street_geometries(engine.r5py))
        for key in fixture.CASE_IDS:
            network = engine.r5py.TransportNetwork(
                work / "streets.osm.pbf", [work / f"{key}.gtfs.zip"], allow_errors=False)
            item = {"id": key, "queries": []}
            report["networks"].append(item)
            with chronology._network_evidence(engine, network, item), \
                    base.correct_interstop_fixture_index(network) as graph:
                item["walking_index"] = graph
                for longitude in DESTINATIONS:
                    query = _observe(engine, network, report, longitude)
                    query["decisions"] = _rank(query["native_control"]["samples"], item["native_catalog_before"])
                    item["queries"].append(query)
    report["status"] = "completed"


def main():
    work = Path.cwd().resolve()
    if not work.name.startswith(PREFIX) or work.is_relative_to(native.smoke.ROOT):
        raise ValueError("Launch through run_routing_final_walk_test.py.")
    report = {"status": "failed", "networks": [], "native_queries_attempted": 0,
              "native_transit_router_modified": False, "fixed_artificial_access_egress_costs": False,
              "explicit_egress_pad_seconds": 60}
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
