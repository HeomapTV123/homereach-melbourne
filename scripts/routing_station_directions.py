"""Check directed R5 street paths against ordered OSM geometry and movement tags.

Only the worker can ask R5 for another path. The parent replays the same
decisions from the source observations, exact exclusions and edge sequences.
No result in this diagnostic is a passenger time or access approval.
"""
from __future__ import annotations

from routing_development_network_validation import _array, _integer, _json_values, _object, _require
from routing_station_walks import _checked_edges, _replay


# Guard the number of additional searches per source record and policy.
MAX_RETRIES = 16


def _matches(point, node):
    # R5 can truncate a coordinate by one fixed unit during conversion.
    return (abs(round(point[0] * 10_000_000) - node["lon_e7"]) <= 1
            and abs(round(point[1] * 10_000_000) - node["lat_e7"]) <= 1)


def movement(edge, way):
    """Never infer direction from edge ID parity, incline or platform number."""
    tag = way["conveying"]
    if tag in (None, "no"):
        return "fixed"
    if tag not in ("forward", "backward"):
        return "unknown_direction"
    positions = []
    for point in edge["geometry"]:
        hits = [i for i, node in enumerate(way["nodes"]) if _matches(point, node)]
        if len(hits) != 1:
            return "ambiguous_geometry"
        positions.append(hits[0])
    if len(positions) < 2:
        return "ambiguous_geometry"
    forward = positions[0] < positions[1]
    step = 1 if forward else -1
    if any(b - a != step for a, b in zip(positions, positions[1:])):
        return "ambiguous_geometry"
    return "with_movement" if forward == (tag == "forward") else "against_movement"


def _inspect(path, edges, get_way):
    facts = dict(distance_mm=path["distance_mm"], edge_indices=path["edge_indices"],
                 with_movement=[], against_movement=[], unknown_direction=[],
                 ambiguous_geometry=[], fixed_steps=[], lift_edges=[], turnstile_nodes=[])
    gates = set()
    for index in path["edge_indices"]:
        edge = edges[index]
        if edge["is_link"]:
            continue
        way = get_way(edge["osm_way_id"])
        _require(edge["stairs"] is (way["highway"] == "steps"), "Native steps flag differs from source.")
        state = movement(edge, way)
        if state != "fixed":
            facts[state].append(index)
        elif edge["stairs"]:
            facts["fixed_steps"].append(index)
        lift = way["highway"] == "elevator"
        for node in way["nodes"]:
            if node["highway"] != "elevator" and node["barrier"] != "turnstile":
                continue
            if any(_matches(point, node) for point in edge["geometry"]):
                lift |= node["highway"] == "elevator"
                if node["barrier"] == "turnstile":
                    gates.add(node["node_id"])
        if lift:
            facts["lift_edges"].append(index)
    facts["turnstile_nodes"] = sorted(gates)
    return facts


def _blocked(facts, policy, original):
    rejected = facts["against_movement"] + facts["unknown_direction"] + facts["ambiguous_geometry"]
    if policy == "unpowered":
        rejected += facts["with_movement"] + facts["lift_edges"]
    if policy == "no_added_steps":
        rejected += facts["lift_edges"]
        rejected += [i for i in facts["fixed_steps"] if i not in original["fixed_steps"]]
    return set(rejected)


def _search(row, original, policy, edges, get_way, reroute, *, previous=None):
    """Cut only observed prohibited directions, then inspect every new route."""
    # The optional follow-up starts at the already screened detour, keeping
    # the original conflict blocked and the original exit steps available.
    excluded = _blocked(original, policy, original) if previous else set()
    current = previous or original
    for attempt in range(MAX_RETRIES + 1):
        blocked = _blocked(current, policy, original)
        if not blocked:
            if not attempt:
                return dict(status="original_clear", attempts=0)
            return dict(status="candidate", attempts=attempt, **current)
        if attempt == MAX_RETRIES:
            return dict(status="search_cap_reached", attempts=attempt)
        excluded.update(blocked)
        query = dict(policy=policy, stop_key=row["stop_key"], from_vertex=row["from_vertex"],
                     to_vertex=row["to_vertex"], excluded_edges=sorted(excluded))
        result = reroute(query)
        replay = _replay(row["from_vertex"], dict(target_vertex=row["to_vertex"],
                         distance_mm=result["distance_mm"], edge_indices=result["edge_indices"]), edges, set())
        if replay["distance_mm"] is None:
            return dict(status="no_path_within_limit", attempts=attempt + 1)
        _require(not excluded.intersection(replay["edge_indices"]), "Excluded direction reused.")
        _require(replay["distance_mm"] >= current["distance_mm"], "Restricted search shortened the minimum.")
        _require(replay["link_edges"] == row["link_edges"], "A reroute changed the stop link.")
        if replay["repeated_vertices"]:
            return dict(status="repeated_vertex", attempts=attempt + 1)
        current = _inspect(replay, edges, get_way)


def evaluate(review, edges, get_way, reroute):
    """Only boarding paths qualify for direction checks. Level probes stay separate."""
    results = []
    for row in review["walks"]:
        result = dict(stop_key=row["stop_key"], kind=row["kind"], baseline_status=row["status"])
        results.append(result)
        if row["status"] != "path_found":
            continue
        original = _inspect(row, edges, get_way)
        result["original"] = original
        if row.get("repeated_vertices"):
            for policy in ("direction", "unpowered"):
                result[policy] = dict(status="repeated_vertex", attempts=0)
            continue
        for policy in ("direction", "unpowered"):
            result[policy] = _search(row, original, policy, edges, get_way, reroute)
        detour = result["direction"]
        if (original["against_movement"] and detour["status"] == "candidate"
                and set(detour["fixed_steps"]).difference(original["fixed_steps"])):
            result["no_added_steps"] = _search(
                row, original, "no_added_steps", edges, get_way, reroute, previous=detour)
    return dict(walks=results, eligible_for_estimates=False, passenger_times_computed=0,
                physical_access_verified=False, paid_access_verified=False, step_free_access_verified=False)


def _ways(records):
    ways, nodes = {}, {}
    for way in _array(records, "OSM ways"):
        _require(set(_object(way, "Way")) == {"way_id", "nodes", "highway", "conveying"}, "Bad way fields.")
        key = _integer(way["way_id"], "Way ID", 1, 2**63 - 1)
        _require(key not in ways and len(_array(way["nodes"], "Nodes")) >= 2, "Duplicate or incomplete way.")
        ways[key] = way
        for node in way["nodes"]:
            _require(set(_object(node, "Node")) == {"node_id", "lon_e7", "lat_e7", "highway", "barrier"},
                     "Bad node fields.")
            identifier = _integer(node["node_id"], "Node ID", 1, 2**63 - 1)
            _integer(node["lon_e7"], "Longitude", -1_800_000_000, 1_800_000_000)
            _integer(node["lat_e7"], "Latitude", -900_000_000, 900_000_000)
            _require(nodes.setdefault(identifier, node) == node, "Inconsistent OSM node.")
            for value in (way["highway"], way["conveying"], node["highway"], node["barrier"]):
                _require(value is None or type(value) is str, "Invalid OSM tag.")
    return ways


def review_directions(observation, baseline, raw_walks, raw):
    """Reconstruct the query sequence and bind every returned edge to the original graph."""
    _json_values(raw)
    _require(set(_object(raw, "Direction check")) == {"ways", "extra_edges", "searches",
             "graph_counts_after", "base_adjacency_unchanged"}, "Unexpected direction evidence.")
    counts = _object(raw["graph_counts_after"], "Direction graph counts")
    _require(raw["base_adjacency_unchanged"] is True and counts == observation["graph_counts_after"]
             and all(type(n) is int for n in counts.values()), "Base street graph changed.")
    extras = _array(raw["extra_edges"], "Additional walk edges")
    edges = _checked_edges(observation, raw_walks["edges"] + extras)
    ways = _ways(raw["ways"])
    searches = iter(_array(raw["searches"], "Direction searches"))
    used_ways, used_edges = set(), set()

    def source(way_id):
        _require(way_id in ways, "Missing OSM way.")
        used_ways.add(way_id)
        return ways[way_id]

    def replay(query):
        trial = _object(next(searches, None), "Missing direction search")
        _require(set(trial) == set(query) | {"distance_mm", "edge_indices"}, "Unexpected search fields.")
        _integer(trial["from_vertex"], "Origin")
        _integer(trial["to_vertex"], "Destination")
        for index in _array(trial["excluded_edges"], "Exclusions"):
            _integer(index, "Excluded edge")
        _require(all(trial[k] == v for k, v in query.items()), "Wrong request or exclusions.")
        for index in _array(trial["edge_indices"], "Rerouted walk"):
            used_edges.add(_integer(index, "Rerouted edge"))
        return trial

    result = evaluate(baseline, edges, source, replay)
    _require(not list(searches) and used_ways == ways.keys()
             and all(e["edge_index"] in used_edges for e in extras), "Unused direction evidence.")
    return result
