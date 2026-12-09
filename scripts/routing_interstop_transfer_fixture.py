"""Separate fictional inputs for a four-stop street-walking transfer baseline.

The published two- and three-stop sources and projection whitelist stay frozen.
This module owns its exact eight source manifests and fixed-date coverage. It
reuses only deterministic calendar, clock, CSV and ZIP helpers from the earlier
projector, after checking their fixed axis. Native transfers and itinerary rows
are never supplied or changed by this fixture generator.
"""
from __future__ import annotations

import csv
from datetime import datetime, timedelta
import hashlib
from io import BytesIO, StringIO
import json
import math
from pathlib import Path
from zipfile import ZIP_STORED, ZipFile, ZipInfo

import routing_service_day_projection as projection


FIXTURE_ID = "homereach_interstop_transfer_v1"
PROJECTION_ID = "homereach_interstop_service_instance_projection_v1"
FIXTURE_KIND = "interstop_transfer"
TIMEZONE = "Australia/Melbourne"
ANCHOR_DATE = "2026-10-13"
SOURCE_DATES = ("2026-10-12", "2026-10-13", "2026-10-14", "2026-10-15")
CIVIL_DEPARTURE = "2026-10-14T01:00:00"
QUERY_WINDOW_SECONDS = 360
MAX_TRIP_DURATION_MINUTES = 30
MAX_SOURCE_SECONDS = 90_600  # The new fixture's largest original clock: 25:10:00.
MAX_ARCHIVE_BYTES = 1_000_000
SIDECAR_NAME = "interstop-transfer-projections.json"
SIDECAR_LIMIT_BYTES = 1_000_000
ORIGIN = (0.0061, 0.018)
DESTINATION = (0.0299, 0.018)
STOP_COORDINATES = {
    "INTERSTOP_A": (0.006, 0.018),
    "INTERSTOP_B_IN": (0.012, 0.018),
    "INTERSTOP_B_OUT": (0.018, 0.018),
    "INTERSTOP_C": (0.030, 0.018),
}
STOP_IDS = tuple(STOP_COORDINATES)
GTFS_FILENAMES = (
    "agency.txt", "stops.txt", "routes.txt", "trips.txt", "stop_times.txt",
    "calendar.txt", "calendar_dates.txt", "shapes.txt", "feed_info.txt",
)
PROJECTED_FILENAMES = tuple(name for name in GTFS_FILENAMES if name != "calendar_dates.txt")
ZIP_TIMESTAMP = (2026, 1, 1, 0, 0, 0)
_CASE_IDS = (
    "mixed_day_transfer", "same_day_transfer", "mixed_remove_first",
    "mixed_remove_second", "mixed_too_short_walk", "same_day_remove_first",
    "same_day_remove_second", "same_day_too_short_walk",
)
CASES = tuple({"id": key, "family": FIXTURE_KIND, "civil_departure": CIVIL_DEPARTURE,
               "projection_key": key} for key in _CASE_IDS)
SOURCE_FIXTURES = tuple(
    {"key": key, "fixture_kind": FIXTURE_KIND, "case_id": key,
     "source_name": f"source-{key}.gtfs.zip", "projected_name": f"projected-{key}.gtfs.zip"}
    for key in _CASE_IDS
)
WALKING_CONTROLS = (
    {"id": "direct", "origin": ORIGIN, "destination": DESTINATION},
    {"id": "access", "origin": ORIGIN, "destination": (0.006, 0.018)},
    {"id": "transfer", "origin": (0.012, 0.018), "destination": (0.018, 0.018)},
    {"id": "egress", "origin": (0.030, 0.018), "destination": DESTINATION},
)

# Original GTFS strings are execution inputs only. The independent oracle owns
# its literal calendar, clock, distance and feasibility expectations.
_TABLE_CASES = {
    "mixed_day_transfer": ("25:05:00", "25:10:00", "tuesday", "01:23:00", "01:28:00", None),
    "same_day_transfer": ("01:05:00", "01:10:00", "wednesday", "01:23:00", "01:28:00", None),
    "mixed_remove_first": ("25:05:00", "25:10:00", "tuesday", "01:23:00", "01:28:00", ("INTERSTOP_FIRST", "20261013", "2")),
    "mixed_remove_second": ("25:05:00", "25:10:00", "tuesday", "01:23:00", "01:28:00", ("INTERSTOP_SECOND", "20261014", "2")),
    "mixed_too_short_walk": ("25:05:00", "25:10:00", "tuesday", "01:12:00", "01:17:00", None),
    "same_day_remove_first": ("01:05:00", "01:10:00", "wednesday", "01:23:00", "01:28:00", ("INTERSTOP_FIRST", "20261014", "2")),
    "same_day_remove_second": ("01:05:00", "01:10:00", "wednesday", "01:23:00", "01:28:00", ("INTERSTOP_SECOND", "20261014", "2")),
    "same_day_too_short_walk": ("01:05:00", "01:10:00", "wednesday", "01:12:00", "01:17:00", None),
}
# SHA256 of sorted {member: SHA256(table bytes)} JSON with separators=(",", ":").
# These are deliberately separate from the frozen older-family whitelist.
SOURCE_MANIFEST_SHA256 = {
    "mixed_day_transfer": "5e12f49b19e54afad5956b3e4c07c468ac555c140fd13b3dbd3c41c9e8516698",
    "same_day_transfer": "6cf99d8c617855af18a446e02414e4e7dd09ff1cf38d17d2ac88156e6570455e",
    "mixed_remove_first": "6cffffbecd54c96d2bb0b5aff9e54d3ae63df079f0c196fb2c846d12da32306f",
    "mixed_remove_second": "6bb7f365438b872009132c4de82b3c529a327e5ea4a9ca3a576fd8d9e98e1360",
    "mixed_too_short_walk": "f2f9e4c6e2cee24a8452685c4998ce37e15e0f67ab6e30b0e4446b0ccfcf1feb",
    "same_day_remove_first": "6ebb9549b7ee117fbc8f70fb3317574810f01fea56c9d05cf563a93faeb5cc79",
    "same_day_remove_second": "fce08d6010e83b06a1a7418e26e3215b9853ab9cf03ac4b10e81fcc99b9618ed",
    "same_day_too_short_walk": "1fe9604d00a200a3441c31ecde737935705b1bd29964dd396c536c3d2d7b2f1f",
}


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _digest(value):
    return hashlib.sha256(value).hexdigest()


def _table_hashes(tables):
    return {name: _digest(value) for name, value in sorted(tables.items())}


def _case(case):
    _require(type(case) is dict and type(case.get("id")) is str and case["id"] in _CASE_IDS,
             "Unknown four-stop fixture case.")
    expected = {"id": case["id"], "family": FIXTURE_KIND, "civil_departure": CIVIL_DEPARTURE,
                "projection_key": case["id"]}
    _require(set(case) == set(expected)
             and all(type(case[key]) is str and case[key] == value for key, value in expected.items()),
             "Altered four-stop fixture case.")
    return case["id"]


def _csv(header, rows):
    stream = StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(header)
    writer.writerows(rows)
    return stream.getvalue().encode("utf-8")


def gtfs_tables(case: dict) -> dict[str, bytes]:
    """Return one exact four-stop, two-trip source with a genuine street gap."""
    key = _case(case)
    depart_a, arrive_b, weekday, depart_b, arrive_c, exception = _TABLE_CASES[key]
    trips = [
        ("INTERSTOP_ROUTE_AB", "INTERSTOP_FIRST", "INTERSTOP_AB", "INTERSTOP_SHAPE_AB"),
        ("INTERSTOP_ROUTE_BC", "INTERSTOP_SECOND", "INTERSTOP_BC", "INTERSTOP_SHAPE_BC"),
    ]
    tables = {
        "agency.txt": _csv(
            ("agency_id", "agency_name", "agency_url", "agency_timezone", "agency_lang"),
            [("INTERSTOP", "HomeReach Fictional Interstop Transfer", "https://example.invalid/homereach-interstop", TIMEZONE, "en")]),
        "stops.txt": _csv(
            ("stop_id", "stop_name", "stop_lat", "stop_lon", "location_type"),
            [("INTERSTOP_A", "Fictional A", "0.0180000", "0.0060000", "0"),
             ("INTERSTOP_B_IN", "Fictional B arrival", "0.0180000", "0.0120000", "0"),
             ("INTERSTOP_B_OUT", "Fictional B departure", "0.0180000", "0.0180000", "0"),
             ("INTERSTOP_C", "Fictional C", "0.0180000", "0.0300000", "0")]),
        "routes.txt": _csv(
            ("route_id", "agency_id", "route_short_name", "route_long_name", "route_type"),
            [(route, "INTERSTOP", route, "Fictional street-walking transfer", "3") for route, *_ in trips]),
        "trips.txt": _csv(
            ("route_id", "service_id", "trip_id", "trip_headsign", "direction_id", "shape_id"),
            [(route, service, trip, "Fictional East", "0", shape) for route, service, trip, shape in trips]),
        "stop_times.txt": _csv(
            ("trip_id", "arrival_time", "departure_time", "stop_id", "stop_sequence", "pickup_type", "drop_off_type", "timepoint"),
            [("INTERSTOP_AB", depart_a, depart_a, "INTERSTOP_A", "1", "0", "0", "1"),
             ("INTERSTOP_AB", arrive_b, arrive_b, "INTERSTOP_B_IN", "2", "0", "0", "1"),
             ("INTERSTOP_BC", depart_b, depart_b, "INTERSTOP_B_OUT", "1", "0", "0", "1"),
             ("INTERSTOP_BC", arrive_c, arrive_c, "INTERSTOP_C", "2", "0", "0", "1")]),
        "calendar.txt": _csv(
            ("service_id", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday", "start_date", "end_date"),
            [("INTERSTOP_FIRST", "0", "1" if weekday == "tuesday" else "0", "1" if weekday == "wednesday" else "0", "0", "0", "0", "0", "20261012", "20261018"),
             ("INTERSTOP_SECOND", "0", "0", "1", "0", "0", "0", "0", "20261012", "20261018")]),
        "shapes.txt": _csv(
            ("shape_id", "shape_pt_lat", "shape_pt_lon", "shape_pt_sequence"),
            [("INTERSTOP_SHAPE_AB", "0.0180000", lon, str(i))
             for i, lon in enumerate(("0.0060000", "0.0120000"), 1)]
            + [("INTERSTOP_SHAPE_BC", "0.0180000", lon, str(i))
               for i, lon in enumerate(("0.0180000", "0.0240000", "0.0300000"), 1)]),
        "feed_info.txt": _csv(
            ("feed_publisher_name", "feed_publisher_url", "feed_lang", "feed_start_date", "feed_end_date", "feed_version"),
            [("HomeReach fictional interstop transfer fixture", "https://example.invalid/homereach-interstop", "en", "20261012", "20261018", FIXTURE_ID + "-" + key)]),
    }
    if exception is not None:
        tables["calendar_dates.txt"] = _csv(("service_id", "date", "exception_type"), [exception])
    return tables


def write_gtfs(path: Path, case: dict) -> None:
    """Create a deterministic original source without replacing caller files."""
    tables = gtfs_tables(case)
    with ZipFile(path, mode="x", compression=ZIP_STORED) as archive:
        for name in GTFS_FILENAMES:
            if name not in tables:
                continue
            info = ZipInfo(name, date_time=ZIP_TIMESTAMP)
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            info.compress_type = ZIP_STORED
            archive.writestr(info, tables[name])


def _read_source(path: Path) -> bytes:
    _require(not path.is_symlink() and path.is_file(), "Expected a regular four-stop source ZIP.")
    with path.open("rb") as handle:
        raw = handle.read(MAX_ARCHIVE_BYTES + 1)
    _require(len(raw) <= MAX_ARCHIVE_BYTES, "Four-stop source ZIP exceeds its fixed size bound.")
    return raw


def _source_tables(source: Path, case_id: str):
    _require(type(case_id) is str and case_id in _CASE_IDS, "Unknown four-stop projection identity.")
    case = {"id": case_id, "family": FIXTURE_KIND, "civil_departure": CIVIL_DEPARTURE,
            "projection_key": case_id}
    expected = gtfs_tables(case)
    manifest = json.dumps(_table_hashes(expected), sort_keys=True, separators=(",", ":")).encode("utf-8")
    _require(_digest(manifest) == SOURCE_MANIFEST_SHA256[case_id],
             "Four-stop fixture generator differs from its reviewed table fingerprint.")
    original = _read_source(source)
    with ZipFile(BytesIO(original)) as archive:
        _require(len(archive.namelist()) == len(expected) and set(archive.namelist()) == set(expected),
                 "Four-stop source ZIP has unsupported or duplicate members.")
        for name, value in expected.items():
            _require(archive.getinfo(name).file_size == len(value), "Four-stop source table size changed.")
            _require(archive.read(name) == value, "Four-stop source table differs from the reviewed bytes.")
    return expected, _digest(original)


def request_spec(civil_departure: str) -> dict:
    """Represent only this experiment's Wednesday civil query on Tuesday."""
    _require(type(civil_departure) is str and civil_departure == CIVIL_DEPARTURE,
             "Only the fixed four-stop civil query is supported.")
    return {"native_date": ANCHOR_DATE, "from_time": 90_000, "to_time": 90_360}


def _coverage(case_id: str) -> dict:
    departure = datetime.fromisoformat(CIVIL_DEPARTURE)
    latest = departure + timedelta(seconds=QUERY_WINDOW_SECONDS, minutes=MAX_TRIP_DURATION_MINUTES)
    earliest_date = departure.date() - timedelta(days=MAX_SOURCE_SECONDS // 86400)
    required = [(earliest_date + timedelta(days=i)).isoformat()
                for i in range((latest.date() - earliest_date).days + 1)]
    _require(set(required).issubset(SOURCE_DATES), "Four-stop projection omits a required service date.")
    return {"max_source_seconds_cap": MAX_SOURCE_SECONDS, "lookback_days": 1,
            "query_window_seconds": QUERY_WINDOW_SECONDS,
            "max_trip_duration_minutes": MAX_TRIP_DURATION_MINUTES,
            "scope": "fixed_non_dst_fixture_dates", "all_required_dates_covered": True,
            "queries": [{"id": case_id, "civil_departure": CIVIL_DEPARTURE,
                         "latest_arrival": latest.isoformat(), "earliest_service_date": earliest_date.isoformat(),
                         "latest_service_date": latest.date().isoformat(), "required_service_dates": required,
                         "covered": True}]}


def projected_zip_bytes(tables: dict[str, bytes]) -> bytes:
    """Reuse the frozen deterministic ZIP serializer for the same member set."""
    _require(PROJECTED_FILENAMES == projection.PROJECTED_FILENAMES,
             "Shared projected ZIP member contract changed.")
    return projection.projected_zip_bytes(tables)


def prepare_projection(source: Path, *, case_id: str, fixture_kind: str = FIXTURE_KIND) -> tuple[dict, dict]:
    """Verify new-family bytes and return their projection and complete ledger."""
    _require(type(fixture_kind) is str and fixture_kind == FIXTURE_KIND,
             "Expected the separate four-stop fixture family.")
    _require(projection.ANCHOR_DATE == ANCHOR_DATE and projection.SOURCE_DATES == SOURCE_DATES
             and projection.TIMEZONE == TIMEZONE and projection.MAX_SOURCE_SECONDS == 118_020,
             "Shared calendar and clock helpers changed their frozen axis.")
    source = Path(source)
    tables, source_sha = _source_tables(source, case_id)
    maximum = max(projection._seconds(row[field]) for row in projection._rows(tables["stop_times.txt"])
                  for field in ("arrival_time", "departure_time"))
    _require(maximum <= MAX_SOURCE_SECONDS, "Four-stop source time exceeds the reviewed 25:10:00 bound.")
    projection._verify_fixed_timezone()
    decisions, calendars = projection._calendar_projection(tables)
    instances, trips, stop_times = projection._trip_projection(tables, decisions)
    _require(bool(trips) and len({row["trip_id"] for row in trips}) == len(trips),
             "Four-stop projection has empty or colliding active trip identities.")
    projected = {name: tables[name] for name in ("agency.txt", "stops.txt", "routes.txt", "shapes.txt")}
    for name, rows in (("calendar.txt", calendars), ("trips.txt", trips), ("stop_times.txt", stop_times)):
        projected[name] = projection._csv_like(tables[name], rows)
    feed = [dict(row, feed_start_date="20261013", feed_end_date="20261013", feed_version=PROJECTION_ID + "-" + case_id)
            for row in projection._rows(tables["feed_info.txt"])]
    projected["feed_info.txt"] = projection._csv_like(tables["feed_info.txt"], feed)
    _require(_digest(_read_source(source)) == source_sha, "Four-stop source changed during projection preparation.")
    audit = {"schema_version": 1, "projection_id": PROJECTION_ID, "fixture_kind": FIXTURE_KIND,
             "case_id": case_id, "source_sha256": source_sha, "source_table_sha256": _table_hashes(tables),
             "projected_sha256": _digest(projected_zip_bytes(projected)),
             "projected_table_sha256": _table_hashes(projected), "anchor_date": ANCHOR_DATE,
             "timezone": TIMEZONE, "source_dates": list(SOURCE_DATES), "max_source_seconds": maximum,
             "calendar_decisions": decisions, "instances": instances, "coverage": _coverage(case_id),
             "original_source_unchanged": True, "production_ready": False}
    return projected, audit


def project_fixture(source: Path, destination: Path, *, case_id: str, fixture_kind: str = FIXTURE_KIND) -> dict:
    """Write an exclusive derived archive without replacing either source."""
    tables, audit = prepare_projection(source, case_id=case_id, fixture_kind=fixture_kind)
    with Path(destination).open("xb") as handle:
        handle.write(projected_zip_bytes(tables))
    _require(_digest(_read_source(Path(source))) == audit["source_sha256"],
             "Four-stop source changed while writing its projection.")
    return audit


def sidecar_bytes(audits: dict) -> bytes:
    return (json.dumps(audits, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")


def write_fixtures(work: Path) -> tuple[str, ...]:
    """Stage eight original/projected pairs and their complete immutable ledger."""
    work = Path(work)
    _require(work.is_dir() and not work.is_symlink(), "Expected a regular four-stop workspace directory.")
    audits, names = {}, []
    for case, item in zip(CASES, SOURCE_FIXTURES):
        source, projected = work / item["source_name"], work / item["projected_name"]
        write_gtfs(source, case)
        audits[item["key"]] = project_fixture(source, projected, case_id=item["case_id"])
        names.extend((source.name, projected.name))
    with (work / SIDECAR_NAME).open("xb") as handle:
        handle.write(sidecar_bytes(audits))
    return (*names, SIDECAR_NAME)


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        _require(key not in result, "Duplicate four-stop sidecar key.")
        result[key] = value
    return result


def read_sidecar(work: Path) -> dict:
    """Read bounded, duplicate-free, finite JSON for independent replay."""
    path = Path(work) / SIDECAR_NAME
    _require(path.is_file() and not path.is_symlink(), "Expected a regular four-stop sidecar.")

    def reject_nonfinite(value):
        raise ValueError("Nonfinite four-stop sidecar number: " + value)

    def finite_float(value):
        parsed = float(value)
        if not math.isfinite(parsed):
            reject_nonfinite(value)
        return parsed

    with path.open("rb") as handle:
        raw = handle.read(SIDECAR_LIMIT_BYTES + 1)
    _require(len(raw) <= SIDECAR_LIMIT_BYTES, "Four-stop sidecar exceeds its fixed size bound.")
    value = json.loads(raw, object_pairs_hook=_unique_object,
                       parse_constant=reject_nonfinite, parse_float=finite_float)
    _require(type(value) is dict, "Four-stop sidecar must be an object.")
    return value
