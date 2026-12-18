"""Six fictional timetables for a four-stop boarding-time boundary experiment.

Only the second bus clocks and feed version vary from each corresponding
positive interstop source. No street connections or walking costs are supplied.
The earlier source whitelists and projection files remain independent.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import routing_interstop_transfer_fixture as interstop
import routing_service_day_projection as projection


FIXTURE_ID = "homereach_boarding_boundary_v1"
PROJECTION_ID = "homereach_boarding_boundary_projection_v1"
FIXTURE_KIND = "boarding_boundary"
SIDECAR_NAME = "boarding-boundary-projections.json"
CIVIL_DEPARTURE = "2026-10-14T01:00:00"
ORIGIN = interstop.ORIGIN
DESTINATION = interstop.DESTINATION
WALKING_CONTROLS = tuple(dict(control) for control in interstop.WALKING_CONTROLS)
projected_zip_bytes = interstop.projected_zip_bytes
sidecar_bytes = interstop.sidecar_bytes
_require = interstop._require

# Original Wednesday clocks at B_OUT. Both source families retain the same
# 300-second second ride and the same 01:10 civil arrival at B_IN.
_DEPARTURES = {"59": "01:22:06", "60": "01:22:07", "61": "01:22:08"}
_TEMPLATES = {"mixed": "mixed_day_transfer", "same_day": "same_day_transfer"}
_CASE_IDS = tuple(f"{family}_gap_{gap}" for family in _TEMPLATES for gap in _DEPARTURES)

# The exact deterministic source ZIP is pinned, including every table and
# its metadata. Unknown archives never have to be decompressed.
SOURCE_ZIP_SHA256 = {
    "mixed_gap_59": "a49ab0d9797a387501aea6447fdde5c1bd8043f079a5e0b8483409a42be6012e",
    "mixed_gap_60": "6eafd2b2b4ba91204b7e584bc4ba2fb7777c757faa68324dc795db13be156f8b",
    "mixed_gap_61": "b836118cd552c1b75ee72db3b5aea92c29ecc5eabce6fb4057a570796cc0e611",
    "same_day_gap_59": "126cab93d7710e953c43290ab087d3b3a1bf2b10a80b3e5afecb4080cfdd0fd0",
    "same_day_gap_60": "db9c0c5d64676596b8538e6705c5a5cb0c5cae39c62c8e304e1c3fac3bbe5ef4",
    "same_day_gap_61": "695198a407c619ea07025be94063152fd16b09546b1578c0303c2aa55af6f3ba",
}


def _case(key):
    _require(type(key) is str and key in _CASE_IDS, "Unknown boarding boundary case.")
    return {"id": key, "family": FIXTURE_KIND, "civil_departure": CIVIL_DEPARTURE, "projection_key": key}


def _files(key):
    return {"key": key, "fixture_kind": FIXTURE_KIND, "case_id": key,
            "source_name": f"source-{key}.gtfs.zip", "projected_name": f"projected-{key}.gtfs.zip"}


CASES = tuple(_case(key) for key in _CASE_IDS)
SOURCE_FIXTURES = tuple(_files(key) for key in _CASE_IDS)


def gtfs_tables(case: dict) -> dict[str, bytes]:
    """Build a fresh copy of the original two-ride timetable for this case."""
    _require(type(case) is dict and all(type(value) is str for value in case.values())
             and case == _case(case.get("id")), "Altered boarding boundary case.")
    family, gap = case["id"].split("_gap_")
    template = next(item for item in interstop.CASES if item["id"] == _TEMPLATES[family])
    tables = interstop.gtfs_tables(template)
    times = projection._rows(tables["stop_times.txt"])
    departing = _DEPARTURES[gap]
    arriving = projection._clock(projection._seconds(departing) + 300)
    for row, clock in zip(times[2:], (departing, arriving), strict=True):
        _require(row["trip_id"] == "INTERSTOP_BC", "Unexpected second bus in interstop template.")
        row.update(arrival_time=clock, departure_time=clock)
    tables["stop_times.txt"] = projection._csv_like(tables["stop_times.txt"], times)
    feed, = projection._rows(tables["feed_info.txt"])
    feed["feed_version"] = FIXTURE_ID + "-" + case["id"]
    tables["feed_info.txt"] = projection._csv_like(tables["feed_info.txt"], [feed])
    return tables


def _source_bytes(tables, key):
    # No calendar exceptions in this family, so the source and projected
    # archives share the same eight-member deterministic serializer.
    raw = projected_zip_bytes(tables)
    _require(interstop._digest(raw) == SOURCE_ZIP_SHA256[key],
             "Boarding boundary generator differs from the reviewed source ZIP.")
    return raw


def write_gtfs(path: Path, case: dict) -> None:
    tables = gtfs_tables(case)
    raw = _source_bytes(tables, case["id"])
    with Path(path).open("xb") as handle:
        handle.write(raw)


def _check_axis():
    days = ("2026-10-12", "2026-10-13", "2026-10-14", "2026-10-15")
    _require(projection.ANCHOR_DATE == interstop.ANCHOR_DATE == "2026-10-13"
             and projection.SOURCE_DATES == interstop.SOURCE_DATES == days
             and projection.TIMEZONE == interstop.TIMEZONE == "Australia/Melbourne"
             and projection.MAX_SOURCE_SECONDS == 118_020 and interstop.MAX_SOURCE_SECONDS == 90_600
             and interstop.CIVIL_DEPARTURE == CIVIL_DEPARTURE
             and interstop.QUERY_WINDOW_SECONDS == 360 and interstop.MAX_TRIP_DURATION_MINUTES == 30,
             "Boarding boundary requires the reviewed calendar and query axis.")
    projection._verify_fixed_timezone()


def prepare_projection(source: Path, *, case_id: str, fixture_kind: str = FIXTURE_KIND) -> tuple[dict, dict]:
    """Verify the supplied archive before projecting the two active rides."""
    _require(type(fixture_kind) is str and fixture_kind == FIXTURE_KIND,
             "Expected the boarding boundary fixture family.")
    _check_axis()
    source = Path(source)
    tables = gtfs_tables(_case(case_id))
    original = _source_bytes(tables, case_id)
    _require(interstop._read_source(source) == original, "Unexpected boarding boundary source ZIP.")
    maximum = max(projection._seconds(row[field]) for row in projection._rows(tables["stop_times.txt"])
                  for field in ("arrival_time", "departure_time"))
    _require(maximum <= interstop.MAX_SOURCE_SECONDS, "Source clock exceeds 25:10:00.")
    decisions, calendars = projection._calendar_projection(tables)
    instances, trips, times = projection._trip_projection(tables, decisions)
    _require(len(trips) == len({row["trip_id"] for row in trips}) == 2 and len(times) == 4,
             "Expected two distinct active bus trips with two stops each.")
    feed, = projection._rows(tables["feed_info.txt"])
    feed.update(feed_start_date="20261013", feed_end_date="20261013", feed_version=PROJECTION_ID + "-" + case_id)
    projected = tables.copy()
    for name, rows in (("calendar.txt", calendars), ("trips.txt", trips),
                       ("stop_times.txt", times), ("feed_info.txt", [feed])):
        projected[name] = projection._csv_like(tables[name], rows)
    audit = {
        "schema_version": 1, "projection_id": PROJECTION_ID, "fixture_kind": FIXTURE_KIND, "case_id": case_id,
        "source_sha256": interstop._digest(original), "source_table_sha256": interstop._table_hashes(tables),
        "projected_sha256": interstop._digest(projected_zip_bytes(projected)),
        "projected_table_sha256": interstop._table_hashes(projected),
        "anchor_date": interstop.ANCHOR_DATE, "timezone": interstop.TIMEZONE,
        "source_dates": list(interstop.SOURCE_DATES), "max_source_seconds": maximum,
        "calendar_decisions": decisions, "instances": instances, "coverage": interstop._coverage(case_id),
        "original_source_unchanged": True, "production_ready": False,
    }
    _require(interstop._read_source(source) == original, "Boarding boundary source changed during projection.")
    return projected, audit


def project_fixture(source: Path, destination: Path, *, case_id: str, fixture_kind: str = FIXTURE_KIND) -> dict:
    tables, audit = prepare_projection(source, case_id=case_id, fixture_kind=fixture_kind)
    with Path(destination).open("xb") as handle:
        handle.write(projected_zip_bytes(tables))
    _require(interstop._digest(interstop._read_source(Path(source))) == audit["source_sha256"],
             "Boarding boundary source changed while writing its projection.")
    return audit


def write_fixtures(work: Path) -> tuple[str, ...]:
    """Write 12 exclusive timetable archives and one complete projection ledger."""
    work = Path(work)
    _require(work.is_dir() and not work.is_symlink(), "Expected a regular boarding boundary workspace.")
    audits, names = {}, []
    for key, case, item in zip(_CASE_IDS, CASES, SOURCE_FIXTURES, strict=True):
        files = _files(key)
        _require(case == _case(key) and item == files, "Changed boarding boundary input inventory.")
        source = work / files["source_name"]
        projected = work / files["projected_name"]
        write_gtfs(source, case)
        audits[key] = project_fixture(source, projected, case_id=key)
        names.extend((source.name, projected.name))
    with (work / SIDECAR_NAME).open("xb") as handle:
        handle.write(sidecar_bytes(audits))
    return (*names, SIDECAR_NAME)


def read_sidecar(work: Path) -> dict:
    """Reject unbounded, ambiguous and nonfinite projection ledgers."""
    path = Path(work) / SIDECAR_NAME
    _require(path.is_file() and not path.is_symlink(), "Expected a regular boarding boundary sidecar.")
    with path.open("rb") as handle:
        raw = handle.read(interstop.SIDECAR_LIMIT_BYTES + 1)
    _require(len(raw) <= interstop.SIDECAR_LIMIT_BYTES, "Boarding boundary sidecar exceeds its size bound.")

    def finite(value):
        number = float(value)
        _require(math.isfinite(number), "Nonfinite boarding boundary number.")
        return number

    result = json.loads(raw.decode("utf-8"), object_pairs_hook=interstop._unique_object,
                        parse_constant=finite, parse_float=finite)
    _require(type(result) is dict and set(result) == set(_CASE_IDS), "Incomplete boarding boundary sidecar.")
    return result
