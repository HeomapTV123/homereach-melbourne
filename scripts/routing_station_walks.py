"""Plan and replay directed street checks against the verified network inventory."""
from __future__ import annotations

from collections import Counter, defaultdict
from itertools import permutations

from routing_development_network_validation import (
    _array, _edge, _integer, _json_values, _object, _require, _vertex,
)


LIMIT_METERS = 1600
# Way and coordinate evidence only. See docs/commute_station_access_review.md.
REVIEWED_WAYS = {28615601, 241661387, 1499210381, 51335781, 46324976, 46325052, 185737824, 1420649145}
GATES = {
    185737824: (6738750072, [144.9671097, -37.81792]),
    1420649145: (6738695240, [144.9673242, -37.8180211]),
}


def _endpoint(point):
    """Use a unique exact endpoint. R5's residual along-edge mm may be nonzero."""
    split = point["split"]
    if split is None:
        return None, "missing_split"
    edge = split["edge"]
    coordinates = [point["longitude"], point["latitude"]]
    if (edge["allows_pedestrian"] and not edge["is_link"] and split["distance_to_edge_mm"] == 0
            and split["distance_to_edge_squared_fixed_degrees"] == 0):
        ends = [edge["from_vertex"], edge["to_vertex"]]
        matches = [v for v in ends if all(v[a] == point[a] and v["fixed_" + a] == split["fixed_" + a]
                                          for a in ("latitude", "longitude"))]
        if len(matches) == 1:
            index = 0 if matches[0] == ends[0] else 1
            position = 0 if index == 0 else len(edge["geometry"]) - 1
            if (split["fraction"] == index and split["segment_index"] == position - index
                    and edge["geometry"][position] == coordinates):
                return matches[0]["vertex_index"], None
    return None, "no_exact_endpoint"


def _shared_streets(locations):
    groups = defaultdict(dict)
    for row in locations:
        match = row["native_matches"][0]
        stop = match["street_vertex_index"]
        for edge in match["link_edges"]:
            street = edge["to_vertex_index"] if edge["from_vertex_index"] == stop else edge["from_vertex_index"]
            key = row["source_stop_key"]
            groups[row["reference_id"], street][key] = dict(
                stop_key=key, stop_vertex=stop, level_id=row["source_fields"].get("level_id") or None)
    shared, probes = [], []
    for (reference, street), members in sorted(groups.items()):
        if len(members) < 2:
            continue
        records = list(members.values())
        levels = {r["level_id"] for r in records if r["level_id"]}
        shared.append(dict(reference_id=reference, vertex=street, locations=records,
                           different_reported_levels=len(levels) > 1))
        for a, b in permutations(records, 2):
            if a["level_id"] and b["level_id"] and a["level_id"] != b["level_id"]:
                probes.append(dict(kind="cross_level_probe", reference_id=reference, shared_vertex=street,
                                   from_stop_key=a["stop_key"], to_stop_key=b["stop_key"],
                                   from_vertex=a["stop_vertex"], to_vertex=b["stop_vertex"], skip_reason=None))
    return shared, probes


def walking_plan(observation, prepared):
    """Use complete stop keys, including unserved and replacement-labelled rows."""
    points = {p["reference_id"]: p for p in observation["approach_points"]}
    platforms = prepared["train_feed"]["stop_times"]["selected_platforms"]
    trips = {p["stop_key"]: p for p in platforms}
    _require(len(trips) == len(platforms), "Duplicate platform trip evidence.")
    requests = []
    for row in observation["selected_locations"]:
        if row["inventory_group"] != "boarding_platforms":
            continue
        key, reference = row["source_stop_key"], row["reference_id"]
        point = points[reference]
        service = trips.pop(key, None)
        _require(service is not None and service["stop_id"] == row["source_stop_id"], "Missing platform identity.")
        _require(row["role"] == point["role"] and row["role"] in ("origin", "destination"), "Wrong station role.")
        approach, reason = _endpoint(point)
        [match] = row["native_matches"]
        stop = match["street_vertex_index"] if match["link_status"] == "linked" else None
        access = row["role"] == "origin"
        fields = row["source_fields"]
        requests.append(dict(kind="access" if access else "egress", reference_id=reference, stop_key=key,
                             platform_code=fields.get("platform_code"), level_id=fields.get("level_id"),
                             active_trip_records=_integer(service["active_trip_records"], "Active trip records"),
                             from_vertex=approach if access else stop, to_vertex=stop if access else approach,
                             skip_reason="unlinked_stop" if stop is None else reason))
    _require(requests and not trips, "Incomplete boarding inventory.")
    shared, probes = _shared_streets(observation["selected_locations"])
    return requests + probes, shared


def search_targets(requests):
    """One forward search per distinct start, with no destination substitution."""
    groups = defaultdict(set)
    for request in requests:
        start, finish = request["from_vertex"], request["to_vertex"]
        if request["skip_reason"] is None and start != finish:
            groups[start].add(finish)
    return {start: sorted(targets) for start, targets in groups.items()}


def _records(values, key, expected):
    values = _array(values, key)
    _require(len(values) == len(expected), "Missing or extra " + key)
    for item, index in zip(values, expected, strict=True):
        _require(_integer(_object(item, key)[key], key) == index, "Unexpected or duplicate " + key)
        yield item


def _checked_edges(observation, raw):
    counts = dict(observation["graph_counts_after"], observed_vertices={}, observed_edges={})
    # Carry over all prior sightings, including the opposite endpoint of each LINK.
    for point in observation["approach_points"]:
        if point["split"] is not None:
            _edge(point["split"]["edge"], counts)
    stop_links = {}
    for location in observation["selected_locations"]:
        match = location["native_matches"][0]
        if match["linked_vertex"] is not None:
            _vertex(match["linked_vertex"], counts)
            links = {_edge(e, counts)["edge_index"] for e in match["link_edges"]}
            stop_links[match["street_vertex_index"]] = (links, len(links) == match["incident_edge_count"])
    edges = {}
    for edge in _array(raw, "Walk edges"):
        _edge(edge, counts)
        index = edge["edge_index"]
        _require(index not in edges and edge["allows_pedestrian"] and type(edge["stairs"]) is bool,
                 "Duplicate, forbidden or malformed walk edge.")
        ends = [edge["from_vertex"], edge["to_vertex"]]
        coordinates = [[v["longitude"], v["latitude"]] for v in ends]
        _require([edge["geometry"][0], edge["geometry"][-1]] == coordinates,
                 "Walk geometry endpoints disagree with direction.")
        for vertex in ends:
            known = stop_links.get(vertex["vertex_index"])
            if known and (edge["is_link"] or known[1]):
                _require(index in known[0], "Walk uses an unobserved stop edge.")
        edges[index] = edge
    return edges


def _replay(start, result, edges, shared):
    finish = result["target_vertex"]
    distance = result["distance_mm"]
    indices = _array(result["edge_indices"], "Walk edge indices")
    if distance is None:
        _require(not indices, "Unreached target must have no path.")
        return dict(status="no_path_within_limit", distance_mm=None, edge_indices=[])
    _integer(distance, "Walk distance", 1, LIMIT_METERS * 1000)
    path, vertices = [], [start]
    for index in indices:
        edge = edges.get(_integer(index, "Walk edge index"))
        _require(edge is not None and edge["from_vertex_index"] == vertices[-1], "Disconnected walk.")
        _require(not (path and path[-1]["is_link"] and edge["is_link"]), "Consecutive LINK edges.")
        path.append(edge)
        vertices.append(edge["to_vertex_index"])
    # Edge.traverse increments the distance by one for a zero-length edge.
    _require(vertices[-1] == finish and sum(max(1, e["length_mm"]) for e in path) == distance,
             "Incorrect path destination or distance.")
    gates = set()
    for edge in path:
        gate = GATES.get(edge["osm_way_id"])
        if gate and gate[1] in edge["geometry"]:
            gates.add(gate[0])
    return dict(status="path_found", distance_mm=distance, edge_indices=indices,
                edge_length_sum_mm=sum(e["length_mm"] for e in path),
                stairs_edges=[e["edge_index"] for e in path if e["stairs"]],
                link_edges=[e["edge_index"] for e in path if e["is_link"]],
                repeated_vertices=sorted(v for v, count in Counter(vertices).items() if count > 1),
                immediate_reversals=[[a, b] for a, b in zip(indices, indices[1:]) if a ^ 1 == b],
                reviewed_way_ids=sorted(REVIEWED_WAYS.intersection(e["osm_way_id"] for e in path)),
                turnstile_coordinate_matches=sorted(gates),
                shared_street_vertices=sorted(shared.intersection(vertices)))


def review_walks(observation, prepared, raw):
    """Parent replay checks coverage and paths. Negative results remain native observations."""
    _json_values(raw)
    _require(set(_object(raw, "Station walks")) == {"street_mode", "reverse_search", "quantity_to_minimize",
             "distance_limit_meters", "graph_counts_after", "searches", "edges"}, "Unexpected walk schema.")
    _require(raw["street_mode"] == "WALK" and raw["reverse_search"] is False
             and raw["quantity_to_minimize"] == "DISTANCE_MILLIMETERS"
             and _integer(raw["distance_limit_meters"], "Limit") == LIMIT_METERS, "Wrong walk policy.")
    counts = _object(raw["graph_counts_after"], "Post-walk counts")
    _require(counts == observation["graph_counts_after"] and all(type(n) is int for n in counts.values()),
             "Graph counts changed during walks.")
    requests, shared = walking_plan(observation, prepared)
    groups = search_targets(requests)
    edges = _checked_edges(observation, raw["edges"])
    shared_vertices = {item["vertex"] for item in shared}
    paths, used = {}, set()
    for search in _records(raw["searches"], "origin_vertex", groups):
        start = search["origin_vertex"]
        for result in _records(search["targets"], "target_vertex", groups[start]):
            path = _replay(start, result, edges, shared_vertices)
            paths[start, result["target_vertex"]] = path
            used.update(path["edge_indices"])
    _require(used == edges.keys(), "Walk edge inventory includes unused edges.")
    for row in requests:
        start, finish = row["from_vertex"], row["to_vertex"]
        if row["skip_reason"]:
            row.update(status=row["skip_reason"], distance_mm=None, edge_indices=[])
        elif start == finish:
            row.update(status="same_vertex", distance_mm=0, edge_indices=[])
        else:
            row.update(paths[start, finish])
    return dict(walks=[r for r in requests if r["kind"] != "cross_level_probe"],
                cross_level_probes=[r for r in requests if r["kind"] == "cross_level_probe"],
                shared_street_vertices=shared, forward_search_count=len(groups),
                physical_access_verified=False, paid_access_verified=False, step_free_access_verified=False)
