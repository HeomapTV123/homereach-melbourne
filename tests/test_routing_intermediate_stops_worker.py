"""Check worker request and cleanup boundaries without a JVM or native routing."""
from contextlib import contextmanager
from datetime import datetime, timedelta
import importlib
from pathlib import Path
from types import SimpleNamespace

import pytest

from test_routing_itinerary_projection_adapter import reviewed_runtime


ROOT = Path(__file__).resolve().parents[1]
CIVIL = "2026-10-14T01:00:00"


@pytest.fixture
def worker(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    module = importlib.import_module("_routing_intermediate_stops_worker")
    monkeypatch.setattr(module.native, "initialize_engine", lambda *_: pytest.fail("Unexpected engine launch"))
    return module


def _request(runtime, longitude=.027266):
    request = runtime.RegionalTask(runtime.network, CIVIL)
    request.max_time = timedelta(seconds=2400)
    request._regional_task.fromLon = .0121
    request._regional_task.toLon = longitude
    request._regional_task.maxTripDurationMinutes = request._regional_task.streetTime = 40
    return request


@pytest.mark.parametrize("longitude", [.027266, .027270, .027275])
def test_matching_one_ride_request_keeps_its_settings_when_rebased(worker, reviewed_runtime, longitude):
    runtime = reviewed_runtime
    request = _request(runtime, longitude)
    before = worker.scopes.prior.native_request_fields(request._regional_task)
    entry = worker._align_request(request, runtime.RegionalTask, runtime.network, longitude)
    after = worker.scopes.prior.native_request_fields(request._regional_task)
    assert entry["request_before"] == before and entry["request_after"] == after
    assert before["from_lon"] == after["from_lon"] == .0121
    assert before["max_rides"] == after["max_rides"] == 1
    assert before["native_date"] == "2026-10-14" and after["native_date"] == "2026-10-13"
    assert (before["from_time"], before["to_time"]) == (3600, 3960)
    assert (after["from_time"], after["to_time"]) == (90000, 90360)
    assert request.departure == datetime(2026, 10, 13) and entry["nonclock_settings_unchanged"]
    assert request.departure_time_window == timedelta(seconds=360)
    assert request.max_time == timedelta(seconds=2400) and request.max_time_walking == timedelta(seconds=1200)
    assert worker.scopes.prior.base._native_walking(request) == {"max_walk_minutes": 20, "street_time_minutes": 40}
    worker.scopes.prior.clock_base._capture_exit(request, entry)
    assert entry["request_unchanged_after_routing"]


@pytest.mark.parametrize("fault", [
    "request-subclass", "other-network", "timezone", "departure", "window", "trip-limit", "walk-limit",
    "unknown-destination", "origin-longitude", "origin-latitude", "native-destination", "native-rides",
    "native-trip-limit", "native-walk-limit", "native-street-limit", "native-start", "native-window",
])
def test_invalid_request_is_rejected_before_either_clock_axis_changes(
        worker, reviewed_runtime, monkeypatch, fault):
    runtime = reviewed_runtime
    request, longitude = _request(runtime), .027266
    if fault == "request-subclass":
        request.__class__ = type("DifferentRequest", (runtime.RegionalTask,), {})
    elif fault == "other-network":
        request.transport_network = SimpleNamespace(timezone="Australia/Melbourne")
    elif fault == "timezone":
        runtime.network.timezone = "UTC"
    elif fault == "departure":
        request.departure = datetime(2026, 10, 13, 1)
    elif fault == "unknown-destination":
        longitude = .0299
    elif fault in {"window", "trip-limit", "walk-limit"}:
        name, seconds = {"window": ("departure_time_window", 359), "trip-limit": ("max_time", 2399),
                         "walk-limit": ("max_time_walking", 1199)}[fault]
        setattr(request, name, timedelta(seconds=seconds))
    else:
        name, value = {"origin-longitude": ("fromLon", .0061), "origin-latitude": ("fromLat", .019),
            "native-destination": ("toLon", .0299), "native-rides": ("maxRides", 2),
            "native-trip-limit": ("maxTripDurationMinutes", 39), "native-walk-limit": ("maxWalkTime", 19),
            "native-street-limit": ("streetTime", 39), "native-start": ("fromTime", 3601),
            "native-window": ("toTime", 3961)}[fault]
        setattr(request._regional_task, name, value)
    before = (request.departure, worker.scopes.prior.native_request_fields(request._regional_task))
    rebased = []

    def unexpected_rebase(*args):
        rebased.append(args)
        pytest.fail("An invalid request reached the clock mutation boundary")

    monkeypatch.setattr(worker.scopes.prior.clock_base, "_rebase", unexpected_rebase)
    with pytest.raises(ValueError, match="request"):
        worker._align_request(request, runtime.RegionalTask, runtime.network, longitude)
    assert rebased == []
    assert (request.departure, worker.scopes.prior.native_request_fields(request._regional_task)) == before


@pytest.mark.parametrize("failed_control", [0, 1, 2])
def test_failed_walking_control_is_counted_and_prior_observations_survive(worker, monkeypatch, failed_control):
    attempts, exits = [], []

    @contextmanager
    def network_evidence(*args):
        try:
            yield
        finally:
            exits.append("network")

    def walking_control(engine, network, control, departure):
        assert departure == CIVIL
        attempts.append(control)
        if len(attempts) == failed_control + 1:
            raise ValueError("Injected walking control failure")
        return dict(id=control["id"], observed=True)

    monkeypatch.setattr(worker.accepted, "_network_evidence", network_evidence)
    monkeypatch.setattr(worker.base, "_walking_control", walking_control)
    monkeypatch.setattr(worker, "_request", lambda *_: pytest.fail("A failed control reached transit request creation"))
    report = dict(queries=[], walking_queries_attempted=0)
    with pytest.raises(ValueError, match="Injected walking"):
        worker._capture_passenger(None, None, worker.fixture.QUERY_CASES[0], report, None, None, {})
    assert len(attempts) == report["walking_queries_attempted"] == failed_control + 1
    expected = ("access_B_IN", "egress_D", "egress_C")
    assert [item["id"] for item in attempts] == list(expected[:failed_control + 1])
    assert attempts[0]["origin"] == (.0121, .018) and attempts[0]["destination"] == (.012, .018)
    assert report["queries"][0]["walking_controls"] == [dict(id=name, observed=True) for name in expected[:failed_control]]
    assert report["queries"][0]["origin_lon"] == .0121 and exits == ["network"]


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
        with pytest.raises(ValueError, match="binding was not restored"):
            worker.execute(tmp_path, report)
        assert report["status"] == "failed"
    else:
        worker.execute(tmp_path, report)
        assert report["status"] == "completed"
    assert captured == [case["id"] for case in worker.fixture.QUERY_CASES]
    assert report["networks_attempted"] == 2
    assert archives == [tmp_path / source["projected_name"] for source in worker.fixture.SOURCE_FIXTURES]
    assert not active and all(audit["restored"] for audit in audits)
