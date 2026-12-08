"""Guard the three-stop contexts with source-backed and graph stand-ins.

These unit tests do not provide native routing evidence. The unchanged two-stop
test helpers supply the grid and serializer models; only three-stop inputs are
added here. Native maps and paths remain the objects consumed by the planner.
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
import routing_transfer_itinerary_adapter as m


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
    native = SimpleNamespace(stopIdForIndex=NativeList("synthetic.gtfs:" + stop for stop in m.STOP_COORDINATES))
    native.getCoordinateForStopFixed = lambda i: SimpleNamespace(
        getX=lambda: layer.vertexStore.coordinates[49 + i][0],
        getY=lambda: layer.vertexStore.coordinates[49 + i][1])
    transit = SimpleNamespace(_transit_layer=native, get_street_vertex_for_stop=lambda i: 49 + i)
    flags = SimpleNamespace(ALLOWS_PEDESTRIAN="walk", LINK="link", LINKABLE="linkable")
    monkeypatch.setattr(m.index_base, "_runtime_types", lambda: (Index, flags, Envelope))
    return SimpleNamespace(street_layer=SimpleNamespace(_street_layer=layer), transit_layer=transit)


def test_three_stop_index_covers_all_grid_edges_and_restores_only_index(network):
    layer = network.street_layer._street_layer
    previous = layer.spatialIndex
    with m.correct_transfer_fixture_index(network) as audit:
        assert layer.spatialIndex is not previous
        assert audit["vertex_count"] == 52 and audit["directed_edge_count"] == 174
        assert audit["street_pairs"] == 84 and audit["connector_pairs"] == 3
        assert audit["linked_stop_vertices"] == {"TRANSFER_A": 49, "TRANSFER_B": 50, "TRANSFER_C": 51}
        assert audit["coverage_before"]["missing_edge_candidates"] > 0
        assert audit["coverage_after"] == {"edge_points_checked": 420, "missing_edge_candidates": 0}
    assert layer.spatialIndex is previous
    assert audit["applied"] and audit["restored"] and audit["network_unchanged"]
    assert audit["graph_sha256_before"] == audit["graph_sha256_after"]


def test_three_stop_index_restores_after_query_error_and_refuses_nesting(network, monkeypatch):
    layer = network.street_layer._street_layer
    original = layer.spatialIndex
    with pytest.raises(ValueError, match="query failed"):
        with m.correct_transfer_fixture_index(network) as audit:
            replacement = layer.spatialIndex
            with pytest.raises(RuntimeError, match="cannot be nested"):
                with m.correct_transfer_fixture_index(network):
                    pytest.fail("nested scope entered")
            assert layer.spatialIndex is replacement
            raise ValueError("query failed")
    assert layer.spatialIndex is original and audit["restored"] and not m._active_index
    monkeypatch.setattr(m.index_base, "_active", True)
    with pytest.raises(RuntimeError, match="cannot be nested"):
        with m.correct_transfer_fixture_index(network):
            pytest.fail("two-stop scope overlapped")
    assert layer.spatialIndex is original


@pytest.mark.parametrize("change", ["size", "identity", "coordinate", "pair", "walk", "length", "shape", "connector"])
def test_unreviewed_three_stop_graph_is_rejected_before_index_replacement(network, change):
    layer = network.street_layer._street_layer
    previous = layer.spatialIndex
    edge = layer.edgeStore.getCursor(0)
    if change == "size":
        layer.edgeStore.nEdges = lambda: 172
    elif change == "identity":
        network.transit_layer._transit_layer.stopIdForIndex[1] = "synthetic.gtfs:TRANSFER_A"
    elif change == "coordinate":
        layer.vertexStore.coordinates[50] = (180_001, 180_000)
    elif change == "pair":
        edge.first = 2
    elif change == "walk":
        edge.flags["walk"] = False
    elif change == "length":
        edge.length += 1
    elif change == "shape":
        edge.extra_point = (.001, .001)
    elif change == "connector":
        layer.edgeStore.getCursor(170).flags["linkable"] = True
    with pytest.raises(RuntimeError):
        with m.correct_transfer_fixture_index(network):
            pytest.fail("unreviewed graph entered")
    assert layer.spatialIndex is previous and not m._active_index


def test_two_stop_guard_remains_closed_to_three_stop_graph(network):
    with pytest.raises(ValueError, match="51-vertex, 172-directed-edge"):
        with m.index_base.correct_fixture_index(network, m.street_fixture):
            pytest.fail("frozen two-stop guard accepted three stops")


def test_index_coverage_failure_does_not_install_replacement(network, monkeypatch):
    original = network.street_layer._street_layer.spatialIndex
    monkeypatch.setattr(m.index_base, "_coverage", lambda *args: {"missing_edge_candidates": 1})
    with pytest.raises(RuntimeError, match="omits a reviewed grid edge"):
        with m.correct_transfer_fixture_index(network):
            pytest.fail("incomplete replacement entered")
    assert network.street_layer._street_layer.spatialIndex is original and not m._active_index


def test_graph_mutation_is_reported_after_index_restoration(network):
    layer = network.street_layer._street_layer
    original = layer.spatialIndex
    with pytest.raises(RuntimeError, match="graph changed"):
        with m.correct_transfer_fixture_index(network) as audit:
            layer.edgeStore.getCursor(0).length += 1
            layer.edgeStore.getCursor(1).length += 1
    assert layer.spatialIndex is original and audit["restored"]
    assert not audit["network_unchanged"] and not m._active_index


@pytest.fixture
def runtime(tmp_path, monkeypatch):
    sources = dict(CLOCK_SOURCES)
    sources["regional_task"] = sources["regional_task"].replace(
        "self.max_time = self.max_time_walking = timedelta(minutes=20)",
        "self.max_time = timedelta(minutes=30)\n        self.max_time_walking = timedelta(minutes=5)"
    ).replace("maxTripDurationMinutes=20, maxRides=1", "maxTripDurationMinutes=30, maxRides=2").replace(
        "maxWalkTime=20, streetTime=20", "maxWalkTime=5, streetTime=30")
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
    # This stand-in deliberately returns the raw mutable geometry mapping. The
    # adapter must take its own independent snapshot before routing runs.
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
        timezone="Australia/Melbourne", search_calls=[],
        transit_layer=SimpleNamespace(_transit_layer=SimpleNamespace(
            stopIdForIndex=NativeList("synthetic.gtfs:" + stop for stop in m.STOP_COORDINATES))),
        access_times=NativeMap({Mode.WALK: {0: 12}}), egress_times=NativeMap({Mode.WALK: {2: 12}}),
        access_paths={Mode.WALK: {0: legs[0]}}, egress_paths={Mode.WALK: {2: legs[1]}})
    return SimpleNamespace(r5py=root, network=network, package=package, modules=modules, hashes=hashes,
                           RegionalTask=modules["regional_task"].RegionalTask,
                           TripPlanner=modules["trip_planner"].TripPlanner)


def run_query(runtime):
    request = runtime.RegionalTask(runtime.network, m.CIVIL_DEPARTURE)
    planner = runtime.r5py.DetailedItineraries()._travel_details_per_od_pair(request, runtime.network)
    return request, planner


def test_walk_bound_changes_actual_search_constants_and_restores_original_objects(runtime):
    planner = runtime.TripPlanner
    originals = planner.MAX_ACCESS_TIME, planner.MAX_EGRESS_TIME
    methods = {name: getattr(planner, "_transit_" + name)
               for name in ("access_paths", "egress_paths", "access_times", "egress_times")}
    with m.bounded_transfer_walk_searches(runtime.r5py) as audit:
        assert planner.MAX_ACCESS_TIME == planner.MAX_EGRESS_TIME == timedelta(seconds=300)
        assert all(getattr(planner, "_transit_" + name) is value for name, value in methods.items())
        assert not runtime.network.search_calls
    assert planner.MAX_ACCESS_TIME is originals[0] and planner.MAX_EGRESS_TIME is originals[1]
    assert audit["applied"] and audit["restored"] and audit["scoped_settings_unchanged"]
    assert audit["after_access_seconds"] == audit["after_egress_seconds"] == 3600
    assert m._active_walk_limits is None


def test_walk_limit_guard_restoration_nesting_and_exception(runtime):
    planner = runtime.TripPlanner
    originals = planner.MAX_ACCESS_TIME, planner.MAX_EGRESS_TIME
    with pytest.raises(ValueError, match="routing failed"):
        with m.bounded_transfer_walk_searches(runtime.r5py) as audit:
            with pytest.raises(RuntimeError, match="cannot be nested"):
                with m.bounded_transfer_walk_searches(runtime.r5py):
                    pytest.fail("nested walk scope entered")
            raise ValueError("routing failed")
    assert audit["restored"] and m._active_walk_limits is None
    assert planner.MAX_ACCESS_TIME is originals[0] and planner.MAX_EGRESS_TIME is originals[1]
    planner.MAX_ACCESS_TIME = timedelta(minutes=20)
    with pytest.raises(RuntimeError, match="pinned original one-hour"):
        with m.bounded_transfer_walk_searches(runtime.r5py):
            pytest.fail("unreviewed original bound accepted")
    assert planner.MAX_ACCESS_TIME == timedelta(minutes=20)


def test_walk_limit_mutation_is_detected_after_restoration(runtime):
    original = runtime.TripPlanner.MAX_EGRESS_TIME
    with pytest.raises(RuntimeError, match="limits changed"):
        with m.bounded_transfer_walk_searches(runtime.r5py) as audit:
            runtime.TripPlanner.MAX_EGRESS_TIME = timedelta(minutes=20)
    assert runtime.TripPlanner.MAX_EGRESS_TIME is original
    assert audit["restored"] and not audit["scoped_settings_unchanged"]
    assert m._active_walk_limits is None


@pytest.mark.parametrize("name", ["access_paths", "egress_paths", "access_times", "egress_times"])
def test_replaced_cached_search_method_is_rejected(runtime, name):
    original = runtime.TripPlanner.MAX_ACCESS_TIME
    setattr(runtime.TripPlanner, "_transit_" + name, property(lambda self: {}))
    with pytest.raises(RuntimeError, match="already modified runtime"):
        with m.bounded_transfer_walk_searches(runtime.r5py):
            pytest.fail("replaced native search accepted")
    assert runtime.TripPlanner.MAX_ACCESS_TIME is original and m._active_walk_limits is None


def test_cloned_two_ride_request_uses_one_clock_and_real_cached_path_snapshots(runtime):
    original = runtime.TripPlanner.__init__
    with m.bounded_transfer_walk_searches(runtime.r5py) as walking:
        with m.align_transfer_projected_requests(runtime.r5py, runtime.network) as audit:
            request, planner = run_query(runtime)
            assert planner.request is not request and planner.request._regional_task is not request._regional_task
            assert request.departure == datetime(2026, 10, 14, 1)
            assert request._regional_task.fromTime == 3600
            assert planner.request.departure == datetime(2026, 10, 13)
            assert str(planner.request._regional_task.date) == "2026-10-13"
            assert planner.request._regional_task.fromTime == 90000 and planner.request._regional_task.toTime == 90360
            assert planner.transit_paths == [datetime(2026, 10, 14, 1), datetime(2026, 10, 14, 1, 5)]
            assert planner._transit_access_times is runtime.network.access_times
            assert planner._transit_egress_paths is runtime.network.egress_paths
            assert len(runtime.network.search_calls) == 4
    assert runtime.TripPlanner.__init__ is original and audit["restored"] and walking["restored"]
    assert len(runtime.network.search_calls) == 4, "exit audit must reuse original cached searches"
    entry = audit["requests"][0]
    assert entry["request_unchanged_after_routing"] and entry["nonclock_settings_unchanged"]
    assert entry["endpoint_walks_unchanged_after_routing"]
    assert entry["native_walking_after_routing"] == {"max_walk_minutes": 5, "street_time_minutes": 30}
    assert entry["endpoint_walks_before"]["costs"] == {
        "access": [{"mode": "WALK", "stop_index": 0, "stop_id": "TRANSFER_A", "seconds": 12}],
        "egress": [{"mode": "WALK", "stop_index": 2, "stop_id": "TRANSFER_C", "seconds": 12}]}
    assert json.loads(json.dumps(audit)) == audit


def test_clock_scope_requires_walking_bounds_and_fixed_civil_timezone(runtime):
    original = runtime.TripPlanner.__init__
    with pytest.raises(RuntimeError, match="active five-minute"):
        with m.align_transfer_projected_requests(runtime.r5py, runtime.network):
            pytest.fail("clock scope entered without endpoint bounds")
    with m.bounded_transfer_walk_searches(runtime.r5py):
        with pytest.raises(RuntimeError, match="fixed three-stop civil"):
            with m.align_transfer_projected_requests(runtime.r5py, runtime.network, "2026-10-14T01:01:00"):
                pytest.fail("other civil departure accepted")
        runtime.network.timezone = "UTC"
        with pytest.raises(RuntimeError, match="Melbourne timezone"):
            with m.align_transfer_projected_requests(runtime.r5py, runtime.network):
                pytest.fail("other timezone accepted")
    assert runtime.TripPlanner.__init__ is original


@pytest.mark.parametrize("field,value", [
    ("max_rides", 1), ("native_walk", 20), ("native_duration", 20),
    ("native_offset", 90000), ("python_walk", timedelta(minutes=20)),
    ("python_departure", datetime(2026, 10, 13, 1)),
])
def test_unreviewed_request_is_rejected_before_original_constructor(runtime, field, value):
    request = runtime.RegionalTask(runtime.network, m.CIVIL_DEPARTURE)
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
    with m.bounded_transfer_walk_searches(runtime.r5py):
        with pytest.raises(RuntimeError, match="Three-stop alignment|Native request"):
            with m.align_transfer_projected_requests(runtime.r5py, runtime.network) as audit:
                runtime.TripPlanner(runtime.network, request)
    assert audit["requests"] == [] and audit["restored"]
    assert runtime.TripPlanner.__init__ is original and not runtime.network.search_calls


@pytest.mark.parametrize("count", [0, 2])
def test_one_completed_planner_required_even_if_inner_error_is_caught(runtime, count):
    original = runtime.TripPlanner.__init__
    with m.bounded_transfer_walk_searches(runtime.r5py):
        with pytest.raises(RuntimeError, match="exactly one"):
            with m.align_transfer_projected_requests(runtime.r5py, runtime.network) as audit:
                for _ in range(count):
                    try:
                        run_query(runtime)
                    except RuntimeError:
                        pass
    assert audit["restored"] and audit["requests_attempted"] == count
    assert runtime.TripPlanner.__init__ is original


def test_nested_clock_and_replaced_binding_restore_original_constructor(runtime):
    original = runtime.TripPlanner.__init__
    with m.bounded_transfer_walk_searches(runtime.r5py):
        with pytest.raises(RuntimeError, match="unchanged planner binding"):
            with m.align_transfer_projected_requests(runtime.r5py, runtime.network) as audit:
                installed = runtime.TripPlanner.__init__
                with pytest.raises(RuntimeError, match="already modified runtime"):
                    with m.align_transfer_projected_requests(runtime.r5py, runtime.network):
                        pytest.fail("nested clock scope entered")
                assert runtime.TripPlanner.__init__ is installed
                run_query(runtime)
                runtime.TripPlanner.__init__ = lambda *args: None
    assert audit["restored"] and runtime.TripPlanner.__init__ is original


@pytest.mark.parametrize("when", ["constructor", "routing", "exit_snapshot"])
def test_original_errors_are_preserved_and_constructor_is_restored(runtime, monkeypatch, when):
    original = runtime.TripPlanner.__init__
    runtime.network.constructor_error = when == "constructor"
    with m.bounded_transfer_walk_searches(runtime.r5py):
        with pytest.raises(ValueError, match="original constructor failed|routing failed"):
            with m.align_transfer_projected_requests(runtime.r5py, runtime.network) as audit:
                run_query(runtime)
                if when == "exit_snapshot":
                    monkeypatch.setattr(m, "_endpoint_walks", lambda planner: (_ for _ in ()).throw(RuntimeError("snapshot failed")))
                raise ValueError("routing failed")
    assert audit["restored"] and runtime.TripPlanner.__init__ is original
    if when == "exit_snapshot":
        assert not audit["requests"][0]["endpoint_walks_unchanged_after_routing"]


@pytest.mark.parametrize("change", ["native", "walking", "cost", "path", "geometry"])
def test_request_and_native_endpoint_evidence_mutations_fail_after_restoration(runtime, change):
    original = runtime.TripPlanner.__init__
    with m.bounded_transfer_walk_searches(runtime.r5py):
        with pytest.raises(RuntimeError, match="physical walking evidence changed"):
            with m.align_transfer_projected_requests(runtime.r5py, runtime.network) as audit:
                _, planner = run_query(runtime)
                before = copy.deepcopy(audit["requests"][0]["endpoint_walks_before"])
                if change == "native":
                    planner.request._regional_task.fromTime %= 86400
                elif change == "walking":
                    planner.request._regional_task.maxWalkTime = 20
                elif change == "cost":
                    planner._transit_access_times[Mode.WALK][0] = 13
                elif change == "path":
                    planner._transit_egress_paths[Mode.WALK][2].distance = 100.0
                elif change == "geometry":
                    planner._transit_access_paths[Mode.WALK][0].geometry.__geo_interface__["coordinates"][0][0] = .007
                assert audit["requests"][0]["endpoint_walks_before"] == before
    assert audit["restored"] and runtime.TripPlanner.__init__ is original
    entry = audit["requests"][0]
    if change in {"cost", "path", "geometry"}:
        assert not entry["endpoint_walks_unchanged_after_routing"]


@pytest.mark.parametrize("field,value", [("distance", 0), ("distance", float("nan")), ("travel_time", timedelta(0))])
def test_nonphysical_endpoint_paths_are_rejected_and_contexts_restore(runtime, field, value):
    original = runtime.TripPlanner.__init__
    setattr(runtime.network.access_paths[Mode.WALK][0], field, value)
    with m.bounded_transfer_walk_searches(runtime.r5py) as walking:
        with pytest.raises(RuntimeError, match="invalid distance or duration"):
            with m.align_transfer_projected_requests(runtime.r5py, runtime.network) as audit:
                run_query(runtime)
    assert audit["restored"] and walking["restored"]
    assert runtime.TripPlanner.__init__ is original and m._active_walk_limits is None
