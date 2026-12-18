"""Two incoming services reach B_IN one second apart on the fictional grid.

The same onward bus can be valid for the earlier arrival and too tight
for the later one. Only original timetables are staged. The retry must
operate on a private copy without replacing any input timetable.
"""
from __future__ import annotations

from pathlib import Path

import routing_boarding_boundary_fixture as boundary
import routing_interstop_transfer_fixture as interstop
import routing_service_day_projection as projection


FIXTURE_ID = "homereach_mixed_feasibility_v1"
PROJECTION_ID = "homereach_mixed_feasibility_projection_v1"
FIXTURE_KIND = "mixed_feasibility"
SIDECAR_NAME = "mixed-feasibility-projections.json"
CIVIL_DEPARTURE = boundary.CIVIL_DEPARTURE
ORIGIN, DESTINATION = boundary.ORIGIN, boundary.DESTINATION
WALKING_CONTROLS = tuple(dict(control) for control in boundary.WALKING_CONTROLS)
projected_zip_bytes = interstop.projected_zip_bytes
sidecar_bytes = interstop.sidecar_bytes
_require = interstop._require

# Gaps measured from the later passenger's physical arrival at 01:21:07.
# The 58-second bus in the exhausted case is too early for either arrival
# even with the native 666-second walk. The pattern survives a one-trip retry.
SCENARIOS = {"recover": (60, 120, 150), "exhausted": (58, 60), "valid": (61, 120)}
_CASES = {f"{family}_{scenario}": (family, gaps)
          for family in ("mixed", "same_day") for scenario, gaps in SCENARIOS.items()}
_CASE_IDS = tuple(_CASES)
SOURCE_ZIP_SHA256 = {
    "mixed_recover": "f54e9ce85b4db8ab5c299cf8a91cfa526ab38f7b2fb9579af388ab75745f84ff",
    "mixed_exhausted": "832990f2b8a001002bf59b429d4897ae82f2dbeaa70fe9e7feb6a4756e82ddde",
    "mixed_valid": "aa33d9c56c762bde2bc5ac41daaaa29e71b3b7a8fe54f8b825a77ad7ead0ff74",
    "same_day_recover": "b5daccb881e471a5bb367b3e6db29c8d2531692d53b84751ee76ad18c34a3282",
    "same_day_exhausted": "f84e69f68655f996d981ced3abe9b5ea631e87ff68df9e23d7c2035ab1d6ab01",
    "same_day_valid": "0b98fa1fbec8cfaef6a76c23d41455cc0cd9274f6f7c1ebf9a41bfc3bad4085e",
}


def _case(key):
    _require(type(key) is str and key in _CASE_IDS, "Unknown mixed feasibility case.")
    return {"id": key, "family": FIXTURE_KIND, "civil_departure": CIVIL_DEPARTURE, "projection_key": key}


def _files(key):
    return {"key": key, "fixture_kind": FIXTURE_KIND, "case_id": key,
            "source_name": f"source-{key}.gtfs.zip", "projected_name": f"projected-{key}.gtfs.zip"}


CASES = tuple(_case(key) for key in _CASE_IDS)
SOURCE_FIXTURES = tuple(_files(key) for key in _CASE_IDS)


def gtfs_tables(case: dict) -> dict[str, bytes]:
    """Reuse both service calendars and the four original stop positions."""
    _require(type(case) is dict and all(type(value) is str for value in case.values())
             and case == _case(case.get("id")), "Altered mixed feasibility case.")
    family, gaps = _CASES[case["id"]]
    tables = boundary.gtfs_tables(next(c for c in boundary.CASES if c["id"] == family + "_gap_60"))
    first, second = projection._rows(tables["trips.txt"])
    start, arrival, boarding, end = projection._rows(tables["stop_times.txt"])
    trips, times = [], []

    def add(template, suffix, at_start, at_end, depart, arrive):
        trip_id = template["trip_id"] + "_" + suffix
        trips.append(dict(template, trip_id=trip_id))
        for row, seconds in ((at_start, depart), (at_end, arrive)):
            clock = projection._clock(seconds)
            times.append(dict(row, trip_id=trip_id, arrival_time=clock, departure_time=clock))

    # The earlier bus departs a minute earlier but reaches the transfer
    # only one second earlier. Both buses keep their actual service date.
    depart = projection._seconds(start["departure_time"])
    arrive = projection._seconds(arrival["arrival_time"])
    add(first, "EARLY", start, arrival, depart - 60, arrive - 1)
    add(first, "LATE", start, arrival, depart, arrive)
    for gap in gaps:
        departure = projection._seconds("01:21:07") + gap
        add(second, str(gap), boarding, end, departure, departure + 300)

    feed, = projection._rows(tables["feed_info.txt"])
    feed["feed_version"] = FIXTURE_ID + "-" + case["id"]
    for name, rows in (("trips.txt", trips), ("stop_times.txt", times), ("feed_info.txt", [feed])):
        tables[name] = projection._csv_like(tables[name], rows)
    return tables


def _source_bytes(tables, key):
    raw = projected_zip_bytes(tables)
    _require(interstop._digest(raw) == SOURCE_ZIP_SHA256[key],
             "Mixed feasibility generator differs from the reviewed source ZIP.")
    return raw


def write_gtfs(path: Path, case: dict) -> None:
    raw = _source_bytes(gtfs_tables(case), case["id"])
    with Path(path).open("xb") as handle:
        handle.write(raw)


def _project(key, tables, original):
    boundary._check_axis()
    maximum = max(projection._seconds(row[field]) for row in projection._rows(tables["stop_times.txt"])
                  for field in ("arrival_time", "departure_time"))
    _require(maximum <= interstop.MAX_SOURCE_SECONDS, "Source clock exceeds 25:10:00.")
    decisions, calendars = projection._calendar_projection(tables)
    instances, trips, times = projection._trip_projection(tables, decisions)
    count = 2 + len(_CASES[key][1])
    _require(len(trips) == len({row["trip_id"] for row in trips}) == count and len(times) == 2 * count,
             "Missing or duplicated mixed feasibility trip.")
    feed, = projection._rows(tables["feed_info.txt"])
    feed.update(feed_start_date="20261013", feed_end_date="20261013", feed_version=PROJECTION_ID + "-" + key)
    projected = tables.copy()
    for name, rows in (("calendar.txt", calendars), ("trips.txt", trips),
                       ("stop_times.txt", times), ("feed_info.txt", [feed])):
        projected[name] = projection._csv_like(tables[name], rows)
    audit = {
        "schema_version": 1, "projection_id": PROJECTION_ID, "fixture_kind": FIXTURE_KIND, "case_id": key,
        "source_sha256": interstop._digest(original), "source_table_sha256": interstop._table_hashes(tables),
        "projected_sha256": interstop._digest(projected_zip_bytes(projected)),
        "projected_table_sha256": interstop._table_hashes(projected),
        "anchor_date": interstop.ANCHOR_DATE, "timezone": interstop.TIMEZONE,
        "source_dates": list(interstop.SOURCE_DATES), "max_source_seconds": maximum,
        "calendar_decisions": decisions, "instances": instances, "coverage": interstop._coverage(key),
        "original_source_unchanged": True, "production_ready": False,
    }
    return projected, audit


def expected_ledger(case_id: str) -> dict:
    """Rebuild the complete expected ledger without reading staged files."""
    tables = gtfs_tables(_case(case_id))
    return _project(case_id, tables, _source_bytes(tables, case_id))[1]


def prepare_projection(source: Path, *, case_id: str, fixture_kind: str = FIXTURE_KIND) -> tuple[dict, dict]:
    _require(type(fixture_kind) is str and fixture_kind == FIXTURE_KIND, "Expected mixed feasibility fixture.")
    source = Path(source)
    tables = gtfs_tables(_case(case_id))
    original = _source_bytes(tables, case_id)
    _require(interstop._read_source(source) == original, "Unexpected mixed feasibility source ZIP.")
    result = _project(case_id, tables, original)
    _require(interstop._read_source(source) == original, "Source changed during projection.")
    return result


def project_fixture(source: Path, destination: Path, *, case_id: str, fixture_kind: str = FIXTURE_KIND) -> dict:
    tables, audit = prepare_projection(source, case_id=case_id, fixture_kind=fixture_kind)
    with Path(destination).open("xb") as handle:
        handle.write(projected_zip_bytes(tables))
    _require(interstop._digest(interstop._read_source(Path(source))) == audit["source_sha256"],
             "Source changed while writing the projection.")
    return audit


def write_fixtures(work: Path) -> tuple[str, ...]:
    """Write six original/projected timetable pairs and one canonical ledger."""
    work = Path(work)
    _require(work.is_dir() and not work.is_symlink(), "Expected a regular mixed feasibility workspace.")
    audits, names = {}, []
    for key, case, item in zip(_CASE_IDS, CASES, SOURCE_FIXTURES, strict=True):
        files = _files(key)
        _require(case == _case(key) and item == files, "Changed mixed feasibility input inventory.")
        source, projected = work / files["source_name"], work / files["projected_name"]
        write_gtfs(source, case)
        audits[key] = project_fixture(source, projected, case_id=key)
        names.extend((source.name, projected.name))
    with (work / SIDECAR_NAME).open("xb") as handle:
        handle.write(sidecar_bytes(audits))
    return (*names, SIDECAR_NAME)


def read_sidecar(work: Path) -> dict:
    """Bound the read to the canonical bytes and reject all deviations."""
    path = Path(work) / SIDECAR_NAME
    _require(path.is_file() and not path.is_symlink(), "Expected a regular mixed feasibility sidecar.")
    expected = {key: expected_ledger(key) for key in _CASE_IDS}
    raw = sidecar_bytes(expected)
    with path.open("rb") as handle:
        _require(handle.read(len(raw) + 1) == raw, "Mixed feasibility sidecar differs from the rebuilt ledgers.")
    return expected
