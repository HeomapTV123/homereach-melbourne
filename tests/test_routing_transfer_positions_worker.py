"""Exercise worker bounds and failure evidence without launching the native engine."""
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime, timedelta
import importlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest


ROOT = Path(__file__).resolve().parents[1]
CIVIL = "2026-10-14T01:00:00"


@pytest.fixture
def worker(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    module = importlib.import_module("_routing_transfer_positions_worker")
    monkeypatch.setattr(module.native, "initialize_engine", lambda *_: pytest.fail("Unexpected engine launch"))
    return module


def test_hop_capture_keeps_all_native_prefix_middle_and_terminal_segments(worker):
    expected_hops = (
        [[(.024, .018), (.006, .018)], [(.006, .018), (.012, .018)], [(.012, .018), (.030, .018)]],
        [[(.012, .018), (.018, .018)], [(.018, .018), (.024, .018)], [(.024, .018), (.030, .018)]],
    )
    calls = []

    def pattern(route, stops, coordinates):
        geometries = [SimpleNamespace(toText=lambda points=points:
            "LINESTRING (" + ", ".join(f"{x} {y}" for x, y in points) + ")") for points in coordinates]

        def get_hops(actual_layer):
            assert actual_layer is layer
            calls.append(route)
            return geometries

        return SimpleNamespace(routeIndex=route, stops=stops, getHopGeometries=get_hops)

    patterns = [pattern(1, [4, 0, 1, 3], expected_hops[0]), pattern(0, [1, 2, 4, 3], expected_hops[1])]
    layer = SimpleNamespace(trip_patterns=patterns,
                            routes=[SimpleNamespace(route_id="onward"), SimpleNamespace(route_id="feeder")])
    observed = worker._native_hops(SimpleNamespace(transit_layer=layer))
    expected = [dict(pattern_index=index, route_id=route, stop_indices=stops,
        hops=[dict(type="LineString", coordinates=points) for points in expected_hops[index]])
        for index, route, stops in ((0, "feeder", [4, 0, 1, 3]), (1, "onward", [1, 2, 4, 3]))]
    assert json.loads(json.dumps(observed)) == json.loads(json.dumps(expected))
    assert calls == [1, 0]
    observed[0]["stop_indices"][0] = 77
    observed[0]["hops"].pop()
    assert patterns[0].stops == [4, 0, 1, 3] and len(patterns[0].getHopGeometries(layer)) == 3


@pytest.mark.parametrize("longitude", [.027266, .027270, .027275])
def test_request_uses_origin_a_two_rides_and_the_reviewed_search_limits(worker, monkeypatch, longitude):
    calls, network, destinations = [], object(), object()
    request = SimpleNamespace(_regional_task=SimpleNamespace(toLon=-1, toLat=-1))

    def regional_task(actual_network, **kwargs):
        assert actual_network is network
        calls.append(kwargs)
        return request

    def points(actual_engine, coordinates, destination_id):
        assert actual_engine is engine and coordinates == (longitude, .018)
        assert destination_id == worker.native.smoke.DESTINATION_ID
        return destinations

    engine = SimpleNamespace(RegionalTask=regional_task, Point=lambda *xy: xy,
                             r5py=SimpleNamespace(TransportMode=SimpleNamespace(BUS="BUS", WALK="WALK")))
    monkeypatch.setattr(worker.base, "_points", points)
    case = dict(civil_departure=CIVIL, destination_lon=longitude)
    assert worker._request(engine, network, case) is request
    assert calls == [dict(origin=(.0061, .018), destinations=destinations,
        departure=datetime(2026, 10, 14, 1), departure_time_window=timedelta(seconds=360),
        transport_modes=["BUS"], access_modes=["WALK"], egress_modes=["WALK"],
        max_time=timedelta(seconds=2400), max_time_walking=timedelta(seconds=1200),
        max_public_transport_rides=2, speed_walking=3.6)]
    assert (request._regional_task.toLon, request._regional_task.toLat) == (longitude, .018)


@pytest.mark.parametrize("failed_control", range(5))
def test_failed_walking_control_is_counted_and_both_hop_snapshots_survive(worker, monkeypatch, failed_control):
    attempts, exits, hop_reads = [], [], []
    hops = [dict(pattern_index=0, route_id="fixture-route", stop_indices=[4, 0, 1, 3], hops=[])]

    @contextmanager
    def network_evidence(*args):
        try:
            yield
        finally:
            exits.append("network")

    def native_hops(network):
        hop_reads.append(network)
        return deepcopy(hops)

    def walking_control(engine, network, control, departure):
        assert departure == CIVIL
        attempts.append(control)
        if len(attempts) == failed_control + 1:
            raise ValueError("Injected walking control failure")
        return dict(id=control["id"], observed=True)

    monkeypatch.setattr(worker.accepted, "_network_evidence", network_evidence)
    monkeypatch.setattr(worker, "_native_hops", native_hops)
    monkeypatch.setattr(worker.base, "_walking_control", walking_control)
    monkeypatch.setattr(worker, "_request", lambda *_: pytest.fail("A failed control reached transit request creation"))
    report = dict(queries=[], walking_queries_attempted=0)
    network = object()
    with pytest.raises(ValueError, match="Injected walking"):
        worker._capture_passenger(None, network, worker.fixture.QUERY_CASES[0], report, None, None, {})
    assert len(attempts) == report["walking_queries_attempted"] == failed_control + 1
    expected = ("access", "egress_D", "egress_C", "transfer", "direct")
    assert [item["id"] for item in attempts] == list(expected[:failed_control + 1])
    assert attempts[0]["origin"] == (.0061, .018) and attempts[0]["destination"] == (.006, .018)
    query = report["queries"][0]
    assert query["walking_controls"] == [dict(id=name, observed=True) for name in expected[:failed_control]]
    assert query["origin_lon"] == .0061 and query["max_public_transport_rides"] == 2
    assert query["native_hops_before"] == query["native_hops_after"] == hops
    assert hop_reads == [network, network] and exits == ["network"]


@pytest.mark.parametrize("fault", [None, "native", "materialization", "extra-search", "walks", "limits", "native-hops"])
def test_passenger_failures_retain_request_walk_and_hop_exit_evidence(worker, monkeypatch, fault):
    events, planners = [], []
    network, request, classes = object(), object(), object()
    engine = SimpleNamespace(RegionalTask=object(), r5py=SimpleNamespace(TransportMode=object()))
    walks = dict(access=dict(A=12), egress=dict(D=364, C=303))
    hops = [dict(pattern_index=0, route_id="fixture-route", stop_indices=[4, 0, 1, 3], hops=[])]
    alignment = dict(request_unchanged_after_routing=False)

    @contextmanager
    def network_evidence(*args):
        try:
            yield
        finally:
            events.append("network-exit")

    def planner_class(actual_network, actual_request):
        assert actual_network is network and actual_request is request
        planner = SimpleNamespace()
        planners.append(planner)
        return planner

    def native_hops(actual_network):
        assert actual_network is network
        events.append("hops")
        result = deepcopy(hops)
        if fault == "native-hops" and events.count("hops") == 2:
            result[0]["route_id"] = "changed-route"
        return result

    def walking_settings(planner, actual_request):
        assert actual_request is request
        return dict(access_limit_seconds=int(planner.MAX_ACCESS_TIME.total_seconds()),
                    egress_limit_seconds=int(planner.MAX_EGRESS_TIME.total_seconds()))

    def endpoint_walks(planner):
        assert planner is planners[0]
        events.append("walks")
        result = deepcopy(walks)
        if fault == "walks" and events.count("walks") == 2:
            result["access"]["A"] += 1
        return result

    def capture_exit(actual_request, actual_alignment):
        assert actual_request is request and actual_alignment is alignment
        actual_alignment["request_unchanged_after_routing"] = True
        events.append("clock-exit")

    def native_control(actual_engine, actual_network, actual_request, planner, query, report):
        assert actual_engine is engine and actual_network is network and actual_request is request
        assert planner.MAX_ACCESS_TIME == timedelta(seconds=300)
        assert planner.MAX_EGRESS_TIME == timedelta(seconds=420)
        assert len(query["walking_controls"]) == 5
        events.append("native")
        if fault == "native":
            raise ValueError("Injected native failure")

    def materialize(planner, actual_classes, mode, query):
        assert actual_classes is classes and mode is engine.r5py.TransportMode
        events.append("materialization")
        if fault == "materialization":
            raise ValueError("Injected materialization failure")
        if fault == "extra-search":
            planner.transit_paths = []
        if fault == "limits":
            planner.MAX_ACCESS_TIME += timedelta(seconds=1)
        return dict(serialized_marker=True)

    monkeypatch.setattr(worker.accepted, "_network_evidence", network_evidence)
    monkeypatch.setattr(worker, "_native_hops", native_hops)
    monkeypatch.setattr(worker.base, "_walking_control", lambda _e, _n, control, _d: dict(id=control["id"]))
    monkeypatch.setattr(worker, "_request", lambda *_: request)
    monkeypatch.setattr(worker.scopes, "align_request", lambda *_: alignment)
    monkeypatch.setattr(worker.accepted, "_walking_settings", walking_settings)
    monkeypatch.setattr(worker.scopes.prior.base, "_endpoint_walks", endpoint_walks)
    monkeypatch.setattr(worker.scopes.prior.clock_base, "_capture_exit", capture_exit)
    monkeypatch.setattr(worker.base, "_native_control", native_control)
    monkeypatch.setattr(worker.adapter, "materialize", materialize)
    report = dict(queries=[], walking_queries_attempted=0)
    if fault is None:
        worker._capture_passenger(engine, network, worker.fixture.QUERY_CASES[0], report, planner_class, classes, {})
    else:
        message = {"native": "Injected native", "materialization": "Injected materialization",
                   "extra-search": "extra", "walks": "changed", "limits": "changed", "native-hops": "changed"}[fault]
        with pytest.raises(ValueError, match=message):
            worker._capture_passenger(engine, network, worker.fixture.QUERY_CASES[0], report, planner_class, classes, {})
    query = report["queries"][0]
    assert report["walking_queries_attempted"] == 5
    assert query["native_hops_before"] == hops
    if fault == "native-hops":
        assert query["native_hops_after"][0]["route_id"] == "changed-route"
    else:
        assert query["native_hops_after"] == hops
    assert query["clock_alignment"]["request_unchanged_after_routing"]
    assert query["walks_before"] == walks and "walks_after" in query
    assert query["walking_limits"]["before"] == dict(access_limit_seconds=300, egress_limit_seconds=420)
    assert "after" in query["walking_limits"]
    assert events.count("hops") == events.count("walks") == 2
    assert events.count("native") == events.count("clock-exit") == 1
    assert events.count("materialization") == int(fault != "native") and events[-1] == "network-exit"


@pytest.mark.parametrize("changed_binding", [False, True])
def test_completed_queries_cannot_hide_an_unrestored_runtime_binding(worker, tmp_path, monkeypatch, changed_binding):
    original, planner_class, request_class = object(), object(), object()
    owner = SimpleNamespace(serializer=original)
    active, audits, captured, archives = [], [], [], []
    report = dict(status="failed", queries=[], networks_attempted=0)

    def scope(name):
        @contextmanager
        def guard(*args):
            active.append(name)
            audit = dict(restored=False)
            audits.append(audit)
            try:
                yield audit
            finally:
                audit["restored"] = True
                assert active.pop() == name
        return guard

    def network(streets, timetables, *, allow_errors):
        assert active == ["legs", "origin", "geometry"]
        assert streets == tmp_path / "streets.osm.pbf" and allow_errors is False
        archives.extend(timetables)
        return object()

    engine = SimpleNamespace(r5py=SimpleNamespace(TransportNetwork=network), RegionalTask=request_class)

    def capture(actual_engine, actual_network, case, result, planner, classes, graph):
        assert actual_engine is engine and planner is planner_class and active[-1] == "index"
        captured.append(case["id"])
        if changed_binding:
            owner.serializer = object()

    monkeypatch.setattr(worker.native, "verify_engine_inputs", lambda *_: None)
    monkeypatch.setattr(worker.fixture, "verify_inputs", lambda *_: {"declared": "offline inputs"})
    monkeypatch.setattr(worker.native, "initialize_engine", lambda *_: engine)
    monkeypatch.setattr(worker.accepted, "_verified_runtime", lambda *_: (
        planner_class, request_class, {}, {"declared": "serializer hash"}, [(owner, "serializer", original)]))
    monkeypatch.setattr(worker.base, "verify_transfer_serializer", lambda *_: {"declared": "transfer hash"})
    monkeypatch.setattr(worker.base, "isolate_cached_legs", scope("legs"))
    monkeypatch.setattr(worker.base, "correct_street_origins", scope("origin"))
    monkeypatch.setattr(worker.base, "correct_street_geometries", scope("geometry"))
    monkeypatch.setattr(worker.scopes, "corrected_index", scope("index"))
    monkeypatch.setattr(worker, "_capture_passenger", capture)
    if changed_binding:
        with pytest.raises(ValueError, match="binding"):
            worker.execute(tmp_path, report)
        assert report["status"] == "failed"
    else:
        worker.execute(tmp_path, report)
        assert report["status"] == "completed"
    assert captured == [case["id"] for case in worker.fixture.QUERY_CASES]
    assert report["networks_attempted"] == 2
    assert archives == [tmp_path / source["projected_name"] for source in worker.fixture.SOURCE_FIXTURES]
    assert not active and all(audit["restored"] for audit in audits)
