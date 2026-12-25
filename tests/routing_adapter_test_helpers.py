"""Shared graph and source-backed runtime stand-ins for transfer adapter tests."""
from datetime import timedelta
from enum import Enum
import hashlib
import importlib.util
import sys
from types import ModuleType, SimpleNamespace
import xml.etree.ElementTree as ET

from test_routing_street_index_correction import Edge, Envelope, Index, VertexStore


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


def grid_network(adapter, monkeypatch):
    """Build the same 49-node street grid with the adapter's explicitly declared stops."""
    root = ET.fromstring(adapter.street_fixture.street_xml())
    nodes = root.findall("node")
    ids = {node.attrib["id"]: i for i, node in enumerate(nodes)}
    coordinates = [(adapter.index_base._fixed(node.attrib["lon"]), adapter.index_base._fixed(node.attrib["lat"]))
                   for node in nodes]
    stops = list(adapter.STOP_COORDINATES.values())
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
    native = SimpleNamespace(stopIdForIndex=NativeList("synthetic.gtfs:" + stop for stop in adapter.STOP_COORDINATES))
    native.getCoordinateForStopFixed = lambda i: SimpleNamespace(
        getX=lambda: layer.vertexStore.coordinates[49 + i][0],
        getY=lambda: layer.vertexStore.coordinates[49 + i][1])
    transit = SimpleNamespace(_transit_layer=native, get_street_vertex_for_stop=lambda i: 49 + i)
    flags = SimpleNamespace(ALLOWS_PEDESTRIAN="walk", LINK="link", LINKABLE="linkable")
    monkeypatch.setattr(adapter.index_base, "_runtime_types", lambda: (Index, flags, Envelope))
    return SimpleNamespace(street_layer=SimpleNamespace(_street_layer=layer), transit_layer=transit)


def source_runtime(tmp_path, monkeypatch, sources):
    """Install isolated fake modules whose files and cached searches remain inspectable."""
    sources = dict(sources)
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
    root.DetailedItineraries = modules["detailed_itineraries"].DetailedItineraries
    # Return the raw mutable geometry mapping: adapters must snapshot it themselves.
    shapely, geometry = ModuleType("shapely"), ModuleType("shapely.geometry")
    shapely.__path__, shapely.geometry = [], geometry
    geometry.mapping = lambda shape: shape.__geo_interface__
    monkeypatch.setitem(sys.modules, "shapely", shapely)
    monkeypatch.setitem(sys.modules, "shapely.geometry", geometry)
    legs = [SimpleNamespace(travel_time=timedelta(seconds=12), distance=distance,
                            geometry=SimpleNamespace(__geo_interface__={"type": "LineString", "coordinates": coords}))
            for distance, coords in ((11.1, [[.0061, .018], [.006, .018]]),
                                     (11.254, [[.03, .018], [.0299, .018]]))]
    return SimpleNamespace(r5py=root, package=package, modules=modules, hashes=hashes, legs=legs)
