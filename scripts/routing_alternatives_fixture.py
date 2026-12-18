"""Fixed alternative buses and paired retry controls on the fictional four-stop grid.

A retry omits only the bus with exactly 60 seconds of physical boarding time.
Trips keep stable IDs across networks even when their native indexes change.
"""
from __future__ import annotations

from pathlib import Path

import routing_boarding_boundary_fixture as boundary
import routing_interstop_transfer_fixture as interstop
import routing_service_day_projection as projection


FIXTURE_ID = "homereach_alternatives_v1"
PROJECTION_ID = "homereach_alternatives_projection_v1"
FIXTURE_KIND = "alternatives"
SIDECAR_NAME = "alternatives-projections.json"
CIVIL_DEPARTURE = boundary.CIVIL_DEPARTURE
ORIGIN = boundary.ORIGIN
DESTINATION = boundary.DESTINATION
WALKING_CONTROLS = tuple(dict(control) for control in boundary.WALKING_CONTROLS)
projected_zip_bytes = interstop.projected_zip_bytes
sidecar_bytes = interstop.sidecar_bytes
_require = interstop._require

# Seconds after the independent walk arrives at B_OUT at 01:21:07.
SCENARIOS = {
    "tight": (60, 120, 150),
    "tight_retry": (120, 150),
    "valid": (61, 120),
    "none": (59, 60),
    "none_retry": (59,),
    "native_skip": (59, 120),
}
_CASES = {f"{family}_{scenario}": (family, gaps)
          for family in ("mixed", "same_day") for scenario, gaps in SCENARIOS.items()}
_CASE_IDS = tuple(_CASES)
SOURCE_ZIP_SHA256 = {
    "mixed_tight": "f5fe3ce39431c210933f04f4c099824cc7a143807c9364701f0f33b4b8ad7086",
    "mixed_tight_retry": "7f047308e8fefcef841d3e1fd5ecf69648266ac02e4f0ac4518c6f8f14b0f547",
    "mixed_valid": "578fa4befa030d4b5cd1a7ac0be2d0e7e58b5110f4ce9d89ded13ba6fbf84e44",
    "mixed_none": "6f3ee5ea80dbf03a17d1f082b797b89c69008869667894ddc2d2c92c029962a2",
    "mixed_none_retry": "e65f4aa84ecfb035f60c1fa337357daddca1b939d1153ad4b7d637d4bf4f3a12",
    "mixed_native_skip": "8015c83d809164e333e5ac091182da59ee66de83d3de1851220329de1835c6d1",
    "same_day_tight": "cc45814193584bcea8b89ef11d32f5ae5d6a92a1dd7a9de7a51436c6d622af8a",
    "same_day_tight_retry": "5c3f8dec7f8336433667c9a7b3b3973d162e817d09580d220c01ac3090cce04b",
    "same_day_valid": "f57324a843b02e0fe6b8b6874fb0f70fca625be8adfd2710638b6e538d885121",
    "same_day_none": "37105054d8b7a932c57eedc0a69978eb19548e0cbf384104d6fa4a9af9c1de8b",
    "same_day_none_retry": "e52fb535b0e1ed5b1f2f1162ad2f3ec5561c0cafe12c985e7ae28c229f2cb854",
    "same_day_native_skip": "966d912aae9e1cca5c57597b2cfb820d1c918c6992cb424d8dce61937669d6c3",
}


def _case(key):
    _require(type(key) is str and key in _CASE_IDS, "Unknown alternatives case.")
    return {"id": key, "family": FIXTURE_KIND, "civil_departure": CIVIL_DEPARTURE, "projection_key": key}


def _files(key):
    return {"key": key, "fixture_kind": FIXTURE_KIND, "case_id": key,
            "source_name": f"source-{key}.gtfs.zip", "projected_name": f"projected-{key}.gtfs.zip"}


CASES = tuple(_case(key) for key in _CASE_IDS)
SOURCE_FIXTURES = tuple(_files(key) for key in _CASE_IDS)


def gtfs_tables(case: dict) -> dict[str, bytes]:
    """Keep both service calendars and the first ride from the 60-second control."""
    _require(type(case) is dict and all(type(value) is str for value in case.values())
             and case == _case(case.get("id")), "Altered alternatives case.")
    family, gaps = _CASES[case["id"]]
    tables = boundary.gtfs_tables(next(c for c in boundary.CASES if c["id"] == family + "_gap_60"))
    first, second = projection._rows(tables["trips.txt"])
    start, arrival, boarding, end = projection._rows(tables["stop_times.txt"])
    trips, times = [first], [start, arrival]
    for gap in gaps:
        trip_id = f"INTERSTOP_BC_{gap}"
        trips.append(dict(second, trip_id=trip_id))
        departure = projection._seconds("01:21:07") + gap
        for row, seconds in ((boarding, departure), (end, departure + 300)):
            clock = projection._clock(seconds)
            times.append(dict(row, trip_id=trip_id, arrival_time=clock, departure_time=clock))
    feed, = projection._rows(tables["feed_info.txt"])
    feed["feed_version"] = FIXTURE_ID + "-" + case["id"]
    for name, rows in (("trips.txt", trips), ("stop_times.txt", times), ("feed_info.txt", [feed])):
        tables[name] = projection._csv_like(tables[name], rows)
    return tables


def _source_bytes(tables, key):
    # No calendar exceptions in this family, so the source and projected
    # archives share the same eight-member deterministic serializer.
    raw = projected_zip_bytes(tables)
    _require(interstop._digest(raw) == SOURCE_ZIP_SHA256[key],
             "Alternatives generator differs from the reviewed source ZIP.")
    return raw


def write_gtfs(path: Path, case: dict) -> None:
    tables = gtfs_tables(case)
    raw = _source_bytes(tables, case["id"])
    with Path(path).open("xb") as handle:
        handle.write(raw)


def _project(case_id, tables, original):
    boundary._check_axis()
    maximum = max(projection._seconds(row[field]) for row in projection._rows(tables["stop_times.txt"])
                  for field in ("arrival_time", "departure_time"))
    _require(maximum <= interstop.MAX_SOURCE_SECONDS, "Source clock exceeds 25:10:00.")
    decisions, calendars = projection._calendar_projection(tables)
    instances, trips, times = projection._trip_projection(tables, decisions)
    count = 1 + len(_CASES[case_id][1])
    _require(len(trips) == len({row["trip_id"] for row in trips}) == count and len(times) == 2 * count,
             "Missing or duplicated alternative bus trip.")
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
    return projected, audit


def expected_ledger(case_id: str) -> dict:
    """Rebuild a clean reference for offline replay without reading untrusted input."""
    tables = gtfs_tables(_case(case_id))
    return _project(case_id, tables, _source_bytes(tables, case_id))[1]


def prepare_projection(source: Path, *, case_id: str, fixture_kind: str = FIXTURE_KIND) -> tuple[dict, dict]:
    """Check every source byte before deriving the projection and its full audit."""
    _require(type(fixture_kind) is str and fixture_kind == FIXTURE_KIND, "Expected alternatives fixture family.")
    source = Path(source)
    tables = gtfs_tables(_case(case_id))
    original = _source_bytes(tables, case_id)
    _require(interstop._read_source(source) == original, "Unexpected alternatives source ZIP.")
    result = _project(case_id, tables, original)
    _require(interstop._read_source(source) == original, "Alternatives source changed during projection.")
    return result


def project_fixture(source: Path, destination: Path, *, case_id: str, fixture_kind: str = FIXTURE_KIND) -> dict:
    tables, audit = prepare_projection(source, case_id=case_id, fixture_kind=fixture_kind)
    with Path(destination).open("xb") as handle:
        handle.write(projected_zip_bytes(tables))
    _require(interstop._digest(interstop._read_source(Path(source))) == audit["source_sha256"],
             "Alternatives source changed while writing its projection.")
    return audit


def write_fixtures(work: Path) -> tuple[str, ...]:
    """Write 24 exclusive timetable archives and one complete projection ledger."""
    work = Path(work)
    _require(work.is_dir() and not work.is_symlink(), "Expected a regular alternatives workspace.")
    audits, names = {}, []
    for key, case, item in zip(_CASE_IDS, CASES, SOURCE_FIXTURES, strict=True):
        files = _files(key)
        _require(case == _case(key) and item == files, "Changed alternatives input inventory.")
        source = work / files["source_name"]
        projected = work / files["projected_name"]
        write_gtfs(source, case)
        audits[key] = project_fixture(source, projected, case_id=key)
        names.extend((source.name, projected.name))
    with (work / SIDECAR_NAME).open("xb") as handle:
        handle.write(sidecar_bytes(audits))
    return (*names, SIDECAR_NAME)


def read_sidecar(work: Path) -> dict:
    """Only the exact, complete canonical ledger is supported."""
    path = Path(work) / SIDECAR_NAME
    _require(path.is_file() and not path.is_symlink(), "Expected a regular alternatives sidecar.")
    expected = {key: expected_ledger(key) for key in _CASE_IDS}
    raw = sidecar_bytes(expected)
    with path.open("rb") as handle:
        _require(handle.read(len(raw) + 1) == raw, "Alternatives sidecar differs from the rebuilt ledgers.")
    return expected
