"""Observe native forward R5 WALK searches on the unmodified loaded street graph."""
from __future__ import annotations

from routing_development_network_native import _edge, _graph_counts, _runtime_types
from routing_station_walks import LIMIT_METERS, search_targets, walking_plan


def trace(state, origin, target, read_edge):
    """Check actual back pointers and costs before returning forward edge indices."""
    if int(state.vertex) != target or not 0 < int(state.distance) <= LIMIT_METERS * 1000:
        raise ValueError("Unexpected final street state.")
    reverse = []
    while state.backState is not None:
        previous = state.backState
        index = int(state.backEdge)
        edge = read_edge(index)
        if (int(previous.vertex) != edge["from_vertex_index"] or int(state.vertex) != edge["to_vertex_index"]
                or int(previous.distance) < 0
                or int(state.distance) - int(previous.distance) != max(1, edge["length_mm"])):
            raise ValueError("Native walk state and edge disagree.")
        reverse.append(index)
        state = previous
    if int(state.vertex) != origin or int(state.backEdge) != -1 or int(state.distance) != 0:
        raise ValueError("Unexpected initial street state.")
    return reverse[::-1]


def search(layer, start, targets, read_edge):
    """Run one forward distance search on the supplied adjacency view."""
    import jpype
    from com.conveyal.r5.streets import StreetRouter

    router = StreetRouter(layer)
    router.streetMode = _runtime_types()[0]
    router.quantityToMinimize = StreetRouter.State.RoutingVariable.DISTANCE_MILLIMETERS
    router.distanceLimitMeters = LIMIT_METERS
    router.timeLimitSeconds = 0
    router.profileRequest.reverseSearch = False
    router.setOrigin(jpype.JInt(start))
    router.route()
    results = []
    for finish in targets:
        state = router.getStateAtVertex(jpype.JInt(finish))
        results.append(dict(target_vertex=finish, distance_mm=None if state is None else int(state.distance),
                            edge_indices=[] if state is None else trace(state, start, finish, read_edge)))
    return results


def street_edge(layer, index, flags):
    edge = _edge(layer, index, flags)
    edge["stairs"] = bool(layer.edgeStore.getCursor(index).getFlag(flags.STAIRS))
    return edge


def observe_walks(network, observation, prepared):
    from com.conveyal.r5.streets import StreetRouter

    layer = network.street_layer._street_layer
    mode, flags = _runtime_types()
    variable = StreetRouter.State.RoutingVariable.DISTANCE_MILLIMETERS
    requests, _ = walking_plan(observation, prepared)
    edges, searches = {}, []

    def read_edge(index):
        if index not in edges:
            edges[index] = street_edge(layer, index, flags)
        return edges[index]

    for start, targets in search_targets(requests).items():
        results = search(layer, start, targets, read_edge)
        searches.append(dict(origin_vertex=start, targets=results))
    return dict(street_mode=str(mode.name()), quantity_to_minimize=str(variable.name()),
                distance_limit_meters=LIMIT_METERS, reverse_search=False, searches=searches,
                edges=list(edges.values()), graph_counts_after=_graph_counts(layer))
