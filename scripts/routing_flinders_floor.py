"""Historical photo measurements in repeating floor-grid units, never lane widths."""
from __future__ import annotations

from itertools import pairwise
from math import isfinite
from pathlib import Path

import numpy as np

from homereach.transport.gtfs import require, sha256_file
from routing_flinders_tour import BASE, INDEX, _xml


def check_views(data, tour, directory=None):
    """Check the source inventory and, optionally, original local Metro cube faces."""
    scenes = data["scenes"]
    require(data["manual"] is True and data["capture_date"] is None and data["publisher"] == tour["publisher"]
            and data["base"] == BASE and data["index_sha256"] == INDEX
            and set(scenes) == set("C18 C21 C20 C37 C35 C36 C31 C30 C38 C34 C32".split()),
            "Review the location, date or scope of these manual observations.")
    root = _xml(Path(directory) / "index.xml", INDEX) if directory is not None else None
    hashes = set()
    for name, scene in scenes.items():
        tail = int(name[1:]) + 161
        sub = scene["directory"]
        require(sub == f"{name.lower()}_{tail}", "Unexpected tour directory.")
        if root is not None:
            image = root.find(f"scene[@name='pano{tail}']/image[@devices='desktop.or.html5']")
            require(image is not None and len(image) == 6, "Check desktop cube.")
        earlier = tour["scenes"].get(name, {}).get("faces", {})
        for f, digest in scene["faces"].items():
            require(f in set("01235") and earlier.get(f, digest) == digest and digest not in hashes,
                    "Duplicate or inconsistent photographic evidence.")
            hashes.add(digest)
            if root is not None:
                src = f"{sub}/html5/{f}.jpg"
                require(image[int(f)].get("url") == src and sha256_file(Path(directory) / src) == digest,
                        "Tour image or path changed.")
        for obs in (*scene.get("crossings", []), *scene.get("features", {}).values(), *scene.get("housings", [])):
            require(str(obs[0]) in scene["faces"], "Missing source image for observation.")
    return len(hashes)


def ray(obs):
    """Right/down coordinates on a unit-depth plane below a cube camera."""
    face, x, y = obs
    require(all(type(v) is int for v in obs) and 0 <= x < 2048 and 0 <= y < 2048
            and (face == 5 or (face in range(4) and y > 1024)), "Expected a floor point below the horizon.")
    u, v = (x - 1024) / 1024, (y - 1024) / 1024
    if face == 5:
        return complex(u, v)
    return complex(u, -1) * (1j ** face) / v


def project(h, point):
    x, y, w = h @ [point.real, point.imag, 1]
    require(w > 1e-6 and all(map(isfinite, (x, y, w))), "Invalid floor projection.")
    return complex(x / w, y / w)


def floor_fit(crossings):
    """Solve an eight-parameter homography for each view using grey floor crossings only."""
    src = [ray(obs[:3]) for obs in crossings]
    dst = [complex(*obs[3:]) for obs in crossings]
    require(len(set(src)) == len(set(dst)) == len(src) >= 6, "Need distinct floor controls.")
    equations = []
    for a, b in zip(src, dst):
        x, y = a.real, a.imag
        equations.extend([[x, y, 1, 0, 0, 0, -x * b.real, -y * b.real],
                          [0, 0, 0, x, y, 1, -x * b.imag, -y * b.imag]])
    values = [v for obs in crossings for v in obs[3:]]
    coef, _, rank, _ = np.linalg.lstsq(equations, values, rcond=None)
    h = np.append(coef, 1).reshape(3, 3)
    require(rank == 8 and np.linalg.det(h) > 0, "Singular or reflected grid.")
    error = max(abs(project(h, a) - b) for a, b in zip(src, dst))
    return h, error


def along(a, b, p):
    """Directed fraction and signed cross-track displacement in the input units."""
    require(a != b, "Cannot project onto a zero baseline.")
    v = (p - a) / (b - a)
    return v.real, v.imag * abs(b - a)


def housing_order(scene):
    """Count base points across face seams. The last group includes different-facing readers."""
    points = [ray(v) for v in scene["housings"]]
    require(len(points) == 14, "Check both groups of housings.")
    pos = [along(points[0], points[-1], p)[0] for p in points]
    require(all(a < b for a, b in pairwise(pos)), "Housing order changed.")
    return [round(x, 3) + 0.0 for x in pos]


def floor_review(data, prior):
    scenes = data["scenes"]
    require(prior["gate"]["gap_from_atms"] == 7 and prior["gate"]["visible_housings"] == 10,
            "Review the earlier ten-housing group.")
    order = {k: housing_order(scenes[k]) for k in ("C20", "C37")}
    fits, points = {}, {}
    for name in ("C18", "C21", "C37", "C35", "C36"):
        scene = scenes[name]
        h, error = floor_fit(scene["crossings"])
        fits[name] = dict(controls=len(scene["crossings"]), max_residual=round(error, 3))
        points[name] = {key: project(h, ray(obs)) for key, obs in scene["features"].items()}
        if name == "C37":
            for i in (1, 7, 8, 14):
                points[name][f"h{i}"] = project(h, ray(scene["housings"][i - 1]))

    checks = {}
    for a, b, names in (("C18", "C21", ("anz", "sticker")),
                        ("C37", "C35", ("column_a", "column_b", "yellow")),
                        ("C35", "C36", ("sticker", "machine", "bend", "bolt_n", "bolt_s"))):
        checks[f"{a}_{b}"] = {k: round(abs(points[a][k] - points[b][k]), 3) for k in names}

    paid, unpaid, exit_view = (points[k] for k in ("C21", "C37", "C36"))
    mouths = {}
    for name, p in (("paid", paid), ("unpaid", unpaid)):
        t, offset = along(p["h7"], p["h8"], p["mouth"])
        require(0 < t < 1, "Strip outside the two housing bases.")
        mouths[name] = dict(fraction_from_7=round(t, 3), offset=round(offset, 3))

    start, bend = unpaid["mouth"], exit_view["bend"]
    intervals = {}
    for name, group in (("C37", ("mouth", "strip_a", "strip_b")),
                        ("C35", ("strip_a", "strip_b", "bend")),
                        ("C36", ("strip_a", "strip_b", "bend"))):
        r = [along(start, bend, points[name][k]) for k in group]
        require(all(x[0] < y[0] for x, y in pairwise(r)), "Review order of ribbed strip observations.")
        intervals[name] = dict(start=round(r[0][0], 3), end=round(r[-1][0], 3),
                               max_offset=round(max(abs(d) for _, d in r), 3))
    overlap = [round(a["end"] - b["start"], 3) for a, b in pairwise(intervals.values())]
    require(min(overlap) > 0, "No overlap between sampled photo extents.")
    a, b = exit_view["bolt_n"], exit_view["bolt_s"]
    t, offset = along(a, b, exit_view["end"])
    require(0 < t < 1, "Check strip end relative to the bollards.")
    straight = {}
    for name in ("C35", "C36"):
        fraction, error = along(bend, exit_view["end"], points[name]["strip_c"])
        require(0 < fraction < 1, "Check the strip leaving the corner.")
        straight[name] = dict(fraction=round(fraction, 3), offset=round(error, 3))
    # Change detectors for this manual transcription, not accessibility thresholds.
    require(max(v["max_residual"] for v in fits.values()) < 0.1
            and max(max(group.values()) for group in checks.values()) < 0.2
            and max(v["max_offset"] for v in intervals.values()) < 0.1
            and max(abs(v["offset"]) for v in straight.values()) < 0.1
            and max(abs(x - y) for x, y in zip(order["C20"], order["C37"])) < 0.02,
            "Review the grid, housing order or common photo details.")
    result = dict(units="grey grid intervals, no assumed tile size", fits=fits,
                  shared_details=checks, relative_row_positions=order, strip_mouths=mouths,
                  diagonal_fractions=intervals, adjacent_overlaps=overlap, after_bend=straight,
                  strip_end_fraction_from_north=round(t, 3), strip_end_offset=round(offset, 3))
    return result, points
