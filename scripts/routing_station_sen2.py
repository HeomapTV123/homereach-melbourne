"""Evidence for one Flinders Street exit. No inferred permission or trip cost."""
from __future__ import annotations

from itertools import pairwise

from shapely.geometry import LineString, Point
from shapely.ops import unary_union

from homereach.transport.gtfs import require, sha256_file
from routing_cooper_bridge import TAGS
from routing_footscray_walks import OSM_HASH, PROJECT, mm
from routing_station_equipment import FSS, graph_for, screen_exits

LIFT, FINISH = 5856680745, 591431019
GATE, MARKER, STREET = 6738695240, 13316343402, 591431015
FENCE, LOWER_FENCE = 717565131, 1079618329
ACCESS_TAGS = TAGS | {
    "wheelchair", "wheelchair:conditional", "wheelchair:description", "kerb", "kerb:height",
    "width", "width:effective", "maxwidth:physical", "direction", "oneway:wheelchair", "ref",
    "tactile_paving", "fence_type", "surface", "smoothness", "door", "locked", "ramp:wheelchair",
}


def walks(evidence, ways):
    """Use the prior ordered node and way lists, including the two distinct sEN3 markers."""
    result = {}
    for item in evidence["swanston_diagnostics"]:
        inside, outside = item["from_lift"], item["to_original_finish"]
        marker = item["marker"]
        require(marker not in result and inside["nodes"][-1] == outside["nodes"][0] == marker
                and not item["used_for_commute"] and not item["gate_operation_verified"]
                and not item["level_continuity_verified"], "Review changed Swanston evidence.")
        result[marker] = dict(label=item["exit"], nodes=inside["nodes"] + outside["nodes"][1:],
                              ways=inside["ways"] + outside["ways"], before_mm=inside["mm"], after_mm=outside["mm"])
    require(set(result) == {MARKER, 13306187130, 13306187131}, "Unexpected candidate set.")
    # The clocks control shares the lift and junction, then takes a different turnstile and steps.
    start = evidence["mapped"]["exits"]["8"]["lift"]["concourse"]
    corridor = ways[185737824]["refs"]
    steps = ways[46325052]
    require(start["nodes"][-1] == corridor[0] and steps["refs"] == [FINISH, corridor[-1]]
            and steps["tags"].get("highway") == "steps" and steps["tags"].get("step_count") == "9"
            and steps["tags"].get("ramp") == "no",
            "Unexpected clocks connection.")
    result[corridor[-1]] = dict(label="sEN1", nodes=start["nodes"] + corridor[1:] + [FINISH],
                                 ways=start["ways"] + [185737824] * (len(corridor) - 1) + [46325052])
    return result


def geometry(nodes, ids):
    return LineString([PROJECT.transform(*nodes[n]["point"]) for n in ids])


def extract(path, traces, nodes):
    """Scan barrier ways geometrically, even if no node ID is shared with a pedestrian way."""
    require(sha256_file(path) == OSM_HASH, "Expected the reviewed Victoria PBF.")
    import osmium

    lines = unary_union([geometry(nodes, r["nodes"]) for r in traces.values()])
    route_ids = {w for r in traces.values() for w in r["ways"]}
    barriers = set()
    stream = (osmium.FileProcessor(path, osmium.osm.NODE | osmium.osm.WAY).with_locations("sparse_mem_array")
              .with_filter(osmium.filter.KeyFilter("barrier")))
    points = [nodes[n]["point"] for row in traces.values() for n in row["nodes"]]
    xs, ys = zip(*points)
    west, east, south, north = min(xs) - .001, max(xs) + .001, min(ys) - .001, max(ys) + .001
    for w in stream:
        if not w.is_way() or len(w.nodes) < 2:
            continue
        coords = [(n.lon, n.lat) for n in w.nodes]
        x, y = zip(*coords)
        if max(x) < west or min(x) > east or max(y) < south or min(y) > north:
            continue
        if lines.intersects(LineString([PROJECT.transform(*pt) for pt in coords])):
            barriers.add(w.id)
    del stream

    def selected(tags):
        return {k: v for k, v in tags if k in ACCESS_TAGS}

    ways, objects = {}, {}
    targets = route_ids | barriers
    for w in osmium.FileProcessor(path, osmium.osm.WAY).with_filter(osmium.filter.IdFilter(sorted(targets))):
        ways[str(w.id)] = dict(refs=[n.ref for n in w.nodes], tags=selected(w.tags))
    ids = {n for w in ways.values() for n in w["refs"]}
    for n in osmium.FileProcessor(path, osmium.osm.NODE).with_filter(osmium.filter.IdFilter(sorted(ids))):
        objects[str(n.id)] = dict(point=[n.lon, n.lat], tags=selected(n.tags))
    require(len(ways) == len(targets) and len(objects) == len(ids) and sha256_file(path) == OSM_HASH,
            "Missing or changed source geometry.")
    return dict(sha256=OSM_HASH, barriers=sorted(barriers), ways=ways, nodes=objects,
                credit="© OpenStreetMap contributors, ODbL 1.0, via Geofabrik Victoria 2026-10-01",
                license="https://www.openstreetmap.org/copyright")


def checked_map(source, old_ways, old_nodes, traces):
    """The focused re-extract must preserve original coordinates, tags and source order."""
    require(source["sha256"] == OSM_HASH, "Different street snapshot.")
    ways = {int(k): v for k, v in source["ways"].items()}
    nodes = {int(k): v for k, v in source["nodes"].items()}
    barriers = set(source["barriers"])
    require(source["barriers"] == sorted(barriers) and barriers == {FENCE, 1420649154, 1420649155, LOWER_FENCE}
            and set(ways) == barriers | {key for r in traces.values() for key in r["ways"]}
            and set(nodes) == {n for w in ways.values() for n in w["refs"]}, "Review changed map coverage.")
    for current, prior, field in ((ways, old_ways, "refs"), (nodes, old_nodes, "point")):
        for key in current.keys() & prior.keys():
            obj, previous = current[key], prior[key]
            require(obj[field] == previous[field] and previous["tags"].items() <= obj["tags"].items(),
                    "Conflicting OSM object or coordinate.")
    return ways, nodes


def position(nodes, ids, point):
    """Project in UTM 55S. Apply the segment fraction to the original WGS84 lengths."""
    projected = geometry(nodes, ids)
    require(projected.is_simple, "Ambiguous walk with a repeated crossing.")
    lengths = [mm(nodes[a]["point"], nodes[b]["point"]) for a, b in pairwise(ids)]
    at = projected.project(point)
    done, travelled = 0.0, 0
    for i, (a, b) in enumerate(pairwise(ids)):
        edge = geometry(nodes, [a, b])
        require(edge.length > 0 and lengths[i] > 0, "Zero-length edge.")
        if at <= done + edge.length or i == len(lengths) - 1:
            fraction = min(1.0, max(0.0, (at - done) / edge.length))
            offset = travelled + round(fraction * lengths[i])
            return dict(edge=[a, b], from_lift_mm=offset, remaining_mm=sum(lengths) - offset,
                        lateral_mm=round(1000 * projected.distance(point)))
        done += edge.length
        travelled += lengths[i]
    raise ValueError("No projected segment.")


def crossings(ways, nodes, ids, barrier_ids):
    """A shared turnstile is stronger evidence than a nearby one. Keep other layers separate."""
    walk = geometry(nodes, ids)
    results = []
    for key in sorted(barrier_ids):
        fence = ways[key]
        refs, tags = fence["refs"], fence["tags"]
        require(tags.get("barrier") == "fence", "Review the barrier type.")
        boundary = geometry(nodes, refs)
        hit = boundary.intersection(walk)
        if hit.is_empty:
            continue
        require(hit.geom_type == "Point" and walk.crosses(boundary), "Ambiguous barrier contact.")
        shared = set(ids).intersection(refs)
        distance = position(nodes, ids, hit)["from_lift_mm"]
        turnstiles = [n for n in refs if nodes[n]["tags"].get("barrier") == "turnstile"]
        nearest = min(((round(1000 * hit.distance(Point(*PROJECT.transform(*nodes[n]["point"])))), n)
                       for n in turnstiles), default=None)
        gate = None
        if key == LOWER_FENCE:
            require(not shared and not turnstiles and tags.get("layer") == "-1"
                    and tags.get("fence_type") == "pole", "Reassess the other-layer fence.")
            kind = "other_layer_no_shared_node"
        else:
            require(tags.get("level") == "0" and nearest, "Missing fare barrier evidence.")
            if shared:
                require(len(shared) == 1 and nearest[0] == 0 and nearest[1] in shared,
                        "Shared node is not a turnstile at the intersection.")
                gate = nearest[1]
                kind = "shared_turnstile"
            else:
                kind = "line_crossing_only"
        results.append(dict(way=key, kind=kind, from_lift_mm=distance, shared_gate=gate,
                            nearest_turnstile=nearest[1] if nearest else None,
                            nearest_turnstile_gap_mm=nearest[0] if nearest else None))
    return sorted(results, key=lambda r: r["from_lift_mm"])


def check_trace(trace, marker, ways, nodes):
    ids, links = trace["nodes"], trace["ways"]
    require(ids[0] == LIFT and ids[-1] == FINISH and len(set(ids)) == len(ids) == len(links) + 1,
            "Incorrect walk endpoints or duplicate node.")
    distances = [0]
    for a, b, key in zip(ids[:-1], ids[1:], links, strict=True):
        refs = ways[key]["refs"]
        require(abs(refs.index(a) - refs.index(b)) == 1, "Noncontiguous walk.")
        distances.append(distances[-1] + mm(nodes[a]["point"], nodes[b]["point"]))
    at_marker = distances[ids.index(marker)]
    if trace["label"] != "sEN1":
        require((trace["before_mm"], trace["after_mm"]) == (at_marker, distances[-1] - at_marker),
                "Distance differs from the original equipment study.")
    return distances


def compare_exits(traces, ways, nodes, barriers, stops):
    choices = {k: (float(v["stop_lon"]), float(v["stop_lat"])) for k, v in stops.items()
               if v["parent_station"] == "vic:rail:FSS" and v["location_type"] == "2"}
    require(len(choices) == 11, "Review station entrance inventory.")
    records = []
    for marker, trace in traces.items():
        ids, label = trace["nodes"], trace["label"]
        offsets = check_trace(trace, marker, ways, nodes)
        hits = crossings(ways, nodes, ids, barriers)
        fare = [r for r in hits if r["kind"] != "other_layer_no_shared_node"]
        require(len(fare) == 1 and len(hits) == 2 and fare[0]["from_lift_mm"] < offsets[ids.index(marker)],
                "Reassess fence order or coverage.")
        match = fare[0]
        require((match["way"], match["shared_gate"]) == {
            MARKER: (FENCE, GATE), 13293687371: (FENCE, 6738750072),
            13306187130: (1420649154, None), 13306187131: (1420649155, None),
        }[marker], "Changed crossing or gate identity.")
        ranking = sorted((mm(nodes[marker]["point"], pt), k) for k, pt in choices.items())
        gap, winner = ranking[0]
        require(gap < ranking[1][0] and winner == FSS + label, "Mapped exit and nearest feed entrance disagree.")
        records.append(dict(entrance=label, marker=marker, nearest_entrance_gap_mm=gap,
                            from_lift_mm=offsets[ids.index(marker)], to_finish_mm=offsets[-1] - offsets[ids.index(marker)],
                            crossings=hits, route_uses_stairs=any(ways[k]["tags"].get("highway") == "steps"
                                                                  for k in trace["ways"])))
    return records


def entrance_detail(trace, ways, nodes, stops):
    """Audit the gate before interpreting GTFS geometry. Offsets never add walking time."""
    ids = trace["nodes"]
    tags = nodes[GATE]["tags"]
    require(ways[1420649145]["refs"] == [1964021911, GATE, MARKER, STREET]
            and ids[ids.index(GATE) - 1:ids.index(GATE) + 3] == ways[1420649145]["refs"]
            and tags.get("barrier") == "turnstile" and tags.get("name") == "Myki Turnstile"
            and tags.get("level") == "0" and tags.get("entrance") == "yes",
            "Recheck the candidate Myki boundary.")
    require(nodes[MARKER]["tags"].get("railway") == "subway_entrance"
            and nodes[MARKER]["tags"].get("wheelchair") == "yes"
            and nodes[LIFT]["tags"].get("highway") == "elevator"
            and nodes[LIFT]["tags"].get("wheelchair") == "yes"
            and nodes[LIFT]["tags"].get("level") == "-1;0", "Lift or entrance annotation changed.")

    keys = list(dict.fromkeys(trace["ways"]))
    require(keys == [1420649139, 1388145058, 1420649145, 1163237368, 46324976]
            and [ways[k]["tags"]["highway"] for k in keys] == ["corridor"] * 3 + ["footway"] * 2
            and all("level" not in ways[k]["tags"] for k in keys),
            "Different corridor or exterior path.")
    for n in ids:
        require(nodes[n]["tags"].get("barrier") == ("turnstile" if n == GATE else None),
                "Unexpected barrier on the north walk.")
    for obj in [nodes[n] for n in ids] + [ways[k] for k in keys]:
        attrs = obj["tags"]
        require(attrs.get("foot", "yes") in {"yes", "designated"} and attrs.get("access", "yes") == "yes"
                and attrs.get("wheelchair", "yes") == "yes" and attrs.get("highway") != "steps"
                and not (attrs.keys() & {"opening_hours", "direction", "oneway", "oneway:foot",
                                          "oneway:wheelchair", "access:conditional", "wheelchair:conditional",
                                          "foot:conditional", "foot:forward", "foot:backward", "locked", "kerb",
                                          "kerb:height", "incline", "width", "width:effective", "maxwidth:physical",
                                          "conveying", "construction", "step_count", "ramp", "ramp:wheelchair",
                                          "layer", "ele", "height", "door", "smoothness"}),
                "Reassess changed access, direction or physical measurements.")
    distances = check_trace(trace, MARKER, ways, nodes)
    positions = {str(n): d for n, d in zip(ids, distances, strict=True)}
    projections = {}
    for key in ("LI5", "sEN2"):
        location = stops[FSS + key]
        pt = (float(location["stop_lon"]), float(location["stop_lat"]))
        projections[key] = position(nodes, ids, Point(*PROJECT.transform(*pt)))
    offset = projections["sEN2"]["from_lift_mm"]
    require(projections["LI5"]["edge"] == ids[:2] and projections["sEN2"]["edge"] == [MARKER, STREET]
            and projections["LI5"]["from_lift_mm"] < positions[str(GATE)] < positions[str(MARKER)]
            < offset < positions[str(STREET)], "Changed alignment across the fare boundary.")
    return dict(nodes=ids, ways=keys, position_mm=positions, projected_locations=projections,
                projected_overlap_mm=offset - positions[str(MARKER)],
                crossing="inferred_paid_to_unpaid", turnstile=GATE, marker=MARKER,
                gate_to_marker_mm=positions[str(MARKER)] - positions[str(GATE)],
                ways_without_explicit_level=[k for k in keys if "level" not in ways[k]["tags"]],
                wheelchair_yes_nodes=[n for n in ids if nodes[n]["tags"].get("wheelchair") == "yes"],
                confirmed_wide_lane=None, gate_open_outbound_on_date=None, gate_extra_seconds=None,
                kerb_height_mm=None, minimum_width_mm=None, slope=None, permitted_for_timing=False)


def feed_review(stops, tables, previous):
    """Review the original directed paths for the two arrival platforms, without a new time model."""
    graph = graph_for(stops, tables, FSS)
    entrance = FSS + "sEN2"
    lift = FSS + "LI5"
    linked = [p for p in tables["pathways"] if p["from_stop_id"] in graph.stops]
    gate_count = sum(p["pathway_mode"] in {"6", "7"} for p in linked)
    incoming = [p for p in linked if entrance in (p["from_stop_id"], p["to_stop_id"])]
    cross = [p for p in incoming if graph.levels[p["from_stop_id"]] != graph.levels[p["to_stop_id"]]]
    same = [p for p in incoming if p not in cross]
    require(len(linked) == 157 and not gate_count and len(incoming) == 12 and len(cross) == 11
            and (same[0]["from_stop_id"], same[0]["to_stop_id"]) == ("26170", entrance)
            and all(p["pathway_mode"] == "1" and p["is_bidirectional"] == "1" for p in incoming),
            "Changed gate or level inventory at Flinders Street.")
    arrivals = {}
    for number, stop in (("8", "12205"), ("9", "12204")):
        details = screen_exits(graph, stop)["sEN2"]
        route = details["diagnostic_only"]
        require(details == previous["routes"]["lift_exit_screen"][number]["sEN2"]
                and route["stops"] == [stop, lift, entrance] and route["levels"] == [0, 1, 0]
                and [(a["mode"], a["reverse"], a["seconds"]) for a in route["arcs"]]
                == [("5", False, 120), ("1", True, 84)] and details["strict_path"] is None,
                "Review changed lift, direction or level evidence.")
        arrivals[number] = dict(platform=stop, steps=route["stops"], levels=route["levels"],
                                lift_pathway=route["arcs"][0]["id"], walkway=route["arcs"][1]["id"],
                                lift_seconds=route["arcs"][0]["seconds"], walkway_seconds=route["arcs"][1]["seconds"],
                                reverse_walkway=True, strict_path=None)
    annotations = {k: v["wheelchair_boarding"] for k, v in graph.stops.items() if v["location_type"] == "2"}
    require(len(annotations) == 11 and set(annotations.values()) == {"1"},
            "Reassess entrance wheelchair labels.")
    return dict(arrivals=arrivals, station_rows=len(linked), explicit_gate_rows=gate_count,
                sen2_links=len(incoming), sen2_level_changing_walkways=len(cross), same_level_peer=same[0]["from_stop_id"],
                wheelchair_boarding_by_entrance=annotations, gate_time_in_walkway=None,
                lift_to_entrance_cost_used=False, level_continuity_verified=False)
