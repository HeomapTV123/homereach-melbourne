"""Compare the Flinders Street tour with the separate, undirected corridor graph."""
from __future__ import annotations

from itertools import pairwise, product
from math import cos, isfinite, radians, sin
import re

from shapely.geometry import Point

from homereach.transport.gtfs import require
from routing_flinders_landmarks import CLOCKS
from routing_flinders_tour import BASE, FACES, INDEX, MESSAGES, SAMPLES, THRESHOLDS
from routing_flinders_turnstiles import JUNCTION, corridor_graph, sequences
from routing_footscray_walks import PROJECT, mm
from routing_station_sen2 import FENCE, GATE, LIFT, MARKER, geometry

# A viewing order only. Panorama jumps supply no physical edges.
VIEWS = "P9-16 C14 C15 C16 C43 C17 C18 C19 C21 C20 C37 C35 C36 C31".split()
# Manual observations in the review. Count ten housings from the ATM end.
# The blank end panel is on a different end viewed from the unpaid side.
# Values: wide marker, first housing with an indicator, gap reached by ribs.
ROW = {"C20": (32937, 2, 7), "C37": (29420, 1, 7)}


def cube_position(horizontal, vertical):
    """Project a tour hotspot to its cube face. Positive vertical angles point down."""
    require(isfinite(horizontal) and isfinite(vertical) and abs(horizontal) <= 180
            and abs(vertical) <= 90, "Invalid panorama angles.")
    h, v = radians(horizontal), radians(vertical)
    x, y, z = sin(h) * cos(v), sin(v), cos(h) * cos(v)
    depths = (z, x, -z, -x, -y, y)
    face = max(range(6), key=depths.__getitem__)
    u, w = ((x, y), (-z, y), (-x, y), (z, y), (x, z), (x, -z))[face]
    return face, [round(1024 * (1 + c / depths[face]), 1) for c in (u, w)]


def inventory(source):
    scenes = source["scenes"]
    require(source["index_sha256"] == INDEX and source["messages_sha256"] == MESSAGES
            and source["base"] == BASE and source["build_year"] == 2021 and source["capture_date"] is None
            and scenes.keys() == FACES.keys(), "Recheck the historical tour inventory.")
    hashes, markers, wide, tactile = [], set(), [], []
    for key, s in scenes.items():
        require(set(s["faces"]) == set(FACES[key]) and set(s["links"]) <= scenes.keys(),
                "Missing view or unknown link.")
        hashes.extend(s["faces"].values())
        for marker, (label, h, v) in s["markers"].items():
            require(marker not in markers, "Repeated tour marker.")
            markers.add(marker)
            face, xy = cube_position(h, v)
            require(str(face) in s["faces"], "Marker points to a face outside the review.")
            if label == "Wide Barrier":
                wide.append(dict(scene=key, marker=int(marker), face=face, xy=xy))
            elif label == "Directional Tactiles":
                tactile.append(key)
    require(len(set(hashes)) == len(hashes) and all(re.fullmatch("[a-f0-9]{64}", s) for s in hashes),
            "Missing or duplicate source image digest.")
    require(len(wide) == 11 and len({m["scene"] for m in wide}) == 8
            and set(tactile) == set("C16 C17 C18 C21 C24 C28 C35 C36 C37 C43 P9-16".split()),
            "Review barrier or tactile labels.")
    require(scenes["C14"]["markers"]["2109"][0] == "To Platform 8 & 9"
            and scenes["P9-16"]["markers"]["2108"][0] == "To Concourse"
            and "C14" in scenes["C13"]["links"] and "C13" in scenes["C14"]["links"]
            and all(b in scenes[a]["links"] and a in scenes[b]["links"] for a, b in pairwise(VIEWS)),
            "Check the lift and reciprocal tour references.")
    return dict(scene_count=len(scenes), face_count=len(hashes), build_year=source["build_year"],
                capture_date=None, view_order=VIEWS, tactile_labels_in_selected_scenes=sorted(tactile),
                wide_markers=wide, links_used_as_walks=False)


def ratios(xs):
    """Four collinear image points per window. Uniform spacing projects to 4/3."""
    return [((c - a) * (d - b)) / ((c - b) * (d - a))
            for a, b, c, d in zip(xs, xs[1:], xs[2:], xs[3:])]


def gap(xs, first):
    """Find the central interval of the unique minimum. Ignore unbracketed ends."""
    require(len(xs) == 9 and all(type(x) is int and 0 <= x < 20480 for x in xs)
            and first in (1, 2) and all((b - a) * (1 if first == 2 else -1) > 40
                                        for a, b in pairwise(xs)), "Check indicator order and spacing.")
    values = ratios(xs)
    best = min(values)
    require(values.count(best) == 1, "No unique spacing minimum.")
    return first + values.index(best) + 1


def stress(xs, first, candidate):
    """Vary each of nine positions independently. Ties are not wins."""
    target = candidate - first - 1
    counts = {}
    for delta in (1, 2):
        wins = 0
        for errors in product((-10 * delta, 0, 10 * delta), repeat=len(xs)):
            values = ratios([x + d for x, d in zip(xs, errors)])
            if values[target] == min(values) and values.count(values[target]) == 1:
                wins += 1
        counts[f"unique_wins_{delta}px"] = wins
    return dict(trials_per_shift=3 ** len(xs), **counts)


def gate_review(source, tour):
    rows = []
    observed = []
    for scene, (marker, first, strip_gap) in ROW.items():
        item, = [r for r in tour["wide_markers"] if r["scene"] == scene and r["marker"] == marker]
        face, colour, box = SAMPLES[scene]
        samples = [source["lamp_x_tenths_px"][scene][str(t)] for t in THRESHOLDS]
        candidates = [gap(xs, first) for xs in samples]
        require(item["face"] == face and set(candidates) == {strip_gap}
                and all(box[0] <= x / 10 < box[2] for xs in samples for x in xs),
                "Review gate photo, indicator position or tactile endpoint.")
        for xs in samples:
            left, right = sorted(xs[strip_gap - first:strip_gap - first + 2])
            require(left / 10 < item["xy"][0] < right / 10, "Wide marker outside the horizontal bracket.")
        ref = samples[THRESHOLDS.index(154)]
        rows.append(dict(scene=scene, face=face, marker=marker, marker_xy=item["xy"], indicator=colour,
                         first_lit_housing=first, gaps_by_threshold=candidates,
                         lamp_bracket_px=[x / 10 for x in ref[strip_gap - first:strip_gap - first + 2]],
                         cross_ratios=[round(v, 5) for v in ratios(ref)],
                         stress=stress(ref, first, strip_gap)))
        observed.append(strip_gap)
    require(len(set(observed)) == 1, "Opposing views disagree.")
    return dict(reference="ATM end of the long row in the historical tour", visible_housings=10,
                manual_strip_gap_from_atms=observed, gap_from_atms=rows[0]["gaps_by_threshold"][1],
                thresholds=list(THRESHOLDS), views=rows, operator_lane_id=None,
                continuous_view_through_gate=False, inferred_width_mm=None)


def branches(full, ways, nodes, lifts):
    """Keep the clocks exit, the mapped sEN2 route and the unassigned arch separate."""
    graph = corridor_graph(full)
    joins = {lifts[k]["upper_join"]: k for k in ("LI5", "LI4", "LI3", "LI2")}
    fence = ways[FENCE]["refs"]
    boundary = geometry(nodes, fence)
    require(len(graph) == 77 and len(joins) == 4, "Review corridor and lift coverage.")

    def order(path):
        return [joins[n] for n in path if n in joins]

    def length(path):
        return sum(mm(nodes[a]["point"], nodes[b]["point"]) for a, b in pairwise(path))

    rows = []
    for end, gate in ((MARKER, GATE), (CLOCKS, 6738750072)):
        paths = list(sequences(graph, LIFT, end))
        crossing = Point(*PROJECT.transform(*nodes[gate]["point"]))
        require(paths and all(set(p).intersection(fence) == {gate}
                              and geometry(nodes, p).intersection(boundary).equals(crossing) for p in paths),
                "Recheck the shared gate and plan crossing.")
        tails = {tuple(p[p.index(gate) + 1:]) for p in paths}
        require(len(tails) == 1, "Check changed paths beyond the gate.")
        best = min(paths, key=length)
        require(JUNCTION in best, "Recheck the shared fork.")
        rows.append(dict(target=end, shared_gate=gate, sequences=len(paths),
                         sequences_via_all_four_in_order=sum(order(p) == list(joins.values()) for p in paths),
                         shortest_mm=length(best), shortest_lift_joins=order(best),
                         to_fork_mm=length(best[:best.index(JUNCTION) + 1]), beyond_gate=list(next(iter(tails)))))
    # Follow only shared corridor nodes on the unpaid side. Remove every fence node.
    todo, seen = [rows[1]["beyond_gate"][0]], set(fence)
    while todo:
        n = todo.pop()
        if n not in seen:
            seen.add(n)
            todo.extend(graph[n])
    require(seen.difference(fence) == set(rows[1]["beyond_gate"]) and MARKER not in seen,
            "Recheck post-gate connectivity.")
    return rows
