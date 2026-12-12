"""Four-stop scope guards and real-cache observation contracts without a JVM.

The source-backed stand-ins expose object identity, mutation and failure paths.
They do not establish native transfer feasibility or Python itinerary acceptance.
"""
from __future__ import annotations

import copy
from datetime import datetime, timedelta
from enum import Enum
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
import xml.etree.ElementTree as ET

import pytest

from test_routing_itinerary_projection_adapter import SOURCES as CLOCK_SOURCES
from test_routing_street_index_correction import Edge, Envelope, Index, VertexStore


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import routing_interstop_transfer_adapter as m

CIVIL = "2026-10-14T01:00:00"


class NativeList(list):
    def get(self, index):
        return self[index]


class NativeMap(dict):
    def entrySet(self):
        return [SimpleNamespace(getKey=lambda key=key: key, getValue=lambda value=value: value)
                for key, value in self.items()]


class Mode(Enum):
    WALK = "WALK"

    def __str__(self):
        return self.name


@pytest.fixture
def network(monkeypatch):
    root = ET.fromstring(m.street_fixture.street_xml())
    nodes = root.findall("node")
    ids = {node.attrib["id"]: i for i, node in enumerate(nodes)}
    coordinates = [(m.index_base._fixed(node.attrib["lon"]), m.index_base._fixed(node.attrib["lat"]))
                   for node in nodes]
    stops = list(m.STOP_COORDINATES.values())
    layer = SimpleNamespace(vertexStore=VertexStore(coordinates + stops))
    edges = []
    for way in root.findall("way"):
        first, last = (ids[node.attrib["ref"]] for node in way.findall("nd"))
        edges.extend([Edge(layer, first, last), Edge(layer, last, first)])
    for stop, coordinate in enumerate(stops, 49):
        grid = coordinates.index(coordinate)
        edges.extend([Edge(layer, stop, grid, True), Edge(layer, grid, stop, True)])
    layer.edgeStore = SimpleNamespace(nEdges=lambda: len(edges), getCursor=lambda i: edges[i])
    layer.spatialIndex = Index()
    for i in range(0, 168, 2):
        first, last = (coordinates[v] for v in (edges[i].first, edges[i].last))
        layer.spatialIndex.insert(
            Envelope(first[0], 2 * first[0] - last[0], first[1], 2 * first[1] - last[1]), i)
    native = SimpleNamespace(
        stopIdForIndex=NativeList("synthetic.gtfs:" + stop for stop in m.STOP_COORDINATES),
        streetTransfers=[[1, 667_000], [0, 667_000, 2, 667_000], [1, 667_000], []])
    native.getCoordinateForStopFixed = lambda i: SimpleNamespace(
        getX=lambda: layer.vertexStore.coordinates[49 + i][0],
        getY=lambda: layer.vertexStore.coordinates[49 + i][1])
    transit = SimpleNamespace(_transit_layer=native, get_street_vertex_for_stop=lambda i: 49 + i)
    flags = SimpleNamespace(ALLOWS_PEDESTRIAN="walk", LINK="link", LINKABLE="linkable")
    monkeypatch.setattr(m.index_base, "_runtime_types", lambda: (Index, flags, Envelope))
    return SimpleNamespace(street_layer=SimpleNamespace(_street_layer=layer), transit_layer=transit)


def test_four_stop_index_covers_grid_and_preserves_native_transfer_objects(network):
    layer, transit = network.street_layer._street_layer, network.transit_layer._transit_layer
    original_index, original_transfers = layer.spatialIndex, transit.streetTransfers
    transfer_snapshot = copy.deepcopy(original_transfers)
    with m.correct_interstop_fixture_index(network) as audit:
        assert layer.spatialIndex is not original_index
        assert audit["vertex_count"] == 53 and audit["directed_edge_count"] == 176
        assert audit["street_pairs"] == 84 and audit["connector_pairs"] == 4
        assert audit["linked_stop_vertices"] == {
            "INTERSTOP_A": 49, "INTERSTOP_B_IN": 50, "INTERSTOP_B_OUT": 51, "INTERSTOP_C": 52}
        assert audit["coverage_before"]["missing_edge_candidates"] > 0
        assert audit["coverage_after"] == {"edge_points_checked": 420, "missing_edge_candidates": 0}
        assert transit.streetTransfers is original_transfers and transit.streetTransfers == transfer_snapshot
    assert layer.spatialIndex is original_index
    assert transit.streetTransfers is original_transfers and transit.streetTransfers == transfer_snapshot
    assert audit["applied"] and audit["restored"] and audit["network_unchanged"]
    assert audit["graph_sha256_before"] == audit["graph_sha256_after"]


def test_index_restores_after_query_error_and_refuses_nested_scope(network):
    layer = network.street_layer._street_layer
    original = layer.spatialIndex
    with pytest.raises(ValueError, match="query failed"):
        with m.correct_interstop_fixture_index(network) as audit:
            replacement = layer.spatialIndex
            with pytest.raises(RuntimeError, match="cannot be nested"):
                with m.correct_interstop_fixture_index(network):
                    pytest.fail("nested scope entered")
            assert layer.spatialIndex is replacement
            raise ValueError("query failed")
    assert layer.spatialIndex is original and audit["restored"] and not m._active_index


@pytest.mark.parametrize("owner", ["two_stop", "three_stop"])
def test_index_rejects_overlapping_frozen_scopes(network, monkeypatch, owner):
    previous = network.street_layer._street_layer.spatialIndex
    target, name = (m.index_base, "_active") if owner == "two_stop" else (m.base, "_active_index")
    monkeypatch.setattr(target, name, True)
    with pytest.raises(RuntimeError, match="cannot be nested"):
        with m.correct_interstop_fixture_index(network):
            pytest.fail("overlapping scope entered")
    assert network.street_layer._street_layer.spatialIndex is previous


@pytest.mark.parametrize("change", [
    "size", "missing_stop", "identity", "coordinate", "link_vertex", "pair",
    "walk", "length", "shape", "connector", "connector_length",
])
def test_unreviewed_four_stop_graph_is_rejected_before_index_replacement(network, change):
    layer, native = network.street_layer._street_layer, network.transit_layer._transit_layer
    original = layer.spatialIndex
    edge = layer.edgeStore.getCursor(0)
    if change == "size":
        layer.edgeStore.nEdges = lambda: 174
    elif change == "missing_stop":
        native.stopIdForIndex.pop()
    elif change == "identity":
        native.stopIdForIndex[1] = "synthetic.gtfs:INTERSTOP_A"
    elif change == "coordinate":
        layer.vertexStore.coordinates[50] = (120_001, 180_000)
    elif change == "link_vertex":
        network.transit_layer.get_street_vertex_for_stop = lambda i: 999
    elif change == "pair":
        edge.first = 2
    elif change == "walk":
        edge.flags["walk"] = False
    elif change == "length":
        edge.length += 1
    elif change == "shape":
        edge.extra_point = (.001, .001)
    elif change == "connector":
        layer.edgeStore.getCursor(174).flags["linkable"] = True
    elif change == "connector_length":
        layer.edgeStore.getCursor(174).length = 1
        layer.edgeStore.getCursor(175).length = 1
    with pytest.raises(RuntimeError):
        with m.correct_interstop_fixture_index(network):
            pytest.fail("unreviewed graph entered")
    assert layer.spatialIndex is original and not m._active_index


def test_frozen_two_and_three_stop_guards_still_reject_four_stops(network):
    with pytest.raises(ValueError, match="51-vertex, 172-directed-edge"):
        with m.index_base.correct_fixture_index(network, m.street_fixture):
            pytest.fail("frozen two-stop guard accepted four stops")
    with pytest.raises(RuntimeError, match="52 vertices and 174 directed edges"):
        with m.base.correct_transfer_fixture_index(network):
            pytest.fail("frozen three-stop guard accepted four stops")


def test_incomplete_coverage_never_installs_index(network, monkeypatch):
    original = network.street_layer._street_layer.spatialIndex
    monkeypatch.setattr(m.index_base, "_coverage", lambda *args: {"missing_edge_candidates": 1})
    with pytest.raises(RuntimeError, match="omits a reviewed edge"):
        with m.correct_interstop_fixture_index(network):
            pytest.fail("incomplete index entered")
    assert network.street_layer._street_layer.spatialIndex is original and not m._active_index


def test_graph_mutation_is_reported_after_original_index_is_restored(network):
    layer = network.street_layer._street_layer
    original = layer.spatialIndex
    with pytest.raises(RuntimeError, match="graph changed"):
        with m.correct_interstop_fixture_index(network) as audit:
            layer.edgeStore.getCursor(0).length += 1
            layer.edgeStore.getCursor(1).length += 1
    assert layer.spatialIndex is original and audit["restored"] and not m._active_index
    assert not audit["network_unchanged"]


@pytest.fixture
def runtime(tmp_path, monkeypatch):
    sources = dict(CLOCK_SOURCES)
    sources["regional_task"] = sources["regional_task"].replace(
        "self.max_time = self.max_time_walking = timedelta(minutes=20)",
        "self.max_time = timedelta(minutes=30)\n        self.max_time_walking = timedelta(minutes=15)"
    ).replace("maxTripDurationMinutes=20, maxRides=1", "maxTripDurationMinutes=30, maxRides=2").replace(
        "maxWalkTime=20, streetTime=20", "maxWalkTime=15, streetTime=30")
    sources["trip_planner"] = sources["trip_planner"].replace(
        "self.request = request", "self.request = request\n        transport_network.events.append('constructor')"
    ).replace("midnight = self.request.departure.replace(",
              "self.transport_network.events.append('python_serializer')\n        midnight = self.request.departure.replace(")
    sources["trip_planner"] += "\n    MAX_ACCESS_TIME = timedelta(hours=1)\n    MAX_EGRESS_TIME = timedelta(hours=1)\n"
    for name in ("access_paths", "egress_paths", "access_times", "egress_times"):
        sources["trip_planner"] += (
            f"\n    @cached_property\n    def _transit_{name}(self):\n"
            f"        self.transport_network.search_calls.append('{name}')\n"
            f"        return self.transport_network.{name}\n")
    package = tmp_path / "r5py"
    (package / "r5").mkdir(parents=True)
    root, nested = ModuleType("r5py"), ModuleType("r5py.r5")
    root.__file__, root.__path__, root.__version__ = str(package / "__init__.py"), [str(package)], "1.1.7"
    nested.__path__ = [str(package / "r5")]
    monkeypatch.setitem(sys.modules, root.__name__, root)
    monkeypatch.setitem(sys.modules, nested.__name__, nested)
    modules, hashes = {}, {}
    for name, source in sources.items():
        relative = f"r5/{name}.py"
        path = package / relative
        path.write_text(source, encoding="utf-8", newline="\n")
        spec = importlib.util.spec_from_file_location(f"r5py.r5.{name}", path)
        module = importlib.util.module_from_spec(spec)
        monkeypatch.setitem(sys.modules, module.__name__, module)
        spec.loader.exec_module(module)
        modules[name] = module
        hashes[relative] = hashlib.sha256(source.encode()).hexdigest()
    monkeypatch.setattr(m.clock_base, "SOURCE_SHA256", hashes)
    root.DetailedItineraries = modules["detailed_itineraries"].DetailedItineraries
    shapely, geometry = ModuleType("shapely"), ModuleType("shapely.geometry")
    shapely.__path__, shapely.geometry = [], geometry
    geometry.mapping = lambda shape: shape.__geo_interface__
    monkeypatch.setitem(sys.modules, "shapely", shapely)
    monkeypatch.setitem(sys.modules, "shapely.geometry", geometry)
    legs = [SimpleNamespace(travel_time=timedelta(seconds=12), distance=distance,
                            geometry=SimpleNamespace(__geo_interface__={"type": "LineString", "coordinates": coords}))
            for distance, coords in ((11.1, [[.0061, .018], [.006, .018]]),
                                     (11.254, [[.03, .018], [.0299, .018]]))]
    network = SimpleNamespace(
        timezone="Australia/Melbourne", search_calls=[], events=[],
        transit_layer=SimpleNamespace(_transit_layer=SimpleNamespace(
            stopIdForIndex=NativeList("synthetic.gtfs:" + stop for stop in m.STOP_COORDINATES))),
        access_times=NativeMap({Mode.WALK: {0: 12}}), egress_times=NativeMap({Mode.WALK: {3: 12}}),
        access_paths={Mode.WALK: {0: legs[0]}}, egress_paths={Mode.WALK: {3: legs[1]}})
    observed = []

    def observer(request, planner):
        network.events.append("native_observer")
        assert request is planner.request
        assert "transit_paths" not in planner.__dict__
        observed.append((request, planner, planner._transit_access_times, planner._transit_egress_times))

    return SimpleNamespace(r5py=root, network=network, modules=modules, hashes=hashes,
                           RegionalTask=modules["regional_task"].RegionalTask,
                           TripPlanner=modules["trip_planner"].TripPlanner,
                           observer=observer, observed=observed)


def clock_scope(runtime, observer=None, civil=CIVIL):
    return m.align_interstop_projected_requests(
        runtime.r5py, runtime.network, civil,
        native_observer=runtime.observer if observer is None else observer)


def run_query(runtime):
    request = runtime.RegionalTask(runtime.network, CIVIL)
    planner = runtime.r5py.DetailedItineraries()._travel_details_per_od_pair(request, runtime.network)
    return request, planner


def test_observer_consumes_actual_cached_maps_once_before_unchanged_serializer(runtime):
    original, serializer = runtime.TripPlanner.__init__, runtime.TripPlanner.transit_paths
    assert m.bounded_interstop_walk_searches is m.base.bounded_transfer_walk_searches
    with m.bounded_interstop_walk_searches(runtime.r5py) as walking:
        with clock_scope(runtime) as audit:
            request, planner = run_query(runtime)
            assert request.departure == datetime(2026, 10, 14, 1)
            assert request._regional_task.fromTime == 3600
            assert planner.request is not request and planner.request._regional_task is not request._regional_task
            assert planner.request.departure == datetime(2026, 10, 13)
            assert str(planner.request._regional_task.date) == "2026-10-13"
            assert planner.request._regional_task.fromTime == 90000
            assert planner.request._regional_task.toTime == 90360
            assert runtime.observed == [(planner.request, planner, runtime.network.access_times, runtime.network.egress_times)]
            assert runtime.observed[0][2] is runtime.network.access_times
            assert runtime.observed[0][3] is runtime.network.egress_times
            assert runtime.network.events == ["constructor", "native_observer"]
            assert runtime.TripPlanner.transit_paths is serializer
            assert planner.transit_paths == [datetime(2026, 10, 14, 1), datetime(2026, 10, 14, 1, 5)]
            assert runtime.network.events == ["constructor", "native_observer", "python_serializer"]
    assert runtime.TripPlanner.__init__ is original and audit["restored"] and walking["restored"]
    assert not m._active_clock and m.base._active_walk_limits is None
    assert audit["requests_attempted"] == audit["native_observations"] == 1
    assert len(runtime.network.search_calls) == 4, "observation and exit must reuse the same cached searches"
    entry = audit["requests"][0]
    assert entry["request_unchanged_after_routing"] and entry["endpoint_walks_unchanged_after_routing"]
    assert entry["native_walking_after_routing"] == {"max_walk_minutes": 15, "street_time_minutes": 30}
    assert entry["endpoint_walks_before"]["costs"] == {
        "access": [{"mode": "WALK", "stop_index": 0, "stop_id": "INTERSTOP_A", "seconds": 12}],
        "egress": [{"mode": "WALK", "stop_index": 3, "stop_id": "INTERSTOP_C", "seconds": 12}]}
    assert json.loads(json.dumps(audit)) == audit


def test_clock_requires_active_real_endpoint_bounds(runtime):
    original = runtime.TripPlanner.__init__
    with pytest.raises(RuntimeError, match="active 300-second"):
        with clock_scope(runtime):
            pytest.fail("unbounded search scope entered")
    assert runtime.TripPlanner.__init__ is original and not m._active_clock


@pytest.mark.parametrize("change", ["civil", "timezone", "observer"])
def test_clock_rejects_unsupported_scope_before_patching(runtime, change):
    original = runtime.TripPlanner.__init__
    civil, observer = CIVIL, runtime.observer
    if change == "civil":
        civil = "2026-10-14T01:01:00"
    elif change == "timezone":
        runtime.network.timezone = "UTC"
    else:
        observer = False
    with m.bounded_interstop_walk_searches(runtime.r5py):
        with pytest.raises(RuntimeError, match="fixed query and a native observer"):
            with clock_scope(runtime, observer, civil):
                pytest.fail("unsupported scope entered")
    assert runtime.TripPlanner.__init__ is original and not m._active_clock


@pytest.mark.parametrize("field,value", [
    ("max_rides", 1), ("native_walk", 5), ("native_duration", 20),
    ("native_offset", 90000), ("python_walk", timedelta(minutes=5)),
    ("python_departure", datetime(2026, 10, 13, 1)),
])
def test_unreviewed_request_never_reaches_constructor_or_observer(runtime, field, value):
    request = runtime.RegionalTask(runtime.network, CIVIL)
    target, name = {
        "max_rides": (request._regional_task, "maxRides"),
        "native_walk": (request._regional_task, "maxWalkTime"),
        "native_duration": (request._regional_task, "maxTripDurationMinutes"),
        "native_offset": (request._regional_task, "fromTime"),
        "python_walk": (request, "max_time_walking"),
        "python_departure": (request, "_departure"),
    }[field]
    setattr(target, name, value)
    original = runtime.TripPlanner.__init__
    with m.bounded_interstop_walk_searches(runtime.r5py):
        with pytest.raises(RuntimeError, match="Four-stop"):
            with clock_scope(runtime) as audit:
                runtime.TripPlanner(runtime.network, request)
    assert runtime.TripPlanner.__init__ is original and audit["restored"]
    assert not runtime.network.events and not runtime.network.search_calls and not runtime.observed
    assert audit["requests"] == [] and not m._active_clock


@pytest.mark.parametrize("count", [0, 2])
def test_exactly_one_attempt_required_even_if_second_constructor_error_is_caught(runtime, count):
    original = runtime.TripPlanner.__init__
    with m.bounded_interstop_walk_searches(runtime.r5py):
        with pytest.raises(RuntimeError, match="incomplete or changed"):
            with clock_scope(runtime) as audit:
                for _ in range(count):
                    try:
                        run_query(runtime)
                    except RuntimeError:
                        pass
    assert audit["restored"] and audit["requests_attempted"] == count
    assert runtime.TripPlanner.__init__ is original and not m._active_clock


def test_nested_clock_rejected_and_replaced_binding_restored(runtime):
    original = runtime.TripPlanner.__init__
    with m.bounded_interstop_walk_searches(runtime.r5py):
        with pytest.raises(RuntimeError, match="incomplete or changed"):
            with clock_scope(runtime) as audit:
                installed = runtime.TripPlanner.__init__
                with pytest.raises(RuntimeError, match="nesting is unsupported"):
                    with clock_scope(runtime):
                        pytest.fail("nested clock entered")
                assert runtime.TripPlanner.__init__ is installed
                run_query(runtime)
                runtime.TripPlanner.__init__ = lambda *args: None
    assert audit["restored"] and runtime.TripPlanner.__init__ is original and not m._active_clock


@pytest.mark.parametrize("when", ["constructor", "observer", "serializer", "exit_snapshot"])
def test_original_exception_survives_cleanup_and_bindings_restore(runtime, monkeypatch, when):
    original = runtime.TripPlanner.__init__
    runtime.network.constructor_error = when == "constructor"

    def observer(request, planner):
        runtime.observer(request, planner)
        if when == "observer":
            raise ValueError("observer failed")

    with m.bounded_interstop_walk_searches(runtime.r5py) as walking:
        with pytest.raises(ValueError, match="original constructor failed|observer failed|serializer failed"):
            with clock_scope(runtime, observer) as audit:
                run_query(runtime)
                if when == "exit_snapshot":
                    monkeypatch.setattr(m.base, "_endpoint_walks", lambda planner: (_ for _ in ()).throw(RuntimeError("snapshot failed")))
                raise ValueError("serializer failed")
    assert audit["restored"] and walking["restored"]
    assert runtime.TripPlanner.__init__ is original and not m._active_clock
    assert audit["native_observations"] == (0 if when in {"constructor", "observer"} else 1)
    if when == "exit_snapshot":
        assert not audit["requests"][0]["endpoint_walks_unchanged_after_routing"]


@pytest.mark.parametrize("stage", ["observer", "serialization"])
@pytest.mark.parametrize("change", ["clock", "walking", "cost", "path", "geometry"])
def test_mutated_request_or_real_endpoint_evidence_fails_after_restoration(runtime, stage, change):
    original = runtime.TripPlanner.__init__

    def mutate(request, planner):
        if change == "clock":
            request._regional_task.fromTime %= 86400
        elif change == "walking":
            request._regional_task.maxWalkTime = 5
        elif change == "cost":
            planner._transit_access_times[Mode.WALK][0] = 13
        elif change == "path":
            planner._transit_egress_paths[Mode.WALK][3].distance = 100.0
        elif change == "geometry":
            planner._transit_access_paths[Mode.WALK][0].geometry.__geo_interface__["coordinates"][0][0] = .007

    def observer(request, planner):
        runtime.observer(request, planner)
        if stage == "observer":
            mutate(request, planner)

    with m.bounded_interstop_walk_searches(runtime.r5py):
        with pytest.raises(RuntimeError, match="Native observation changed|evidence changed during serialization"):
            with clock_scope(runtime, observer) as audit:
                _, planner = run_query(runtime)
                before = copy.deepcopy(audit["requests"][0]["endpoint_walks_before"])
                if stage == "serialization":
                    mutate(planner.request, planner)
                assert audit["requests"][0]["endpoint_walks_before"] == before
    assert audit["restored"] and runtime.TripPlanner.__init__ is original and not m._active_clock
    if change in {"cost", "path", "geometry"}:
        assert not audit["requests"][0]["endpoint_walks_unchanged_after_routing"]
