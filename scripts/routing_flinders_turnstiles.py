"""Audit mapped connections between the Platforms 8/9 lift and the corner-side Swanston exit."""
from __future__ import annotations

from collections import defaultdict
from itertools import pairwise

from shapely.geometry import LineString, Point

from homereach.transport.gtfs import require, sha256_file
from routing_flinders_levels import LIFTS, NORTH, feed_point, reconcile
from routing_footscray_walks import DISTANCE, OSM_HASH, PROJECT, mm
from routing_station_sen2 import FENCE, FSS, GATE, LIFT, MARKER, geometry

TRIO = (GATE, 6738792185, 6738792186)  # fence order, no assumed equipment numbers
JUNCTION = 1964021911
TACTILE = ("tactile_paving", "tactile_guiding_line", "tactile_writing", "tactile_map")
WINDOW_M = 1  # discover nearby tags only, never join nodes within a tolerance


def component(ways, seed):
    """Take whole ways linked through common node IDs. Coordinates never create edges."""
    by_node = defaultdict(list)
    for wid, way in ways.items():
        for n in way["refs"]:
            by_node[n].append(wid)
    seen, todo = set(), [seed]
    while todo:
        for wid in by_node[todo.pop()]:
            if wid not in seen:
                seen.add(wid)
                todo.extend(ways[wid]["refs"])
    return {k: ways[k] for k in sorted(seen)}


def extract(path, route):
    """Find the lift's corridor component statewide and independently screen for tactile tags."""
    require(sha256_file(path) == OSM_HASH, "Expected the pinned Victoria PBF.")
    import osmium

    corridors, tactile, points = {}, {}, {}
    for w in osmium.FileProcessor(path, osmium.osm.WAY).with_filter(osmium.filter.TagFilter(("highway", "corridor"))):
        corridors[w.id] = dict(refs=[n.ref for n in w.nodes], tags=dict(w.tags))
    ways = component(corridors, LIFT)
    refs = {n for w in ways.values() for n in w["refs"]}
    require(set(route) <= refs, "Baseline is no longer in the corridor component.")
    for w in osmium.FileProcessor(path, osmium.osm.WAY).with_filter(osmium.filter.KeyFilter(*TACTILE)):
        tactile[w.id] = dict(refs=[n.ref for n in w.nodes], tags=dict(w.tags))
    needed = refs.union(TRIO, (n for w in tactile.values() for n in w["refs"]))
    for n in osmium.FileProcessor(path, osmium.osm.NODE).with_filter(osmium.filter.IdFilter(sorted(needed))):
        points[n.id] = dict(point=[n.lon, n.lat], tags=dict(n.tags))
    require(needed == points.keys(), "Missing corridor or tactile way coordinates.")
    targets = [geometry(points, route), *(Point(*PROJECT.transform(*points[n]["point"])) for n in TRIO)]

    def nearby(shape):
        return any(shape.distance(target) <= WINDOW_M for target in targets)

    hits = {str(k): w for k, w in tactile.items() if nearby(geometry(points, w["refs"]))}
    tagged = {}
    for n in osmium.FileProcessor(path, osmium.osm.NODE).with_filter(osmium.filter.KeyFilter(*TACTILE)):
        if nearby(Point(*PROJECT.transform(n.lon, n.lat))):
            tagged[str(n.id)] = dict(point=[n.lon, n.lat], tags=dict(n.tags))
    require(sha256_file(path) == OSM_HASH, "Street file changed during extraction.")
    return dict(sha256=OSM_HASH, ways={str(k): w for k, w in ways.items()},
                nodes={str(n): points[n] for n in sorted(refs)},
                tactile_keys=list(TACTILE), window_m=WINDOW_M, tactile_nodes=tagged, tactile_ways=hits,
                credit="© OpenStreetMap contributors, ODbL 1.0, via Geofabrik Victoria 2026-10-01",
                license="https://www.openstreetmap.org/copyright")


def baseline(sen2):
    ids = sen2["north_exit"]["nodes"]
    require(ids.count(MARKER) == 1, "Recheck the north exit marker.")
    return ids[:ids.index(MARKER) + 1]


def index(snapshot, source, streets):
    """Check all overlaps with the earlier lift, corridor and fence records."""
    ways, nodes = reconcile(source, streets)
    full = {int(k): v for k, v in snapshot["ways"].items()}
    points = {int(k): v for k, v in snapshot["nodes"].items()}
    require(snapshot["sha256"] == OSM_HASH and len(full) == 39 and len(points) == 77
            and all(w["tags"].get("highway") == "corridor" for w in full.values())
            and component(full, LIFT) == full
            and {n for w in full.values() for n in w["refs"]} == points.keys(),
            "Changed or incomplete LI5 corridor component.")
    for new, old, field in ((full, ways, "refs"), (points, nodes, "point")):
        for k in new.keys() & old.keys():
            require(old[k][field] == new[k][field] and old[k]["tags"].items() <= new[k]["tags"].items(),
                    "Conflicting geometry or tags between extracts.")
    barriers = {int(k): v for k, v in source["barrier_nodes"].items()}
    for n, data in barriers.items():
        if n in points:
            require(data == points[n], "Gate differs between corridor and barrier inventories.")
        if n in nodes:
            require(nodes[n]["point"] == data["point"], "Changed barrier position.")
    return full, ways | full, nodes | points | barriers


def corridor_graph(ways):
    """Undirected incidence for a connectivity test only. Keep the source way for each edge."""
    graph = defaultdict(dict)
    for wid, w in ways.items():
        for a, b in pairwise(w["refs"]):
            require(a != b and b not in graph[a], "Review duplicate or parallel corridor edges.")
            graph[a][b] = graph[b][a] = wid
    return dict(graph)


def sequences(graph, start, end, omit=None):
    """All node-simple paths in this small fixed component. Never assume permission."""
    stack = [] if start == omit else [[start]]
    while stack:
        path = stack.pop()
        if path[-1] == end:
            yield path
            continue
        for n in graph[path[-1]]:
            if n != omit and n not in path:
                stack.append(path + [n])


def connectivity(full, nodes, boundary, prior, sen2):
    graph = corridor_graph(full)
    edges = sum(map(len, graph.values())) // 2
    require(edges == 84, "Reassess corridor topology before counting paths.")
    paths = list(sequences(graph, LIFT, MARKER))
    require(paths, "No corridor sequence from LI5 to sEN2.")
    route = baseline(sen2)
    shared = set.intersection(*map(set, paths))
    unique = [n for n in route if n in shared]
    join = prior["lifts"]["LI5"]["upper_join"]
    require(shared == set(unique) and unique == [LIFT, join, JUNCTION, GATE, MARKER],
            "Shared path nodes changed.")
    visited = set().union(*paths)
    used = {graph[a][b] for path in paths for a, b in pairwise(path)}
    require(all(full[w]["tags"].items() <= {
        ("highway", "corridor"), ("indoor", "yes"), ("tunnel", "building_passage"),
        ("lit", "24/7"), ("foot", "yes"), ("wheelchair", "yes")} for w in used)
        and all(full[w]["tags"].get("indoor") == "yes" for w in used)
        and not any(nodes[n]["tags"] for n in visited - {LIFT, GATE, MARKER})
        and all(nodes[n]["tags"].get("wheelchair") == "yes" and set(TACTILE).isdisjoint(nodes[n]["tags"])
                for n in (LIFT, MARKER)),
        "Reassess corridor or intermediate node attributes.")
    gate_point = Point(*PROJECT.transform(*nodes[GATE]["point"]))
    require(all(geometry(nodes, p).intersection(boundary).equals(gate_point) for p in paths),
            "A sequence has a different plan crossing of the fare fence.")
    remaining = {str(n): sum(1 for _ in sequences(graph, LIFT, MARKER, n)) for n in TRIO}
    require(len(paths) == 144 and remaining == {str(n): 0 if n == GATE else len(paths) for n in TRIO},
            "Review alternate connections at the three gates.")

    def length(path):
        return sum(mm(nodes[a]["point"], nodes[b]["point"]) for a, b in pairwise(path))

    ranked = sorted((length(p), p) for p in paths)
    require(len(ranked) >= 2 and ranked[0][1] == route and ranked[0][0] < ranked[1][0],
            "Baseline no longer uniquely shortest in the corridor graph.")
    legs = []
    for a, b in pairwise(unique):
        part = route[route.index(a):route.index(b) + 1]
        wid, = {graph[u][v] for u, v in pairwise(part)}
        legs.append(dict(start=a, end=b, way=wid, length_mm=length(part),
                         from_lift_mm=length(route[:route.index(b) + 1])))
    require([r["way"] for r in legs] == [*sen2["north_exit"]["ways"][:3], 1420649145]
            and all(r["from_lift_mm"] == sen2["north_exit"]["position_mm"][str(r["end"])] for r in legs),
            "Baseline corridor or position differs from the entrance review.")
    wheelchair = sorted(w for w in used if full[w]["tags"].get("wheelchair") == "yes")
    require(not any(r["way"] in wheelchair for r in legs), "Recheck the baseline wheelchair tags.")
    return dict(scope="undirected_highway_corridor_only", ways=len(full), nodes=len(graph), edges=edges,
                assumed_upper_landing=LIFT, simple_sequences=len(paths), mandatory_nodes=unique,
                sequences_after_node_removal=remaining, only_fence_intersection=GATE,
                ways_on_sequences=sorted(used), ways_tagged_wheelchair_yes=wheelchair,
                ways_with_explicit_level=[], shortest_nodes=route, shortest_mm=ranked[0][0],
                next_shortest_mm=ranked[1][0], legs=legs, outbound_permission_verified=False)


def screen_tactile(snapshot, ways, nodes, route):
    """A plan crossing with a tagged platform perimeter does not establish a guidance line."""
    path = geometry(nodes, route)
    points = [Point(*PROJECT.transform(*nodes[n]["point"])) for n in TRIO]
    require(snapshot["tactile_keys"] == list(TACTILE) and snapshot["window_m"] == WINDOW_M
            and not snapshot["tactile_nodes"], "Review the tactile screen or point features.")
    hits, results = snapshot["tactile_ways"], []
    platforms = {w for pair in LIFTS.values() for w in pair[:2]}
    for wid in platforms:
        w = ways[wid]
        edge = geometry(nodes, w["refs"])
        gap = min(edge.distance(target) for target in [path, *points])
        if gap > WINDOW_M:
            continue
        tags = w["tags"]
        require(hits.get(str(wid)) == w and tags.get("level") == "-1"
                and tags.get("railway") == "platform" and tags.get("tactile_paving") == "yes"
                and set(w["refs"]).isdisjoint(route) and set(w["refs"]).isdisjoint(TRIO),
                "Review platform tags and actual connections to the concourse.")
        results.append(dict(way=wid, name=tags["name"], level=tags["level"],
                            crosses_in_plan=edge.crosses(path), gap_to_path_mm=round(1000 * edge.distance(path))))
    require({str(row["way"]) for row in results} == hits.keys(), "Unexplained tactile way near the route.")
    return dict(keys=list(TACTILE), window_m=WINDOW_M, node_hits=0, shared_nodes=[],
                platform_edges=sorted(results, key=lambda r: r["name"]), guidance_line_identified=False)


def proximity(reference, ids, nodes):
    """Rank whole-fence points. Keep the ranking independent of actual graph membership."""
    ranked = sorted((mm(reference, nodes[k]["point"]), k) for k in ids)
    require({k for _, k in ranked[:3]} == set(TRIO), "Recheck the three nearest turnstiles.")
    first, second = ranked[:2]
    # Shortest planar shift of this reference alone to make G1 and G2 equidistant.
    p, a, b = (Point(*PROJECT.transform(*loc)) for loc in (reference, *(nodes[n]["point"] for n in TRIO[:2])))
    shift = abs(p.distance(a)**2 - p.distance(b)**2) / (2 * a.distance(b))
    return dict(nearest_three=[k for _, k in ranked[:3]], first_margin_mm=second[0] - first[0],
                fourth_mm=ranked[3][0], g1_g2_plan_bisector_mm=round(shift * 1000))


def gate_geometry(source, ways, nodes, stops, boundary, route, prior):
    fence = ways[FENCE]["refs"]
    inventory = prior["fare_boundary"]
    ids = inventory["on_fence"]
    require(fence[1:4] == list(TRIO) and len(ids) == len(set(ids)) == 17
            and [k for k in fence if k in ids] == ids and inventory["candidate"] == GATE,
            "Review the gate set or ordering.")
    marker, feed = nodes[MARKER]["point"], feed_point(stops[NORTH])
    osm_rank = proximity(marker, ids, nodes)
    feed_rank = proximity(feed, ids, nodes)
    require(osm_rank["nearest_three"] == list(TRIO) and feed_rank["nearest_three"] == [TRIO[1], GATE, TRIO[2]],
            "Reference rankings changed.")
    detached, = inventory["detached"]
    loose = detached["node"]
    joins = source["highway_memberships"]
    require(loose not in fence and not any(loose in group for group in joins.values())
            and round(boundary.distance(Point(*PROJECT.transform(*nodes[loose]["point"]))) * 1000)
            == detached["fence_gap_mm"], "Recheck the disconnected turnstile.")
    path = geometry(nodes, route)
    gate, exit_point = (Point(*PROJECT.transform(*nodes[n]["point"])) for n in (GATE, MARKER))
    rows = []
    for i, n in enumerate(TRIO):
        coords = nodes[n]["point"]
        point = Point(*PROJECT.transform(*coords))
        highways = sorted(int(k) for k, group in joins.items() if n in group)
        require(nodes[n]["tags"] == {"barrier": "turnstile", "name": "Myki Turnstile",
                                     "entrance": "yes", "level": "0"}
                and highways == ([1420649145] if i == 0 else []),
                "Reassess gate attributes or exact path membership.")
        side = ((exit_point.x - gate.x) * (point.y - gate.y)
                - (exit_point.y - gate.y) * (point.x - gate.x))
        require(n == GATE or side > 0, "Changed outbound orientation.")
        rows.append(dict(label=f"G{i + 1}", node=n, highway_ways=highways,
                         from_previous_mm=mm(nodes[TRIO[i - 1]]["point"], coords) if i else None,
                         to_marker_mm=mm(marker, coords), to_feed_mm=mm(feed, coords),
                         plan_gap_to_corridor_mm=round(1000 * point.distance(path)),
                         facing_exit="on_path" if n == GATE else "left", clear_width_mm=None))

    def azimuth(a, b):
        return DISTANCE.inv(*nodes[a]["point"], *nodes[b]["point"])[0] % 360

    approach, exit_bearing, row = azimuth(JUNCTION, GATE), azimuth(GATE, MARKER), azimuth(GATE, TRIO[-1])
    skew = abs((row - approach) % 180 - 90)
    return dict(fence=FENCE, candidates=rows, common_tags=nodes[GATE]["tags"], marker_rank=osm_rank,
                feed_rank=feed_rank, marker_to_feed_mm=mm(marker, feed),
                row_chord_mm=mm(nodes[GATE]["point"], nodes[TRIO[-1]]["point"]),
                row_bearing_deg=round(row, 3), approach_bearing_deg=round(approach, 3),
                exit_bearing_deg=round(exit_bearing, 3), deviation_from_perpendicular_deg=round(skew, 3),
                detached=detached, detached_to_marker_mm=mm(nodes[loose]["point"], marker),
                wide_lane_node=None, outbound_on_service_date=None, gate_seconds=None)


def feed_control(prior, stops, tables, boundary, nodes, ways):
    """Test the tempting shortcut between stop coordinates without adding a connection."""
    li5 = FSS + "LI5"
    rows = [r for r in tables["pathways"] if {r["from_stop_id"], r["to_stop_id"]} == {NORTH, li5}]
    link = prior["feed"]["li5_to_sen2"]
    require(rows == [dict(pathway_id=link["pathway"], from_stop_id=NORTH, to_stop_id=li5,
                          pathway_mode="1", traversal_time="84", is_bidirectional="1")]
            and link["reverse"] and (link["from_level"], link["to_level"]) == (1, 0),
            "Recheck LI5 walkway fields, direction and levels.")
    chord = LineString([PROJECT.transform(*feed_point(stops[key])) for key in (li5, NORTH)])
    hit = chord.intersection(boundary)
    segment = ways[FENCE]["refs"][:2]
    require(hit.geom_type == "Point" and not hit.is_empty and geometry(nodes, segment).distance(hit) < 1e-6,
            "Review the straight-line control.")
    nearest_mm, nearest = min((round(1000 * hit.distance(Point(*PROJECT.transform(*nodes[n]["point"])))), n)
                              for n in prior["fare_boundary"]["on_fence"])
    require(nearest == GATE and nearest_mm > 0, "Recheck feed chord relative to gates.")
    return dict(walkway=link, chord_crosses_fence_edge=segment, nearest_on_fence_node=nearest,
                plan_gap_to_gate_mm=nearest_mm, chord_used_as_walk=False, lane_inferred=False)
