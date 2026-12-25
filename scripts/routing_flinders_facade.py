"""Municipal evidence for two faces of the Flinders Street station building."""
from __future__ import annotations

from collections import Counter
from itertools import pairwise
import json
from math import acos, degrees
from pathlib import Path
import struct
from urllib.parse import urlencode

import numpy as np
from shapely.geometry import shape

from homereach.transport.gtfs import require, sha256_file
from routing_flinders_concourse import GATE, MARKER, PROJECT
from routing_flinders_gradient import LAS_SHA, MGA

CITY = "https://data.melbourne.vic.gov.au/api/explore/v2.1/catalog/datasets/"
FURNITURE = "street-furniture-including-bollards-bicycle-rails-bins-drinking-fountains-horse-"
BUILDINGS = "2023-building-footprints"
BOX = "144.96691 -37.81808,144.96752 -37.81808,144.96752 -37.81753,144.96691 -37.81753,144.96691 -37.81808"
CAST = "Bollard - Cast Iron Bollard"
CREDIT = "City of Melbourne, Street furniture, 2023 Building Footprints, Footpaths and 3D Point Cloud 2018, CC BY 4.0."


class Frame:
    """Local metric axes from the earlier comparison. X points from G1 to the marker."""

    def __init__(self, nodes, projection=PROJECT):
        self.projection = projection
        self.origin, end = (complex(*projection.transform(*nodes[n]["point"])) for n in (GATE, MARKER))
        require(abs(end - self.origin) > 1, "Review map axes.")
        self.unit = (end - self.origin) / abs(end - self.origin)

    def local(self, z):
        return (z - self.origin) / self.unit

    def __call__(self, lonlat):
        return self.local(complex(*self.projection.transform(*lonlat)))

    def lonlat(self, z):
        p = self.origin + z * self.unit
        return [round(i, 5) for i in self.projection.transform(p.real, p.imag, direction="INVERSE")]


def url(dataset, field):
    where = f"intersects({field},geom'POLYGON(({BOX}))')"
    return CITY + dataset + "/records?" + urlencode(dict(where=where, limit=100))


def _records(path, key):
    raw = json.loads(Path(path).read_bytes())
    rows = raw["results"]
    require(len({r[key] for r in rows}) == len(rows) == raw["total_count"] <= 100,
            "Truncated or duplicate municipal response.")
    return rows


def extract_city(folder):
    """Select all cast-iron candidates in the search box and adjacent station tier vertices."""
    furniture = _records(Path(folder) / "furniture.json", "assetid")
    buildings = _records(Path(folder) / "buildings.json", "objectid")
    bollards = [r for r in furniture if r["type"] == "Bollard"]
    fields = ("modelno", "colourscheme", "installationdate", "evaluationdate", "locationdescription")
    points = {}
    for r in sorted(bollards, key=lambda row: row["assetid"]):
        if r["description"] == CAST:
            ll = r["json_geometry"]["geometry"]["coordinates"]
            require(ll == [r["geo_point_2d"][k] for k in ("lon", "lat")], "Municipal point fields disagree.")
            points[r["assetid"]] = dict(point=ll, grid_fields=[float(r[k]) for k in ("easting", "northing")],
                                        **{k: r[k] for k in fields})
    tiers = {}
    for key, first, last in (("1139", 28, 32), ("1146", 71, 78), ("1148", 10, 13)):
        require(key in {r["objectid"] for r in buildings}, "Station tier missing.")
        r = next(r for r in buildings if r["objectid"] == key)
        poly = r["geo_shape"]["geometry"]
        require(poly["type"] == "Polygon" and r["structure_id"] == "804817", "Different station structure.")
        elevations = [r["footprint_min_elevation"], r["footprint_max_elevation"]]
        tiers[key] = dict(captured=r["date_captured"], elevations=elevations, start=first,
                          vertices=poly["coordinates"][0][first:last+1])
    return dict(furniture_url=url(FURNITURE, "geo_point_2d"), buildings_url=url(BUILDINGS, "geo_shape"),
                furniture_rows=len(furniture), building_rows=len(buildings),
                bollards=dict(sorted(Counter(r["description"] for r in bollards).items())),
                cast_iron=points, structure_id="804817", tiers=tiers)


def validate_city(city, surface, frame):
    require(city["furniture_url"] == url(FURNITURE, "geo_point_2d")
            and city["buildings_url"] == url(BUILDINGS, "geo_shape")
            and city["furniture_rows"] == 76 and city["building_rows"] == 9
            and city["bollards"] == {CAST: 4, "Security Bollard - Flinders Street Station": 49}
            and len(city["cast_iron"]) == 4, "Review the municipal search and all candidate posts.")
    points = {}
    for key, r in city["cast_iron"].items():
        require(r["modelno"] == "200401-016" and r["colourscheme"] == "Dark Brunswick Green"
                and r["locationdescription"].startswith("Flinders Street Railway Station,"),
                "Review cast-iron post identity.")
        points[int(key)] = frame(r["point"])
    require(len(set(points.values())) == 4, "Duplicated bollard position.")
    tiers = city["tiers"]
    require(city["structure_id"] == "804817" and set(tiers) == {"1139", "1146", "1148"}
            and all(t["captured"] == "20230511" for t in tiers.values())
            and tiers["1146"]["elevations"] == [10.4, 15.2], "Review the 2023 structure.")
    mid = tiers["1146"]["vertices"]
    require([tiers[k]["start"] for k in ("1139", "1146", "1148")] == [28, 71, 10]
            and len(mid) == 8 and mid[:4] == tiers["1148"]["vertices"][::-1]
            and mid[3:] == tiers["1139"]["vertices"], "Footprint tiers disagree along the frontage.")
    rows = surface["sources"]["footpaths"]["rows"]
    faces = [shape(r["geometry"]) for r in rows if str(r["mcc_id"]) == "1388660"]
    require(len(faces) == 1 and faces[0].geom_type == "MultiPolygon" and len(faces[0].geoms) == 1,
            "Check the footpath around the two openings.")
    street = list(faces[0].geoms[0].exterior.coords)
    edges = {"side": (street[9:11], mid[1:3]), "angled": (street[13:15], mid[3:5])}
    return points, {name: [[frame(p) for p in pair] for pair in lines] for name, lines in edges.items()}


def edge_test(posts, edges):
    """Compare pair directions modulo 180 degrees. Keep all distances in plan."""
    p, q = posts
    v = q - p
    result = dict(separation_m=round(abs(v), 3))
    for key, (a, b) in zip(("footpath", "building"), edges, strict=True):
        require(min(abs(b - a), abs(v)) > 0, "Degenerate frontage.")
        w = (b - a) / abs(b - a)
        along = [(z - a) / w for z in posts]
        angle = degrees(acos(min(1., abs((v / w).real) / abs(v))))
        result[key] = dict(angle_deg=round(angle, 2), length_m=round(abs(b - a), 2),
                           perpendicular_m=[round(abs(z.imag), 2) for z in along],
                           within_span=all(0 < z.real < abs(b - a) for z in along))
    return result


def extract_cloud(path, nodes):
    """Retain unclassified upper-level samples only. Keep native LAS heights separate from AHD."""
    require(sha256_file(path) == LAS_SHA, "Expected the original 2018 station LAS tile.")
    with Path(path).open("rb") as stream:
        header = stream.read(1551)
    start, _, fmt, stride, count = struct.unpack_from("<IIBHI", header, 96)
    require((start, fmt, stride) == (1551, 2, 26) and b"GDA94 / MGA zone 55 + EGM96 geoid height" in header,
            "Check LAS coordinate references.")
    scale, offset = (np.array(struct.unpack_from("<3d", header, i)) for i in (131, 155))
    records = np.memmap(path, dtype=[("xyz", "<i4", 3), ("skip", "u1", 3), ("cls", "u1"), ("rest", "u1", 10)],
                        offset=start, mode="r", shape=count)
    xyz = records["xyz"] * scale + offset
    # Use the same numeric map longitude and latitude on the MGA94 grid for proximity only.
    z = Frame(nodes, MGA).local(xyz[:, 0] + 1j * xyz[:, 1])
    keep = ((-20 <= z.real) & (z.real < -5) & (6 <= z.imag) & (z.imag < 13)
            & (18 <= xyz[:, 2]) & (xyz[:, 2] < 24))
    require(np.all((records["cls"][keep] & 31) == 0), "Check LAS classifications.")
    return dict(sha256=LAS_SHA, scale=scale.tolist(), offset=offset.tolist(), classification=0,
                horizontal="GDA94 / MGA zone 55", file_height="EGM96", catalogue_height="AHD",
                points=records["xyz"][keep].tolist())


def upper_alignment(cloud, nodes, centres):
    require(cloud["sha256"] == LAS_SHA and cloud["classification"] == 0 and cloud["file_height"] == "EGM96"
            and cloud["catalogue_height"] == "AHD", "Review the cloud and height references.")
    xyz = np.asarray(cloud["points"]) * cloud["scale"] + cloud["offset"]
    p = Frame(nodes, MGA).local(xyz[:, 0] + 1j * xyz[:, 1])
    require(np.all((-20 <= p.real) & (p.real < -5) & (6 <= p.imag) & (p.imag < 13)
                   & (18 <= xyz[:, 2]) & (xyz[:, 2] < 24)), "Upper sample outside the selected window.")
    fits = []
    for low, high in ((18, 24), *pairwise(range(18, 25, 2))):
        pts = p[(xyz[:, 2] >= low) & (xyz[:, 2] < high)]
        bins = [pts.imag[np.floor(pts.real) == i] for i in range(-20, -5)]
        require(all(len(b) for b in bins), "Missing upper-level sample band.")
        ys = np.array([np.median(b) for b in bins])
        xs = np.arange(-19.5, -5, 1)
        slope, intercept = np.polyfit(xs, ys, 1)
        gaps = {k: round(float(abs(z.imag - slope*z.real - intercept) / np.hypot(1, slope)), 2)
                for k, z in centres.items()}
        fits.append(dict(z_range=[low, high], count=len(pts), slope=round(float(slope), 5),
                         intercept=round(float(intercept), 4), column_to_line_m=gaps))
    return fits
