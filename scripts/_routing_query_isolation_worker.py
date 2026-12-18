"""Run serial passenger queries on one base network and its private R5 scenario."""
from __future__ import annotations

from contextlib import ExitStack
from copy import copy
from datetime import datetime, timedelta
import json
from pathlib import Path
import sys
import traceback
import warnings

if __name__ == "__main__":
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import _routing_alternatives_worker as prior
import routing_transfer_itinerary_adapter as walking
import run_routing_query_isolation_test as runner

base, native, boundary, fixture = prior.base, prior.native, prior.boundary, prior.fixture


def verify_inputs(work):
    native.verify_engine_inputs(work)
    ledgers = runner.read_sidecar(work)
    for item in runner.SOURCE_FIXTURES:
        key = item["case_id"]
        tables, ledger = fixture.prepare_projection(work / item["source_name"], case_id=key)
        path = work / item["projected_name"]
        if ledger != ledgers[key] or native.smoke.sha256(path) != ledger["projected_sha256"]:
            raise ValueError("Unverified timetable or ledger for " + key)
        native.verify_timetable(path, tables, key)
    return ledgers


def _observe(engine, network, report, case):
    """Use the unchanged native control and five-leg assessment on either network."""
    observed = {"id": case["id"], "departure": case["civil_departure"],
                "departure_time_window_seconds": 360, "max_time_seconds": 1800,
                "max_time_walking_seconds": 900, "max_public_transport_rides": 2,
                "transport_modes": ["BUS"], "walking_controls": []}
    with boundary.prior._network_evidence(engine, network, observed):
        with base.correct_interstop_fixture_index(network) as graph:
            observed["walking_index"] = graph
            for control in fixture.WALKING_CONTROLS:
                report["walking_queries_attempted"] += 1
                observed["walking_controls"].append(
                    base._walking_control(engine, network, control, observed["departure"]))
            boundary._observe_transit(engine, network, report, observed)
    return observed


def _passenger(engine, network, report):
    """A different origin near B_OUT, one BUS and actual planner endpoint walks."""
    from r5py.r5.trip_planner import TripPlanner

    report["control_queries_attempted"] += 1
    control = {}
    with boundary.prior._network_evidence(engine, network, control), \
            base.correct_interstop_fixture_index(network) as graph, \
            base.bounded_interstop_walk_searches(engine.r5py) as limits:
        control.update(walking_index=graph, walking_limits=limits)
        request = engine.RegionalTask(
            network, origin=engine.Point(0.0181, 0.018),
            destinations=base._points(engine, fixture.DESTINATION, native.smoke.DESTINATION_ID),
            departure=datetime(2026, 10, 14, 1, 20, 50), departure_time_window=timedelta(seconds=360),
            transport_modes=[engine.r5py.TransportMode.BUS], access_modes=[engine.r5py.TransportMode.WALK],
            egress_modes=[engine.r5py.TransportMode.WALK], max_time=timedelta(minutes=30),
            max_time_walking=timedelta(minutes=15), max_public_transport_rides=1,
            speed_walking=native.smoke.WALK_SPEED_KMH)
        task = request._regional_task
        task.toLon, task.toLat = fixture.DESTINATION
        # Express 01:20:50 on the same projected clock as the two-ride search.
        task.date = engine.LocalDate.parse("2026-10-13")
        task.fromTime, task.toTime = 91250, 91610
        planner = TripPlanner(network, request)
        control["walks_before"] = walking._endpoint_walks(planner)
        base._native_control(engine, network, request, planner, control, report)
        control["walks_after"] = walking._endpoint_walks(planner)
    return control


def _excluded(first):
    """Permit one unambiguous refusal, never a route or a whole pattern."""
    trigger = prior._retry_trigger(first, first["id"] + "_retry")
    schedules = first["native_catalog_before"]["schedules"]
    matches = [s for s in schedules if s["trip_id"] == trigger["excluded_projected_trip_id"]]
    if (len(matches) != 1 or type(matches[0]["pattern_index"]) is not int or matches[0]["pattern_index"] != 1
            or matches[0]["stop_ids"] != ["INTERSTOP_B_OUT", "INTERSTOP_C"]
            or matches[0]["frequency_based"] is not False
            or matches[0]["scoped_trip_id"] != "projected-" + first["id"] + ".gtfs:" + matches[0]["trip_id"]
            or sum(s["pattern_index"] == 1 for s in schedules) < 2):
        raise ValueError("Refusal must identify one scoped second ride with a surviving pattern.")
    return matches[0]["scoped_trip_id"]


def _scenario(engine, network, excluded):
    """Use R5's public scenario lifecycle, including its derived-index maintenance."""
    java = engine.jpype.JClass
    scenario = java("com.conveyal.r5.analyst.scenario.Scenario")()
    removal = java("com.conveyal.r5.analyst.scenario.RemoveTrips")()
    removal.trips = java("java.util.Collections").singleton(java("java.lang.String")(excluded))
    scenario.id = "homereach-private-" + excluded
    scenario.modifications.add(removal)
    original = network._transport_network
    scenario.feedChecksums = original.transitLayer.feedChecksums
    private = scenario.applyToTransportNetwork(original)
    if private is None or removal.errors or removal.warnings or _same(engine, original, private):
        raise ValueError("R5 could not apply the one-trip scenario cleanly.")
    # Never rebind the original wrapper. Discard both cached Python layer
    # wrappers, which otherwise still reference the base Java network.
    view = copy(network)
    if view is network:
        raise ValueError("Cannot detach the r5py transport network wrapper.")
    view._transport_network = private
    for key in ("street_layer", "transit_layer"):
        vars(view).pop(key, None)
    return view


def _same(engine, left, right):
    """Compare Java references, including when JPype creates new Python proxies."""
    if left is None or right is None:
        return False
    identities = engine.jpype.JClass("java.util.IdentityHashMap")()
    identities.put(left, left)
    return bool(identities.containsKey(right))


def _sharing(engine, original, view, excluded):
    a, b = original._transport_network, view._transport_network
    for wrapper, java in ((original, a), (view, b)):
        if (not _same(engine, wrapper.transit_layer._transit_layer, java.transitLayer)
                or not _same(engine, wrapper.street_layer._street_layer, java.streetLayer)):
            raise ValueError("Stale Python layer wrapper.")
    pa, pb = a.transitLayer.tripPatterns, b.transitLayer.tripPatterns
    if len(pa) != 2 or len(pb) != 2:
        raise ValueError("A whole pattern was lost.")
    surviving = [s for s in pa.get(1).tripSchedules if str(s.tripId) != excluded]
    current = list(pb.get(1).tripSchedules)
    return {
        "distinct_network": not _same(engine, a, b),
        "distinct_transit_layer": not _same(engine, a.transitLayer, b.transitLayer),
        "shared_edge_store": _same(engine, a.streetLayer.edgeStore, b.streetLayer.edgeStore),
        "shared_vertex_store": _same(engine, a.streetLayer.vertexStore, b.streetLayer.vertexStore),
        "shared_first_pattern": _same(engine, pa.get(0), pb.get(0)),
        "distinct_second_pattern": not _same(engine, pa.get(1), pb.get(1)),
        "shared_surviving_schedules": bool(surviving) and len(current) == len(surviving)
            and all(_same(engine, x, y) for x, y in zip(current, surviving, strict=True)),
    }


def _retry(engine, network, report, case, first):
    excluded = _excluded(first)
    original = network._transport_network
    isolation = {"control_phases": []}
    controls = []

    def observe_base(phase):
        if not _same(engine, original, network._transport_network):
            raise ValueError("The base network was replaced.")
        controls.append(_passenger(engine, network, report))
        isolation["control_phases"].append(phase)

    observe_base("before_copy")
    report["scenario_copies_attempted"] += 1
    view = _scenario(engine, network, excluded)
    sharing = _sharing(engine, network, view, excluded)
    if not all(sharing.values()):
        raise ValueError("R5 scenario identity checks failed: " + str(sharing))
    observe_base("private_ready")
    retry = _observe(engine, view, report, case)
    observe_base("after_retry")
    if sharing != _sharing(engine, network, view, excluded):
        raise ValueError("R5 scenario references changed during routing.")
    isolation.update(sharing, base_network_retained=_same(engine, original, network._transport_network))
    for role, wrapper, observation in (("base", network, first), ("private", view, retry)):
        layer = wrapper._transport_network.transitLayer
        isolation[role + "_catalog_unchanged"] = (
            base.native_catalog(layer) == observation["native_catalog_before"] == observation["native_catalog_after"])
        isolation[role + "_transfers_unchanged"] = (
            native.transfer_inventory(layer) == observation["street_transfers_before"]
            == observation["street_transfers_after"])
    if not all(isolation.values()):
        raise ValueError("A live timetable or transfer inventory changed.")
    return {"id": case["id"], "excluded_scoped_trip_id": excluded, "controls": controls,
            "query": retry, "isolation": isolation}


def execute(work, report):
    report["projections"] = verify_inputs(work)
    engine = native.initialize_engine(work, report)
    report["transfer_source_sha256"] = base.verify_transfer_serializer(engine.r5py)
    with ExitStack() as scopes:
        report["itinerary_adapter"] = scopes.enter_context(base.isolate_cached_legs(engine.r5py))
        correction = report["walking_correction"] = {}
        correction["origin"] = scopes.enter_context(base.correct_street_origins(
            engine.r5py, work, work / native.smoke.ENGINE_NAME))
        correction["geometry"] = scopes.enter_context(base.correct_street_geometries(engine.r5py))
        for case, item in zip(runner.CASES, runner.SOURCE_FIXTURES, strict=True):
            report["networks_attempted"] += 1
            network = engine.r5py.TransportNetwork(
                work / "streets.osm.pbf", [work / item["projected_name"]], allow_errors=False)
            first = _observe(engine, network, report, case)
            report["queries"].append(first)
            if first["boarding_assessment"]["outcome"] == "rejected":
                report["retries"].append(_retry(engine, network, report, case, first))
    report["status"] = "completed"


def main():
    work = Path.cwd().resolve()
    if not work.name.startswith(runner.WORKSPACE_PREFIX) or work.is_relative_to(native.smoke.ROOT):
        raise ValueError("Launch through run_routing_query_isolation_test.py.")
    report = {
        "status": "failed", "networks_attempted": 0, "queries_attempted": 0,
        "native_queries_attempted": 0, "walking_queries_attempted": 0, "queries": [], "retries": [],
        "control_queries_attempted": 0, "scenario_copies_attempted": 0,
        "itinerary_mode": "isolated_legs", "transit_itinerary_serialization_used": True,
        "native_transit_router_modified": False, "fixed_artificial_access_egress_costs": False,
        "interstop_transfer_model": "unchanged_native_street_transfers",
        "physical_transfer_model": "interstop_B_IN_to_B_OUT_native_street_walk",
        "boarding_model": "post_serialization_whole_query", "explicit_egress_pad_seconds": 60,
        "retry_model": "private_r5_remove_trips_scenario_copy",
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
