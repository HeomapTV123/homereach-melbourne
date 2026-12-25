"""Audit the walk from the Swanston Myki gate to the foot of the clocks steps."""
from __future__ import annotations

from itertools import pairwise
import json

import numpy as np
from shapely import transform
from shapely.geometry import Point, Polygon, shape
from shapely.ops import unary_union

from homereach.transport.gtfs import require, sha256_file
from routing_footscray_walks import OSM_HASH, PROJECT, mm
from routing_station_sen2 import FINISH, GATE, LOWER_FENCE, MARKER, STREET, geometry, position

CORRIDOR, FIRST, LAST = 1420649145, 1163237368, 46324976
STEPS, SIDEWALK, KERB = 46325052, 1173260390, 10901587555
BUILDING, PLAZA = 1418831738, 712606593
OUTLINE_NODE, PLAZA_NODE = 8816580546, 13293687372
PLATFORMS = {"14": (1079190323, 292444942), "1": (1079190324, 1492421527)}
RAILS = (1193102926, 708795914, 340881501, 529188722, 292492931)
TARGETS = {CORRIDOR, FIRST, LAST, STEPS, SIDEWALK, BUILDING, PLAZA, LOWER_FENCE, *RAILS}
TARGETS.update(key for pair in PLATFORMS.values() for key in pair)
THRESHOLD_KEYS = {"kerb", "kerb:height", "barrier", "door", "step_count", "incline", "ramp",
                  "ramp:wheelchair", "tactile_paving", "width", "smoothness", "ele"}
AREA = "POLYGON((144.96710 -37.81808,144.96752 -37.81808,144.96752 -37.81766,144.96710 -37.81766,144.96710 -37.81808))"
FOOT, GRADE, TACTILE = "footpaths", "footpath-steepness", "tactile-ground-surface-indicator"
MEASURES = ("distance", "deltaz", "rlmin", "rlmax", "gradepc", "grade1in")
FIELDS = {FOOT: ("mcc_id", "asset_type"), GRADE: ("mcc_id", "address", *MEASURES),
          TACTILE: ("asset_number", "asset_description", "location")}


def extract(path):
    """Read complete tags and check nearby points even without shared way membership."""
    require(sha256_file(path) == OSM_HASH, "Expected the reviewed Victoria file.")
    import osmium

    ways, nodes, nearby = {}, {}, {}
    for w in osmium.FileProcessor(path, osmium.osm.WAY).with_filter(osmium.filter.IdFilter(sorted(TARGETS))):
        ways[str(w.id)] = dict(refs=[n.ref for n in w.nodes], tags=dict(w.tags))
    ids = {n for row in ways.values() for n in row["refs"]}
    for n in osmium.FileProcessor(path, osmium.osm.NODE).with_filter(osmium.filter.IdFilter(sorted(ids))):
        nodes[n.id] = dict(point=[n.lon, n.lat], tags=dict(n.tags))
    require(len(ways) == len(TARGETS) and set(nodes) == ids, "Missing surface geometry.")
    walk = walk_ids({int(k): v for k, v in ways.items()})
    path_xy = geometry(nodes, walk)
    xs, ys = zip(*(nodes[n]["point"] for n in walk))
    west, east, south, north = min(xs) - .001, max(xs) + .001, min(ys) - .001, max(ys) + .001
    for n in osmium.FileProcessor(path, osmium.osm.NODE).with_filter(osmium.filter.KeyFilter(*sorted(THRESHOLD_KEYS))):
        if west <= n.lon <= east and south <= n.lat <= north:
            if path_xy.distance(Point(*PROJECT.transform(n.lon, n.lat))) <= 1:
                nearby[str(n.id)] = dict(point=[n.lon, n.lat], tags=dict(n.tags))
    require(sha256_file(path) == OSM_HASH, "Source changed during extraction.")
    return dict(sha256=OSM_HASH, ways=ways, nodes={str(k): v for k, v in nodes.items()}, within_one_metre=nearby,
                credit="© OpenStreetMap contributors, ODbL 1.0, via Geofabrik Victoria 2026-10-01",
                license="https://www.openstreetmap.org/copyright")


def city_extract(directory):
    """Select fields from the three complete API responses. Keep every polygon fragment."""
    sources = {}
    for key, fields in FIELDS.items():
        content = json.loads((directory / f"surface-{key}.json").read_bytes())
        records = content["results"]
        require(0 < len(records) == content["total_count"] <= 100, "Incomplete City of Melbourne response.")
        rows = []
        for record in records:
            row = {field: record[field] for field in fields}
            if key != TACTILE:
                row["geometry"] = record["geo_shape"]["geometry"]
            rows.append(row)
        field = "location" if key == TACTILE else "geo_shape"
        sources[key] = dict(url=f"https://data.melbourne.vic.gov.au/api/explore/v2.1/catalog/datasets/{key}/records",
                            where=f"intersects({field},geom'{AREA}')", limit=100, rows=sorted(rows, key=json.dumps))
    return dict(credit="City of Melbourne, Footpaths, Footpath steepness and Tactile Ground Surface Indicator. "
                       "Filtered records and selected fields, CC BY 4.0.",
                license="https://creativecommons.org/licenses/by/4.0/", sources=sources)


def walk_ids(ways):
    start = ways[CORRIDOR]["refs"]
    first, last = ways[FIRST]["refs"], ways[LAST]["refs"]
    require(start[-3:] == [GATE, MARKER, STREET] and first[0] == STREET and first[-1] == last[0]
            and last[-1] == FINISH, "Broken or reversed exit walk.")
    return start[-3:] + first[1:] + last[1:]


def reconcile(source, streets):
    ways, nodes = ({int(k): v for k, v in source[key].items()} for key in ("ways", "nodes"))
    require(source["sha256"] == OSM_HASH and set(ways) == TARGETS
            and set(nodes) == {n for w in ways.values() for n in w["refs"]}, "Unexpected street extract.")
    for current, old, field in ((ways, streets[0], "refs"), (nodes, streets[1], "point")):
        for key in current.keys() & old.keys():
            require(current[key][field] == old[key][field] and old[key]["tags"].items() <= current[key]["tags"].items(),
                    "Conflicting street geometry or tags.")
    require(source["within_one_metre"] == {str(GATE): nodes[GATE]}, "Review nearby obstacles and measurements.")
    return ways, nodes


def walk_review(ways, nodes, north):
    ids = walk_ids(ways)
    require(ids == north["nodes"][north["nodes"].index(GATE):] and geometry(nodes, ids).is_simple,
            "Different exit or endpoint.")
    require(nodes[GATE]["tags"]["barrier"] == "turnstile" and nodes[MARKER]["tags"]["wheelchair"] == "yes",
            "Changed gate or entrance marker.")
    parts = [(CORRIDOR, GATE, MARKER), (CORRIDOR, MARKER, STREET),
             (FIRST, STREET, ways[FIRST]["refs"][-1]), (LAST, ways[LAST]["refs"][0], FINISH)]
    unmeasured = THRESHOLD_KEYS | {"kerb:both", "width:effective", "level", "maxwidth:physical"}
    require(all(not unmeasured.intersection(nodes[n]["tags"]) for n in ids[1:]), "Review threshold or level tags.")
    at = {GATE: 0}
    for a, b in pairwise(ids):
        distance = mm(nodes[a]["point"], nodes[b]["point"])
        require(distance > 0, "Coincident walk nodes.")
        at[b] = at[a] + distance
    ref = north["position_mm"]
    require(all(x == ref[str(n)] - ref[str(GATE)] for n, x in at.items()), "Different walk lengths.")
    segments = []
    for key, a, b in parts:
        tags = ways[key]["tags"]
        require(not unmeasured.intersection(tags), "Review way measurements.")
        if key == CORRIDOR:
            require(tags["highway"] == "corridor" and tags["indoor"] == "yes" and tags["tunnel"] == "building_passage"
                    and "surface" not in tags, "Review indoor passage.")
        else:
            require(tags["highway"] == "footway" and tags["foot"] == "yes" and tags["surface"] == "paving_stones",
                    "Review footway paving.")
        segments.append(dict(way=key, start=a, end=b, length_mm=at[b] - at[a],
                             surface=tags.get("surface"), lit=tags.get("lit")))
    feed = north["projected_locations"]["sEN2"]
    location = feed["from_lift_mm"] - ref[str(GATE)]
    require(feed["edge"] == [MARKER, STREET] and at[MARKER] < location < at[STREET]
            and location + feed["remaining_mm"] == at[FINISH]
            and location - at[MARKER] == north["projected_overlap_mm"], "Different sEN2 projection.")
    return dict(nodes=ids, from_gate_mm={str(n): x for n, x in at.items()}, segments=segments, total_mm=at[FINISH],
                indoor_surface_unknown_mm=at[STREET], paved_mm=at[FINISH] - at[STREET],
                after_marker_mm=at[FINISH] - at[MARKER], feed_projection_mm=location,
                feed_lateral_mm=feed["lateral_mm"], after_projection_mm=feed["remaining_mm"],
                possible_overlap_mm=location - at[MARKER], overlap_correction_s=None)


def adjacent(ways, nodes, ids):
    """Keep stairs and the flush kerb on their own ways, outside the measured walk."""
    steps, side = ways[STEPS], ways[SIDEWALK]
    for way in (steps, side):
        require(way["refs"][0] == FINISH and set(way["refs"]) & set(ids) == {FINISH}
                and geometry(nodes, way["refs"]).intersection(geometry(nodes, ids)).equals(
                    Point(*PROJECT.transform(*nodes[FINISH]["point"]))), "Review the finish junction.")
    tags = nodes[KERB]["tags"]
    require(steps["tags"]["highway"] == "steps" and steps["tags"]["step_count"] == "9"
            and side["tags"]["footway"] == "sidewalk" and side["refs"][-1] == KERB
            and tags["barrier"] == "kerb" and tags["kerb"] == "flush" and tags["tactile_paving"] == "yes",
            "Review the steps or adjacent kerb.")
    return dict(stair_way=STEPS, step_count=9, sidewalk_way=SIDEWALK, flush_kerb=KERB,
                beyond_finish_mm=sum(mm(nodes[a]["point"], nodes[b]["point"]) for a, b in pairwise(side["refs"])),
                stairs_used=False, kerb_on_walk=False)


def offset(nodes, ids, point):
    # position() measures from the first supplied node. Here the trace begins at the gate.
    return position(nodes, ids, point)["from_lift_mm"]


def rail_review(ways, nodes, ids):
    walk = geometry(nodes, ids)

    def outline(key):
        ring = geometry(nodes, ways[key]["refs"])
        require(ring.is_ring, "Invalid outline.")
        return Polygon(ring)

    station, plaza = outline(BUILDING), outline(PLAZA)
    require(ways[BUILDING]["tags"]["building"] == "train_station" and ways[BUILDING]["tags"]["layer"] == "1"
            and ways[PLAZA]["tags"]["area"] == "yes" and ways[PLAZA]["tags"]["surface"] == "paving_stones"
            and OUTLINE_NODE in ways[BUILDING]["refs"] and OUTLINE_NODE not in ids
            and PLAZA_NODE in ways[PLAZA]["refs"] and nodes[OUTLINE_NODE]["point"] == nodes[PLAZA_NODE]["point"],
            "Review the coincident building and plaza points.")
    change = ids.index(PLAZA_NODE)
    require(station.intersection(walk).equals(geometry(nodes, ids[:change + 1]))
            and plaza.intersection(walk).equals(geometry(nodes, ids[change:])), "Changed footprint coverage.")

    def crossing(key):
        row = ways[key]
        line = geometry(nodes, row["refs"])
        hit = walk.intersection(line)
        require(walk.crosses(line) and hit.geom_type == "Point" and not set(ids).intersection(row["refs"]),
                "Review a possible pedestrian junction.")
        return hit

    fence = ways[LOWER_FENCE]
    tags = fence["tags"]
    require(len(fence["refs"]) == 2 and tags["barrier"] == "fence" and tags["fence_type"] == "pole" and tags["layer"] == "-1"
            and "level" not in tags, "Review fence layer.")
    joins = []
    for endpoint, (number, (edge, platform)) in zip(fence["refs"], PLATFORMS.items(), strict=True):
        e, p = ways[edge], ways[platform]
        require(endpoint in e["refs"] and endpoint in p["refs"] and e["tags"]["railway"] == "platform_edge"
                and e["tags"]["ref"] == number and e["tags"]["level"] == "-1"
                and p["tags"]["railway"] == "platform" and p["tags"]["name"] == f"Platform {number}"
                and p["tags"]["level"] == p["tags"]["layer"] == "-1", "Unconfirmed fence attachment.")
        joins.append(dict(node=endpoint, platform=number, edge=edge, outline=platform))
    hit = crossing(LOWER_FENCE)
    require(plaza.contains(hit), "Fence outside the plaza.")
    rails = []
    for key in RAILS:
        tags = ways[key]["tags"]
        require(tags["railway"] == "rail" and tags["layer"] == tags["level"] == "-1", "Review rail levels.")
        rails.append(dict(way=key, from_gate_mm=offset(nodes, ids, crossing(key))))
    return dict(footprint_change_mm=offset(nodes, ids, Point(*PROJECT.transform(*nodes[PLAZA_NODE]["point"]))),
                building_node=OUTLINE_NODE, plaza_node=PLAZA_NODE, rails=rails, fence=LOWER_FENCE, attachments=joins,
                fence_from_gate_mm=offset(nodes, ids, hit), shared_pedestrian_node=False,
                interpretation="lower_rail_feature_supported", vertical_clearance_mm=None)


def municipal_review(city, nodes, ids):
    """Compare footprints in plan. The gradient record has no surveyed alignment here."""
    walk = geometry(nodes, ids)
    sources = city["sources"]

    def project_xy(coords):
        return np.column_stack(PROJECT.transform(coords[:, 0], coords[:, 1]))

    def affected(key):
        groups = {}
        for row in sources[key]["rows"]:
            area = transform(shape(row["geometry"]), project_xy)
            require(area.is_valid and area.geom_type == "MultiPolygon", "Invalid municipal geometry.")
            groups.setdefault(int(row["mcc_id"]), []).append((row, area))
        # A single asset can be split across many records. Clip the union once.
        overlaps = {}
        for asset, items in groups.items():
            clipped = unary_union([area for _, area in items]).intersection(walk)
            if clipped.is_empty:
                continue
            require(clipped.geom_type == "LineString" and clipped.length > 0,
                    "Review discontinuous footpath coverage.")
            a, b = sorted(offset(nodes, ids, Point(xy)) for xy in (clipped.coords[0], clipped.coords[-1]))
            require(b == offset(nodes, ids, Point(walk.coords[-1])), "Footpath ends before the clocks.")
            overlaps[asset] = (a, b, items)
        require(len(overlaps) == 1, "Expected one overlapping municipal asset.")
        return next(iter(overlaps.items()))

    asset, (start, end, footprints) = affected(FOOT)
    other, (a, b, sections) = affected(GRADE)
    require(other == asset and (start, end) == (a, b) and len(footprints) == 1, "Footpath sources disagree.")
    measures = {tuple(row[k] for k in MEASURES) for row, _ in sections}
    require(len(measures) == 1, "Conflicting gradients for this asset.")
    distance, delta, low, high, grade, ratio = measures.pop()
    require(distance > 0 and 0 < delta and round(high - low, 2) == delta and round(100 * delta / distance, 2) == grade,
            "Inconsistent section measurements.")
    require(distance * 1000 < end - start, "Reassess the extent of the gradient record.")
    tactile = sources[TACTILE]["rows"]
    require(len(tactile) == 1, "Review tactile coverage.")
    point = tactile[0]["location"]
    near = position(nodes, ids, Point(*PROJECT.transform(point["lon"], point["lat"])))
    require(near["lateral_mm"] > 0 and near["remaining_mm"] == 0, "Review tactile location.")
    marker = offset(nodes, ids, Point(*PROJECT.transform(*nodes[MARKER]["point"])))
    return dict(asset=asset, from_gate_mm=start, before_marker_mm=marker - start, coverage_mm=end - start,
                gradient_records=len(sections), intersecting_fragments=sum(area.intersects(walk) for _, area in sections),
                record_distance_m=distance, record_height_range_m=delta, record_grade_percent=grade, record_one_in=ratio,
                grade_applies_to_walk=None, walk_grade_percent=None, downhill_direction=None,
                tactile_asset=tactile[0]["asset_number"], tactile_offset_at_finish_mm=near["lateral_mm"])
