"""Historical Flinders Street fare line. Local references never become gate IDs."""
from __future__ import annotations

from cmath import phase, rect
from itertools import chain, pairwise, product
from math import isfinite, radians
from statistics import mean, median

from shapely.geometry import LineString

from homereach.transport.gtfs import require
import routing_flinders_architecture as arch
import routing_flinders_concourse as hall
from routing_flinders_facade import Frame, validate_city
from routing_flinders_floor import along, floor_fit, floor_review, project, ray
from routing_flinders_tactile import cube_position

# The long run has a rail between housings 10 and 11. Test its two parts separately.
SECTIONS = (("H", 1, 10), ("H", 11, 14), ("M", 1, 5), ("B", 1, 5))
OPPOSITE_VIEWS = {"H7-H8": ("C20", "C37"), "H13-H14": ("C20", "C37"),
                  "M1-M2": ("C20", "C38"), "B4-B5": ("C22", "C30")}
FACES = {"straight": (72, 73), "angled": (74, 75), "clocks": (76, 1)}


def sheet_review(record):
    pages = record["pages"]
    ids = list(chain.from_iterable(pages[k] for k in ("2", "3", "4")))
    require(record["id"] == "P33487" and record["scope"] == "Degraves upgrade" and set(pages) == {"2", "3", "4"}
            and record["issue"] == "2021-11-29" and len(set(ids)) == len(ids) == 35
            and ids == sorted(ids) and all(k in ids for k in ("A0551", "A1010", "A2002", "A2003")),
            "Review architectural drawing index.")
    return dict(permit=record["id"], listed_sheets=len(ids), scope=record["scope"],
                reviewed_sheet_content=False, swanston_lane_schedule_verified=False)


def calibration(drawing):
    """A scale check from room annotations. Never measure lane width from a drawing."""
    readings = []
    seen = set()
    for room, axis, feet, inches, start, end in drawing["rooms"]:
        require((room, axis) not in seen and axis in ("x", "y") and feet > 0 and 0 <= inches < 12
                and 0 <= start < end < drawing["size"][("x", "y").index(axis)], "Invalid dimension.")
        seen.add((room, axis))
        readings.append((feet * 12 + inches) * 0.0254 / (end - start))
    require(seen == {(2, "x"), (2, "y"), (8, "x"), (8, "y"), (15, "x")}
            and max(readings) / min(readings) < 1.05, "Recheck dimension readings.")
    return readings


def supports(views, city_obs, data):
    """Fit A and B as before. Keep both sightings of C out of the registration."""
    posts, _, rims, _ = arch.measurements(views, city_obs)
    a, b = [arch.circle(rims["C35"][k] + rims["C37"][k])[0] for k in "AB"]
    third = {}
    for name, count in (("C36", 10), ("C35", 8)):
        scene = views["scenes"][name]
        pixels = data["c_rims"][name]
        require(len(pixels) == count and "3" in scene["faces"] and all(p[0] == 3 for p in pixels),
                "Missing third support arc.")
        h, _ = floor_fit(scene["crossings"])
        third[name] = arch.circle([project(h, ray(p)) for p in pixels])[0]
    return a, b, third, posts


def register(drawing, a, b, third):
    """Floor grid and image both have downward y. Preserve handedness here."""
    marks = drawing["supports"]
    require(len(marks) == 3 and all(0 <= x < drawing["size"][0] and 0 <= y < drawing["size"][1]
                                    for x, y in marks), "Invalid plan points.")
    u, v, w = [complex(*p) for p in marks]
    require(a != b and u != v, "Collapsed support baseline.")

    def pixel(z):
        return u + (z - a) / (b - a) * (v - u)

    errors = {k: round(abs(pixel(z) - w), 2) for k, z in third.items()}
    reverse = abs(v + (third["C36"] - a) / (b - a) * (u - v) - w)
    require(max(errors.values()) < 7 and reverse > 100, "Review third support or A/B order.")
    return dict(ab_px=round(abs(v-u), 2), predicted_c_px={k: arch.rounded(pixel(z)) for k, z in third.items()},
                third_error_px=errors, reversed_error_px=round(reverse, 2)), pixel


def check_boundary(args, saved, paths, data):
    prior, views, _, extra, _, nodes, fence, _ = args
    a, b, third, samples = supports(views, saved["observations"], data)
    first, pixel = register(data["first"], a, b, third)
    other, _ = register(data["concourse"], a, b, third)
    readings = calibration(data["first"])
    scale = median(readings)
    dimensions = dict(m_per_pixel=[round(v, 6) for v in readings], median_m_per_pixel=round(scale, 6),
                      ab_check_m=round(first["ab_px"] * scale, 2))

    # None of the four historical post feet, indoor POIs or OSM barrier nodes set the fit.
    nodes = hall.landmarks(extra, nodes)
    frame = Frame(nodes)
    city_posts, _ = validate_city(saved["city"], paths, frame)
    city = data["city"]
    require(city["vertex_index"] == 1 and city["objectid"] == "1146", "Check clocks frontage.")
    tier = saved["city"]["tiers"]["1146"]
    coords = dict(enumerate(tier["vertices"], tier["start"]))
    coords[1] = city["lon_lat"]
    segments = {}
    for key, ids in FACES.items():
        pair = data["first"]["facade_pairs"][key]
        require(len(pair) == 2, "Need both ends of the frontage.")
        segments[key] = [(complex(*p), frame(coords[i])) for p, i in zip(pair, ids, strict=True)]

    _, positions = floor_review(views, prior)
    row, door = positions["C37"], positions["C36"]
    points = dict(opening=(row["mouth"] + positions["C21"]["mouth"])/2, unpaid=row["mouth"],
                  bend=door["bend"], end=door["end"])
    boundary = LineString([arch.pair(frame(nodes[n]["point"])) for n in fence])
    turns = [frame(n["point"]) for n in nodes.values() if n["tags"].get("barrier") == "turnstile"]
    comparisons = []
    # Three omitted-frontage checks and one fixed-scale fit in addition to the all-corner fit.
    for omit in ("none", *FACES, "fixed_scale"):
        controls = [pair for k, group in segments.items() if k != omit for pair in group]
        src, dst = zip(*controls, strict=True)
        rms, mpp, transform = arch.fit(src, dst)
        use_scale = scale if omit == "fixed_scale" else mpp
        if omit == "fixed_scale":
            transform = rescale(transform, sum(dst)/len(dst), scale/mpp)
            rms = mean(abs(transform(p)-q)**2 for p, q in controls)**0.5

        def locate(z, model=transform):
            return model(pixel(z))

        opening, distance, trace, hit = arch.conflict(locate, points, boundary)
        crossing = complex(hit.x, hit.y) if hit.geom_type == "Point" and not hit.is_empty else None
        post_errors = [abs(locate(z)-city_posts[k]) for z, k in zip(samples, arch.POST_ORDER, strict=True)]
        name = "all_corners" if omit == "none" else ("omit_" + omit if omit in FACES else omit)
        comparisons.append(dict(fit=name,
                                controls=len(controls), metres_per_px=round(use_scale, 6),
                                facade_rms_m=round(rms, 3), post_errors_m=[round(x, 2) for x in post_errors],
                                opening_local_m=arch.rounded(opening), opening_to_fence_m=round(distance, 2),
                                unpaid_crosses_fence=trace.crosses(boundary),
                                crossing_local_m=arch.rounded(crossing) if crossing is not None else None,
                                crossing_to_turnstile_m=round(min(abs(crossing-z) for z in turns), 2)
                                if crossing is not None else None))
    return dict(plans=dict(first=first, concourse=other), dimensions=dimensions, comparisons=comparisons,
                opening_px=arch.rounded(pixel(points["opening"])),
                unpaid_trace_px=[arch.rounded(pixel(points[k])) for k in ("unpaid", "bend", "end")])


def rescale(transform, centre, ratio):
    """Hold the target centroid and rotation fixed when testing the room scale."""
    return lambda point: centre + (transform(point)-centre) * ratio


def spacing(samples):
    """Compare relative pitches within a single run. Endpoints refer to base centres."""
    pts = [ray(obs) for obs in samples]
    fractions = [along(pts[0], pts[-1], p)[0] for p in pts]
    gaps = [b - a for a, b in pairwise(fractions)]
    require(min(gaps) > 0 and all(isfinite(g) for g in gaps), "Broken housing order.")
    return fractions, gaps


def azimuth_fraction(left, right, horizontal):
    """Compare horizontal directions across a cube seam. Height is not a floor coordinate."""
    origin = ray(left)
    span = phase(ray(right)/origin)
    require(0 < abs(span) < 1.57, "Ambiguous bearing span.")
    # Horizontal tour angles start on face zero, pointing along negative imaginary y.
    return phase(rect(1, radians(horizontal)) * -1j / origin) / span


def bearing_test(left, right, horizontal, shift):
    """Change only horizontal picks. Vertical changes cannot alter a side-face azimuth."""
    def move(p, sign):
        return [p[0], p[1]+sign*shift, p[2]]

    fractions = [azimuth_fraction(move(left, a), move(right, b), horizontal)
                 for a, b in product((-1, 1), repeat=2)]
    return all(0 < f < 1 for f in fractions)

def inventory(views, tour, data):
    rows = {"H": {name: views["scenes"][name]["housings"] for name in ("C20", "C37")},
            **data["rows"]}
    expected = {"H": (14, {"C20", "C37"}), "M": (5, {"C20", "C38", "C30"}), "B": (5, {"C22", "C30"})}
    faces = {f"{c}/{face}" for src in (views, tour) for c, s in src["scenes"].items() for face in s["faces"]}
    faces.add("C22/2")
    require(rows.keys() == expected.keys() and list(data["directions"]) == ["H", "M", "B"],
            "Review the three groups.")
    for key, (count, scenes) in expected.items():
        require(rows[key].keys() == scenes, "Missing opposite view.")
        for name, samples in rows[key].items():
            require(len(samples) == count, "Missing housing base.")
            require(all(f"{name}/{p[0]}" in faces for p in samples), "Unrecorded cube face.")
    labels = [key+str(i+1) for key, (count, _) in expected.items() for i in range(count)]
    rails = {f"{a}-{b}" for a, b, _, _ in data["rails"]}
    require(len(data["rails"]) == 3 and rails == {"H10-H11", "H14-M1", "M5-B1"}
            and all(set(refs) <= faces and len(set(refs)) == 2 for _, _, *refs in data["rails"]),
            "Recheck rail observations before interpreting gaps.")
    intervals = {f"{a}-{b}": "unclassified" for a, b in pairwise(labels)}
    for name in rails:
        intervals[name] = "rail"

    groups, markers = {}, {}
    for key, first, last in SECTIONS:
        stats = {}
        winner = None
        for camera, samples in rows[key].items():
            fractions, gaps = spacing(samples[first-1:last])
            largest = gaps.index(max(gaps)) + first
            require(gaps.count(max(gaps)) == 1 and (winner is None or winner == largest),
                    "Largest relative pitch disagrees across views.")
            winner = largest
            stats[camera] = dict(base_fractions=[round(x, 4) + 0.0 for x in fractions],
                                 largest_to_median=round(max(gaps) / median(gaps), 3))
        name = f"{key}{winner}-{key}{winner+1}"
        require(name in data["marker_views"] and intervals[name] == "unclassified",
                "Review operator markers against the widest pitch.")
        groups[f"{key}{first}-{key}{last}"] = dict(candidate=name, views=stats)
        markers[name] = {}
        require(name in OPPOSITE_VIEWS and set(data["marker_views"][name]) == set(OPPOSITE_VIEWS[name]),
                "Check the sides of the housing group.")
        for camera in OPPOSITE_VIEWS[name]:
            code = data["marker_views"][name][camera]
            scene = tour["scenes"][camera]
            label, h, v = scene["markers"][str(code)]
            face, xy = cube_position(h, v)
            left, right = rows[key][camera][winner-1:winner+1]
            f = azimuth_fraction(left, right, h)
            require(label == "Wide Barrier" and str(face) in scene["faces"] and 0 < f < 1,
                    "Review the marker near the two housings.")
            markers[name][camera] = dict(tour_hotspot=code, face=face, pixel=xy,
                                         bearing_fraction=round(f, 3), strictly_between=0 < f < 1,
                                         stable_2px=bearing_test(left, right, h, 2),
                                         stable_5px=bearing_test(left, right, h, 5))
        intervals[name] = "wide_candidate"
    ids = {r["tour_hotspot"] for pair in markers.values() for r in pair.values()}
    available = {int(code) for row in rows.values() for camera in row
                 for code, item in tour["scenes"][camera]["markers"].items() if item[0] == "Wide Barrier"}
    require(ids == available and len(ids) == 8 and data["marker_views"].keys() == markers.keys(),
            "Review repeated or missing tour annotations.")
    return dict(housing_counts={k: v[0] for k, v in expected.items()}, intervals=intervals,
                sections=groups, markers=markers, non_rail_intervals=len(intervals)-len(rails))


def review(args, saved, paths, data):
    require(data["manual_review"] is True and data["drawing_dates"] is data["photo_capture_date"] is None
            and data["first"]["size"] == [3000, 500] and data["concourse"]["size"] == [1750, 600],
            "Reassess the historical evidence if its date changes.")
    return dict(index=sheet_review(data["permit"]), **check_boundary(args, saved, paths, data),
                **inventory(args[1], args[2], data))
