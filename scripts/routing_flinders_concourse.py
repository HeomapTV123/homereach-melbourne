"""Compare a historical floor grid with the archived station map. No new walking edges."""
from __future__ import annotations

from itertools import pairwise, product
from math import sqrt

from shapely.geometry import LineString, Point

from homereach.transport.gtfs import require, sha256_file
from routing_flinders_floor import along
from routing_flinders_landmarks import CLOCKS, POLICE, feed_point
from routing_flinders_levels import NORTH
from routing_flinders_turnstiles import corridor_graph
from routing_footscray_walks import OSM_HASH, PROJECT, mm
from routing_station_sen2 import FENCE, GATE, MARKER

ATM, TOILETS, LI2 = 2356990939, 2356990374, 5856680740
MACHINES = (2103446127, 9308042625, 9308042624)
OUTLINES = (271939456, 1418831738)
SEAM = (2768639318, 2768639319)
RUN_ENDS = (6738750072, 6738750083)  # in order away from the ATM end


def extract(path):
    """Only the additional POIs and two footprints that share the street-facing segment."""
    require(sha256_file(path) == OSM_HASH, "Expected the pinned Victoria PBF.")
    import osmium

    ways = {}
    for w in osmium.FileProcessor(path, osmium.osm.WAY).with_filter(osmium.filter.IdFilter(list(OUTLINES))):
        ways[str(w.id)] = dict(tags={k: v for k, v in w.tags if k in {"building", "layer"}},
                               refs=[n.ref for n in w.nodes])
    ids = {n for w in ways.values() for n in w["refs"]} | {ATM, TOILETS, *MACHINES}
    points = {}
    for n in osmium.FileProcessor(path, osmium.osm.NODE).with_filter(osmium.filter.IdFilter(sorted(ids))):
        tags = {k: v for k, v in n.tags if k in {"level", "name", "amenity", "brand", "vending", "entrance", "door"}}
        points[str(n.id)] = dict(point=[n.lon, n.lat], tags=tags)
    require(set(map(int, ways)) == set(OUTLINES) and set(map(int, points)) == ids and sha256_file(path) == OSM_HASH,
            "Incomplete or changed street extract.")
    return dict(sha256=OSM_HASH, ways=ways, nodes=points,
                credit="© OpenStreetMap contributors, ODbL 1.0, via Geofabrik Victoria 2026-10-01",
                license="https://www.openstreetmap.org/copyright")


def landmarks(extra, nodes):
    shapes = {int(k): w for k, w in extra["ways"].items()}
    points = {int(k): v for k, v in extra["nodes"].items()}
    require(extra["sha256"] == OSM_HASH and set(shapes) == set(OUTLINES)
            and set(points) == {n for w in shapes.values() for n in w["refs"]} | {ATM, TOILETS, *MACHINES},
            "Check station footprints or points.")
    for k in points.keys() & nodes.keys():
        old, new = nodes[k], points[k]
        require(old["point"] == new["point"] and all(old["tags"].get(t, v) == v for t, v in new["tags"].items()),
                "Map extracts disagree.")
    for key, edge in zip(OUTLINES, (SEAM[::-1], SEAM)):
        way = shapes[key]
        require(way["tags"] == {"building": "train_station", "layer": "1"}
                and way["refs"][0] == way["refs"][-1] and edge in pairwise(way["refs"]),
                "Check the common station outline segment.")
    tags = {k: v["tags"] for k, v in (nodes | points).items()}
    require(tags[ATM]["amenity"] == "atm" and tags[ATM]["brand"] == "ANZ"
            and tags[TOILETS]["amenity"] == "toilets" and tags[POLICE]["amenity"] == "police"
            and tags[LI2]["highway"] == "elevator" and "0" in tags[LI2]["level"].split(";")
            and all(tags[k]["name"] == "myki" and tags[k]["vending"] == "public_transport_tickets"
                    for k in MACHINES)
            and all(tags[k]["level"] == "0" for k in (ATM, TOILETS, POLICE, *MACHINES)),
            "Recheck the lift, ANZ, toilets, police or machines.")
    return points | nodes


def similarity(controls):
    """Fit a rotation, translation and common scale after reflecting west to east."""
    pairs = [(a.conjugate(), b) for a, b in controls]
    x, y = (sum(t) / len(pairs) for t in zip(*pairs))
    variance = sum(abs(a - x) ** 2 for a, _ in pairs)
    require(variance > 0, "Coincident floor landmarks.")
    c = sum((a - x).conjugate() * (b - y) for a, b in pairs) / variance
    require(abs(c) > 0, "Degenerate map registration.")
    return abs(c), lambda q: y + c * (q.conjugate() - x)


def compare_grid(p, nodes, stops, fence):
    def xy(n):
        return complex(*PROJECT.transform(*nodes[n]["point"]))

    def pt(z):
        return z.real, z.imag

    def line(ids):
        return LineString([pt(xy(n)) for n in ids])

    lift, paid, row, hall, door = (p[k] for k in ("C18", "C21", "C37", "C35", "C36"))
    require(lift["li2"].real > lift["toilets"].real > lift["anz"].real > paid["h1"].real,
            "Review lift, toilet and ATM order.")
    controls = {"ANZ": ((lift["anz"] + paid["anz"]) / 2, xy(ATM)),
                "LI2": (lift["li2"], xy(LI2)), "toilets": (lift["toilets"], xy(TOILETS)),
                "police": ((row["booth_n"] + row["booth_s"]) / 2, xy(POLICE))}
    arch = (door["bolt_n"] + door["bolt_s"]) / 2
    opening = (paid["mouth"] + row["mouth"]) / 2
    feed = complex(*PROJECT.transform(*feed_point(stops[NORTH])))
    boundary = line(fence)
    seam = line(SEAM)
    require(stops[NORTH]["stop_name"] == "Swanston St" and stops[NORTH]["location_type"] == "2",
            "Review the Swanston feed point.")
    turns = [n for n in nodes if nodes[n]["tags"].get("barrier") == "turnstile"]
    path = [row["mouth"], door["bend"], door["end"]]

    def overlay(register):
        return LineString([pt(register(q)) for q in path]).intersection(boundary)

    def scenario(omit=None):
        pairs = [v for k, v in controls.items() if k != omit]
        scale, register = similarity(pairs)
        g, a = register(opening), register(arch)
        hit = Point(pt(g))
        result = dict(omit=omit, metres_per_grid_interval=round(scale, 2),
                      fit_rms_m=round(sqrt(sum(abs(register(q) - target)**2 for q, target in pairs) / len(pairs)), 2),
                      omitted_error_m=None if not omit else round(abs(register(controls[omit][0]) - controls[omit][1]), 2),
                      gate_to_fence_m=round(boundary.distance(hit), 2),
                      gate_to_closest_turnstile_m=round(min(abs(g - xy(n)) for n in turns), 2),
                      unpaid_intersects_fence=not overlay(register).is_empty,
                      arch_along_frontage_from_police_m=round(((a - xy(POLICE)) / unit).imag, 2),
                      arch_to_outline_segment_m=round(seam.distance(Point(pt(a))), 2),
                      arch_to_sen2_feed_m=round(abs(a - feed), 2), arch_to_marker_m=round(abs(a - xy(MARKER)), 2),
                      arch_to_clocks_marker_m=round(abs(a - xy(CLOCKS)), 2))
        return result

    scale, transform = similarity(controls.values())
    a, b = xy(GATE), xy(MARKER)
    unit = (b - a) / abs(b - a)

    def local(z):
        v = (z - a) / unit
        return [round(v.real, 2), round(v.imag, 2)]

    cross = overlay(transform)
    require(cross.geom_type == "Point" and not cross.is_empty, "Review overlay conflict with mapped fare fence.")
    crossing = complex(cross.x, cross.y)
    screen = {"opening": opening, "unpaid": row["mouth"], "bend": door["bend"], "strip_end": door["end"],
              "bollards": arch, "atm_end": row["h1"], "divider_end": row["h14"]}
    locations = {k: local(transform(v)) for k, v in screen.items()}
    return dict(controls=dict(ANZ=ATM, LI2=LI2, toilets=TOILETS, police=POLICE), turnstiles_checked=len(turns),
                controls_error_m={k: round(abs(transform(q) - target), 2) for k, (q, target) in controls.items()},
                sensitivity=[scenario(k) for k in (None, *controls)],
                local_axis=dict(origin=GATE, positive_x_towards=MARKER, positive_y="left", unit="metre"),
                diagnostic_positions=locations, mapped_segment_nodes=list(SEAM),
                sen2_feed=local(feed), mapped_police=local(xy(POLICE)),
                holdout_myki_m={k: {str(n): round(abs(transform(q) - xy(n)), 2) for n in MACHINES}
                                for k, q in (("at_bend", door["machine"]), ("west_wall", hall["west_machine"]))},
                unpaid_chords_cross_fence=FENCE, intersection_local=local(crossing),
                intersection_to_nearest_turnstile_m=round(min(abs(crossing - xy(k)) for k in turns), 2),
                photographic_span_m=round(scale * abs(row["h14"] - row["h1"]), 2))


def check_offset(points):
    """Vary the phase of the paid grid. Compare corresponding faces without fitting to the map."""
    paid, unpaid = points["C21"], points["C37"]
    unit = unpaid["h14"] - unpaid["h1"]
    scores = {}
    for i, j in product((-1, 0, 1), repeat=2):
        delta = complex(i, j)
        gaps = [abs(paid[k] + delta - unpaid[k]) for k in ("h1", "h7", "h8")]
        scores[i, j] = sum(gaps) / len(gaps)
    require(scores[0, 0] < min(v for k, v in scores.items() if k != (0, 0)),
            "Recheck grid numbering across the housings.")
    _, transverse = along(0j, unit, paid["mouth"] - unpaid["mouth"])
    return dict(mean_separation=round(scores.pop((0, 0)), 3), best_other_one_interval_shift=round(min(scores.values()), 3),
                across_row_component=round(abs(transverse), 3), units="grey grid intervals")


def map_review(nodes, fence, full):
    start, end = RUN_ENDS
    bank = list(reversed(fence[fence.index(end):fence.index(start) + 1]))
    graph = corridor_graph(full)
    require(len(bank) == 13 and all(nodes[n]["tags"].get("barrier") == "turnstile" for n in bank)
            and [n for n in bank if n in graph] == [start]
            and all(mm(nodes[ATM]["point"], nodes[a]["point"]) < mm(nodes[ATM]["point"], nodes[b]["point"])
                    for a, b in pairwise(bank)), "Review the diagonal turnstile cluster.")
    gaps = [mm(nodes[a]["point"], nodes[b]["point"]) for a, b in pairwise(bank)]
    blocked = set(fence)
    todo, seen = [CLOCKS], set()
    while todo:
        n = todo.pop()
        if n not in seen and n not in blocked:
            seen.add(n)
            todo.extend(graph[n])
    require(seen == {CLOCKS, 4714436860} and MARKER not in seen and seen.intersection(graph[start]),
            "Recheck connections with fence nodes excluded.")
    return dict(order_from_atm=bank, chord_mm=mm(nodes[start]["point"], nodes[end]["point"]),
                consecutive_mm=gaps, corridor_member=start, unpaid_clocks_component=sorted(seen),
                hypothetical_seventh=bank[6], rank_accepted=False)
