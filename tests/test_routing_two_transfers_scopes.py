"""Request validation precedes clock changes; graph scopes always restore."""
from copy import deepcopy
from datetime import datetime, timedelta
import importlib
from pathlib import Path
from types import SimpleNamespace

import pytest

from routing_adapter_test_helpers import grid_network
from test_routing_itinerary_projection_adapter import reviewed_runtime


@pytest.fixture
def scopes(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    return importlib.import_module("routing_two_transfers_scopes")


def _request(runtime, rides):
    request = runtime.RegionalTask(runtime.network, "2026-10-14T01:00:00")
    request.max_time, request.max_time_walking = timedelta(minutes=60), timedelta(minutes=30)
    native = request._regional_task
    native.toLon, native.maxRides = .0359, rides
    native.maxTripDurationMinutes = native.streetTime = 60
    native.maxWalkTime = 30
    return request


@pytest.mark.parametrize("rides", (2, 3))
def test_clock_alignment_preserves_the_declared_ride_cap_and_all_nonclock_fields(scopes, reviewed_runtime, rides):
    runtime = reviewed_runtime
    request = _request(runtime, rides)
    before = scopes.base.native_request_fields(request._regional_task)
    audit = scopes.align_request(request, runtime.RegionalTask, runtime.network, rides)
    after = scopes.base.native_request_fields(request._regional_task)
    assert {key for key in before if before[key] != after[key]} == {"native_date", "from_time", "to_time"}
    assert (after["native_date"], after["from_time"], after["to_time"]) == ("2026-10-13", 90000, 90360)
    assert after["max_rides"] == rides and after["max_trip_duration_minutes"] == 60
    assert request.departure == datetime(2026, 10, 13)
    assert request.max_time_walking == timedelta(minutes=30)
    assert audit["request_before"] == before and audit["request_after"] == after
    assert audit["nonclock_settings_unchanged"] is True
    scopes.base.clock_base._capture_exit(request, audit)
    assert audit["request_unchanged_after_routing"] is True


@pytest.mark.parametrize("fault", (
    "subclass", "network", "timezone", "civil", "window", "duration", "walk-budget",
    "fromLon", "fromLat", "toLon", "toLat", "fromTime", "toTime", "maxRides",
    "maxWalkTime", "streetTime", "maxTripDurationMinutes", "monteCarloDraws", "walkSpeed",
    "reverseSearch", "transitModes", "accessModes", "egressModes",
))
def test_invalid_requests_never_reach_clock_mutation(scopes, reviewed_runtime, monkeypatch, fault):
    runtime = reviewed_runtime
    request = _request(runtime, 3)
    if fault == "subclass":
        request.__class__ = type("OtherRequest", (runtime.RegionalTask,), {})
    elif fault == "network":
        request.transport_network = object()
    elif fault == "timezone":
        runtime.network.timezone = "UTC"
    elif fault == "civil":
        request.departure = datetime(2026, 10, 14, 2)
    elif fault in ("window", "duration", "walk-budget"):
        name = {"window": "departure_time_window", "duration": "max_time", "walk-budget": "max_time_walking"}[fault]
        setattr(request, name, getattr(request, name) - timedelta(seconds=1))
    else:
        value = {"fromLon": .006, "fromLat": .019, "toLon": .0358, "toLat": .019,
            "fromTime": 3601, "toTime": 3959, "maxRides": 2, "maxWalkTime": 29, "streetTime": 59,
            "maxTripDurationMinutes": 59, "monteCarloDraws": 59, "walkSpeed": 1.1, "reverseSearch": True,
            "transitModes": ["RAIL"], "accessModes": ["BICYCLE"], "egressModes": ["BICYCLE"]}[fault]
        setattr(request._regional_task, fault, value)
    before = request.departure, deepcopy(vars(request._regional_task))
    monkeypatch.setattr(scopes.base.clock_base, "_rebase", lambda *_: pytest.fail("Invalid request crossed the mutation boundary"))
    with pytest.raises(ValueError):
        scopes.align_request(request, runtime.RegionalTask, runtime.network, 3)
    assert request.departure == before[0]
    assert str(request._regional_task.date) == str(before[1].pop("date"))
    assert {key: value for key, value in vars(request._regional_task).items() if key != "date"} == before[1]


@pytest.mark.parametrize("rides", (None, True, False, 1, 4, 3.0, "3"))
def test_ride_limit_requires_one_of_the_two_explicit_integer_controls(scopes, reviewed_runtime, monkeypatch, rides):
    runtime = reviewed_runtime
    request = _request(runtime, 3)
    monkeypatch.setattr(scopes.base.clock_base, "_rebase", lambda *_: pytest.fail("Invalid cap was rebased"))
    with pytest.raises(ValueError, match="ride limit"):
        scopes.align_request(request, runtime.RegionalTask, runtime.network, rides)
    assert request.departure == datetime(2026, 10, 14, 1)


@pytest.fixture
def network(scopes, monkeypatch):
    declared = {"INTERSTOP_" + name: (longitude, 180000) for name, longitude in (
        ("A", 60000), ("B_IN", 120000), ("B_OUT", 180000), ("D", 240000), ("C", 300000), ("E", 360000))}
    api = SimpleNamespace(STOP_COORDINATES=declared, street_fixture=scopes.base.street_fixture,
                          index_base=scopes.base.index_base)
    return grid_network(api, monkeypatch)


@pytest.mark.parametrize("raised", (False, True))
def test_corrected_index_restores_on_success_and_routing_failure(scopes, network, raised):
    layer = network.street_layer._street_layer
    original = layer.spatialIndex
    def run():
        with scopes.corrected_index(network) as audit:
            assert layer.spatialIndex is not original and scopes._active is True
            assert (audit["vertex_count"], audit["directed_edge_count"], audit["connector_pairs"], audit["street_pairs"]) == (55, 180, 6, 84)
            assert audit["coverage_after"] == dict(edge_points_checked=420, missing_edge_candidates=0)
            with pytest.raises(ValueError, match="overlap"):
                with scopes.corrected_index(network):
                    pytest.fail("Nested replacement accepted")
            if raised:
                raise RuntimeError("passenger routing failed")
        return audit
    if raised:
        with pytest.raises(RuntimeError, match="passenger routing failed"):
            run()
    else:
        audit = run()
        assert audit["restored"] and audit["network_unchanged"]
        assert audit["graph_sha256_after"] == audit["graph_sha256_before"]
    assert layer.spatialIndex is original and scopes._active is False


@pytest.mark.parametrize("fault", ("last-connector", "missing-vertex", "missing-edge", "reverse-edge",
    "street-geometry", "street-length", "pedestrian-access", "connector-length", "connector-link", "duplicate-stop"))
def test_invalid_graphs_are_rejected_before_the_index_changes(scopes, network, monkeypatch, fault):
    layer = network.street_layer._street_layer
    original = layer.spatialIndex
    edge, reverse, link = (layer.edgeStore.getCursor(i) for i in (0, 1, 178))
    if fault == "last-connector":
        layer.vertexStore.coordinates[-1] = (360001, 180000)
    elif fault == "missing-vertex":
        layer.vertexStore.coordinates.pop()
    elif fault == "missing-edge":
        monkeypatch.setattr(layer.edgeStore, "nEdges", lambda: 178)
    elif fault == "reverse-edge":
        reverse.first = reverse.last
    elif fault == "street-geometry":
        edge.extra_point = (.001, .001)
    elif fault == "street-length":
        edge.length += 1
    elif fault == "pedestrian-access":
        edge.flags["walk"] = False
    elif fault == "connector-length":
        link.length = layer.edgeStore.getCursor(179).length = 1
    elif fault == "connector-link":
        link.flags["link"] = False
    else:
        network.transit_layer._transit_layer.stopIdForIndex[-1] = "synthetic.gtfs:INTERSTOP_A"
    with pytest.raises(ValueError):
        with scopes.corrected_index(network):
            pytest.fail("Invalid graph entered routing")
    assert layer.spatialIndex is original and scopes._active is False


def test_graph_change_during_routing_is_reported_after_index_restoration(scopes, network):
    layer = network.street_layer._street_layer
    original = layer.spatialIndex
    with pytest.raises(ValueError, match="changed the six-stop graph"):
        with scopes.corrected_index(network) as audit:
            layer.edgeStore.getCursor(0).length += 1
            layer.edgeStore.getCursor(1).length += 1
    assert layer.spatialIndex is original and scopes._active is False
    assert audit["restored"] is True and audit["network_unchanged"] is False


def test_incomplete_replacement_index_is_never_installed(scopes, network, monkeypatch):
    layer = network.street_layer._street_layer
    original = layer.spatialIndex
    monkeypatch.setattr(scopes.base.index_base, "_coverage", lambda *_: dict(edge_points_checked=420, missing_edge_candidates=1))
    with pytest.raises(ValueError, match="cover all"):
        with scopes.corrected_index(network):
            pytest.fail("Incomplete replacement accepted")
    assert layer.spatialIndex is original and scopes._active is False
