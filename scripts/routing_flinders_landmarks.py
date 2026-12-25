"""Cross-check manually reviewed Flinders Street plans and photos against two lift systems."""
from __future__ import annotations

from datetime import date
from itertools import combinations

from homereach.transport.gtfs import require, sha256_file
from routing_flinders_levels import FSS, LIFTS, feed_point, graph_for
from routing_flinders_turnstiles import TRIO, index
from routing_footscray_walks import DISTANCE, OSM_HASH, PROJECT, mm
from routing_station_sen2 import LIFT, MARKER

SUBWAY_LIFT, SUBWAY_JOIN = 638049332, 638049333
SUBWAY_WAYS = {1159871378, 1416655784, 1416655785, 1416655787}
POLICE, ROZZIS, BAKERY = 613987395, 5856680722, 2163364028
LANDMARKS = {POLICE: "Flinders Street Station Police Booth", ROZZIS: "Rozzis", BAKERY: "Flinders Street Bakehouse"}
PLATFORMS = {"8": "12205", "9": "12204"}
CLOCKS = 13293687371
SOUTH = (13306187131, 13306187130)
ENTRANCES = {CLOCKS: "sEN1", MARKER: "sEN2", SOUTH[0]: "sEN3", SOUTH[1]: "sEN3"}


def extract(path):
    """Only add the Degraves connections and three landmarks missing from the prior studies."""
    require(sha256_file(path) == OSM_HASH, "Expected the pinned Victoria street file.")
    import osmium

    ways, nodes = {}, {}
    for w in osmium.FileProcessor(path, osmium.osm.WAY).with_filter(osmium.filter.IdFilter(sorted(SUBWAY_WAYS))):
        ways[str(w.id)] = dict(tags=dict(w.tags), refs=[n.ref for n in w.nodes])
    refs = {n for way in ways.values() for n in way["refs"]} | set(LANDMARKS)
    for n in osmium.FileProcessor(path, osmium.osm.NODE).with_filter(osmium.filter.IdFilter(sorted(refs))):
        tags = {k: v for k, v in n.tags if k in {"highway", "name", "level", "layer", "shop", "amenity"}}
        nodes[str(n.id)] = dict(point=[n.lon, n.lat], tags=tags)
    require(set(map(int, ways)) == SUBWAY_WAYS and set(map(int, nodes)) == refs
            and sha256_file(path) == OSM_HASH, "Incomplete or changed landmark evidence.")
    return dict(sha256=OSM_HASH, ways=ways, nodes=nodes,
                credit="© OpenStreetMap contributors, ODbL 1.0, via Geofabrik Victoria 2026-10-01",
                license="https://www.openstreetmap.org/copyright")


def merged_map(extra, args):
    _, snapshot, (_, source, streets, _, _) = args
    _, ways, nodes = index(snapshot, source, streets)
    new = {int(k): v for k, v in extra["ways"].items()}
    points = {int(k): v for k, v in extra["nodes"].items()}
    require(extra["sha256"] == OSM_HASH and new.keys() == SUBWAY_WAYS
            and points.keys() == {n for way in new.values() for n in way["refs"]} | set(LANDMARKS),
            "Check the additional map records.")
    for w in new.keys() & ways.keys():
        require(new[w]["refs"] == ways[w]["refs"] and ways[w]["tags"].items() <= new[w]["tags"].items(),
                "Conflicting Degraves way.")
    for n in points.keys() & nodes.keys():
        require(points[n]["point"] == nodes[n]["point"]
                and all(nodes[n]["tags"].get(k, v) == v for k, v in points[n]["tags"].items()),
                "Conflicting Degraves node.")
    return ways | new, points | nodes


def side(nodes, a, b, n):
    """Signed side facing from a to b in WGS84 / UTM zone 55S."""
    (x, y), (u, v), (s, t) = (PROJECT.transform(*nodes[k]["point"]) for k in (a, b, n))
    cross = (u - x) * (t - y) - (v - y) * (s - x)
    require(cross != 0, "Reassess collinear landmarks.")
    return "left" if cross > 0 else "right"


def lifts(prior, levels, ways, nodes, stops, tables):
    """Both lift systems serve both platforms. Require distinct junctions on opposite floors."""
    graph = graph_for(stops, tables, FSS)
    by_name = levels["lifts"]["LI5"]
    upper = by_name["upper_join"]
    eight, nine, platform_link, lower_spur, _, upper_spur = LIFTS["LI5"]
    link = ways[platform_link]["refs"]
    subway = ways[1159871378]["refs"]
    require(len(link) == len(subway) == 3 and subway[1] == SUBWAY_LIFT
            and by_name["elevator"] == LIFT and ways[lower_spur]["refs"] == [LIFT, link[1]]
            and ways[upper_spur]["refs"] == [LIFT, upper]
            and prior["corridors"]["shortest_nodes"][:2] == [LIFT, upper]
            and ways[1416655784]["refs"] == [SUBWAY_LIFT, SUBWAY_JOIN]
            and all(ways[k]["tags"].get("level") == "-1" for k in (platform_link, lower_spur, 1159871378)),
            "Unexpected landing or platform links.")
    for wid in SUBWAY_WAYS - {1159871378}:
        tags = ways[wid]["tags"]
        require(SUBWAY_JOIN in ways[wid]["refs"] and tags.get("highway") == "footway"
                and tags.get("level") == "-2" and (wid == 1416655784 or tags.get("name") == "Degraves Street Subway"),
                "The subway connection changed.")
    orientation = {}
    for number, outline, i in (("8", eight, 0), ("9", nine, -1)):
        platform = ways[outline]
        require(platform["tags"]["name"] == "Platform " + number
                and {link[i], subway[i]} <= set(platform["refs"])
                and by_name["platforms"][number]["stop"] == PLATFORMS[number],
                "Recheck named platform joins at both lifts.")
        orientation[number] = side(nodes, LIFT, link[1], link[i])
    require(orientation == {"9": "left", "8": "right"}, "Platform side differs from the operator guide.")
    rows = [r for r in tables["pathways"] if r["pathway_mode"] == "5"
            and {r["from_stop_id"], r["to_stop_id"]}.intersection(PLATFORMS.values())]
    require(len(rows) == 4 and all(graph.levels[k] == 0 for k in PLATFORMS.values()),
            "Changed elevator links from platforms 8 and 9.")

    def point(n):
        return nodes[n]["point"]

    def system(key, lift, join, to_level, tag):
        stop_id = FSS + key
        group = [r for r in rows if r["to_stop_id"] == stop_id]
        require(len(group) == 2 and {r["from_stop_id"] for r in group} == set(PLATFORMS.values())
                and all(r["is_bidirectional"] == "1" and r["traversal_time"] == "120" for r in group)
                and graph.levels[stop_id] == to_level and nodes[lift]["tags"].get("highway") == "elevator"
                and nodes[lift]["tags"].get("level") == tag,
                "Recheck the two lift systems and their levels.")
        stop = feed_point(stops[stop_id])
        return dict(feed=stop_id, node=lift, join=join, feed_levels=[0, to_level],
                    map_levels=[-1, to_level - 1], seconds=[int(r["traversal_time"]) for r in group],
                    to_feed_mm=mm(stop, point(lift)), join_to_feed_mm=mm(stop, point(join)))

    li5 = system("LI5", LIFT, upper, 1, "-1;0")
    degraves = system("dDP8", SUBWAY_LIFT, SUBWAY_JOIN, -1, "-2;-1")
    li4 = levels["lifts"]["LI4"]
    path = prior["corridors"]["shortest_nodes"]
    require(li4["upper_join"] in path and li4["elevator"] not in path and SUBWAY_LIFT not in path
            and SUBWAY_JOIN not in path, "Review the neighbouring lift and route.")
    return dict(li5=li5, degraves=degraves, platforms=PLATFORMS,
                node_separation_mm=mm(point(LIFT), point(SUBWAY_LIFT)),
                feed_point_separation_mm=mm(feed_point(stops[li5["feed"]]), feed_point(stops[degraves["feed"]])),
                side_leaving_lift_at_platform=orientation,
                platform_spur_bearing_deg=round(DISTANCE.inv(*point(LIFT), *point(link[1]))[0] % 360, 3),
                upper_spur_bearing_deg=round(DISTANCE.inv(*point(LIFT), *point(upper))[0] % 360, 3),
                adjacent_li4_mm=mm(point(LIFT), point(li4["elevator"])), upper_door_bearing_deg=None)


def entrances(sen2, stops, nodes):
    """Compare street names, numbers and physical landmarks without equating identifiers."""
    comparisons = {r["marker"]: r for r in sen2["comparisons"]}
    require(comparisons.keys() == ENTRANCES.keys() and all(nodes[n]["tags"].get("name") == label
            and nodes[n]["tags"].get("level") == "0" for n, label in LANDMARKS.items()),
            "Reassess the exit landmarks or marker set.")
    result = []
    for marker, label in ENTRANCES.items():
        prev = comparisons[marker]
        loc = nodes[marker]["point"]
        d = {k: mm(loc, feed_point(stops[FSS + k])) for k in sorted(set(ENTRANCES.values()))}
        ref = nodes[marker]["tags"].get("ref")
        require(min(d, key=d.get) == label == prev["entrance"] and d[label] == prev["nearest_entrance_gap_mm"]
                and ref == ("2" if marker in SOUTH else "1"), "Recheck the entrance crosswalk.")
        result.append(dict(marker=marker, osm_ref=ref, feed=label, feed_gap_mm=d[label],
                           police_mm=mm(loc, nodes[POLICE]["point"]), rozzis_mm=mm(loc, nodes[ROZZIS]["point"]),
                           stairs=prev["route_uses_stairs"], shared_gate=prev["crossings"][0]["shared_gate"]))
    require(min(result, key=lambda x: x["police_mm"])["marker"] == MARKER
            and min(result, key=lambda x: x["rozzis_mm"])["marker"] == SOUTH[0]
            and all(row["stairs"] == (row["marker"] == CLOCKS) for row in result)
            and all(row["shared_gate"] is None for row in result if row["marker"] in SOUTH)
            and comparisons[MARKER]["crossings"][0]["shared_gate"] == TRIO[0],
            "Recheck landmark associations and the two southern controls.")
    return result


def gate_order(nodes):
    """Increasing distance from the booth. Hold the two independent map anchors fixed."""
    require(side(nodes, TRIO[0], MARKER, POLICE) == "left"
            and side(nodes, TRIO[0], MARKER, BAKERY) == "right", "Changed outward frame.")
    row = [dict(node=n, police_mm=mm(nodes[n]["point"], nodes[POLICE]["point"]),
                bakery_mm=mm(nodes[n]["point"], nodes[BAKERY]["point"])) for n in TRIO]
    order = sorted(row, key=lambda r: r["police_mm"])
    require([r["node"] for r in order] == list(reversed(TRIO))
            and order == sorted(row, key=lambda r: -r["bakery_mm"]), "Gate order no longer agrees.")
    return order


def order_sensitivity(order, reader_count):
    """Conditional illustration only. No assumption that photos and map points correspond."""
    require(reader_count == 5 and len(order) == 3, "Re-evaluate the historical bank comparison.")
    positions = list(range(1, reader_count))
    matches = list(combinations(positions, len(order)))
    return dict(from_booth=[r["node"] for r in order], historical_spaces=len(positions),
                possible_assignments=[list(m) for m in matches],
                far_end_unmatched=sum(positions[-1] not in m for m in matches),
                one_to_one_assumed_for_routing=False, confirmed_assignment=None)


def source_review(sources, service_date):
    """Manual annotations are pinned inputs. This check never downloads or interprets photographs."""
    rows = sources["records"]
    records = {r["id"]: r for r in rows}
    expected = {"plan": "layout", "guide": "guidance", "degraves": "subway", "H110_7087": "adjacent_lift",
                "H113_8643": "adjacent_lift", "H113_8860": "clocks", "H110_7078": "main_bank",
                "E120_7797": "corner_bank", "H111_8270": "exit_sign", "H111_8219": "retail_bank",
                "wheeleasy": "south_view"}
    require(sources["schema_version"] == 1 and len(records) == len(rows)
            and {k: v["role"] for k, v in records.items()} == expected
            and len({r["url"] for r in rows}) == len(rows)
            and all(r["url"].startswith("https://") and r["observation"].strip() for r in rows),
            "Reassess the manual source inventory.")
    dated = []
    for key, r in records.items():
        if key in {"plan", "guide", "degraves", "wheeleasy"}:
            require(r["captured"] is None, "Publication or page update cannot supply a capture date.")
            continue
        require(r["kind"] == "dated_photo" and r["url"].endswith("/" + key + ".jpg.html")
                and date.fromisoformat(r["captured"]) < date.fromisoformat(service_date),
                "Check photograph identity and historical scope.")
        dated.append(r["captured"])
    bank = sources["historical_bank"]
    require(bank["source"] == "E120_7797" and records[bank["source"]]["captured"] == "2013-02-22"
            and bank["measured_clear_width_mm"] is None and bank["assigned_node"] is None
            and sources["direct_observation"] == dict(li5_upper_doors=None, continuous_guidance=None,
                                                      wide_lane_node=None, service_date_operation=None),
            "New physical evidence requires review.")
    return dict(method="manual_annotations", checked_sources=len(rows), dated_photos=len(dated),
                first_capture=min(dated), latest_capture=max(dated), capture_on_service_date=False,
                bank_photo=bank["source"], direct_observation=sources["direct_observation"],
                operator_guidance_documented=True, photo_analysis_automated=False)
