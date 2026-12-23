"""Screen mapped Footscray sidewalks and measure walks to the unpaid side of EN9."""
from __future__ import annotations

from collections import defaultdict
from heapq import heappop, heappush

from pyproj import Geod, Transformer
from shapely import LineString, Point, Polygon, STRtree, polygonize

from homereach.transport.gtfs import require, sha256_file

OSM_HASH = "5e775844a1b4424dc3c549e601c4a014f4d2816fe7f0ea3fda7d1b39fb966cc0"
FOOTSCRAY = 2399653
BEFORE_GATE = 2492542319
TARGETS = (400, 800, 1200)
TOLERANCE_M = 50
DISTANCE = Geod(ellps="WGS84")
PROJECT = Transformer.from_crs(4326, 32755, always_xy=True)
NAMED_ROADS = {"residential", "living_street", "tertiary", "secondary", "primary", "trunk", "unclassified"}
NON_ROADS = {"footway", "pedestrian", "steps", "path", "cycleway"}
EXCLUDE = {"conveying", "opening_hours", "oneway:foot", "foot:conditional", "access:conditional",
           "ford", "indoor", "construction", "foot:forward", "foot:backward", "railway", "entrance"}
KEYS = EXCLUDE | {"access", "foot", "area", "highway", "footway", "crossing", "crossing:signals",
                  "barrier", "level", "oneway", "layer", "bridge", "landuse", "tunnel", "sidewalk"}


def allowed(tags, *, bridge=False):
    """Accept only straightforward bidirectional links on this research corridor."""
    levels = {"0", "1", "0;1", "1;0"} if bridge else {"0"}
    return (not EXCLUDE.intersection(tags) and tags.get("foot", "yes") in {"yes", "designated"}
            and tags.get("access", "yes") in {"yes", "designated"} and tags.get("level", "0") in levels
            and tags.get("barrier") in {None, "kerb"} and tags.get("highway") != "elevator"
            and tags.get("area", "no") == "no" and tags.get("oneway", "no") == "no"
            and tags.get("crossing") != "no")


def mm(a, b):
    return round(DISTANCE.inv(*a, *b)[2] * 1000)


def shortest(graph, end, limit_mm):
    """One distance search on undirected footways. Predecessors point towards EN9."""
    queue = [(0, end)]
    distance, following = {end: 0}, {}
    while queue:
        cost, node = heappop(queue)
        if cost != distance[node]:
            continue
        for other, way, length in sorted(graph[node]):
            total = cost + length
            if total < distance.get(other, limit_mm + 1):
                following[other] = node, way
                distance[other] = total
                heappush(queue, (total, other))
    return distance, following


def route(start, following):
    nodes, links = [start], []
    while nodes[-1] != BEFORE_GATE:
        node, way = following[nodes[-1]]
        nodes.append(node)
        links.append(way)
    return nodes, links


def network(ways, coordinates, tags, *, bridge=False):
    graph, motor, sidewalk, crossing = defaultdict(list), set(), set(), set()
    for way, (ids, attrs) in ways.items():
        kind = attrs.get("highway")
        if not kind:
            continue
        if kind not in NON_ROADS:
            motor.update(ids)
        extra = kind in {"steps", "path", "pedestrian"} or (
            kind == "cycleway" and attrs.get("foot") in {"yes", "designated"})
        if (kind != "footway" and not (bridge and extra)) or not allowed(attrs, bridge=bridge):
            continue
        if attrs.get("footway") == "sidewalk":
            sidewalk.update(ids)
        if attrs.get("footway") == "crossing":
            crossing.update(ids)
        for a, b in zip(ids, ids[1:]):
            if not all(allowed(tags.get(v, {}), bridge=bridge) for v in (a, b)):
                continue
            length = mm(coordinates[a], coordinates[b])
            if length > 0:
                graph[a].append((b, way, length))
                graph[b].append((a, way, length))
    return graph, motor, sidewalk - crossing


def nearest(features):
    ids = sorted(features)
    index = STRtree([features[k] for k in ids])

    def find(point):
        keys = (ids[i] for i in index.query_nearest(point))
        key = min(keys, key=lambda k: (point.distance(features[k]), k))
        return key, round(point.distance(features[key]) * 1000)

    return find


def select(ways, coordinates, tags, outline):
    """Pick existing sidewalk nodes by distance only, before reading any timetable."""
    graph, motor, starts = network(ways, coordinates, tags)
    distance, following = shortest(graph, BEFORE_GATE, (max(TARGETS) + TOLERANCE_M) * 1000)
    xy = {n: PROJECT.transform(*pt) for n, pt in coordinates.items()}
    parts = polygonize([LineString([xy[i] for i in ways[k][0]]) for k in outline])
    require(len(parts.geoms) == 1 and parts.geoms[0].is_valid, "Incomplete Footscray boundary.")
    suburb = parts.geoms[0]
    roads, blocks = {}, {}
    for key, (ids, attrs) in ways.items():
        if attrs.get("highway") in NAMED_ROADS and attrs.get("name"):
            roads[key] = LineString([xy[i] for i in ids])
        if attrs.get("landuse") == "residential" and len(ids) >= 4 and ids[0] == ids[-1]:
            poly = Polygon([xy[i] for i in ids])
            if poly.is_valid:
                blocks[key] = poly
    road_near, block_near = nearest(roads), nearest(blocks)
    selected = []
    for target in TARGETS:
        eligible = []
        for n in starts.intersection(distance):
            gap = abs(distance[n] - target * 1000)
            if gap > TOLERANCE_M * 1000 or tags.get(n, {}).get("highway") not in {None, "bus_stop"}:
                continue
            if "barrier" in tags.get(n, {}):
                continue
            path, links = route(n, following)
            # Reject the entire candidate if the shortest walk shares an unmarked
            # road node. Do not make another path appear better by forcing a detour.
            if any(v in motor and tags.get(v, {}).get("highway") != "crossing" for v in path):
                continue
            if not suburb.covers(LineString([xy[i] for i in path])):
                continue
            point = Point(xy[n])
            road, road_mm = road_near(point)
            block, gap_mm = block_near(point)
            if road_mm <= 12000 and gap_mm <= 25000:
                eligible.append((gap, n, dict(target_m=target, street=ways[road][1]["name"],
                    road_id=road, road_gap_mm=road_mm, residential_id=block, residential_gap_mm=gap_mm,
                    start_node=n, distance_mm=distance[n], direct_mm=mm(coordinates[n], coordinates[BEFORE_GATE]),
                    nodes=path, ways=links)))
        require(eligible, f"No screened sidewalk within {TOLERANCE_M} m of the {target} m target.")
        selected.append(dict(min(eligible)[2], candidates=len(eligible)))

    # A route using the station footbridge is a distance check only. Stairs
    # have vertical costs that our level walking clock does not represent.
    expanded, _, _ = network(ways, coordinates, tags, bridge=True)
    other, prev = shortest(expanded, BEFORE_GATE, (max(TARGETS) + TOLERANCE_M) * 1000)
    diagnostics = []
    for item in selected:
        start = item["start_node"]
        if other[start] < item["distance_mm"]:
            ids, links = route(start, prev)
            require(suburb.covers(LineString([xy[i] for i in ids])) and
                    all(i not in motor or tags.get(i, {}).get("highway") == "crossing" for i in ids),
                    "Unreviewed crossing on alternate route.")
            diagnostics.append(dict(street=item["street"], start_node=start, nodes=ids, ways=links,
                                    distance_mm=other[start], distance_only=True,
                                    stair_ways=sorted({k for k in links if ways[k][1]["highway"] == "steps"})))
    return selected + diagnostics


def source_data(path):
    """Optional full rebuild. The normal replay does not need pyosmium."""
    require(sha256_file(path) == OSM_HASH, "Expected the reviewed Victoria street archive.")
    import osmium

    outline = []
    for rel in osmium.FileProcessor(path, osmium.osm.RELATION).with_filter(osmium.filter.IdFilter([FOOTSCRAY])):
        require(rel.tags["name"] == "Footscray" and rel.tags["place"] == "suburb", "Unexpected suburb.")
        for m in rel.members:
            if m.type == "w":
                require(m.role == "outer", "Unexpected Footscray boundary member.")
                outline.append(m.ref)
    require(len(set(outline)) == 10, "Missing Footscray boundary ways.")
    tags, ways, coordinates = {}, {}, {}
    # The ten suburb boundary ways in this snapshot carry only source:geometry.
    keys = sorted(KEYS | {"boundary", "source:geometry"})
    stream = (osmium.FileProcessor(path, osmium.osm.NODE | osmium.osm.WAY)
              .with_locations("sparse_mem_array").with_filter(osmium.filter.KeyFilter(*keys)))

    def local(node):
        return 144.875 < node.lon < 144.926 and -37.821 < node.lat < -37.782

    for obj in stream:
        if obj.is_node():
            if local(obj):
                flags = {k: v for k, v in obj.tags if k in KEYS}
                if flags:
                    tags[obj.id] = flags
        elif obj.is_way() and len(obj.nodes) >= 2:
            if obj.id not in outline:
                if "highway" not in obj.tags and obj.tags.get("landuse") != "residential":
                    continue
                if not local(obj.nodes[0]):
                    continue
            flags = {k: v for k, v in obj.tags if k in KEYS or k == "name"}
            ids = []
            for point in obj.nodes:
                coordinates[point.ref] = (point.lon, point.lat)
                ids.append(point.ref)
            ways[obj.id] = ids, flags
    require(sha256_file(path) == OSM_HASH and set(outline) <= ways.keys(), "Incomplete street input.")
    return ways, coordinates, tags, outline


def build(path):
    """Retain the selected public routes and any shorter bridge alternatives."""
    raw = source_data(path)
    ways, coordinates, tags, _ = raw
    features = []
    for item in select(*raw):
        path_ids = item["nodes"]
        item["node_tags"] = {str(n): tags[n] for n in path_ids if n in tags}
        item["distance_only"] = item.get("distance_only", False)
        item["highways"] = {str(k): ways[k][1]["highway"] for k in item["ways"]}
        item["footway_types"] = {str(k): ways[k][1].get("footway") for k in item["ways"]}
        features.append(dict(type="Feature", properties=item, geometry=dict(
            type="LineString", coordinates=[list(coordinates[n]) for n in path_ids])))
    return dict(type="FeatureCollection", source_sha256=OSM_HASH, suburb_relation=FOOTSCRAY,
                attribution="© OpenStreetMap contributors, ODbL 1.0, via Geofabrik Victoria 2026-10-01",
                license="https://www.openstreetmap.org/copyright", features=features)


def measures(evidence):
    """Recheck each archived line independently of the complete street search."""
    require(evidence["source_sha256"] == OSM_HASH and evidence["suburb_relation"] == FOOTSCRAY,
            "Unexpected street source.")
    features = [f for f in evidence["features"] if not f["properties"]["distance_only"]]
    alternate = [f for f in evidence["features"] if f["properties"]["distance_only"]]
    require(len(features) == len(TARGETS) and len(alternate) == 2, "Expected three walks and two alternatives.")
    result = []
    for target, feature in zip(TARGETS, features, strict=True):
        p, line = feature["properties"], feature["geometry"]
        points, ids = line["coordinates"], p["nodes"]
        require(line["type"] == "LineString" and len(points) == len(ids) == len(set(ids)) == len(p["ways"]) + 1
                and ids[0] == p["start_node"] and ids[-2:] == [12888161631, BEFORE_GATE]
                and p["footway_types"][str(p["ways"][0])] == "sidewalk"
                and all(p["highways"][str(k)] == "footway" for k in p["ways"]),
                "Invalid sidewalk or station join.")
        length = sum(mm(a, b) for a, b in zip(points, points[1:]))
        require(p["target_m"] == target and length == p["distance_mm"]
                and abs(length - target * 1000) <= TOLERANCE_M * 1000
                and mm(points[0], points[-1]) == p["direct_mm"] <= length
                and 0 <= p["residential_gap_mm"] <= 25000 and 0 <= p["road_gap_mm"] <= 12000,
                "Inconsistent distance or residential context.")
        flags = p["node_tags"]
        require(all(int(k) in ids and allowed(t) for k, t in flags.items()), "Unexpected node restriction.")
        crossings = [t for t in flags.values() if t.get("highway") == "crossing"]
        signals = sum(c.get("crossing") == "traffic_signals" or c.get("crossing:signals") == "yes"
                      for c in crossings)
        result.append(dict(street=p["street"], start_node=ids[0], street_mm=length, direct_mm=p["direct_mm"],
                           crossing_nodes=len(crossings), signal_nodes=signals, shorter_bridge_mm=None))
    for feature in alternate:
        p, points = feature["properties"], feature["geometry"]["coordinates"]
        match = [i for i, row in enumerate(result) if row["start_node"] == p["start_node"]]
        require(len(match) == 1, "Unknown alternate origin.")
        i = match[0]
        row = result[i]
        original = features[i]["geometry"]["coordinates"]
        length = sum(mm(a, b) for a, b in zip(points, points[1:]))
        require(row["shorter_bridge_mm"] is None and p["street"] == row["street"]
                and p["nodes"][0] == row["start_node"] and p["nodes"][-2:] == [655123860, BEFORE_GATE]
                and (points[0], points[-1]) == (original[0], original[-1])
                and 51335781 in p["stair_ways"] and p["highways"]["51335781"] == "steps"
                and length == p["distance_mm"] < row["street_mm"], "Inconsistent stair alternative.")
        row["shorter_bridge_mm"] = length
    return result
