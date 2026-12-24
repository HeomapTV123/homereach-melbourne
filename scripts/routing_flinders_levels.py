"""Reconcile the Swanston concourse evidence without editing levels or inferring access."""
from __future__ import annotations

from collections import Counter

from shapely.geometry import Point, Polygon

from homereach.transport.gtfs import require, sha256_file
from routing_footscray_walks import OSM_HASH, PROJECT, mm
from routing_station_equipment import FSS, graph_for
from routing_station_sen2 import FENCE, GATE, LIFT, MARKER, geometry

# Two named platform outlines, their common crosswalk, lower spur, shaft and upper spur.
LIFTS = {
    "LI2": (292446009, 1476663840, 1166108775, 1166108774, 1166108788, 1420649142),
    "LI3": (1476663839, 292492436, 1166108777, 1166108776, 1166108789, 1420649141),
    "LI4": (1476663838, 113689450, 1166108779, 1166108778, 1166108790, 1420649140),
    "LI5": (113689449, 1476663841, 1166108780, 1166108781, 1166108791, 1420649139),
}
EXTRA = {way for group in LIFTS.values() for way in group}
NORTH, SOUTH, CLOCKS, OUTER = (FSS + name for name in ("sEN2", "sEN3", "sEN1", "CN1"))
BUS = "26170"
RADIUS_M = 1  # Retrieval window around the entire fence. Never a connection tolerance.


def extract(path, streets):
    """Retain platform identity tags and survey barrier nodes independently of shared way IDs."""
    require(sha256_file(path) == OSM_HASH, "Expected the pinned Victoria street file.")
    import osmium

    ways, nodes = streets
    boundary = geometry(nodes, ways[FENCE]["refs"])
    connectors, points, gates, joins = {}, {}, {}, {}
    for w in osmium.FileProcessor(path, osmium.osm.WAY).with_filter(osmium.filter.IdFilter(sorted(EXTRA))):
        connectors[str(w.id)] = dict(refs=[n.ref for n in w.nodes], tags=dict(w.tags))
    refs = {n for w in connectors.values() for n in w["refs"]}
    for n in osmium.FileProcessor(path, osmium.osm.NODE).with_filter(osmium.filter.IdFilter(sorted(refs))):
        points[str(n.id)] = dict(point=[n.lon, n.lat], tags=dict(n.tags))
    # A generous geographic prefilter bounds the projection work at Melbourne latitudes.
    xs, ys = zip(*(nodes[n]["point"] for n in ways[FENCE]["refs"]))
    west, east, south, north = min(xs) - .001, max(xs) + .001, min(ys) - .001, max(ys) + .001
    for n in osmium.FileProcessor(path, osmium.osm.NODE).with_filter(osmium.filter.KeyFilter("barrier")):
        if west <= n.lon <= east and south <= n.lat <= north:
            if boundary.distance(Point(*PROJECT.transform(n.lon, n.lat))) <= RADIUS_M:
                gates[str(n.id)] = dict(point=[n.lon, n.lat], tags=dict(n.tags))
    # Check actual membership on every highway way, even for unconnected points in the window.
    ids = set(map(int, gates))
    for w in osmium.FileProcessor(path, osmium.osm.WAY).with_filter(osmium.filter.KeyFilter("highway")):
        hits = [n.ref for n in w.nodes if n.ref in ids]
        if hits:
            joins[str(w.id)] = hits
    require(len(connectors) == len(EXTRA) and len(points) == len(refs) and sha256_file(path) == OSM_HASH,
            "Incomplete or changed lift evidence.")
    return dict(sha256=OSM_HASH, ways=connectors, nodes=points, barrier_nodes=gates,
                radius_m=RADIUS_M, highway_memberships=joins,
                credit="© OpenStreetMap contributors, ODbL 1.0, via Geofabrik Victoria 2026-10-01",
                license="https://www.openstreetmap.org/copyright")


def links(graph, key):
    """Keep parallel arcs visible. This reviewed concourse has one outgoing arc per peer."""
    arcs = graph.outgoing[key]
    result = {a.target: a for a in arcs}
    require(len(arcs) == len(result), "Reassess parallel links on this part of the concourse.")
    return result


def sensitivity(graph, key, new_level):
    """Describe the local effect of changing one label. Never edit the graph or use it for routing."""
    entries = []
    for arc in graph.outgoing[key]:
        peer = graph.levels[arc.target]
        before, after = graph.levels[key] != peer, new_level != peer
        if before != after:
            entries.append(dict(peer=arc.target, mode=arc.mode, crosses_before=before, crosses_after=after))
    return dict(stop=key, original=graph.levels[key], hypothetical=new_level, affected=entries)


def level_review(graph, tables):
    rows = [p for p in tables["pathways"]
            if p["from_stop_id"] in graph.stops or p["to_stop_id"] in graph.stops]
    levels = graph.levels
    require(len(graph.stops) == 58 and len(rows) == 157
            and all(r["from_stop_id"] in levels and r["to_stop_id"] in levels for r in rows),
            "Station inventory or external connections changed.")
    inventory = Counter(levels.values())
    entrances = [k for k, s in graph.stops.items() if s["location_type"] == "2"]
    walks = [p for p in rows if p["pathway_mode"] == "1"]
    cross = [p for p in walks if levels[p["from_stop_id"]] != levels[p["to_stop_id"]]]
    require(inventory == {-1: 18, 0: 27, 1: 13} and len(entrances) == 11
            and all(levels[k] == 0 for k in entrances) and len(walks) == 91 and len(cross) == 37,
            "Review station levels and walkways.")
    peers = [FSS + name for name in ("DP1", "DP2", "DP3", "DP4", "DP5", "DP6", "DP7", *LIFTS)]
    north, south, outer = (links(graph, k) for k in (NORTH, SOUTH, OUTER))
    require(set(north) == set(peers) | {BUS} and set(south) == set(peers)
            and set(outer) == set(peers) | {CLOCKS} and levels[OUTER] == 1
            and all(levels[k] == 1 for k in peers) and levels[BUS] == 0
            and graph.stops[BUS]["platform_code"] == "Replacement bus",
            "Changed Swanston or Outer Concourse neighbours.")
    # A consistency check, never a passenger path via the replacement bus stop.
    stairs = outer[CLOCKS]
    require((stairs.mode, stairs.seconds, stairs.reverse) == ("2", 12, True)
            and set(links(graph, CLOCKS)) == {OUTER, BUS}
            and all((arc.mode, arc.reverse) == ("1", True) for arc in (north[BUS], links(graph, CLOCKS)[BUS])),
            "Recheck the clocks stairs and street-side references.")
    comparison = {}
    for peer in peers:
        label = peer.removeprefix(FSS)
        arcs = [north[peer], south[peer], outer[peer]]
        reverse = [a for a in graph.outgoing[peer] if a.target in {NORTH, SOUTH, OUTER}]
        require(all(a.mode == "1" and not a.reverse for a in arcs)
                and len(reverse) == 3 and all(a.reverse for a in reverse)
                and {a.identifier for a in reverse} == {a.identifier for a in arcs},
                "Missing bidirectional comparison walkway.")
        comparison[label] = dict(sEN2_s=north[peer].seconds, sEN3_s=south[peer].seconds,
                                 CN1_s=outer[peer].seconds, clocks_stairs_s=stairs.seconds,
                                 equal_to_clocks=north[peer].seconds == outer[peer].seconds + stairs.seconds)
    li5 = FSS + "LI5"
    outbound = links(graph, li5)[NORTH]
    matches = [k for k, v in comparison.items() if v["equal_to_clocks"]]
    require(matches == ["DP2", *LIFTS], "Reassess the timing comparison.")
    return dict(stops=len(levels), stops_by_level={str(int(k)): inventory[k] for k in sorted(inventory)},
                street_entrances_at_zero=len(entrances), station_rows=len(rows), walkway_rows=len(walks),
                changing_walkways=len(cross), swanston_changing_walkways=2 * len(peers),
                peers=comparison, equal_seconds=matches, controls_used_for_routing=False,
                li5_to_sen2=dict(pathway=outbound.identifier, reverse=outbound.reverse,
                                 from_level=int(levels[li5]), to_level=int(levels[NORTH]), mode=outbound.mode,
                                 seconds=outbound.seconds, grade=None, same_level=levels[li5] == levels[NORTH]),
                diagnostic_relabels=[sensitivity(graph, li5, 0), sensitivity(graph, NORTH, 1)])


def reconcile(source, streets):
    ways, nodes = streets
    require(source["sha256"] == OSM_HASH and set(map(int, source["ways"])) == EXTRA
            and set(map(int, source["nodes"])) == {n for w in source["ways"].values() for n in w["refs"]},
            "Changed lift extract.")
    for values, prior, field in ((source["ways"], ways, "refs"), (source["nodes"], nodes, "point"),
                                 (source["barrier_nodes"], nodes, "point")):
        for key, obj in values.items():
            if int(key) in prior:
                before = prior[int(key)]
                require(obj[field] == before[field] and before["tags"].items() <= obj["tags"].items(),
                        "Map geometry or tags conflict with sEN2 evidence.")
    return (ways | {int(k): v for k, v in source["ways"].items()},
            nodes | {int(k): v for k, v in source["nodes"].items()})


def polygon(nodes, way):
    ids = way["refs"]
    require(len(ids) >= 4 and ids[0] == ids[-1], "Open outline.")
    shape = Polygon(geometry(nodes, ids))
    require(shape.is_valid and shape.area > 0, "Invalid outline.")
    return shape


def feed_point(stop):
    return float(stop["stop_lon"]), float(stop["stop_lat"])


def lift_review(graph, ways, nodes):
    """Use spatial containment, names and shared nodes. A conflicting external ID stays visible."""
    platforms = {i: polygon(nodes, ways[i]) for group in LIFTS.values() for i in group[:2]}
    spine = ways[1388145058]["refs"]
    clocks = ways[185737824]["refs"]
    junction = ways[1420649145]["refs"][0]
    require(spine[-1] == clocks[0] == junction, "Corridors no longer meet at the same junction.")
    lift_nodes = {k: ways[v[3]]["refs"][0] for k, v in LIFTS.items()}
    require(len(set(lift_nodes.values())) == 4 and lift_nodes["LI5"] == LIFT, "Changed lift identities.")
    result = {}
    for label, (left, right, link, lower, shaft, upper) in LIFTS.items():
        elevator = lift_nodes[label]
        stop = FSS + label
        landing = feed_point(graph.stops[stop])
        ranking = sorted((mm(landing, nodes[n]["point"]), n) for n in lift_nodes.values())
        require(ranking[0][1] == elevator and ranking[0][0] < ranking[1][0], "Lift location mismatch.")
        point = Point(*PROJECT.transform(*nodes[elevator]["point"]))
        car, outline = nodes[elevator]["tags"], ways[shaft]["tags"]
        require(car.get("highway") == "elevator" and outline.get("building:part") == "elevator"
                and all(set(z.get("level", "").split(";")) == {"-1", "0"} and z.get("wheelchair") == "yes"
                        for z in (car, outline)) and polygon(nodes, ways[shaft]).contains(point),
                "Review lift levels, footprint or wheelchair tags.")
        foot = ways[link]["refs"]
        require(len(foot) == 3 and ways[lower]["refs"] == [elevator, foot[1]]
                and all(ways[k]["tags"].get("level") == "-1" and ways[k]["tags"].get("highway") == "footway"
                        and ways[k]["tags"].get("wheelchair") == "yes" for k in (link, lower)),
                "Missing lower lift connection.")
        branch = ways[upper]
        join = branch["refs"][-1]
        require(branch["refs"][0] == elevator and join in (clocks[:clocks.index(6738750072)] if label == "LI2" else spine)
                and branch["tags"].get("highway") == "corridor" and "level" not in branch["tags"],
                "Recheck unlabelled upper connection.")
        entries = {}
        for key, endpoint in zip((left, right), (foot[0], foot[-1]), strict=True):
            boundary = ways[key]
            tags = boundary["tags"]
            require(tags["railway"] == "platform" and tags["level"] == "-1" and endpoint in boundary["refs"],
                    "Disconnected platform outline.")
            number = tags["name"].removeprefix("Platform ")
            require(number.isdigit() and number not in entries, "Missing or repeated platform number.")
            matches = [k for k, st in graph.stops.items() if st["platform_code"] == number]
            require(len(matches) == 1, "Ambiguous feed platform.")
            platform = matches[0]
            p = Point(*PROJECT.transform(*feed_point(graph.stops[platform])))
            require([i for i, shape in platforms.items() if shape.contains(p)] == [key],
                    "Feed point and named outline disagree.")
            rides = [arc for arc in graph.outgoing[platform] if arc.target == stop]
            require(len(rides) == 1 and (rides[0].mode, rides[0].reverse, rides[0].seconds) == ("5", False, 120)
                    and graph.levels[platform] == 0 and graph.levels[stop] == 1, "Recheck platform lift direction.")
            ref, local = tags.get("gtfs:stop_id"), tags.get("local_ref")
            state = "absent" if ref is None and local is None else "match" if (ref, local) == (platform, number) else "conflict"
            entries[number] = dict(stop=platform, outline=key, lower_join=endpoint, tagged_stop=ref,
                                   local_ref=local, reference_check=state)
        result[label] = dict(elevator=elevator, shaft=shaft, platforms=entries,
                             nearest_of_four_mm=ranking[0][0], upper_join=join, upper_way_level=None,
                             osm_lift_levels=[-1, 0], feed_lift_levels=[0, 1])
    require([n for r in result.values() for n, v in r["platforms"].items() if v["reference_check"] == "conflict"]
            == ["3", "8"], "Reassess platform identifiers.")
    return result


def gate_review(source, ways, nodes):
    """Only a shared ID establishes a mapped connection. No spacing is treated as clear width."""
    fence = ways[FENCE]
    boundary = geometry(nodes, fence["refs"])
    candidates = {int(k): v for k, v in source["barrier_nodes"].items()}
    on_fence = [n for n in fence["refs"] if nodes[n]["tags"].get("barrier") == "turnstile"]
    require(source["radius_m"] == RADIUS_M and len(on_fence) == 17 and len(set(on_fence)) == 17
            and set(candidates) == set(on_fence) | {6738750071}, "Changed barrier inventory.")
    joins = {int(k): v for k, v in source["highway_memberships"].items()}
    require(joins == {185737824: [6738750072], 1420649145: [GATE]}
            and all(ways[k]["tags"]["highway"] == "corridor"
                    and [n for n in ways[k]["refs"] if n in candidates] == hits for k, hits in joins.items())
            and ways[1420649145]["refs"][1:3] == [GATE, MARKER], "Recheck gate and corridor membership.")
    observed = {"name": "Myki Turnstile", "entrance": "yes", "barrier": "turnstile", "level": "0"}
    stray = []
    for key, obj in candidates.items():
        point = Point(*PROJECT.transform(*obj["point"]))
        gap = boundary.distance(point)
        if key in on_fence:
            require(obj == nodes[key] and gap == 0 and obj["tags"] == observed,
                    "Reassess lane-specific attributes or location.")
        else:
            require(0 < gap <= RADIUS_M and obj["tags"] == dict(observed, fixme="join node with fence at the correct position"),
                    "Review the detached turnstile.")
            stray.append(dict(node=key, fence_gap_mm=round(gap * 1000), position_flagged=True))
    return dict(fence=FENCE, radius_m=RADIUS_M, on_fence=on_fence, detached=stray,
                corridor_gates={str(k): v[0] for k, v in joins.items()}, candidate=GATE,
                gate_attributes=observed, mapped_clear_width_mm=None, wheelchair_lane_node=None,
                exit_direction_on_date=None, operation_on_date=None, gate_seconds=None)
