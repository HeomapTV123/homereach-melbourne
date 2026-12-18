"""Compare a direct bus and a physical transfer using the same five-stop grid.

The new direct A--D service replaces only the preceding experiment's B--D
service in these new archives. Both feeders and the B_OUT--C service retain
their clocks. Three measured destination positions create a one-second win,
an exact tie, and a one-second loss for the direct journey.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

import routing_transfer_final_walk_fixture as prior


FIXTURE_ID = "homereach_direct_transfer_v1"
PROJECTION_ID = "homereach_direct_transfer_projection_v1"
FIXTURE_KIND = "direct_transfer"
SIDECAR_NAME = "direct-transfer-projections.json"
CIVIL_DEPARTURE, ORIGIN = prior.CIVIL_DEPARTURE, prior.ORIGIN
QUERY_WINDOW_SECONDS = prior.QUERY_WINDOW_SECONDS
MAX_TRIP_DURATION_MINUTES = prior.MAX_TRIP_DURATION_MINUTES
MAX_WALKING_SECONDS = prior.MAX_WALKING_SECONDS
ACCESS_SEARCH_SECONDS, EGRESS_SEARCH_SECONDS = prior.ACCESS_SEARCH_SECONDS, prior.EGRESS_SEARCH_SECONDS
STOP_COORDINATES = dict(prior.STOP_COORDINATES)
DESTINATIONS = (("direct_faster", .027266), ("tied", .027270), ("transfer_faster", .027275))
CASE_IDS = ("mixed", "same_day")
SOURCE_ZIP_SHA256 = {
    "mixed": "2049d1179b694fffaf845889137dfc844be87f5b332310d467862200395f715f",
    "same_day": "5960b0ca0e08217d5f134ae53078630d154c668614e12954680aa2bbe855498a",
}
sidecar_bytes, request_spec = prior.sidecar_bytes, prior.request_spec
_require, projection = prior._require, prior.projection


def _case(key):
    _require(type(key) is str and key in CASE_IDS, "Unknown direct-transfer case.")
    return dict(id=key, family=FIXTURE_KIND, civil_departure=CIVIL_DEPARTURE, projection_key=key)


def _files(key):
    return dict(key=key, fixture_kind=FIXTURE_KIND, case_id=key,
                source_name=f"direct-transfer-source-{key}.gtfs.zip",
                projected_name=f"direct-transfer-projected-{key}.gtfs.zip")


def _query_cases():
    return tuple(dict(_case(key), id=f"{key}_{label}", destination_lon=longitude)
                 for key in CASE_IDS for label, longitude in DESTINATIONS)


CASES = tuple(_case(key) for key in CASE_IDS)
SOURCE_FIXTURES = tuple(_files(key) for key in CASE_IDS)
QUERY_CASES = _query_cases()


def _source(key):
    _case(key)
    tables = prior._source(key)
    rows = {name: projection._rows(tables[name])
            for name in ("routes.txt", "trips.txt", "stop_times.txt", "shapes.txt")}
    route, = [row for row in rows["routes.txt"] if row["route_id"] == "INTERSTOP_ROUTE_BD"]
    route.update(route_id="INTERSTOP_ROUTE_AD", route_short_name="INTERSTOP_ROUTE_AD")
    trip, = [row for row in rows["trips.txt"] if row["trip_id"] == "INTERSTOP_BC_61"]
    trip.update(trip_id="INTERSTOP_DIRECT_AD", route_id="INTERSTOP_ROUTE_AD", shape_id="INTERSTOP_SHAPE_AD")
    for row in rows["stop_times.txt"]:
        if row["trip_id"] == "INTERSTOP_BC_61":
            row["trip_id"] = "INTERSTOP_DIRECT_AD"
            if row["stop_sequence"] == "1":
                row.update(stop_id="INTERSTOP_A", arrival_time="01:05:30", departure_time="01:05:30")
    for row in rows["shapes.txt"]:
        if row["shape_id"] == "INTERSTOP_SHAPE_BD":
            row["shape_id"] = "INTERSTOP_SHAPE_AD"
            if row["shape_pt_sequence"] == "1":
                row["shape_pt_lon"] = "0.0060000"
    for name, content in rows.items():
        tables[name] = projection._csv_like(tables[name], content)
    prior._version(tables, FIXTURE_ID + "-" + key)
    return tables


def _coverage(key):
    coverage = prior._coverage(key)
    cases = [case for case in QUERY_CASES if case["projection_key"] == key]
    for query, case in zip(coverage["queries"], cases, strict=True):
        query["id"] = case["id"]
    return coverage


def _archives(key):
    tables = _source(key)
    original = prior.interstop.projected_zip_bytes(tables)
    _require(hashlib.sha256(original).hexdigest() == SOURCE_ZIP_SHA256[key],
             "Direct-transfer generator differs from its reviewed source ZIP.")
    projected, ledger = prior.mixed._project(key + "_valid", tables, original)
    prior._version(projected, PROJECTION_ID + "-" + key)
    derived = prior.interstop.projected_zip_bytes(projected)
    ledger.update(case_id=key, projection_id=PROJECTION_ID, fixture_kind=FIXTURE_KIND,
        coverage=_coverage(key), projected_sha256=hashlib.sha256(derived).hexdigest(),
        projected_table_sha256=prior.interstop._table_hashes(projected))
    return original, derived, ledger


def expected_ledger(key):
    """Reconstruct all four original service dates and the projected clocks."""
    return _archives(key)[2]


def _inventory(work):
    _require(work.is_dir() and not work.is_symlink(), "Expected a regular direct-transfer workspace.")
    _require(CASE_IDS == ("mixed", "same_day") == tuple(SOURCE_ZIP_SHA256)
             and CASES == tuple(_case(key) for key in CASE_IDS)
             and SOURCE_FIXTURES == tuple(_files(key) for key in CASE_IDS)
             and DESTINATIONS == (("direct_faster", .027266), ("tied", .027270), ("transfer_faster", .027275))
             and QUERY_CASES == _query_cases(), "Changed direct-transfer input inventory.")
    files, ledgers = {}, {}
    for item in SOURCE_FIXTURES:
        original, projected, ledgers[item["key"]] = _archives(item["key"])
        files[item["source_name"]], files[item["projected_name"]] = original, projected
    files[SIDECAR_NAME] = sidecar_bytes(ledgers)
    return files, ledgers


def write_fixtures(work: Path):
    """Write only new files after validating the complete two-feed inventory."""
    work = Path(work)
    files, _ = _inventory(work)
    for name, raw in files.items():
        with (work / name).open("xb") as handle:
            handle.write(raw)
    return tuple(files)


def verify_inputs(work: Path):
    """Require exact staged archives and sidecar before a native query runs."""
    work = Path(work)
    files, ledgers = _inventory(work)
    for name, expected in files.items():
        path = work / name
        _require(path.is_file() and not path.is_symlink(), "Missing or irregular direct-transfer input: " + name)
        with path.open("rb") as handle:
            _require(handle.read(len(expected) + 1) == expected, "Changed direct-transfer input: " + name)
    return ledgers
