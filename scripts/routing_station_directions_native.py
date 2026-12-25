"""Re-search station walks on isolated R5 adjacency lists with OSM movement evidence."""
from __future__ import annotations

from collections import defaultdict
from contextlib import contextmanager
from pathlib import Path

from routing_development_network_native import _graph_counts, _runtime_types
from routing_station_directions import evaluate
from routing_station_walks import review_walks
from routing_station_walks_native import search, street_edge


@contextmanager
def _source_index(work):
    """Use only r5py's freshly built temporary index of the verified original PBF."""
    from com.conveyal.osmlib import OSM
    from r5py.util.config import Config

    cache = Path(Config().CACHE_DIR).resolve()
    files = list(cache.glob("*.mapdb"))
    if (not cache.is_relative_to(work.resolve()) or len(files) != 1
            or files[0].is_symlink() or not files[0].is_file() or not files[0].stat().st_size):
        raise ValueError("Expected one local OSM index from this network build.")
    source = OSM(str(files[0]))
    try:
        yield source
    finally:
        source.close()


def _osm_way(source, way_id):
    import jpype

    way = source.ways.get(jpype.JLong(way_id))
    if way is None:
        raise ValueError(f"OSM way {way_id} is absent from the staged index.")

    def tag(entity, name):
        value = entity.getTag(name)
        return None if value is None else str(value)

    nodes = []
    for identifier in way.nodes:
        node = source.nodes.get(jpype.JLong(identifier))
        if node is None:
            raise ValueError(f"Missing OSM node on way {way_id}.")
        nodes.append(dict(node_id=int(identifier), lon_e7=int(node.fixedLon), lat_e7=int(node.fixedLat),
                          highway=tag(node, "highway"), barrier=tag(node, "barrier")))
    return dict(way_id=way_id, nodes=nodes, highway=tag(way, "highway"), conveying=tag(way, "conveying"))


@contextmanager
def filtered_view(layer, excluded, edges):
    """Copy each outer list and replace only affected rows. Never edit shared Java objects."""
    from java.util import ArrayList
    from gnu.trove.list.array import TIntArrayList

    view = layer.clone()
    before = []
    for side, field in (("outgoingEdges", "from_vertex_index"), ("incomingEdges", "to_vertex_index")):
        original = getattr(layer, side)
        copied = ArrayList(original)
        removed = defaultdict(set)
        for index in excluded:
            removed[edges[index][field]].add(index)
        for vertex, rejected in removed.items():
            row = tuple(map(int, original.get(vertex).toArray()))
            if not rejected.issubset(row):
                raise ValueError("Excluded street edge absent from native adjacency.")
            before.append((original, vertex, row))
            allowed = TIntArrayList()
            for index in row:
                if index not in rejected:
                    allowed.add(index)
            copied.set(vertex, allowed)
        setattr(view, side, copied)
    try:
        yield view
    finally:
        if any(tuple(map(int, table.get(vertex).toArray())) != row for table, vertex, row in before):
            raise ValueError("Original adjacency changed during a filtered search.")


def observe_directions(network, observation, prepared, raw_walks, work):
    baseline = review_walks(observation, prepared, raw_walks)
    layer = network.street_layer._street_layer
    _, flags = _runtime_types()
    edges = {e["edge_index"]: e for e in raw_walks["edges"]}
    extras, searches, ways = [], [], {}

    def read_edge(index):
        if index not in edges:
            edge = street_edge(layer, index, flags)
            edges[index] = edge
            extras.append(edge)
        return edges[index]

    def reroute(query):
        with filtered_view(layer, query["excluded_edges"], edges) as view:
            [result] = search(view, query["from_vertex"], [query["to_vertex"]], read_edge)
        trial = dict(query, distance_mm=result["distance_mm"], edge_indices=result["edge_indices"])
        searches.append(trial)
        return trial

    with _source_index(work) as source:
        def get_way(identifier):
            if identifier not in ways:
                ways[identifier] = _osm_way(source, identifier)
            return ways[identifier]

        evaluate(baseline, edges, get_way, reroute)
    return dict(ways=list(ways.values()), extra_edges=extras, searches=searches,
                graph_counts_after=_graph_counts(layer), base_adjacency_unchanged=True)
