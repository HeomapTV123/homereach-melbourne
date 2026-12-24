"""Locate possible placements of a council grade without treating surface heights as pavement."""
from __future__ import annotations

from collections import Counter, defaultdict
from itertools import product
import json
from math import hypot
from statistics import median
import struct
import subprocess
from tempfile import TemporaryDirectory
from pathlib import Path

import numpy as np
from pyproj import Transformer

from homereach.transport.gtfs import require, sha256_file
from routing_footscray_walks import PROJECT

DSM_SHA = "3ff26fb98073c7cd51c91c4087430c542db12193151a8abc9cc8c2112a720c86"
LAS_SHA = "55665c7701b45057731210d5f6cda8c7e69371aec79f8a110a04eb7ad3890b49"
# COM_E7.tif, upper left pixel corner from GDAL. The world file refers to the cell centre.
WEST, NORTH, PIXEL = 320835.96286127227, 5813198.306352929, 0.1
WINDOWS = (1, 3, 5, 7, 9, 11)
SHIFTS = tuple(product((-5, 0, 5), repeat=2))
# The LAS header uses MGA94 zone 55. Use the same numeric longitude and latitude
# for this proximity diagnostic only. No correction for the unknown map epoch.
MGA = Transformer.from_crs(4283, 28355, always_xy=True)
PROBES = (0, 5498, 9873, 27846, 28010, 28570, 30000, 32144, 35050, 38000, 40000, 42000, 44000, 46000, 48650)


def asset_extract(path, city):
    """Compare all records for this ID to the earlier, spatially filtered response."""
    data = json.loads(path.read_bytes())
    rows = data["results"]
    require(len(rows) == data["total_count"] == 24, "Incomplete or changed asset response.")
    existing = [r for r in city["sources"]["footpath-steepness"]["rows"] if r["mcc_id"] == 1388660]
    mapped, missing = [], []
    for row in rows:
        item = {key: row[key] for key in existing[0] if key != "geometry"}
        if row["geo_shape"] is None:
            missing.append(dict(**item, geo_point_2d=row["geo_point_2d"], geometry=None))
        else:
            mapped.append(dict(**item, geometry=row["geo_shape"]["geometry"]))

    def records(group):
        return Counter(json.dumps(r, sort_keys=True) for r in group)

    require(records(mapped) == records(existing), "Asset query changed the mapped fragments.")
    return dict(mapped_rows=len(mapped), without_shape=sorted(missing, key=json.dumps))


def trace(prior, nodes, projection=PROJECT):
    line = prior["walk"]
    distances = [line["from_gate_mm"][str(key)] for key in line["nodes"]]
    require(distances[0] == 0 and distances[-1] == line["total_mm"] and np.all(np.diff(distances) > 0),
            "Review the reference distances.")
    xs, ys = zip(*(projection.transform(*nodes[key]["point"]) for key in line["nodes"]))

    def xy(at):
        require(np.min(at) >= 0 and np.max(at) <= distances[-1], "Point beyond the gate or clocks.")
        return np.interp(at, distances, xs), np.interp(at, distances, ys)

    return xy


def cells(xy, at):
    x, y = xy(at)
    return np.column_stack((np.floor((NORTH - y) / PIXEL), np.floor((x - WEST) / PIXEL))).astype(int)


def placements(prior, nodes):
    """Enumerate integer millimetres, then coalesce starts with identical endpoint cells."""
    area = prior["municipal"]
    first, finish = area["from_gate_mm"], prior["walk"]["total_mm"]
    length = round(area["record_distance_m"] * 1000)
    require(first + area["coverage_mm"] == finish and 0 < length <= area["coverage_mm"], "Invalid grade extent.")
    xy = trace(prior, nodes)
    starts = np.arange(first, finish - length + 1)
    pairs = np.column_stack((cells(xy, starts), cells(xy, starts + length)))
    boundaries = np.flatnonzero((pairs[:-1] != pairs[1:]).any(axis=1)) + 1
    groups = [(int(starts[i]), int(starts[j - 1]), tuple(pairs[i, :2]), tuple(pairs[i, 2:]))
              for i, j in zip(np.r_[0, boundaries], np.r_[boundaries, len(pairs)], strict=True)]
    require(len({(a, b) for _, _, a, b in groups}) == len(groups), "Repeated endpoint cells on this walk.")
    return groups


def sample_cells(prior, nodes):
    """Keep only the cells used by the six window sizes and the endpoint shift tests."""
    groups = placements(prior, nodes)
    targets = {cell for _, _, a, b in groups for cell in (a, b)}
    targets.update(map(tuple, cells(trace(prior, nodes), PROBES)))
    wanted = set()
    for centres, shifts, radius in ((targets, [(0, 0)], max(WINDOWS) // 2), (groups[-1][2:], SHIFTS, 3)):
        for (i, j), (di, dj) in product(centres, shifts):
            for u, v in product(range(-radius, radius + 1), repeat=2):
                wanted.add((int(i + di + u), int(j + dj + v)))
    return sorted(wanted)


def raster_extract(path, prior, nodes):
    """Use GDAL only on request. The ordinary offline check needs no raster package."""
    require(sha256_file(path) == DSM_SHA, "Expected the original COM_E7.tif.")
    wanted = sample_cells(prior, nodes)
    rows, cols = zip(*wanted)
    top, left = min(rows), min(cols)
    h, w = max(rows) - top + 1, max(cols) - left + 1
    with TemporaryDirectory() as folder:
        out = Path(folder) / "surface.bin"
        subprocess.run(["gdal_translate", "-q", "-of", "ENVI", "-srcwin", str(left), str(top), str(w), str(h),
                        str(path), str(out)], check=True)
        data = np.fromfile(out, dtype=np.float32).reshape(h, w)
    runs = []
    for i, j in wanted:
        if not runs or runs[-1][0] != i or runs[-1][1] + len(runs[-1][2]) != j:
            runs.append([i, j, []])
        # Integer storage preserves the source float to within half a micrometre.
        runs[-1][2].append(round(float(data[i - top, j - left]) * 1_000_000))
    return runs


def cloud_extract(path, prior, nodes):
    """Read just the XYZ and class fields of the pinned, uncompressed LAS 1.2 tile."""
    require(sha256_file(path) == LAS_SHA, "Expected Tile_+016_+010.las.")
    with path.open("rb") as f:
        header = f.read(1551)
    start, _, fmt, stride, count = struct.unpack_from("<IIBHI", header, 96)
    require((start, fmt, stride) == (1551, 2, 26) and b"GDA94 / MGA zone 55 + EGM96 geoid height" in header,
            "Review LAS metadata.")
    scale = np.array(struct.unpack_from("<3d", header, 131))
    origin = np.array(struct.unpack_from("<3d", header, 155))
    records = np.memmap(path, dtype=[("xyz", "<i4", 3), ("skip", "u1", 3), ("classification", "u1"),
                                     ("unused", "u1", 10)], offset=start, mode="r", shape=count)
    x, y = trace(prior, nodes, MGA)(PROBES)
    coords = records["xyz"] * scale + origin
    local = ((coords[:, 0] >= x.min() - 1) & (coords[:, 0] <= x.max() + 1)
             & (coords[:, 1] >= y.min() - 1) & (coords[:, 1] <= y.max() + 1))
    nearby = coords[local]
    keep = np.zeros(len(nearby), dtype=bool)
    for a, b in zip(x, y, strict=True):
        keep |= np.hypot(nearby[:, 0] - a, nearby[:, 1] - b) <= 1
    return dict(horizontal="GDA94 / MGA zone 55", header_height="EGM96 geoid height", catalogue_height="AHD",
                scale=scale.tolist(), origin=origin.tolist(),
                points=[[*row["xyz"].tolist(), int(row["classification"]) & 31] for row in records[local][keep]])


def asset_review(prior, city, extra):
    area = prior["municipal"]
    mapped = [r for r in city["sources"]["footpath-steepness"]["rows"] if r["mcc_id"] == area["asset"]]
    missing = extra["without_shape"]
    require(len(mapped) == extra["mapped_rows"] == area["gradient_records"] and len(missing) == 3
            and all(r["geometry"] is None for r in missing), "Review asset coverage.")
    rows = mapped + missing
    fields = ("mcc_id", "distance", "deltaz", "gradepc", "rlmin", "rlmax", "grade1in")
    measures = {tuple(row[k] for k in fields) for row in rows}
    require(len(measures) == 1, "Contradictory section measurements.")
    asset, run, delta, grade, low, high, ratio = measures.pop()
    require(asset == 1388660 and run == area["record_distance_m"] == 20.08
            and delta == round(high - low, 2) == area["record_height_range_m"]
            and grade == round(100 * delta / run, 2) == area["record_grade_percent"]
            and ratio == area["record_one_in"], "Grade arithmetic or identity changed.")
    return dict(id=asset, records=len(rows), polygons=len(mapped), missing_polygons=len(missing),
                distinct_measurements=1, low_m=low, high_m=high, range_m=delta, distance_m=run, percent=grade)


def raster_values(runs, prior, nodes):
    raster = {}
    for i, j, values in runs:
        for k, value in enumerate(values):
            cell = (i, j + k)
            require(cell not in raster and type(value) is int, "Duplicate or invalid surface cell.")
            raster[cell] = value
    require(sorted(raster) == sample_cells(prior, nodes), "Unexpected raster coverage.")
    return raster


def height(raster, cell, width):
    i, j = cell
    radius = width // 2
    return median(raster[i + u, j + v] for u, v in product(range(-radius, radius + 1), repeat=2)) / 1_000_000


def sweep(groups, raster, asset):
    """Find every match at the record's precision, including those away from the finish."""
    windows = []
    length = round(1000 * asset["distance_m"])
    for width in WINDOWS:
        matches, level_matches = [], 0
        for lo, hi, a, b in groups:
            start, end = height(raster, a, width), height(raster, b, width)
            grade = 100 * abs(start - end) / asset["distance_m"]
            if round(grade, 2) == asset["percent"]:
                matches.append(dict(first_start_mm=lo, last_start_mm=hi, first_end_mm=lo + length,
                                    last_end_mm=hi + length, start_surface_m=start, end_surface_m=end))
            if sorted([round(start, 2), round(end, 2)]) == [asset["low_m"], asset["high_m"]]:
                level_matches += 1
        windows.append(dict(width_px=width, matching_pairs=matches, numeric_level_pair_matches=level_matches))
    return dict(first_start_mm=groups[0][0], last_start_mm=groups[-1][1],
                placements=sum(hi - lo + 1 for lo, hi, _, _ in groups),
                distinct_cell_pairs=len(groups), windows=windows)


def terminal_check(prior, nodes, raster, group):
    """Test one hypothesis with the clocks fixed and a grid of common translations."""
    _, start, first, last = group
    finish = prior["walk"]["total_mm"]
    x, y = trace(prior, nodes)([start, finish])
    shifts = []
    for dr, dc in SHIFTS:
        a, b = (height(raster, (i + dr, j + dc), 7) for i, j in (first, last))
        shifts.append(dict(east_mm=dc * 100, north_mm=-dr * 100, start_surface_m=a, end_surface_m=b,
                           apparent_drop_m=round(a - b, 6),
                           apparent_percent=round(100000 * (a - b) / (finish - start), 2)))
    return dict(start_mm=start, end_mm=finish, after_outline_mm=start - prior["rail_context"]["footprint_change_mm"],
                chord_mm=round(1000 * hypot(x[1] - x[0], y[1] - y[0])), shifts=shifts)


def profile(prior, nodes, raster, cloud):
    """Retain the range of unclassified points. Never average the two elevation products."""
    require(cloud["horizontal"] == "GDA94 / MGA zone 55" and cloud["header_height"] == "EGM96 geoid height"
            and cloud["catalogue_height"] == "AHD", "Review vertical reference evidence.")
    records = np.asarray(cloud["points"])
    require(records.ndim == 2 and records.shape[1] == 4 and np.all(records[:, 3] == 0),
            "Review point classifications.")
    xyz = records[:, :3] * cloud["scale"] + cloud["origin"]
    x, y = trace(prior, nodes, MGA)(PROBES)
    grid = cells(trace(prior, nodes), PROBES)
    stats = []
    for d, i, j, cell in zip(PROBES, x, y, grid, strict=True):
        local = xyz[np.hypot(xyz[:, 0] - i, xyz[:, 1] - j) <= 1, 2]
        require(len(local) > 0, "Missing nearby cloud points.")
        stats.append(dict(from_gate_mm=d, dsm_median_7px_m=height(raster, cell, 7), points=len(local),
                          las_low_m=round(float(min(local)), 3), las_high_m=round(float(max(local)), 3),
                          las_span_m=round(float(np.ptp(local)), 3)))
    return stats
