"""Three-ride capture retains observations and closes every scope on failure."""
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime, timedelta
import importlib
import json
from pathlib import Path
from types import SimpleNamespace
import warnings

import pytest


ROOT = Path(__file__).resolve().parents[1]
CONTROL_IDS = ("access", "egress", "transfer_first", "transfer_second", "direct")


@pytest.fixture
def worker(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    module = importlib.import_module("_routing_two_transfers_worker")
    monkeypatch.setattr(module.native, "initialize_engine", lambda *_: pytest.fail("Native execution is outside these tests"))
    return module


def test_both_physical_transfer_controls_have_distinct_directed_endpoints(worker):
    assert worker._controls() == (
        dict(id="access", origin=(.0061, .018), destination=(.006, .018)),
        dict(id="egress", origin=(.036, .018), destination=(.0359, .018)),
        dict(id="transfer_first", origin=(.012, .018), destination=(.018, .018)),
        dict(id="transfer_second", origin=(.024, .018), destination=(.030, .018)),
        dict(id="direct", origin=(.0061, .018), destination=(.0359, .018)),
    )


@pytest.mark.parametrize("rides", (2, 3))
def test_request_binds_the_passenger_endpoint_modes_limits_and_ride_cap(worker, monkeypatch, rides):
    calls, network, destinations = [], object(), object()
    request = SimpleNamespace(_regional_task=SimpleNamespace(toLon=-1, toLat=-1))
    def regional_task(actual_network, **kwargs):
        assert actual_network is network
        calls.append(kwargs)
        return request
    engine = SimpleNamespace(RegionalTask=regional_task, Point=lambda *coordinates: coordinates,
        r5py=SimpleNamespace(TransportMode=SimpleNamespace(BUS="BUS", WALK="WALK")))
    def points(actual_engine, coordinates, destination_id):
        assert actual_engine is engine and coordinates == (.0359, .018)
        assert destination_id == worker.native.smoke.DESTINATION_ID
        return destinations
    monkeypatch.setattr(worker.base, "_points", points)
    case = dict(civil_departure="2026-10-14T01:00:00", max_public_transport_rides=rides)
    assert worker._request(engine, network, case) is request
    assert calls == [dict(origin=(.0061, .018), destinations=destinations, departure=datetime(2026, 10, 14, 1),
        departure_time_window=timedelta(seconds=360), transport_modes=["BUS"], access_modes=["WALK"], egress_modes=["WALK"],
        max_time=timedelta(minutes=60), max_time_walking=timedelta(minutes=30),
        max_public_transport_rides=rides, speed_walking=3.6)]
    assert (request._regional_task.toLon, request._regional_task.toLat) == (.0359, .018)


@pytest.mark.parametrize("fault", (None, "first-walk", "second-walk", "native", "materialize", "extra-search", "walks", "limits", "clock", "hops", "permissions"))
def test_capture_keeps_raw_seven_state_paths_and_failure_exit_evidence(worker, monkeypatch, fault):
    network, request, classes = object(), object(), object()
    engine = SimpleNamespace(RegionalTask=object(), r5py=SimpleNamespace(TransportMode=object()))
    events, planners = [], []
    alignment = dict(request_unchanged_after_routing=False)
    walks = dict(access=[12], egress=[12])
    hops = [dict(route_id=role, stop_indices=stops) for role, stops in
            (("FIRST", [0, 1]), ("MIDDLE", [2, 4]), ("LAST", [3, 5]))]
    permissions = [dict(route_id=role, pickups=["SCHEDULED", "SCHEDULED"], dropoffs=["SCHEDULED", "SCHEDULED"])
                   for role in ("FIRST", "MIDDLE", "LAST")]
    chain = [dict(state=role, time=clock) for role, clock in zip(
        ("access", "first", "transfer_first", "middle", "transfer_second", "last", "egress"),
        (90012, 90600, 91266, 91628, 92294, 92656, 92728), strict=True)]
    samples = [dict(departure_seconds=90000, chains=[chain, deepcopy(chain)]), dict(departure_seconds=90228, chains=[])]

    @contextmanager
    def network_evidence(_engine, _network, query):
        query["native_catalog_before"] = {"observed": True}
        try:
            yield
        finally:
            query["native_catalog_after"] = {"observed": True}
            events.append("network-exit")

    def pattern(kind, value):
        events.append(kind)
        return [] if fault == kind and events.count(kind) == 2 else deepcopy(value)

    def walking_control(_engine, _network, control, departure):
        assert departure == "2026-10-14T01:00:00"
        events.append(control["id"])
        rejected = {"first-walk": "transfer_first", "second-walk": "transfer_second"}.get(fault)
        if control["id"] == rejected:
            raise RuntimeError("injected walking failure")
        return dict(control, observed=True)

    def planner_class(actual_network, actual_request):
        assert actual_network is network and actual_request is request
        planner = SimpleNamespace()
        planners.append(planner)
        return planner

    def endpoint_walks(planner):
        events.append("walks")
        result = deepcopy(walks)
        if fault == "walks" and events.count("walks") == 2:
            result["egress"][0] = 13
        return result

    def capture_exit(actual_request, actual_alignment):
        assert actual_request is request and actual_alignment is alignment
        events.append("clock-exit")
        alignment["request_unchanged_after_routing"] = fault != "clock"

    def native_control(_engine, _network, _request, planner, query, report):
        assert planner.MAX_ACCESS_TIME == timedelta(seconds=300)
        assert planner.MAX_EGRESS_TIME == timedelta(seconds=420)
        report["native_queries_attempted"] += 1
        query["native_control"] = dict(samples=deepcopy(samples))
        events.append("native")
        if fault == "native":
            raise RuntimeError("injected native failure")

    def materialize(planner, actual_classes, modes, query):
        assert actual_classes is classes and modes is engine.r5py.TransportMode
        assert query["native_control"]["samples"] == samples
        events.append("materialize")
        if fault == "materialize":
            raise RuntimeError("injected materialization failure")
        if fault == "extra-search":
            planner.transit_paths = []
        if fault == "limits":
            planner.MAX_EGRESS_TIME += timedelta(seconds=1)
        return dict(rows=[], candidates=[], decisions=[], order_invariant=True, rejected_native_paths=[])

    monkeypatch.setattr(worker.accepted, "_network_evidence", network_evidence)
    monkeypatch.setattr(worker.capture.previous, "_native_hops", lambda _: pattern("hops", hops))
    monkeypatch.setattr(worker.capture, "_stop_permissions", lambda _: pattern("permissions", permissions))
    monkeypatch.setattr(worker.base, "_walking_control", walking_control)
    monkeypatch.setattr(worker, "_request", lambda *_: request)
    monkeypatch.setattr(worker.scopes, "align_request", lambda *_: alignment)
    monkeypatch.setattr(worker.accepted, "_walking_settings", lambda p, r: dict(
        access=int(p.MAX_ACCESS_TIME.total_seconds()), egress=int(p.MAX_EGRESS_TIME.total_seconds())))
    monkeypatch.setattr(worker.capture.scopes.prior.base, "_endpoint_walks", endpoint_walks)
    monkeypatch.setattr(worker.capture.scopes.prior.clock_base, "_capture_exit", capture_exit)
    monkeypatch.setattr(worker.base, "_native_control", native_control)
    report = worker._initial_report()
    def run():
        worker._capture_passenger(engine, network, worker.fixture.QUERY_CASES[0], report, planner_class, classes, {}, materialize)
    if fault:
        with pytest.raises((RuntimeError, ValueError), match="injected|changed|another"):
            run()
    else:
        run()
    query, = report["queries"]
    assert events[-1] == "network-exit"
    assert query["native_catalog_before"] == query["native_catalog_after"]
    assert query["native_hops_before"] == hops and query["stop_permissions_before"] == permissions
    assert query["native_hops_after"] == ([] if fault == "hops" else hops)
    assert query["stop_permissions_after"] == ([] if fault == "permissions" else permissions)
    if fault in ("first-walk", "second-walk"):
        attempts = 3 if fault == "first-walk" else 4
        assert report["walking_queries_attempted"] == attempts
        assert [item["id"] for item in query["walking_controls"]] == list(CONTROL_IDS[:attempts - 1])
        assert not planners and report["native_queries_attempted"] == 0
    else:
        assert report["walking_queries_attempted"] == 5 and report["native_queries_attempted"] == 1
        assert query["native_control"]["samples"] == samples
        assert query["walks_before"] == walks and "walks_after" in query
        assert events.count("clock-exit") == 1 and events.count("walks") == 2
        assert query["walking_limits"]["scope"] == "planner_instance"


@pytest.mark.parametrize("fault", (None, "query", "network", "binding", "request-binding"))
def test_twelve_queries_reuse_ten_networks_and_close_the_complete_scope_stack(worker, monkeypatch, tmp_path, fault):
    active, audits, networks, captures = [], [], [], []
    original, planner, request, materialize = object(), object(), object(), object()
    owner = SimpleNamespace(serializer=original)
    @contextmanager
    def scope(name):
        active.append(name)
        audit = dict(restored=False)
        audits.append(audit)
        try:
            yield audit
        finally:
            audit["restored"] = True
            assert active.pop() == name
    def network(streets, feeds, *, allow_errors):
        assert active == ["legs", "origin", "geometry"] and allow_errors is False
        assert streets == tmp_path / "streets.osm.pbf"
        if fault == "network" and len(networks) == 2:
            raise RuntimeError("network construction failed")
        value = SimpleNamespace(feed=feeds[0])
        networks.append(value)
        return value
    engine = SimpleNamespace(r5py=SimpleNamespace(TransportNetwork=network), RegionalTask=request)
    def capture(_engine, actual_network, case, report, actual_planner, classes, graph, actual_materialize):
        assert _engine is engine and actual_planner is planner and actual_materialize is materialize
        assert active == ["legs", "origin", "geometry", "index"]
        captures.append((case["id"], actual_network))
        if fault == "query" and len(captures) == 4:
            raise RuntimeError("passenger query failed")
        if fault == "binding":
            owner.serializer = object()
    monkeypatch.setattr(worker.native, "verify_engine_inputs", lambda *_: None)
    monkeypatch.setattr(worker.fixture, "verify_inputs", lambda *_: {"reviewed": True})
    monkeypatch.setattr(worker.native, "initialize_engine", lambda *_: engine)
    monkeypatch.setattr(worker.accepted, "_verified_runtime", lambda *_: (
        planner, object() if fault == "request-binding" else request, {}, {}, [(owner, "serializer", original)]))
    monkeypatch.setattr(worker.base, "verify_transfer_serializer", lambda *_: {})
    monkeypatch.setattr(worker.base, "isolate_cached_legs", lambda *_: scope("legs"))
    monkeypatch.setattr(worker.base, "correct_street_origins", lambda *_: scope("origin"))
    monkeypatch.setattr(worker.base, "correct_street_geometries", lambda *_: scope("geometry"))
    monkeypatch.setattr(worker.scopes, "corrected_index", lambda *_: scope("index"))
    monkeypatch.setattr(worker, "_capture_passenger", capture)
    report = worker._initial_report()
    if fault:
        with pytest.raises((RuntimeError, ValueError), match="failed|binding"):
            worker.execute(tmp_path, report, materialize=materialize)
        assert report["status"] == "failed"
    else:
        worker.execute(tmp_path, report, materialize=materialize)
        assert report["status"] == "completed"
    assert not active and all(audit["restored"] for audit in audits)
    if fault in (None, "binding"):
        assert [key for key, _ in captures] == [case["id"] for case in worker.fixture.QUERY_CASES]
        assert len(networks) == report["networks_attempted"] == 10
        assert captures[-2][1] is captures[0][1] and captures[-1][1] is captures[5][1]
        assert [item.feed for item in networks] == [tmp_path / item["projected_name"] for item in worker.fixture.SOURCE_FIXTURES]
    elif fault == "request-binding":
        assert not networks and not captures and not audits


@pytest.mark.parametrize("fault", (None, "execute", "existing-file", "existing-symlink"))
def test_main_preserves_partial_observations_and_never_overwrites_a_result(worker, tmp_path, monkeypatch, capsys, fault):
    work = tmp_path / "homereach-two-transfers-offline"
    work.mkdir()
    monkeypatch.chdir(work)
    raw = [dict(native_control=dict(samples=[dict(chains=[[dict(ride=3)]])]))]
    def execute(actual_work, report):
        assert actual_work == work
        report["queries"] = deepcopy(raw)
        warnings.warn("fixture observation", UserWarning)
        warnings.warn("fixture observation", UserWarning)
        if fault == "execute":
            raise RuntimeError("failure after native observations")
        report["status"] = "completed"
    monkeypatch.setattr(worker, "execute", execute)
    target = work / "worker-result.json"
    protected = tmp_path / "protected.json"
    protected.write_bytes(b"retained user result")
    if fault == "existing-file":
        target.write_bytes(b"existing result")
    elif fault == "existing-symlink":
        target.symlink_to(protected)
    assert worker.main() == int(fault is not None)
    output = capsys.readouterr()
    if fault in ("existing-file", "existing-symlink"):
        report = json.loads(output.out)
        assert "FileExistsError" in report["report_write_error"]
        assert target.read_bytes() == (b"existing result" if fault == "existing-file" else b"retained user result")
    else:
        report = json.loads(target.read_text())
        assert not output.out
    assert protected.read_bytes() == b"retained user result"
    assert report["queries"] == raw and report["warnings"] == ["fixture observation"]
    assert report["status"] == ("completed" if fault is None else "failed")
    if fault == "execute":
        assert "failure after native observations" in report["error"] and "RuntimeError" in output.err


@pytest.mark.parametrize("inside_checkout", (False, True))
def test_worker_requires_both_the_external_location_and_the_workspace_prefix(worker, tmp_path, monkeypatch, capsys, inside_checkout):
    work = tmp_path / ("homereach-two-transfers-wrong-root" if inside_checkout else "wrong-prefix")
    work.mkdir()
    monkeypatch.chdir(work)
    if inside_checkout:
        monkeypatch.setattr(worker.native.smoke, "ROOT", tmp_path)
    monkeypatch.setattr(worker, "execute", lambda *_: pytest.fail("Invalid worker location launched"))
    assert worker.main() == 1
    report = json.loads(capsys.readouterr().out)
    assert report["status"] == "failed" and report["queries"] == []
    assert "external temporary workspace" in report["error"] and not list(work.iterdir())
