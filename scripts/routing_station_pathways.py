"""Directed GTFS station graph for the reviewed train feed. No journey or fare model."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import heapq
import math
import re

VERTICAL = {"2", "4", "5"}
POWERED = {"3", "4", "5"}
GATES = {"6", "7"}
PROFILES = ("recorded", "unpowered", "same_level", "without_gates")


@dataclass(frozen=True)
class Arc:
    identifier: str
    target: str
    mode: str
    seconds: int
    reverse: bool


@dataclass
class Graph:
    stops: dict
    levels: dict
    outgoing: dict[str, list[Arc]]


def station_graph(stops, levels, pathways):
    """Keep parallel pathways. A reverse arc requires explicit permission in the feed."""
    parents = {row["parent_station"] for row in stops.values()}
    if len(parents) != 1 or not all(parents):
        raise ValueError("Expected the children of one station.")
    indices = {}
    for identifier, row in stops.items():
        level = levels.get(row["level_id"])
        if (not identifier or row["stop_id"] != identifier or not row["level_id"]
                or type(level) not in (float, int) or not math.isfinite(level)):
            raise ValueError(f"Missing or invalid stop or level for {identifier!r}.")
        indices[identifier] = level
    outgoing = {key: [] for key in stops}
    seen = set()
    for row in pathways:
        key = row["pathway_id"]
        a, b = row["from_stop_id"], row["to_stop_id"]
        mode, both = row["pathway_mode"], row["is_bidirectional"]
        value = row["traversal_time"]
        if not key or key.strip() != key or key in seen or a == b or a not in stops or b not in stops:
            raise ValueError(f"Duplicate or invalid pathway or endpoint for {key!r}.")
        if (mode not in {"1", "2", "3", "4", "5", "6", "7"} or both not in {"0", "1"}
                or (mode == "7" and both == "1")):
            raise ValueError(f"Invalid mode or direction for {key!r}.")
        # The reviewed subset supplies every time. Do not invent a weight for other feeds.
        if not isinstance(value, str) or not re.fullmatch(r"[0-9]+", value) or int(value) <= 0:
            raise ValueError(f"Expected a positive traversal time for {key!r}.")
        seen.add(key)
        outgoing[a].append(Arc(key, b, mode, int(value), False))
        if both == "1":
            outgoing[b].append(Arc(key, a, mode, int(value), True))
    return Graph(stops, indices, outgoing)


def _allowed(graph, origin, arc, profile):
    if profile == "recorded":
        return True
    if profile == "without_gates":
        return arc.mode not in GATES
    if profile == "unpowered":
        return arc.mode not in POWERED
    return (arc.mode not in VERTICAL | POWERED
            and graph.levels[origin] == graph.levels[arc.target])


def _trace(graph, start, end, parents):
    nodes, arcs = [end], []
    while nodes[-1] != start:
        previous, arc = parents[nodes[-1]]
        nodes.append(previous)
        arcs.append(arc)
    nodes.reverse()
    arcs.reverse()
    levels = [graph.levels[key] for key in nodes]
    return dict(pathway_seconds=sum(a.seconds for a in arcs), stop_ids=nodes, level_indices=levels,
                pathway_ids=[a.identifier for a in arcs], reverse=[a.reverse for a in arcs],
                gate_ids=[a.identifier for a in arcs if a.mode in GATES],
                intermediate_platforms=[k for k in nodes[1:-1] if graph.stops[k]["location_type"] in {"", "0"}],
                level_changes_without_vertical_mode=[a.identifier for i, a in enumerate(arcs)
                    if levels[i] != levels[i + 1] and a.mode not in VERTICAL])


def shortest(graph, start, end, profile="recorded", *, allow_other_platforms=True):
    """Minimise supplied seconds, then number of arcs, then ordered source IDs and directions."""
    if profile not in PROFILES or start not in graph.stops or end not in graph.stops or start == end:
        raise ValueError("Unknown profile or invalid pathway endpoints.")
    best, parents = {start: (0, 0, ())}, {}
    queue = [(best[start], start)]
    while queue:
        rank, current = heapq.heappop(queue)
        if rank != best[current]:
            continue
        if current == end:
            return _trace(graph, start, end, parents)
        seconds, hops, order = rank
        for arc in graph.outgoing[current]:
            if not _allowed(graph, current, arc, profile):
                continue
            if (not allow_other_platforms and arc.target != end
                    and graph.stops[arc.target]["location_type"] in {"", "0"}):
                continue
            candidate = seconds + arc.seconds, hops + 1, order + ((arc.identifier, arc.reverse),)
            if arc.target not in best or candidate < best[arc.target]:
                best[arc.target] = candidate
                parents[arc.target] = current, arc
                heapq.heappush(queue, (candidate, arc.target))
    return None


def _separation(point, entrance):
    """Spherical coordinate separation in metres. Never added to any path cost."""
    lat1, lon1 = map(math.radians, point)
    lat2 = math.radians(float(entrance["stop_lat"]))
    lon2 = math.radians(float(entrance["stop_lon"]))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6_371_008.8 * math.asin(math.sqrt(h))


def _entrances(point, stops):
    ordered = sorted((_separation(point, row), key) for key, row in stops.items() if row["location_type"] == "2")
    if not ordered:
        raise ValueError("No declared entrances for this station.")
    return [dict(stop_id=k, name=stops[k]["stop_name"], separation_m=round(d, 3)) for d, k in ordered]


def _gate_evidence(nodes, path):
    if path is None:
        return "no_gtfs_path"
    if path["gate_ids"]:
        return "both" if nodes else "gtfs_only"
    return "osm_only" if nodes else "neither"


def inspect_station(reference, children, levels, pathways, walks, gates, coordinates, probes):
    """Evaluate all entrance/platform pairs. Keep the nearest entrance as a hypothesis."""
    graph = station_graph(children, levels, pathways)
    role = reference["role"]
    station = reference["gtfs_station_reference"]["parent_station_id"]
    if role not in ("origin", "destination") or any(s["parent_station"] != station for s in children.values()):
        raise ValueError("Station or role differs from reference.")
    boarding = {k for k, row in children.items() if row["location_type"] in ("", "0")}
    if len(walks) != len(boarding) or {r["stop_key"] for r in walks} != {"2:" + k for k in boarding}:
        raise ValueError("Expected every boarding record exactly once.")
    entrances = _entrances((reference["latitude"], reference["longitude"]), children)
    nearest = entrances[0]["stop_id"]
    results = []
    for row in walks:
        key = row["stop_key"]
        platform = key.removeprefix("2:")
        access = role == "origin"
        if row["kind"] != ("access" if access else "egress"):
            raise ValueError("Station search direction differs from the walk.")
        durations, details, restricted = {}, {}, {}
        for entry in entrances:
            en = entry["stop_id"]
            start, end = (en, platform) if access else (platform, en)
            costs = {}
            for profile in PROFILES:
                path = shortest(graph, start, end, profile)
                costs[profile] = None if path is None else path["pathway_seconds"]
                if en == nearest:
                    details[profile] = path
                    if path and path["intermediate_platforms"]:
                        path = shortest(graph, start, end, profile, allow_other_platforms=False)
                    restricted[profile] = None if path is None else path["pathway_seconds"]
            durations[en] = costs
        results.append(dict(stop_key=key, platform_code=row["platform_code"], kind=row["kind"],
                            active_trip_records=row["active_trip_records"], osm_turnstile_nodes=gates[key],
                            nearest_gate_evidence=_gate_evidence(gates[key], details["recorded"]),
                            nearest_seconds_without_other_platforms=restricted,
                            nearest_entrance_paths=details, pathway_seconds_by_entrance=durations))

    turnstiles = sorted({node for row in results for node in row["osm_turnstile_nodes"]})
    comparisons = [dict(osm_node_id=node, nearest_entrance=_entrances(coordinates[node], children)[0])
                   for node in turnstiles]
    level_probes = []
    for probe in probes:
        a, b = (probe[k].removeprefix("2:") for k in ("from_stop_key", "to_stop_key"))
        level_probes.append(dict(from_stop_id=a, to_stop_id=b, shared_street_vertex=probe["shared_vertex"],
                                 paths={mode: shortest(graph, a, b, mode) for mode in PROFILES}))
    cross = Counter(p["pathway_mode"] for p in pathways
                    if graph.levels[p["from_stop_id"]] != graph.levels[p["to_stop_id"]])
    return dict(station_id=station, role=role, reference_id=reference["id"], entrances=entrances,
                nearest_entrance_id=nearest, turnstiles=comparisons, boarding_records=results,
                pathway_records=len(pathways), directed_arcs=sum(map(len, graph.outgoing.values())),
                mode_counts=dict(sorted(Counter(p["pathway_mode"] for p in pathways).items())),
                level_changes_by_mode=dict(sorted(cross.items())), cross_level_probes=level_probes)
