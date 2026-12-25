"""Intermediate boarding and alighting around one real street-walking transfer.

The five-stop street graph is unchanged. Each feeder retains its unused D
prefix and its C suffix outside the journey horizon. The onward service
starts at B_IN before the query, then boards at B_OUT and serves D and C.
Complete shape distances disambiguate the feeder's backtracking full shape.
"""
from __future__ import annotations

from datetime import datetime, timedelta
import hashlib
from pathlib import Path

import routing_direct_transfer_fixture as prior
import routing_service_day_projection as projection


FIXTURE_ID = "homereach_transfer_positions_v1"
PROJECTION_ID = "homereach_transfer_positions_projection_v1"
FIXTURE_KIND = "transfer_positions"
SIDECAR_NAME = "transfer-positions-projections.json"
ANCHOR_DATE, TIMEZONE = "2026-10-13", "Australia/Melbourne"
SOURCE_DATES = ("2026-10-12", "2026-10-13", "2026-10-14", "2026-10-15")
CIVIL_DEPARTURE = "2026-10-14T01:00:00"
ORIGIN = (.0061, .018)
QUERY_WINDOW_SECONDS, MAX_TRIP_DURATION_MINUTES = 360, 40
MAX_WALKING_SECONDS, MAX_PUBLIC_TRANSPORT_RIDES = 1200, 2
ACCESS_SEARCH_SECONDS, EGRESS_SEARCH_SECONDS = 300, 420
MAX_SOURCE_SECONDS = 93_060  # Both previous-day feeders retain their 25:50/25:51 suffix.
STOP_COORDINATES = dict(prior.STOP_COORDINATES)
FEEDER_STOPS = tuple("INTERSTOP_" + stop for stop in ("D", "A", "B_IN", "C"))
ONWARD_STOPS = tuple("INTERSTOP_" + stop for stop in ("B_IN", "B_OUT", "D", "C"))
FEEDER_SHAPE_METRES = ("0.000", "2000.397", "2667.196", "4667.593")
ONWARD_SHAPE_METRES = ("0.000", "666.799", "1333.598", "2000.397")
DESTINATIONS = (("d_faster", .027266), ("tied", .027270), ("c_faster", .027275))
CASE_IDS = ("mixed", "same_day")
SOURCE_ZIP_SHA256 = {
    "mixed": "39e4163c4528130e01a4a06728e40eea9bb52a293b7a17a3818672bfca65d6a8",
    "same_day": "538cda61b5d80323eee36c2bb9be5efbe789d88ec67f10a6390c2039397cc40c",
}
sidecar_bytes, request_spec, _require = prior.sidecar_bytes, prior.request_spec, prior._require
interstop = prior.prior.interstop


def _case(key):
    _require(type(key) is str and key in CASE_IDS, "Unknown transfer-positions case.")
    return dict(id=key, family=FIXTURE_KIND, civil_departure=CIVIL_DEPARTURE, projection_key=key)


def _files(key):
    return dict(key=key, fixture_kind=FIXTURE_KIND, case_id=key,
        source_name=f"transfer-positions-source-{key}.gtfs.zip",
        projected_name=f"transfer-positions-projected-{key}.gtfs.zip")


def _query_cases():
    return tuple(dict(_case(key), id=f"{key}_{label}", destination_lon=longitude)
                 for key in CASE_IDS for label, longitude in DESTINATIONS)


CASES = tuple(_case(key) for key in CASE_IDS)
SOURCE_FIXTURES = tuple(_files(key) for key in CASE_IDS)
QUERY_CASES = _query_cases()


def _source(key):
    _case(key)
    tables = prior._source(key)
    route_template = projection._rows(tables["routes.txt"])[0]
    trip_template = projection._rows(tables["trips.txt"])[0]
    time_template = projection._rows(tables["stop_times.txt"])[0]
    routes, trips, times, shapes = [], [], [], []
    patterns = (
        ("FEEDER", FEEDER_STOPS, FEEDER_SHAPE_METRES, (3300, 3810, 4199, 6600),
         (3300, 3840, 4229, 6600), "FIRST", (("FEEDER_EARLY", 0), ("FEEDER_LATE", 60))),
        ("ONWARD", ONWARD_STOPS, ONWARD_SHAPE_METRES, (3300, 4920, 5228, 5288),
         (3300, 4987, 5258, 5288), "SECOND", (("ONWARD", 0),)),
    )
    for pattern, stops, distances, arrivals, departures, service, variants in patterns:
        route_id = "INTERSTOP_ROUTE_POSITION_" + pattern
        shape_id = "INTERSTOP_SHAPE_POSITION_" + pattern
        routes.append(dict(route_template, route_id=route_id, route_short_name=route_id,
            route_long_name="Fictional transfer-position " + pattern.lower() + " bus"))
        for suffix, offset in variants:
            trip_id = "INTERSTOP_POSITION_" + suffix
            trips.append(dict(trip_template, trip_id=trip_id, service_id="INTERSTOP_" + service,
                route_id=route_id, shape_id=shape_id))
            shift = offset + (86400 if key == "mixed" and service == "FIRST" else 0)
            for sequence, (stop, arrival, departure, distance) in enumerate(
                    zip(stops, arrivals, departures, distances, strict=True), 1):
                times.append(dict(time_template, trip_id=trip_id, stop_id=stop, stop_sequence=str(sequence),
                    arrival_time=projection._clock(arrival + shift), departure_time=projection._clock(departure + shift),
                    shape_dist_traveled=distance))
        shapes.extend(dict(shape_id=shape_id, shape_pt_lat=f"{STOP_COORDINATES[stop][1]:.7f}",
            shape_pt_lon=f"{STOP_COORDINATES[stop][0]:.7f}", shape_pt_sequence=str(index),
            shape_dist_traveled=distance) for index, (stop, distance) in enumerate(zip(stops, distances, strict=True), 1))
    # R5 only uses distance-based shape positions when BOTH tables are complete.
    # The frozen CSV writer preserves its input header, so extend the new feed's
    # headers explicitly without changing the generic projection helper.
    for name in ("stop_times.txt", "shapes.txt"):
        tables[name] = tables[name].split(b"\n", 1)[0] + b",shape_dist_traveled\n"
    feed, = projection._rows(tables["feed_info.txt"])
    feed["feed_version"] = FIXTURE_ID + "-" + key
    for name, rows in (("routes.txt", routes), ("trips.txt", trips), ("stop_times.txt", times),
                       ("shapes.txt", shapes), ("feed_info.txt", [feed])):
        tables[name] = projection._csv_like(tables[name], rows)
    return tables


def _coverage(key):
    departure = datetime.fromisoformat(CIVIL_DEPARTURE)
    latest = departure + timedelta(seconds=QUERY_WINDOW_SECONDS, minutes=MAX_TRIP_DURATION_MINUTES)
    earliest = departure.date() - timedelta(days=MAX_SOURCE_SECONDS // 86400)
    required = [(earliest + timedelta(days=i)).isoformat()
                for i in range((latest.date() - earliest).days + 1)]
    _require(set(required).issubset(SOURCE_DATES), "A transfer-positions query omits a required service date.")
    return dict(max_source_seconds_cap=MAX_SOURCE_SECONDS, lookback_days=1,
        query_window_seconds=QUERY_WINDOW_SECONDS, max_trip_duration_minutes=MAX_TRIP_DURATION_MINUTES,
        scope="fixed_non_dst_fixture_dates", all_required_dates_covered=True,
        queries=[dict(id=case["id"], civil_departure=CIVIL_DEPARTURE, latest_arrival=latest.isoformat(),
            earliest_service_date=earliest.isoformat(), latest_service_date=latest.date().isoformat(),
            required_service_dates=required, covered=True) for case in QUERY_CASES if case["projection_key"] == key])


def _archives(key):
    _require(projection.ANCHOR_DATE == ANCHOR_DATE and projection.TIMEZONE == TIMEZONE
             and projection.SOURCE_DATES == SOURCE_DATES and projection.MAX_SOURCE_SECONDS == 118_020,
             "The frozen calendar projection axis changed.")
    projection._verify_fixed_timezone()
    tables = _source(key)
    original = interstop.projected_zip_bytes(tables)
    _require(hashlib.sha256(original).hexdigest() == SOURCE_ZIP_SHA256[key],
             "Transfer-positions generator differs from its reviewed source ZIP.")
    maximum = max(projection._seconds(row[field]) for row in projection._rows(tables["stop_times.txt"])
                  for field in ("arrival_time", "departure_time"))
    _require(maximum <= MAX_SOURCE_SECONDS, "Source clock exceeds the transfer-positions bound.")
    decisions, calendars = projection._calendar_projection(tables)
    instances, trips, times = projection._trip_projection(tables, decisions)
    _require(len(trips) == len({row["trip_id"] for row in trips}) == 3 and len(times) == 12,
             "Expected three active four-stop services.")
    projected = tables.copy()
    feed, = projection._rows(tables["feed_info.txt"])
    feed.update(feed_start_date="20261013", feed_end_date="20261013", feed_version=PROJECTION_ID + "-" + key)
    for name, rows in (("calendar.txt", calendars), ("trips.txt", trips),
                       ("stop_times.txt", times), ("feed_info.txt", [feed])):
        projected[name] = projection._csv_like(tables[name], rows)
    derived = interstop.projected_zip_bytes(projected)
    ledger = dict(schema_version=1, projection_id=PROJECTION_ID, fixture_kind=FIXTURE_KIND, case_id=key,
        source_sha256=hashlib.sha256(original).hexdigest(), source_table_sha256=interstop._table_hashes(tables),
        projected_sha256=hashlib.sha256(derived).hexdigest(), projected_table_sha256=interstop._table_hashes(projected),
        anchor_date=ANCHOR_DATE, timezone=TIMEZONE, source_dates=list(SOURCE_DATES), max_source_seconds=maximum,
        calendar_decisions=decisions, instances=instances, coverage=_coverage(key),
        original_source_unchanged=True, production_ready=False)
    return original, derived, ledger


def expected_ledger(key):
    """Rebuild every active and inactive date from the complete original trips."""
    _case(key)
    return _archives(key)[2]


def _inventory(work):
    _require(work.is_dir() and not work.is_symlink(), "Expected a regular transfer-positions workspace.")
    _require(CASE_IDS == ("mixed", "same_day") == tuple(SOURCE_ZIP_SHA256)
        and CASES == tuple(_case(key) for key in CASE_IDS)
        and SOURCE_FIXTURES == tuple(_files(key) for key in CASE_IDS)
        and DESTINATIONS == (("d_faster", .027266), ("tied", .027270), ("c_faster", .027275))
        and QUERY_CASES == _query_cases() and ORIGIN == (.0061, .018)
        and CIVIL_DEPARTURE == "2026-10-14T01:00:00"
        and (FIXTURE_ID, PROJECTION_ID, FIXTURE_KIND, SIDECAR_NAME) == (
            "homereach_transfer_positions_v1", "homereach_transfer_positions_projection_v1",
            "transfer_positions", "transfer-positions-projections.json")
        and (QUERY_WINDOW_SECONDS, MAX_TRIP_DURATION_MINUTES, MAX_WALKING_SECONDS,
             MAX_PUBLIC_TRANSPORT_RIDES, ACCESS_SEARCH_SECONDS, EGRESS_SEARCH_SECONDS,
             MAX_SOURCE_SECONDS) == (360, 40, 1200, 2, 300, 420, 93060),
        "Changed transfer-positions input inventory.")
    files, ledgers = {}, {}
    for item in SOURCE_FIXTURES:
        original, projected, ledgers[item["key"]] = _archives(item["key"])
        files[item["source_name"]], files[item["projected_name"]] = original, projected
    files[SIDECAR_NAME] = sidecar_bytes(ledgers)
    return files, ledgers


def write_fixtures(work: Path):
    """Stage exclusive new archives only after checking the full bounded inventory."""
    work = Path(work)
    files, _ = _inventory(work)
    for name, raw in files.items():
        with (work / name).open("xb") as handle:
            handle.write(raw)
    return tuple(files)


def verify_inputs(work: Path):
    """Require exact source feeds, projected feeds and sidecar before native routing."""
    work = Path(work)
    files, ledgers = _inventory(work)
    for name, expected in files.items():
        path = work / name
        _require(path.is_file() and not path.is_symlink(), "Missing or irregular transfer-positions input: " + name)
        with path.open("rb") as handle:
            _require(handle.read(len(expected) + 1) == expected, "Changed transfer-positions input: " + name)
    return ledgers
