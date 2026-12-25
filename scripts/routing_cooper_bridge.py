"""Reconcile the two William Cooper Bridge approaches with the scheduled station paths."""
from __future__ import annotations

from homereach.transport.gtfs import require, sha256_file
from routing_footscray_walks import BEFORE_GATE, KEYS, OSM_HASH, allowed, mm
from routing_station_pathways import shortest, station_graph


PREFIX = "vic:rail:FSY_"
# Same two public sidewalk starts and exits as the Footscray experiment.
# Node order follows travel, including the shared descent into the unpaid forecourt.
CORRIDORS = {
    "Hyde Street": (1032787630, ("EN11", "DP9", "DP6", "DP5", "EN7", "EN9")),
    "Railway Place": (1392028868, ("EN4", "CN1", "DP4", "DP5", "EN7", "EN9")),
}
DESCENT = 51335781
GATE_WAYS = {241661382, 241661387, 185737824, 46325052}
TAGS = KEYS | {"incline", "step_count", "ramp", "handrail", "height", "ele", "name"}


def extract(path, features):
    """Collect original way order, walking restrictions and both end stations' gates."""
    wanted = GATE_WAYS | {k for f in features for k in f["properties"]["ways"]}
    return extract_ways(path, wanted)


def extract_ways(path, wanted):
    """Read all referenced nodes and the original order of a fixed set of ways."""
    require(sha256_file(path) == OSM_HASH, "Expected Victoria 1 October 2026.")
    import osmium

    ways = {}
    for w in osmium.FileProcessor(path, osmium.osm.WAY).with_filter(osmium.filter.IdFilter(sorted(wanted))):
        ways[str(w.id)] = dict(refs=[i.ref for i in w.nodes],
                               tags={k: v for k, v in w.tags if k in TAGS})
    require(len(ways) == len(wanted), "Missing OSM ways.")
    ids = {n for w in ways.values() for n in w["refs"]}
    nodes = {}
    for n in osmium.FileProcessor(path, osmium.osm.NODE).with_filter(osmium.filter.IdFilter(sorted(ids))):
        nodes[str(n.id)] = dict(point=[n.lon, n.lat], tags={k: v for k, v in n.tags if k in TAGS - {"name"}})
    require(len(nodes) == len(ids) and sha256_file(path) == OSM_HASH, "Incomplete or changed map data.")
    return dict(sha256=OSM_HASH, ways=ways, nodes=nodes,
                credit="© OpenStreetMap contributors, ODbL 1.0, via Geofabrik Victoria 2026-10-01",
                license="https://www.openstreetmap.org/copyright")


def check_boundaries(source, review):
    """Verify the physical sequence against the PBF, keeping lane operation unknown."""
    ways, nodes = source["ways"], source["nodes"]
    entry, exit_ = review["footscray"], review["flinders_street"]
    require(review["physical_review"] == "partial" and entry["crossing"] == "unpaid_to_paid"
            and exit_["crossing"] == "paid_to_unpaid"
            and all(site["operating_direction_on_service_date"] is None
                    and site["extra_gate_seconds"] is None and site["physical_gate_id_verified"] is False
                    for site in (entry, exit_)), "Review changed gate identity, cost or operating evidence.")
    entrance = ways["241661382"]["refs"]
    branch = ways["241661387"]["refs"]
    platform = next(p for p in entry["platforms"] if p["platform"] == "5")
    require(source["sha256"] == OSM_HASH and entry["matching_entrances"] == [PREFIX + "EN9"]
            and entry["gate_node"] == 6208159034
            and entrance == entry["approach_nodes"][-3:] == [BEFORE_GATE, 6208159034, 2492542323]
            and platform["stop_id"] == "26508" and branch[2:4] == [entrance[-1], platform["main_tag_after_gate"]]
            and nodes[str(branch[3])]["tags"].get("entrance") == "main", "Footscray gate or branch changed.")
    corridor, stairs = ways["185737824"], ways["46325052"]
    selected = exit_["corridors"][0]
    require(corridor["refs"][-3:] == [6738750072, 4714436860, 13293687371]
            and stairs["refs"] == [591431019, corridor["refs"][-1]]
            and stairs["tags"]["incline"] == "up" and stairs["tags"]["step_count"] == "9"
            and selected["gate"] == 6738750072 and selected["matched_walks"] == 6
            and selected["nearby_entrance"] == "vic:rail:FSS_sEN1" and exit_["gtfs_gate_rows"] == 0,
            "Flinders gate, exit stairs or pathway coverage changed.")
    require(all(nodes[str(k)]["tags"].get("barrier") == "turnstile"
                for k in (entrance[1], selected["gate"])), "Missing mapped turnstile.")
    return dict(layout_review="supported", physical_review="partial", historical_operations_verified=False,
                exact_gate_identity_verified=False, gate_operation_assumed=True,
                entry=dict(gate=entrance[1], direction=entry["crossing"], platform_stop=platform["stop_id"],
                           gtfs_gate=platform["entry_id"], open_on_service_date=None),
                exit=dict(gate=selected["gate"], direction=exit_["crossing"], gtfs_gate=None,
                          open_on_service_date=None, extra_gate_s=None, exit_steps=selected["stairs"]),
                bridge_stairs_open_on_service_date=None, measured_stair_times_s=None)


def check_geometry(feature, source):
    """Require an actual contiguous traversal, including the direction of each stair."""
    props, points = feature["properties"], feature["geometry"]["coordinates"]
    ids, links = props["nodes"], props["ways"]
    ascent, _ = CORRIDORS[props["street"]]
    require(props["distance_only"] and len(ids) == len(points) == len(links) + 1
            and len(set(ids)) == len(ids) and ids[-1] == BEFORE_GATE, "Invalid bridge geometry.")
    for n, point in zip(ids, points):
        node = source["nodes"][str(n)]
        require(point == node["point"] and allowed(node["tags"], bridge=True), "Disconnected or restricted node.")
    lengths, steps, signals = [], [], 0
    for i, k in enumerate(links):
        a, b = ids[i:i + 2]
        way = source["ways"][str(k)]
        refs, tags = way["refs"], way["tags"]
        require(abs(refs.index(b) - refs.index(a)) == 1 and allowed(tags, bridge=True)
                and tags["highway"] == props["highways"][str(k)], "Restricted or disconnected way.")
        if tags["highway"] == "cycleway":
            require(tags.get("foot") in {"yes", "designated"}, "Shared way lacks pedestrian permission.")
        if tags["highway"] == "steps":
            is_up = k == ascent
            require(refs == [a, b] and tags.get("incline") == ("up" if is_up else "down")
                    and tags.get("level") == ("0;1" if is_up else "1;0")
                    and tags.get("ramp") == "no", "Unexpected staircase direction or level.")
            steps.append(i)
        t = source["nodes"][str(a)]["tags"]
        signals += t.get("crossing") == "traffic_signals" or t.get("crossing:signals") == "yes"
        lengths.append(mm(points[i], points[i + 1]))
    require([links[i] for i in steps] == [ascent, DESCENT] and sum(lengths) == props["distance_mm"],
            "Expected one ascent and one descent on the reviewed path.")
    up, down = steps
    # The Irving stair has a short unnamed landing between its top and CN1.
    deck = links[up + 1:down]
    expected = [1032787628, 229676858] if ascent == 1032787630 else [1415089841, 1392028876, 229676858]
    require(list(dict.fromkeys(deck)) == expected, "Unexpected bridge alignment.")
    for k in deck:
        t = source["ways"][str(k)]["tags"]
        named = t.get("name") == "William Cooper Bridge" and t.get("foot") == "yes"
        landing = k == 1415089841 and t.get("highway") == "footway"
        require(t.get("bridge") == "yes" and t.get("level") == "1" and (landing or named),
                "Unverified bridge span.")
    return lengths, up, down, signals


def footscray_graph(stops, tables):
    children = {k: v for k, v in stops.items() if v["parent_station"] == "vic:rail:FSY"}
    levels = {row["level_id"]: int(row["level_index"]) for row in tables["levels"]}
    return station_graph(children, levels, [p for p in tables["pathways"] if p["from_stop_id"] in children])


def stair_path(graph, street):
    """Use actual GTFS arc direction and time. Reject alternate platforms and equipment."""
    expected = [PREFIX + k for k in CORRIDORS[street][1]] + ["26508"]
    path = shortest(graph, expected[0], expected[-1], "unpowered", allow_other_platforms=False)
    require(path and path["stop_ids"] == expected and path["level_indices"] == [0, 1, 1, 1, 0, 0, 0]
            and not path["level_changes_without_vertical_mode"] and not path["intermediate_platforms"],
            "Missing or changed directed stair route.")
    arcs = []
    for i, key in enumerate(path["pathway_ids"]):
        a, b = expected[i:i + 2]
        arc, = [item for item in graph.outgoing[a] if item.identifier == key and item.target == b]
        arcs.append(dict(id=key, mode=arc.mode, seconds=arc.seconds, reverse=arc.reverse))
    require([a["mode"] for a in arcs] == ["2", "1", "1", "2", "1", "6"]
            and not arcs[-1]["reverse"] and arcs[3]["reverse"], "Invalid entry or stair sequence.")
    return arcs


def reconcile(feature, source, graph, access):
    lengths, up, down, signals = check_geometry(feature, source)
    props, points = feature["properties"], feature["geometry"]["coordinates"]
    street = props["street"]
    ascent, labels = CORRIDORS[street]
    arcs = stair_path(graph, street)
    require(arcs[-1]["id"] == access["entry"]["gtfs_gate"], "Wrong gate to platform 5.")

    # Compare ground-level approaches only before the climb, bridge positions
    # only on the deck, and EN7/EN9 only after descending. No access via a snap.
    spans = [range(up + 1)] + [range(up + 1, down + 1)] * 3 + [[down + 1], [len(points) - 1]]
    matches = []
    for label, indices in zip(labels, spans, strict=True):
        stop = graph.stops[PREFIX + label]
        pt = (float(stop["stop_lon"]), float(stop["stop_lat"]))
        gap, i = min((mm(points[j], pt), j) for j in indices)
        matches.append(dict(stop=label, index=i, node=props["nodes"][i], gap_mm=gap))
    require(all(a["index"] < b["index"] for a, b in zip(matches, matches[1:]))
            and all(m["gap_mm"] <= (6000 if m["stop"].startswith(("DP", "CN")) else 2000)
                    for m in matches), "Station anchors do not match this bridge traversal.")
    join = matches[0]["index"]
    return dict(street=street, start_node=props["start_node"], ascent=ascent, descent=DESCENT,
                anchors=matches, pathways=arcs, signal_nodes=signals, full_mm=sum(lengths),
                prefix_mm=sum(lengths[:join]), replaced_mm=sum(lengths[join:]),
                stairs_mm=lengths[up] + lengths[down],
                stair_s=sum(a["seconds"] for a in arcs if a["mode"] == "2"),
                walkway_s=sum(a["seconds"] for a in arcs if a["mode"] == "1"),
                gate_path_s=arcs[-1]["seconds"])
