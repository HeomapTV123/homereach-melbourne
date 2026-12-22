"""Test two entrance hypotheses against directed walks. Never splice the graphs."""
from __future__ import annotations

import math

from routing_development_network_validation import _require
from routing_station_directions import _matches
from routing_station_pathways import _separation, shortest


# Exploratory screen for this station pair only. Report the sensitivity too.
RADIUS_M = 2
SPHERE_M = 6_371_008.8


def entrances(point, stops):
    """Rank every declared entrance at the proposed boundary, with no tie breaking."""
    ranked = sorted((_separation(point[::-1], s), key) for key, s in stops.items()
                    if s["location_type"] == "2")
    counts = {str(r): sum(d <= r for d, _ in ranked) for r in (0.5, 1, RADIUS_M, 5)}
    _require(counts[str(RADIUS_M)] == 1, "Expected a unique entrance near the boundary.")
    return dict(stop_id=ranked[0][1], gap_m=round(ranked[0][0], 3), counts_within_radius=counts,
                ranked=[dict(stop_id=k, gap_m=round(d, 3)) for d, k in ranked])


def variants(row):
    """Collapse identical edge sequences while retaining every policy that produced them."""
    groups = {}
    for policy in ("direction", "unpowered", "no_added_steps"):
        if policy not in row and policy == "no_added_steps":
            continue
        result = row[policy]
        _require(result["status"] in ("candidate", "original_clear"), "Missing reviewed direction variant.")
        path = row["original"] if result["status"] == "original_clear" else result
        _require(not any(path[k] for k in ("against_movement", "unknown_direction",
                                           "ambiguous_geometry", "lift_edges")), "Unresolved movement.")
        groups.setdefault(tuple(path["edge_indices"]), (path, []))[1].append(policy)
    return list(groups.values())


def _partition(path, edges, cut, *, access):
    """Keep complete street edges only. Never interpolate a sub-edge distance at a gate."""
    ids = path["edge_indices"]
    kept, excluded = ids[:cut], ids[cut:]
    links = [i for i in ids if edges[i]["is_link"]]
    _require(len(ids) == len(set(ids)) and excluded and links == [ids[-1] if access else ids[0]]
             and links[0] in excluded, "Expected one stop LINK, wholly inside the excluded section.")
    left = sum(edges[i]["length_mm"] for i in kept)
    right = sum(edges[i]["length_mm"] for i in excluded)
    _require(left + right == path["distance_mm"], "Street distance did not reconcile.")
    return dict(kept_edges=kept, kept_mm=left, excluded_edges=excluded, excluded_mm=right,
                stop_link=links[0], walk_distance_mm=path["distance_mm"])


def gate_position(path, edges, ways):
    """One occurrence in walk order. An edge end and the next start share a position."""
    hits = set()
    for i, index in enumerate(path["edge_indices"]):
        edge = edges[index]
        if edge["is_link"]:
            continue
        points = edge["geometry"]
        for node in ways[edge["osm_way_id"]]["nodes"]:
            if node["barrier"] != "turnstile":
                continue
            for j, point in enumerate(points):
                if _matches(point, node):
                    pos = (i + 1, 0) if j == len(points) - 1 else (i, j)
                    hits.add((*pos, node["node_id"]))
    _require(len(hits) == 1, "Expected one turnstile occurrence.")
    i, j, gate = hits.pop()
    _require(path["turnstile_nodes"] == [gate], "Turnstile differs from the direction review.")
    return i, j, gate


def _branch(incoming, outgoing):
    # Longitude points east, latitude north. Scaling longitude by cos(lat)
    # at this junction leaves the sign of the cross product unchanged.
    a, b = incoming["geometry"][-2:]
    c = outgoing["geometry"][1]
    cross = (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])
    _require(cross != 0, "No distinct turn at the platform fork.")
    return "left" if cross > 0 else "right"


def access_check(graph, reference, platform, walks, edges, ways):
    """Use the branch to the adjacent platform as an independent layout check."""
    _require(graph.stops[platform]["platform_code"] == "5", "Expected platform 5 at McNab.")
    candidates = variants(walks[platform])
    _require(len(candidates) == 1, "Conflicting McNab approaches.")
    path, policies = candidates[0]
    ids = path["edge_indices"]
    first = edges[ids[0]]
    _require(first["geometry"][0] == [reference["longitude"], reference["latitude"]]
             and any(n["node_id"] == reference["osm_node_id"] and _matches(first["geometry"][0], n)
                     for n in ways[first["osm_way_id"]]["nodes"])
             and not path["fixed_steps"] and not path["with_movement"], "Unexpected McNab approach.")
    cut, point, gate = gate_position(path, edges, ways)
    _require(0 < cut < len(ids) - 2 and point == 1, "Expected a vertex immediately before an interior gate.")
    crossing = edges[ids[cut]]
    boundary = crossing["geometry"][0]
    match = entrances(boundary, graph.stops)
    entry = match["stop_id"]
    branches, traces = [], {}
    for code, turn in (("4", "left"), ("5", "right")):
        peers = [k for k, s in graph.stops.items() if s["platform_code"] == code and s["location_type"] in ("", "0")]
        _require(len(peers) == 1, "Expected one boarding record for each branch.")
        key = peers[0]
        other = walks[key]["original"]
        route = other["edge_indices"]
        _require(len(route) > cut + 2 and route[:cut + 1] == ids[:cut + 1]
                 and gate_position(other, edges, ways) == (cut, point, gate)
                 and not other["against_movement"] and not edges[route[cut + 1]]["is_link"]
                 and _branch(crossing, edges[route[cut + 1]]) == turn, "Unexpected platform fork.")
        gates = [a for a in graph.outgoing[entry] if a.target == key and a.mode == "6" and not a.reverse]
        trace = shortest(graph, entry, key, "same_level", allow_other_platforms=False)
        _require(len(gates) == 1 and trace and trace["pathway_ids"] == [gates[0].identifier],
                 "Missing direct same-level fare gate in the entry direction.")
        traces[key] = trace
        branches.append(dict(platform=code, stop_id=key, turn=turn, edge=route[cut + 1],
                             fare_gate=gates[0].identifier))
    return dict(stop_id=platform, policies=policies, vertex=crossing["from_vertex_index"],
                entrances=match, gate_edge=ids[cut], gate_node=gate, gate_geometry_index=point,
                gate_to_entrance_m=round(_separation(crossing["geometry"][point][::-1], graph.stops[entry]), 3),
                branches=branches, gtfs=traces[platform], street=_partition(path, edges, cut, access=True))


def project(stop, route):
    """Closest point on non-LINK segments, in a local plane centred on this GTFS stop."""
    lon, lat = float(stop["stop_lon"]), float(stop["stop_lat"])
    scale = SPHERE_M * math.pi / 180

    def xy(point):
        return ((point[0] - lon) * scale * math.cos(math.radians(lat)), (point[1] - lat) * scale)

    hits = []
    for i, edge in enumerate(route):
        if edge["is_link"]:
            continue
        points = list(map(xy, edge["geometry"]))
        offset = 0.0
        for j, ((x, y), (u, v)) in enumerate(zip(points, points[1:])):
            dx, dy = u - x, v - y
            length = math.hypot(dx, dy)
            _require(length > 0, "Degenerate street segment.")
            t = min(1.0, max(0.0, -(x * dx + y * dy) / length**2))
            hits.append((math.hypot(x + t * dx, y + t * dy), i, j, t, offset + t * length))
            offset += length
    hits.sort()
    _require(hits and hits[0][0] <= RADIUS_M, "No close projection onto the street walk.")
    gap, i, segment, fraction, offset = hits[0]
    _require(len(hits) == 1 or hits[1][0] - gap > 1e-6, "Ambiguous projection onto the street walk.")
    return i, dict(edge=route[i]["edge_index"], segment=segment, fraction=round(fraction, 6),
                   offset_on_edge_m=round(offset, 3), gap_m=round(gap, 3))


def egress_check(graph, reference, exit_id, platform, path, policies, edges, ways):
    """Compare the ascent, concourse, turnstile and descending stair in travel order."""
    ids = path["edge_indices"]
    route = [edges[k] for k in ids]
    i, j, gate = gate_position(path, edges, ways)
    _require(i == len(ids) - 2 and j == 0 and ways[route[i]["osm_way_id"]]["highway"] == "corridor",
             "Expected the gate at the start of the final corridor.")
    stair = route[-1]
    nodes = ways[stair["osm_way_id"]]["nodes"]
    _require(stair["osm_way_id"] in reference["supporting_way_ids"]
             and [n["node_id"] for n in nodes] == [reference["osm_node_id"], reference["upper_stair_node_id"]]
             and _matches(stair["geometry"][0], nodes[-1]) and _matches(stair["geometry"][-1], nodes[0])
             and stair["geometry"][-1] == [reference["longitude"], reference["latitude"]]
             and path["fixed_steps"][-1:] == [ids[-1]], "Expected the reviewed descending exit stairs.")
    moving = path["with_movement"]
    ascent = moving + path["fixed_steps"][:-1]
    _require(len(ascent) == 1 and edges[ascent[0]]["stairs"], "Expected one stair or escalator ascent.")
    profile = "recorded" if moving else "unpowered"
    trace = shortest(graph, platform, exit_id, profile, allow_other_platforms=False)
    _require(trace and len(trace["pathway_ids"]) == 3, "Expected a three-part GTFS exit path.")
    modes = {a.identifier: a.mode for arcs in graph.outgoing.values() for a in arcs}
    levels = trace["level_indices"]
    _, dp, cn, _ = trace["stop_ids"]
    _require([modes[k] for k in trace["pathway_ids"]] == ["4" if moving else "2", "1", "2"]
             and levels[0] < levels[1] == levels[2] > levels[3]
             and graph.stops[dp]["location_type"] == graph.stops[cn]["location_type"] == "3",
             "GTFS levels or modes disagree with the observed exit sequence.")
    before, decision = project(graph.stops[dp], route)
    after, concourse = project(graph.stops[cn], route)
    _require(ids.index(ascent[0]) < before < i == after and 0 < concourse["fraction"] < 1,
             "Expected the gate between decision point and outer concourse.")
    return dict(stop_id=platform, platform=graph.stops[platform]["platform_code"], policies=policies,
                ascent="escalator" if moving else "stairs", ascent_edge=ascent[0],
                decision=decision, gate_node=gate, gate_status="osm_only", concourse=concourse,
                gate_to_lower_stair_mm=route[i]["length_mm"] + stair["length_mm"],
                gtfs=trace, street=_partition(path, edges, 0, access=False))
