"""Project reviewed fictional service instances onto one native service date.

This is deliberately not a general GTFS converter. It accepts only the exact
two frozen fixture families, enumerates four fixed non-DST service dates, and
retains calendar exclusions and original clocks in a sidecar. The source ZIP is
read-only; active instances are copied into an exclusive temporary output.
No router state, installed package, original timetable or itinerary is edited.
"""
from __future__ import annotations

import csv
from datetime import date, datetime, timedelta
import hashlib
from io import BytesIO, StringIO
import json
from pathlib import Path
from zipfile import ZIP_STORED, ZipFile, ZipInfo
from zoneinfo import ZoneInfo

import routing_service_day_fixture as service_day
import routing_service_day_transfer as transfer


PROJECTION_ID = "homereach_service_instance_projection_v1"
ANCHOR_DATE = "2026-10-13"
TIMEZONE = "Australia/Melbourne"
SOURCE_DATES = ("2026-10-12", "2026-10-13", "2026-10-14", "2026-10-15")
MAX_SOURCE_SECONDS = 118020  # Reviewed 32:47:00 maximum, including inactive trips.
QUERY_WINDOW_SECONDS = 360
MAX_TRIP_DURATION_MINUTES = 30
MAX_ARCHIVE_BYTES = 1_000_000
PROJECTIONS_FILENAME = "projections.json"
WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
PROJECTED_FILENAMES = (
    "agency.txt", "stops.txt", "routes.txt", "trips.txt", "stop_times.txt",
    "calendar.txt", "shapes.txt", "feed_info.txt",
)
# Pinned hashes of the sorted {member: SHA256(bytes)} JSON manifest, using
# separators=(",", ":"). A change to a frozen generator is not auto-approved.
SOURCE_MANIFEST_SHA256 = {
    "service_day": "d992c1dbe7d37032c0ff0241eae8bca4080925a72f3087c49c79d4d76622ae64",
    "mixed_day_transfer": "7bacdef4e9d06db074d204aed0301bc78edfc9809ea351de71cba9a93af75d8d",
    "same_day_transfer": "297ca73ac55a7cd56786179866c99f4515df485dbcd6742fb1b724ffe8a09ba6",
    "mixed_remove_first": "ec9fa372965744c725a3d0a76baaa6369a566cddd61bfc865466dfa559dc3b9e",
    "mixed_remove_second": "c3f212048b121ae6fde9f1d460d718553c0f6cd7bfcd549254f80c817206afb4",
    "mixed_impossible_connection": "31ccfd422a382ab4e5ad87dfe6132b1c33be9096a9810f71c36da819aa3d706c",
    "same_day_remove_first": "ee8090f6f0448e167567f1836df148bcff49b7c14a6b83aeb1e75c451fa581d0",
    "same_day_remove_second": "a7eb16be5d0fa3f2ece0bb8727dc2598560b7f9a43d0308f5543c068f81b6a24",
    "same_day_impossible_connection": "a4d5194ba4ac46e541c4b055ed599c841bd9d49aa581825040f239d2a82c88ed",
}
SOURCE_FIXTURES = tuple(
    {"key": key, "fixture_kind": "service_day" if key == "service_day" else "transfer",
     "case_id": None if key == "service_day" else key,
     "source_name": f"source-{key}.gtfs.zip", "projected_name": f"projected-{key}.gtfs.zip"}
    for key in SOURCE_MANIFEST_SHA256
)
_CIVIL_DEPARTURES = frozenset((
    "2026-10-13T08:00:00", "2026-10-14T09:00:00", "2026-10-13T10:00:00",
    "2026-10-13T11:00:00", "2026-10-13T23:50:00", "2026-10-14T00:10:00",
    "2026-10-14T01:00:00", "2026-10-14T08:37:00", "2026-10-14T02:00:00",
    "2026-10-14T03:00:00", "2026-10-13T01:00:00", "2026-10-15T01:00:00",
))


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _table_hashes(tables):
    return {name: _digest(value) for name, value in sorted(tables.items())}


def case_definitions() -> tuple[dict, ...]:
    """Execution specifications only; acceptance expectations live elsewhere."""
    return tuple(
        [{"id": case["id"], "family": "transfer", "civil_departure": case["civil_departure"],
          "projection_key": case["id"]} for case in transfer.CASES]
        + [{"id": case["id"], "family": "service_day", "civil_departure": case["departure"],
            "projection_key": "service_day"} for case in service_day.CASES]
    )


def request_spec(civil_departure: str) -> dict:
    """Represent a reviewed civil query on the fixed non-DST Tuesday axis."""
    _require(type(civil_departure) is str and civil_departure in _CIVIL_DEPARTURES,
             "Only the fixed reviewed civil query instants are supported.")
    seconds = int((datetime.fromisoformat(civil_departure)
                   - datetime.fromisoformat(ANCHOR_DATE)).total_seconds())
    return {"native_date": ANCHOR_DATE, "from_time": seconds,
            "to_time": seconds + QUERY_WINDOW_SECONDS}


def _read_source(path: Path) -> bytes:
    _require(not path.is_symlink() and path.is_file(), "Expected a regular source fixture ZIP.")
    with path.open("rb") as handle:
        value = handle.read(MAX_ARCHIVE_BYTES + 1)
    _require(len(value) <= MAX_ARCHIVE_BYTES, "Source fixture ZIP exceeds its fixed size bound.")
    return value


def _source_tables(source, fixture_kind, case_id):
    if fixture_kind == "service_day" and case_id is None:
        key, expected = "service_day", service_day.gtfs_tables()
    elif fixture_kind == "transfer" and type(case_id) is str:
        matches = [case for case in transfer.CASES if case["id"] == case_id]
        _require(len(matches) == 1, "Unknown transfer fixture identity.")
        key, expected = case_id, transfer.gtfs_tables(matches[0])
    else:
        raise ValueError("Expected a reviewed service_day or transfer fixture specification.")
    expected_hashes = _table_hashes(expected)
    manifest = json.dumps(expected_hashes, sort_keys=True, separators=(",", ":")).encode("utf-8")
    _require(_digest(manifest) == SOURCE_MANIFEST_SHA256[key],
             "The frozen fixture generator differs from its reviewed table fingerprint.")
    original = _read_source(source)
    with ZipFile(BytesIO(original)) as archive:
        _require(len(archive.namelist()) == len(expected) and set(archive.namelist()) == set(expected),
                 "Source fixture ZIP has unsupported or duplicate members.")
        for name, value in expected.items():
            _require(archive.getinfo(name).file_size == len(value), "Source fixture table size changed.")
            _require(archive.read(name) == value, "Source fixture table differs from the reviewed bytes.")
    return key, expected, _digest(original)


def _rows(table):
    return list(csv.DictReader(StringIO(table.decode("utf-8"))))


def _csv_like(original: bytes, rows: list[dict]) -> bytes:
    fields = next(csv.reader(StringIO(original.decode("utf-8"))))
    stream = StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue().encode("utf-8")


def _seconds(clock: str) -> int:
    parts = clock.split(":")
    _require(len(parts) == 3 and all(part.isascii() and part.isdecimal() for part in parts),
             "Unsupported fixture service-time format.")
    hours, minutes, seconds = map(int, parts)
    _require(minutes < 60 and seconds < 60, "Invalid fixture service-time minutes or seconds.")
    value = hours * 3600 + minutes * 60 + seconds
    _require(0 <= value <= MAX_SOURCE_SECONDS, "Source service time exceeds the reviewed 32:47:00 bound.")
    return value


def _clock(seconds: int) -> str:
    _require(type(seconds) is int and 0 <= seconds < 2**31, "Invalid projected service-time integer.")
    hours, remainder = divmod(seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    return f"{hours:02}:{minutes:02}:{seconds:02}"


def _instance_id(original: str, service_date: str) -> str:
    _require(original and original.isascii() and all(c.isalnum() or c == "_" for c in original),
             "Unsupported fixture ID; projected IDs must preserve unambiguous native suffixes.")
    return "HRP_" + service_date.replace("-", "") + "_" + original


def _verify_fixed_timezone():
    # The general GTFS epoch is local noon minus twelve elapsed hours. These
    # fixed dates have a constant UTC offset, so the fixture's midnight axis is
    # equivalent. The check also covers the maximum extended-time tail.
    zone = ZoneInfo(TIMEZONE)
    start = datetime.fromisoformat(SOURCE_DATES[0])
    end = datetime.fromisoformat(SOURCE_DATES[-1]) + timedelta(seconds=MAX_SOURCE_SECONDS)
    while start <= end:
        _require(start.replace(tzinfo=zone).utcoffset() == timedelta(hours=11),
                 "The fixed projection span must retain the reviewed non-DST UTC offset.")
        start += timedelta(hours=1)


def _coverage(key: str) -> dict:
    queries = []
    lookback_days = MAX_SOURCE_SECONDS // 86400
    for case in case_definitions():
        if case["projection_key"] != key:
            continue
        request_spec(case["civil_departure"])
        departure = datetime.fromisoformat(case["civil_departure"])
        latest = departure + timedelta(seconds=QUERY_WINDOW_SECONDS,
                                       minutes=MAX_TRIP_DURATION_MINUTES)
        first_date = departure.date() - timedelta(days=lookback_days)
        last_date = latest.date()
        required = [(first_date + timedelta(days=i)).isoformat()
                    for i in range((last_date - first_date).days + 1)]
        _require(set(required).issubset(SOURCE_DATES), "Declared source dates omit the query's conservative horizon.")
        queries.append({"id": case["id"], "civil_departure": case["civil_departure"],
                        "latest_arrival": latest.isoformat(), "earliest_service_date": first_date.isoformat(),
                        "latest_service_date": last_date.isoformat(), "required_service_dates": required,
                        "covered": True})
    _require(bool(queries), "Projection has no reviewed query coverage.")
    return {"max_source_seconds_cap": MAX_SOURCE_SECONDS, "lookback_days": lookback_days,
            "query_window_seconds": QUERY_WINDOW_SECONDS,
            "max_trip_duration_minutes": MAX_TRIP_DURATION_MINUTES,
            "scope": "fixed_non_dst_fixture_dates", "all_required_dates_covered": True, "queries": queries}


def _calendar_projection(tables):
    calendars = _rows(tables["calendar.txt"])
    exceptions = {(row["service_id"], row["date"]): int(row["exception_type"])
                  for row in _rows(tables.get("calendar_dates.txt", b"service_id,date,exception_type\n"))}
    decisions, projected = [], []
    for service_date in SOURCE_DATES:
        day = date.fromisoformat(service_date)
        gtfs_date = service_date.replace("-", "")
        for calendar in calendars:
            in_range = calendar["start_date"] <= gtfs_date <= calendar["end_date"]
            weekday = calendar[WEEKDAYS[day.weekday()]] == "1"
            exception = exceptions.get((calendar["service_id"], gtfs_date))
            active = exception == 1 if exception is not None else in_range and weekday
            projected_id = _instance_id(calendar["service_id"], service_date) if active else None
            decisions.append({"original_service_id": calendar["service_id"],
                              "original_service_date": service_date, "calendar_in_range": in_range,
                              "calendar_weekday_active": weekday, "calendar_exception_type": exception,
                              "active": active, "projected_service_id": projected_id})
            if active:
                _require(service_date >= ANCHOR_DATE, "An active service predates the fixed projection anchor.")
                row = dict(calendar, service_id=projected_id, start_date="20261013", end_date="20261013")
                row.update({weekday_name: "1" if weekday_name == "tuesday" else "0" for weekday_name in WEEKDAYS})
                projected.append(row)
    return decisions, projected


def _trip_projection(tables, decisions):
    trips = _rows(tables["trips.txt"])
    source_times = _rows(tables["stop_times.txt"])
    decisions_by_key = {(row["original_service_id"], row["original_service_date"]): row for row in decisions}
    instances, projected_trips, projected_times = [], [], []
    for service_date in SOURCE_DATES:
        epoch = datetime.fromisoformat(service_date)
        shift = (date.fromisoformat(service_date) - date.fromisoformat(ANCHOR_DATE)).days * 86400
        for trip in trips:
            decision = decisions_by_key[(trip["service_id"], service_date)]
            active = decision["active"]
            times = [row for row in source_times if row["trip_id"] == trip["trip_id"]]
            arrivals = [_seconds(row["arrival_time"]) for row in times]
            departures = [_seconds(row["departure_time"]) for row in times]
            projected_id = _instance_id(trip["trip_id"], service_date) if active else None
            projected_arrivals = [value + shift for value in arrivals] if active else None
            projected_departures = [value + shift for value in departures] if active else None
            instances.append({"original_trip_id": trip["trip_id"], "original_route_id": trip["route_id"],
                              "original_service_id": trip["service_id"], "original_service_date": service_date,
                              "active": active, "projected_trip_id": projected_id,
                              "projected_service_id": decision["projected_service_id"],
                              "original_stop_ids": [row["stop_id"] for row in times],
                              "original_arrivals": arrivals, "original_departures": departures,
                              "projected_arrivals": projected_arrivals, "projected_departures": projected_departures,
                              "civil_arrivals": [(epoch + timedelta(seconds=value)).isoformat() for value in arrivals],
                              "civil_departures": [(epoch + timedelta(seconds=value)).isoformat() for value in departures]})
            if active:
                projected_trips.append(dict(trip, trip_id=projected_id, service_id=decision["projected_service_id"]))
                for row, arrival, departure in zip(times, projected_arrivals, projected_departures):
                    projected_times.append(dict(row, trip_id=projected_id, arrival_time=_clock(arrival),
                                                departure_time=_clock(departure)))
    return instances, projected_trips, projected_times


def projected_zip_bytes(tables: dict[str, bytes]) -> bytes:
    """Serialize exactly the fixed projected member set with stable ZIP metadata."""
    _require(set(tables) == set(PROJECTED_FILENAMES), "Unexpected projected table set.")
    stream = BytesIO()
    with ZipFile(stream, mode="w", compression=ZIP_STORED) as archive:
        for name in PROJECTED_FILENAMES:
            info = ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            info.compress_type = ZIP_STORED
            archive.writestr(info, tables[name])
    return stream.getvalue()


def prepare_projection(source: Path, *, fixture_kind: str, case_id: str | None = None) -> tuple[dict, dict]:
    """Read and verify a fixed source; return derived tables and a complete audit.

    This read-only preparation is also used by the isolated worker to verify
    staged projection bytes and sidecars before loading the native engine.
    """
    source = Path(source)
    key, tables, source_sha = _source_tables(source, fixture_kind, case_id)
    _verify_fixed_timezone()
    coverage = _coverage(key)
    decisions, calendar_rows = _calendar_projection(tables)
    instances, trip_rows, stop_time_rows = _trip_projection(tables, decisions)
    _require(bool(trip_rows), "The reviewed projected network must contain active service instances.")
    projected_ids = [row["trip_id"] for row in trip_rows]
    _require(len(projected_ids) == len(set(projected_ids)), "Projected trip identities collide.")
    projected = {name: tables[name] for name in ("agency.txt", "stops.txt", "routes.txt", "shapes.txt")}
    for name, rows in (("calendar.txt", calendar_rows), ("trips.txt", trip_rows), ("stop_times.txt", stop_time_rows)):
        projected[name] = _csv_like(tables[name], rows)
    feed = [dict(row, feed_start_date="20261013", feed_end_date="20261013", feed_version=PROJECTION_ID + "-" + key)
            for row in _rows(tables["feed_info.txt"])]
    projected["feed_info.txt"] = _csv_like(tables["feed_info.txt"], feed)
    maximum = max(_seconds(row[field]) for row in _rows(tables["stop_times.txt"])
                  for field in ("arrival_time", "departure_time"))
    _require(_digest(_read_source(source)) == source_sha, "Original source changed during projection preparation.")
    audit = {"schema_version": 1, "projection_id": PROJECTION_ID, "fixture_kind": fixture_kind,
             "case_id": case_id, "source_sha256": source_sha, "source_table_sha256": _table_hashes(tables),
             "projected_sha256": _digest(projected_zip_bytes(projected)),
             "projected_table_sha256": _table_hashes(projected), "anchor_date": ANCHOR_DATE,
             "timezone": TIMEZONE, "source_dates": list(SOURCE_DATES), "max_source_seconds": maximum,
             "calendar_decisions": decisions, "instances": instances, "coverage": coverage,
             "original_source_unchanged": True, "production_ready": False}
    return projected, audit


def project_fixture(source: Path, destination: Path, *, fixture_kind: str, case_id: str | None = None) -> dict:
    """Write a new deterministic projection, preserving any existing destination."""
    tables, audit = prepare_projection(source, fixture_kind=fixture_kind, case_id=case_id)
    with Path(destination).open("xb") as handle:
        handle.write(projected_zip_bytes(tables))
    _require(_digest(_read_source(Path(source))) == audit["source_sha256"],
             "Original source changed while writing the projection.")
    return audit
