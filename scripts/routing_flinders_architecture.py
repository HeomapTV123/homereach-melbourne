"""Fit a historical concourse to exterior post pairs. Never route across a fitted line."""
from __future__ import annotations

from itertools import permutations, product
from math import sqrt

import numpy as np
from shapely.geometry import LineString, Point

from homereach.transport.gtfs import require
import routing_flinders_concourse as hall
import routing_flinders_facade as facade
from routing_flinders_floor import floor_fit, floor_review, project, ray

# Expected after ranking all assignments. No gate or entrance node is selected.
POST_ORDER = (1486723, 1486722, 1508624, 1508623)


def pair(z):
    return z.real, z.imag


def rounded(z):
    return [round(v, 2) for v in pair(z)]


def circle(points):
    """Algebraic circle from sampled visible rim points in common floor coordinates."""
    require(len(set(points)) == len(points) >= 6, "Need distinct points on the base.")
    a = [[2*p.real, 2*p.imag, 1] for p in points]
    (x, y, c), _, rank, _ = np.linalg.lstsq(a, [abs(p)**2 for p in points], rcond=None)
    require(rank == 3 and c + x*x + y*y > 0, "Degenerate column base.")
    centre, radius = complex(x, y), sqrt(c + x*x + y*y)
    return centre, radius, max(abs(abs(p - centre) - radius) for p in points)


def measurements(views, obs):
    require(obs["manual"] is True and obs["capture_date"] is None
            and all(obs[k] == views[k] for k in ("publisher", "base", "index_sha256")),
            "Review photo source and capture date.")
    scenes = views["scenes"]
    casts = obs["column_bases"]
    require(set(casts) == {"C35", "C36", "C37"}, "Check column views.")
    fits = {k: floor_fit(scenes[k]["crossings"])[0] for k in casts}

    def at(k, sample):
        require(str(sample[0]) in scenes[k]["faces"], "Observation lacks a pinned face.")
        return project(fits[k], ray(sample))

    rims = {}
    for cam, face in (("C35", 0), ("C36", 2), ("C37", 1)):
        row = casts[cam]
        require(row["face"] == face and all(len(row[k]) == 7 for k in "AB"), "Check rim samples.")
        rims[cam] = {k: [at(cam, [face, x, y]) for x, y in row[k]] for k in "AB"}

    posts = obs["c36_posts"]
    door = scenes["C36"]["features"]
    require(len(posts) == 4 and posts[:2] == [door["bolt_s"], door["bolt_n"]]
            and [p[0] for p in posts] == [0, 0, 3, 3] and obs["c35_clock_post"][0] == 2,
            "Recheck both entrances and clock post.")
    return [at("C36", p) for p in posts], at("C35", obs["c35_clock_post"]), rims, fits["C36"]


def fit(source, target):
    require(len(source) == len(target) >= 2 and len(set(source)) == len(set(target)) == len(source),
            "Repeated or unmatched controls.")
    scale, transform = hall.similarity(zip(source, target, strict=True))
    errors = [abs(transform(z) - p) for z, p in zip(source, target, strict=True)]
    return sqrt(sum(d*d for d in errors) / len(errors)), scale, transform


def rank_posts(photo, city):
    require(len(photo) == len(city) == 4, "Need two pairs on the two faces.")
    ranked = sorted((fit(photo, [city[k] for k in ids])[0], ids) for ids in permutations(city))
    best, ids = ranked[0]
    require(best < ranked[1][0] and ids == POST_ORDER, "Review the historical post correspondence.")
    targets = [city[n] for n in ids]
    _, scale, transform = fit(photo, targets)
    residuals = [round(abs(transform(z)-p), 3) for z, p in zip(photo, targets, strict=True)]
    return dict(in_photo_order=list(ids), assignments=len(ranked), rms_m=round(best, 3),
                next_rms_m=round(ranked[1][0], 3), next_order=list(ranked[1][1]),
                metres_per_interval=round(scale, 3), errors_m=residuals), targets, transform


def column_review(rims, transform, frame):
    """Fit the two opposing close views, then check the third view from the turn."""
    centres, checks = {}, {}
    for k in "AB":
        near = rims["C35"][k] + rims["C37"][k]
        c, radius, residual = circle(near)
        one = {cam: circle(rim[k])[0] for cam, rim in rims.items()}
        z = transform(c)
        scale = abs(transform(1j) - transform(0j))
        require(abs(one["C35"] - one["C37"]) < 0.1 and residual < radius / 2,
                "Close views disagree on a column base.")
        centres[k] = c
        checks[k] = dict(local_m=rounded(z), approximate_lon_lat=frame.lonlat(z),
                         max_radial_residual_m=round(residual * scale, 2),
                         close_centres_apart_m=round(abs(one["C35"] - one["C37"]) * scale, 2),
                         c36_centre_error_m=round(abs(one["C36"] - c) * scale, 2))
    require(centres["B"].real > centres["A"].real, "Column order reversed.")
    checks["separation_m"] = round(abs(transform(centres["A"]) - transform(centres["B"])), 2)
    return centres, checks


def conflict(transform, points, boundary):
    gate = transform(points["opening"])
    trace = LineString([pair(transform(points[k])) for k in ("unpaid", "bend", "end")])
    return gate, boundary.distance(Point(pair(gate))), trace, trace.intersection(boundary)


def compare(name, transform, points, boundary, turns, frame):
    gate, dist, trace, hit = conflict(transform, points, boundary)
    unique = hit.geom_type == "Point" and not hit.is_empty
    crossing = complex(hit.x, hit.y) if unique else None
    return dict(fit=name, opening_to_fence_m=round(dist, 2), opening_local_m=rounded(gate),
                opening_to_turnstile_m=round(min(abs(gate-p) for p in turns), 2),
                unpaid_crosses_fence=trace.crosses(boundary), crossing_local_m=rounded(crossing) if unique else None,
                crossing_to_turnstile_m=round(min(abs(crossing-p) for p in turns), 2) if unique else None,
                centres_local_m={k: rounded(transform(points[k])) for k in "AB"},
                centre_lon_lat={k: frame.lonlat(transform(points[k])) for k in "AB"})


def sensitivity(samples, targets, model, points, boundary, turns, frame, clock, marker):
    cases = [compare("four_posts", model, points, boundary, turns, frame)]
    for omit in (*[(i,) for i in range(4)], (2, 3), (0, 1)):
        keep = [j for j in range(4) if j not in omit]
        _, _, register = fit([samples[j] for j in keep], [targets[j] for j in keep])
        name = "omit_" + str(POST_ORDER[omit[0]]) if len(omit) == 1 else ("side_only" if 0 in keep else "angled_only")
        case = compare(name, register, points, boundary, turns, frame)
        case["excluded_errors_m"] = [round(abs(register(samples[j]) - targets[j]), 2) for j in omit]
        cases.append(case)
    # Stress test only. The middle post and the OSM entrance marker need not coincide.
    _, _, register = fit(samples + [clock], targets + [marker])
    cases.append(compare("include_clocks_marker", register, points, boundary, turns, frame))
    return cases


def pixel_check(obs, matrix, targets, points, boundary):
    """All corners of a ±2 pixel box on each of the four manually selected post bases."""
    values = []
    for delta in product((-2, 2), repeat=8):
        moved = [project(matrix, ray([f, x + delta[2*i], y + delta[2*i+1]]))
                 for i, (f, x, y) in enumerate(obs["c36_posts"])]
        _, _, tr = fit(moved, targets)
        _, distance, trace, _ = conflict(tr, points, boundary)
        values.append((distance, trace.crosses(boundary)))
    distances, hits = zip(*values)
    interval = [round(fn(distances), 2) for fn in (min, max)]
    return dict(variants=len(values), crossings=sum(hits), opening_to_fence_m=interval)


def review(args, city, obs, cloud, surface):
    tactile, views, _, extra, _, nodes, fence, stops = args
    nodes = hall.landmarks(extra, nodes)
    frame = facade.Frame(nodes)
    posts, edges = facade.validate_city(city, surface, frame)
    samples, clock, rims, matrix = measurements(views, obs)
    match, targets, tr = rank_posts(samples, posts)
    centres, columns = column_review(rims, tr, frame)
    upper = facade.upper_alignment(cloud, nodes, {k: tr(z) for k, z in centres.items()})
    frontage = {k: facade.edge_test(targets[i:i+2], edges[k]) for k, i in (("side", 0), ("angled", 2))}
    for face in frontage.values():
        require(all(face[k]["within_span"] and face[k]["angle_deg"] < 6 for k in ("footpath", "building")),
                "Review post directions against both municipal layers.")

    def mapped(key):
        return frame(nodes[key]["point"])

    _, p = floor_review(views, tactile)
    door, row = p["C36"], p["C37"]
    points = dict(centres, opening=(row["mouth"] + p["C21"]["mouth"]) / 2, unpaid=row["mouth"],
                  bend=door["bend"], end=door["end"])
    boundary = LineString([pair(mapped(k)) for k in fence])
    turns = [mapped(n) for n in nodes if nodes[n]["tags"].get("barrier") == "turnstile"]
    require(len(turns) == 27 and hall.GATE in fence, "Review retained turnstiles.")
    cases = sensitivity(samples, targets, tr, points, boundary, turns, frame, clock, mapped(hall.CLOCKS))
    pixels = pixel_check(obs, matrix, targets, points, boundary)
    side = (targets[0] + targets[1]) / 2
    feed = frame(hall.feed_point(stops[hall.NORTH]))
    booth = mapped(hall.POLICE)
    require(side.imag > booth.imag > feed.imag, "Recheck ordering along the façade.")
    # Retain, but never substitute, the unlabelled easting and northing fields.
    offsets = [abs(frame.local(complex(*r["grid_fields"])) - posts[int(n)]) for n, r in city["cast_iron"].items()]
    return dict(match=match, frontage=frontage, columns=columns, upper_alignment=upper, comparisons=cases,
                pixel_check=pixels, trace_local_m=[rounded(tr(points[k])) for k in ("unpaid", "bend", "end")],
                clock_post_to_marker_m=round(abs(tr(clock)-mapped(hall.CLOCKS)), 2),
                side_pair_midpoint_m=rounded(side), side_pair_to_feed_m=round(abs(side-feed), 2),
                side_pair_to_osm_marker_m=round(abs(side-mapped(hall.MARKER)), 2),
                frontage_from_booth_m=dict(side=round((side-booth).imag, 2), feed=round((feed-booth).imag, 2)),
                grid_field_offsets_m=[round(v, 3) for v in offsets], boundary_way=hall.FENCE,
                retained_turnstiles=len(turns))
