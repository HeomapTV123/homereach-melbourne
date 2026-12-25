"""Repeated visits and failure observations survive the composed native scopes."""
from contextlib import contextmanager
from copy import deepcopy
from datetime import timedelta
import importlib
import json
from pathlib import Path
from types import SimpleNamespace
import warnings

import pytest

from routing_retry_runner_helpers import assert_worker_restoration


ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def worker(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    module = importlib.import_module("_routing_loop_visits_worker")
    monkeypatch.setattr(module.native, "initialize_engine", lambda *_: pytest.fail("Unexpected native execution"))
    return module


def test_complete_permission_capture_keeps_separate_visits_to_the_same_physical_stop(worker):
    names = ["SCHEDULED", "SCHEDULED", "NONE", "NONE", "SCHEDULED", "NONE"]
    enums = [SimpleNamespace(name=lambda value=value: value) for value in names]
    pattern = SimpleNamespace(routeIndex=0, stops=[1, 2, 4, 2, 4, 3], pickups=enums, dropoffs=enums[::-1])
    ids = {i: "loop.gtfs:INTERSTOP_" + name for i, name in enumerate(["A", "B_IN", "B_OUT", "C", "D"])}
    layer = SimpleNamespace(trip_patterns=[pattern], get_stop_id_from_index=ids.__getitem__,
                            routes=[SimpleNamespace(route_id="onward")])
    observed = worker.capture._stop_permissions(SimpleNamespace(transit_layer=layer))
    assert observed == [dict(pattern_index=0, route_id="onward", stop_indices=[1, 2, 4, 2, 4, 3],
        stop_ids=["INTERSTOP_" + name for name in ["B_IN", "B_OUT", "D", "B_OUT", "D", "C"]],
        pickups=names, dropoffs=names[::-1])]
    observed[0]["stop_indices"][3] = 99
    observed[0]["dropoffs"][4] = "changed"
    assert pattern.stops == [1, 2, 4, 2, 4, 3] and enums[1].name() == "SCHEDULED"


def test_native_sample_capture_retains_duplicate_chains_with_visit_positions(worker):
    access = SimpleNamespace(back=None, time=4865, boardTime=-1, pattern=-1, trip=-1,
        round=1, stop=2, boardStopPosition=-1, alightStopPosition=-1, accessMode="WALK", egressMode=None)
    ride = SimpleNamespace(back=access, time=5448, boardTime=5388, pattern=1, trip=0,
        round=2, stop=4, boardStopPosition=3, alightStopPosition=4, accessMode="WALK", egressMode=None)
    final = SimpleNamespace(back=ride, time=5812, boardTime=0, pattern=-1, trip=-1,
        round=0, stop=-1, boardStopPosition=0, alightStopPosition=0, accessMode="WALK", egressMode="WALK")
    router = SimpleNamespace(finalStatesByDepartureTime={3600: [final, final]})
    samples = worker.native._native_samples(router, SimpleNamespace(date="2026-10-13"))
    assert len(samples) == 1 and samples[0]["departure_seconds"] == 3600
    first, duplicate = samples[0]["chains"]
    assert first == duplicate and first is not duplicate
    assert (first[1]["stop"], first[1]["board_stop_position"], first[1]["alight_stop_position"]) == (4, 3, 4)
    first[1]["board_stop_position"] = 1
    assert duplicate[1]["board_stop_position"] == ride.boardStopPosition == 3


@pytest.mark.parametrize("fault", [None, "walking-control", "native", "materialize", "extra-search",
    "hops", "permissions", "walks", "limits", "clock"])
def test_composed_capture_keeps_raw_duplicates_and_exit_observations(worker, monkeypatch, fault):
    events, planners = [], []
    network, request, classes = object(), object(), object()
    engine = SimpleNamespace(RegionalTask=object(), r5py=SimpleNamespace(TransportMode=object()))
    alignment = dict(request_unchanged_after_routing=False)
    hops = [dict(pattern_index=1, route_id="onward", stop_indices=[1, 2, 4, 2, 4, 3],
                 hops=[dict(type="LineString", coordinates=[(.018, .018), (.024, .018)])])]
    permissions = [dict(pattern_index=1, stop_indices=[1, 2, 4, 2, 4, 3], pickups=["SCHEDULED"] * 6)]
    walks = dict(access=[12], egress=[364, 304])
    duplicate = [dict(stop=4, board_stop_position=3, alight_stop_position=4, time=5448)]
    raw_samples = [dict(departure_seconds=3600, chains=[deepcopy(duplicate), deepcopy(duplicate)])]

    @contextmanager
    def network_evidence(_engine, _network, query):
        query["native_catalog_before"] = {"complete": True}
        try:
            yield
        finally:
            query["native_catalog_after"] = {"complete": True}
            events.append("network-exit")

    def read_pattern(kind, value):
        events.append(kind)
        result = deepcopy(value)
        if fault == kind and events.count(kind) == 2:
            result.clear()
        return result

    def control(_engine, _network, observed, departure):
        assert departure == "2026-10-14T01:00:00"
        events.append("control")
        if fault == "walking-control" and events.count("control") == 3:
            raise ValueError("Injected walking-control failure")
        return dict(id=observed["id"])

    def planner_class(actual_network, actual_request):
        assert actual_network is network and actual_request is request
        planner = SimpleNamespace()
        planners.append(planner)
        return planner

    def endpoint_walks(planner):
        assert planner is planners[0]
        events.append("walks")
        result = deepcopy(walks)
        if fault == "walks" and events.count("walks") == 2:
            result["access"][0] += 1
        return result

    def capture_exit(actual_request, actual_alignment):
        assert actual_request is request and actual_alignment is alignment
        events.append("clock-exit")
        alignment["request_unchanged_after_routing"] = fault != "clock"

    def native_control(_engine, _network, _request, planner, query, report):
        assert planner.MAX_ACCESS_TIME == timedelta(seconds=300)
        assert planner.MAX_EGRESS_TIME == timedelta(seconds=420)
        report["native_queries_attempted"] += 1
        query["native_control"] = dict(samples=deepcopy(raw_samples))
        events.append("native")
        if fault == "native":
            raise ValueError("Injected native failure after raw capture")

    def materialize(planner, actual_classes, mode, query):
        assert actual_classes is classes and mode is engine.r5py.TransportMode
        assert query["native_control"]["samples"] == raw_samples
        events.append("materialize")
        if fault == "materialize":
            raise ValueError("Injected materialization failure")
        if fault == "extra-search":
            planner.transit_paths = []
        if fault == "limits":
            planner.MAX_ACCESS_TIME += timedelta(seconds=1)
        return dict(rows=[], candidates=[], decisions=[], excluded_candidates=[], native_permission_findings=[],
                    native_identity_groups=[dict(native_path_indices=[0, 1])], order_invariant=True)

    monkeypatch.setattr(worker.accepted, "_network_evidence", network_evidence)
    monkeypatch.setattr(worker.capture.previous, "_native_hops", lambda _: read_pattern("hops", hops))
    monkeypatch.setattr(worker.capture, "_stop_permissions", lambda _: read_pattern("permissions", permissions))
    monkeypatch.setattr(worker.base, "_walking_control", control)
    monkeypatch.setattr(worker, "_request", lambda *_: request)
    monkeypatch.setattr(worker.scopes, "align_request", lambda *_: alignment)
    monkeypatch.setattr(worker.accepted, "_walking_settings", lambda planner, _request: dict(
        access=int(planner.MAX_ACCESS_TIME.total_seconds()), egress=int(planner.MAX_EGRESS_TIME.total_seconds())))
    monkeypatch.setattr(worker.scopes.prior.base, "_endpoint_walks", endpoint_walks)
    monkeypatch.setattr(worker.scopes.prior.clock_base, "_capture_exit", capture_exit)
    monkeypatch.setattr(worker.base, "_native_control", native_control)
    monkeypatch.setattr(worker.adapter, "materialize", materialize)
    report = dict(queries=[], walking_queries_attempted=0, native_queries_attempted=0)
    call = lambda: worker._capture_passenger(engine, network, worker.fixture.QUERY_CASES[0],
                                             report, planner_class, classes, {})
    if fault is None:
        call()
    else:
        with pytest.raises(ValueError, match="Injected|changed|additional"):
            call()
    query, = report["queries"]
    assert query["native_catalog_before"] == query["native_catalog_after"] == {"complete": True}
    assert query["native_hops_before"] == hops and query["stop_permissions_before"] == permissions
    assert query["native_hops_after"] == ([] if fault == "hops" else hops)
    assert query["stop_permissions_after"] == ([] if fault == "permissions" else permissions)
    assert events.count("hops") == events.count("permissions") == 2
    assert events[-1] == "network-exit"
    if fault == "walking-control":
        assert report["walking_queries_attempted"] == 3 and len(query["walking_controls"]) == 2
        assert not planners and "native_control" not in query
        return
    assert report["walking_queries_attempted"] == 5 and report["native_queries_attempted"] == 1
    assert query["native_control"]["samples"] == raw_samples
    assert len(query["native_control"]["samples"][0]["chains"]) == 2
    assert query["walks_before"] == walks and "walks_after" in query
    assert set(query["walking_limits"]) == {"scope", "before", "after"}
    assert query["walking_limits"]["scope"] == "planner_instance"
    assert events.count("clock-exit") == 1 and events.count("walks") == 2
    if fault not in ("native", "materialize"):
        assert query["native_identity_groups"] == [dict(native_path_indices=[0, 1])]


@pytest.mark.parametrize("changed_binding", [False, True])
def test_ten_networks_exit_all_correction_scopes_and_check_runtime_bindings(
        worker, tmp_path, monkeypatch, changed_binding):
    assert_worker_restoration(worker, tmp_path, monkeypatch, changed_binding,
                              error_match="binding", expected_networks=10)


@pytest.mark.parametrize("fault", [None, "execute", "existing-result"])
def test_main_retains_partial_raw_observations_on_execution_and_output_failure(
        worker, tmp_path, monkeypatch, capsys, fault):
    work = tmp_path / "homereach-loop-visits-unit"
    work.mkdir()
    monkeypatch.chdir(work)
    raw = [dict(native_control=dict(samples=[dict(chains=[[{"visit": 3}], [{"visit": 3}]])]))]

    def execute(actual_work, report):
        assert actual_work == work
        report["queries"] = deepcopy(raw)
        report["networks_attempted"] = 1
        warnings.warn("fixture warning", UserWarning)
        warnings.warn("fixture warning", UserWarning)
        if fault == "execute":
            raise ValueError("Injected error after repeated-stop capture")
        report["status"] = "completed"

    monkeypatch.setattr(worker, "execute", execute)
    target = work / "worker-result.json"
    if fault == "existing-result":
        target.write_bytes(b"original result remains intact")
    assert worker.main() == int(fault is not None)
    output = capsys.readouterr()
    if fault == "existing-result":
        assert target.read_bytes() == b"original result remains intact"
        report = json.loads(output.out)
        assert "FileExistsError" in report["report_write_error"]
    else:
        report = json.loads(target.read_bytes())
        assert not output.out
    assert report["queries"] == raw and report["networks_attempted"] == 1
    assert report["warnings"] == ["fixture warning"]
    assert report["status"] == ("completed" if fault is None else "failed")
    if fault == "execute":
        assert "Injected error" in report["error"] and "ValueError" in output.err


def test_misplaced_main_emits_failure_json_without_writing_into_the_checkout(worker, monkeypatch, capsys):
    monkeypatch.chdir(ROOT)
    target = ROOT / "worker-result.json"
    assert not target.exists()
    monkeypatch.setattr(worker, "execute", lambda *_: pytest.fail("Misplaced worker launched"))
    assert worker.main() == 1
    report = json.loads(capsys.readouterr().out)
    assert report["status"] == "failed" and report["queries"] == []
    assert "external temporary workspace" in report["error"]
    assert not target.exists()
