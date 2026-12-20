"""Six-stop schedules for three rides and two independently measured walks.

Only calendar/clock, CSV, ZIP and permission helpers are reused. The accepted
older fixtures remain unchanged. Public staging requires independently reviewed
archive and ledger pins; the raw builder is available for that prior review.
"""
from __future__ import annotations

from datetime import datetime, timedelta
import hashlib
from io import BytesIO
from pathlib import Path
from zipfile import ZIP_STORED, ZipFile, ZipInfo

import routing_interstop_transfer_fixture as shared
import routing_service_day_projection as projection
import routing_stop_permissions_fixture as permissions


FIXTURE_ID = "homereach_two_transfers_v1"
PROJECTION_ID = "homereach_two_transfers_projection_v1"
FIXTURE_KIND = "two_transfers"
SIDECAR_NAME = "two-transfers-projections.json"
ANCHOR_DATE, TIMEZONE = "2026-10-13", "Australia/Melbourne"
SOURCE_DATES = ("2026-10-12", "2026-10-13", "2026-10-14", "2026-10-15")
CIVIL_DEPARTURE = "2026-10-14T01:00:00"
ORIGIN, DESTINATION = (.0061, .018), (.0359, .018)
DESTINATION_LONGITUDE = .0359
QUERY_WINDOW_SECONDS, MAX_TRIP_DURATION_MINUTES = 360, 60
MAX_WALKING_SECONDS, MAX_PUBLIC_TRANSPORT_RIDES = 1800, 3
ACCESS_SEARCH_SECONDS, EGRESS_SEARCH_SECONDS, MAX_SOURCE_SECONDS = 300, 420, 90600
FAMILIES = ("mixed", "same_day")
VARIANTS = ("valid", "first_boundary", "second_boundary", "remove_middle", "remove_last")
CASE_IDS = tuple(f"{family}_{variant}" for family in FAMILIES for variant in VARIANTS)
ROLES = ("FIRST", "MIDDLE", "LAST")
STOP_COORDINATES = {"INTERSTOP_" + stop: (longitude, .018) for stop, longitude in
                    (("A", .006), ("B_IN", .012), ("B_OUT", .018), ("D", .024), ("C", .030), ("E", .036))}
PATTERNS = (("INTERSTOP_A", "INTERSTOP_B_IN"), ("INTERSTOP_B_OUT", "INTERSTOP_D"),
            ("INTERSTOP_C", "INTERSTOP_E"))
SOURCE_MEMBERS = (*projection.PROJECTED_FILENAMES, "calendar_dates.txt")
# Adopted after independent review of every archive row and complete dated ledger.
SOURCE_ZIP_SHA256 = {'mixed_valid': '0eac8aa5051875cbca7988986a7ee0c9683a3fb6ed65b5aaa46beef13b4dfacc',
 'mixed_first_boundary': '28422165f724c9187a8327421089cdba5a2e1c65626d9233e8d3f40d041ccc84',
 'mixed_second_boundary': '73c6b9fd348c9f922d132c02475eb34d5da3c0778481e555437dff1984c1d0c4',
 'mixed_remove_middle': '700fd4a82ade457cc304735e68713d5d97d5b74faa9b68caedf0c574790f3d77',
 'mixed_remove_last': '0c1b49fec310b8ccf0599d96ee382f31690a3e54f0de1f4abd2b52818b0f7694',
 'same_day_valid': '998f586c8641a6dbd2dd3271cb4bbc0837aa1f6834203742a3a4e549ef3e7b39',
 'same_day_first_boundary': 'cde8ec12fac0beec7c1f436db2429f2091aab3971a5234e50156d4f094400e94',
 'same_day_second_boundary': 'a871000945034041c196919989c0433cad4ecad5bcf107da486da64394a33cc5',
 'same_day_remove_middle': '975640d9fbf7c6465a250886e323d9ed4118b454537239d6160da2772cac5daa',
 'same_day_remove_last': '5a4713f6e70f167f81de0361fb8d590aadaa52877ce8ff64f09cbc3d7c6825a5'}
PROJECTED_ZIP_SHA256 = {'mixed_valid': '598d730bb7c50916640f3f827400a7582fb246cd86a01bf355b63307cee8861d',
 'mixed_first_boundary': '2f3eba1c25504d44e4d744bb674bbfcd4a5b3ff04e9045ec0b04935bd8469a7e',
 'mixed_second_boundary': '75fdfec68b74df9264d67c08f3f37307cd1f6a1c25fc7e8d9a3dc702a34a7fb2',
 'mixed_remove_middle': '72278676fc618b628d90e0f7b5a3ac6c22fbfac106ad55e4660a8846b9d72026',
 'mixed_remove_last': '952c70974d79c3c18e652dca510cc4e80e64859be729ebaef2381bc89ef7f485',
 'same_day_valid': '83aa760ddac2c873a23718c60e76a95b84adc5c693006a6122e6e3b33ab8ed77',
 'same_day_first_boundary': '9051903fe2d19b06629061cb6ff85e43e4eb52925c82d2f4f0654b4ef8744682',
 'same_day_second_boundary': 'ff883a6fc1222ebe14ea1496bc79439741dcd930c4f80d0832b1bbffe4e176b4',
 'same_day_remove_middle': 'f8a4587c936824292f233816dc49ab0cf7b2145a8fd866b4e678400caccc0c18',
 'same_day_remove_last': 'b5044eea2efd85438ba1ae7eed0ae977e222ced204fceef13696a3bfdee69bfd'}
LEDGER_SHA256 = {'mixed_valid': '801d2e5ffbf55235d71d147d76af07a2f4d4dd7dfac63c3af00ebb6329e6c808',
 'mixed_first_boundary': 'a4d54afa14cdc96daf0829c45d4f2116fbc448d1489d2709730fb6e3b7c978a1',
 'mixed_second_boundary': '65f8079c532342a95b79027d7b843dd7f65589c87671bd49273b1c632fcb2aaa',
 'mixed_remove_middle': 'dcf895d684c0c6e633cfb24482559ddba3e3db446d95ff728ef47d9b2917c5cf',
 'mixed_remove_last': 'd5d3caa6f8fe7fc133196033a5f67786378dc0d3f1b170f0229617c3cc0fafde',
 'same_day_valid': '1e17fd621a101a45c7312fc1325b9160024570ce90d4255a33c920911c16887b',
 'same_day_first_boundary': 'e21b6e83b588d74398b17de3ac22c683ca81076b2f34f52fe3de0730847b0fd6',
 'same_day_second_boundary': 'd144689bad78a1e4954440ef8b01f2c0932e8efd470c0f68b47d582a0c5b1749',
 'same_day_remove_middle': 'f0558d7b301e96271a905757a717ed8c6b4f0dcd7123b6b3a4e38633d231d534',
 'same_day_remove_last': '58a8737eece6f5e0f717e49e0e41d0b9c216eac0211bcdd7feb983320e8aa927'}
SIDECAR_SHA256 = '3e03d23a0441473bcca56d6572bdb4ebade079ecc32beecc03deb0cd1ebff013'
sidecar_bytes, request_spec, _require = shared.sidecar_bytes, projection.request_spec, shared._require


def _case(key):
    _require(type(key) is str and key in CASE_IDS, "Unknown two-transfers source case.")
    family = next(value for value in FAMILIES if key.startswith(value + "_"))
    return dict(id=key, family=family, variant=key[len(family) + 1:],
                civil_departure=CIVIL_DEPARTURE, projection_key=key)


def _files(key):
    return dict(key=key, fixture_kind=FIXTURE_KIND, case_id=key,
        source_name=f"two-transfers-source-{key}.gtfs.zip",
        projected_name=f"two-transfers-projected-{key}.gtfs.zip")


def _queries():
    result = [dict(_case(key), destination_lon=DESTINATION_LONGITUDE,
                   max_public_transport_rides=3) for key in CASE_IDS]
    result.extend(dict(_case(family + "_valid"), id=family + "_two_rides", variant="two_rides",
                       destination_lon=DESTINATION_LONGITUDE, max_public_transport_rides=2)
                  for family in FAMILIES)
    return tuple(result)


CASES = tuple(_case(key) for key in CASE_IDS)
SOURCE_FIXTURES = tuple(_files(key) for key in CASE_IDS)
QUERY_CASES = _queries()


def _validate_inventory():
    expected = dict(fixture_id="homereach_two_transfers_v1", projection_id="homereach_two_transfers_projection_v1",
        fixture_kind="two_transfers", sidecar="two-transfers-projections.json", anchor="2026-10-13",
        timezone="Australia/Melbourne", dates=("2026-10-12", "2026-10-13", "2026-10-14", "2026-10-15"),
        departure="2026-10-14T01:00:00", origin=(.0061, .018), destination=(.0359, .018), longitude=.0359,
        limits=(360, 60, 1800, 3, 300, 420, 90600), families=("mixed", "same_day"),
        variants=("valid", "first_boundary", "second_boundary", "remove_middle", "remove_last"),
        roles=("FIRST", "MIDDLE", "LAST"),
        stops={"INTERSTOP_" + name: (longitude, .018) for name, longitude in
               (("A", .006), ("B_IN", .012), ("B_OUT", .018), ("D", .024), ("C", .030), ("E", .036))},
        patterns=(("INTERSTOP_A", "INTERSTOP_B_IN"), ("INTERSTOP_B_OUT", "INTERSTOP_D"), ("INTERSTOP_C", "INTERSTOP_E")))
    actual = dict(fixture_id=FIXTURE_ID, projection_id=PROJECTION_ID, fixture_kind=FIXTURE_KIND,
        sidecar=SIDECAR_NAME, anchor=ANCHOR_DATE, timezone=TIMEZONE, dates=SOURCE_DATES,
        departure=CIVIL_DEPARTURE, origin=ORIGIN, destination=DESTINATION, longitude=DESTINATION_LONGITUDE,
        limits=(QUERY_WINDOW_SECONDS, MAX_TRIP_DURATION_MINUTES, MAX_WALKING_SECONDS, MAX_PUBLIC_TRANSPORT_RIDES,
                ACCESS_SEARCH_SECONDS, EGRESS_SEARCH_SECONDS, MAX_SOURCE_SECONDS),
        families=FAMILIES, variants=VARIANTS, roles=ROLES, stops=STOP_COORDINATES, patterns=PATTERNS)
    _require(sidecar_bytes(actual) == sidecar_bytes(expected), "Changed two-transfers scope or request bounds.")
    _require(CASE_IDS == tuple(f"{family}_{variant}" for family in FAMILIES for variant in VARIANTS)
             and sidecar_bytes(CASES) == sidecar_bytes(tuple(_case(key) for key in CASE_IDS))
             and sidecar_bytes(SOURCE_FIXTURES) == sidecar_bytes(tuple(_files(key) for key in CASE_IDS))
             and sidecar_bytes(QUERY_CASES) == sidecar_bytes(_queries())
             and SOURCE_MEMBERS == ("agency.txt", "stops.txt", "routes.txt", "trips.txt", "stop_times.txt",
                                    "calendar.txt", "shapes.txt", "feed_info.txt", "calendar_dates.txt"),
             "Changed two-transfers case, query or filename inventory.")


def _source(key):
    case = _case(key)
    clocks = [(3900, 4200), (4928, 5228), (5956, 6256)]
    if case["family"] == "mixed":
        clocks[0] = (90300, 90600)
    if case["variant"] == "first_boundary":
        clocks[1] = (4927, 5227)
    if case["variant"] == "second_boundary":
        clocks[2] = (5955, 6255)
    trips, times, calendars, shapes = [], [], [], []
    for role, stops, seconds in zip(ROLES, PATTERNS, clocks, strict=True):
        trip, route, service, shape = ("TWOTRANSFER_" + value for value in
                                     (role, "ROUTE_" + role, role + "_SERVICE", "SHAPE_" + role))
        trips.append((route, service, trip, "Fictional East", "0", shape))
        tuesday = role == "FIRST" and case["family"] == "mixed"
        calendars.append((service, "0", str(int(tuesday)), str(int(not tuesday)), "0", "0", "0", "0", "20261012", "20261018"))
        for position, (stop, second) in enumerate(zip(stops, seconds, strict=True)):
            clock = projection._clock(second)
            times.append((trip, clock, clock, stop, str(10 * (position + 1)), "0", "0", "1"))
            longitude, latitude = STOP_COORDINATES[stop]
            shapes.append((shape, f"{latitude:.7f}", f"{longitude:.7f}", str(position + 1)))
    csv = shared._csv
    tables = {
        "agency.txt": csv(("agency_id", "agency_name", "agency_url", "agency_timezone", "agency_lang"),
            [("TWOTRANSFER", "HomeReach Fictional Two Transfers", "https://example.invalid/homereach-two-transfers", TIMEZONE, "en")]),
        "stops.txt": csv(("stop_id", "stop_name", "stop_lat", "stop_lon", "location_type"),
            [(stop, "Fictional " + stop.removeprefix("INTERSTOP_"), f"{latitude:.7f}", f"{longitude:.7f}", "0")
             for stop, (longitude, latitude) in STOP_COORDINATES.items()]),
        "routes.txt": csv(("route_id", "agency_id", "route_short_name", "route_long_name", "route_type"),
            [("TWOTRANSFER_ROUTE_" + role, "TWOTRANSFER", role, "Fictional two-transfer " + role.lower() + " bus", "3") for role in ROLES]),
        "trips.txt": csv(("route_id", "service_id", "trip_id", "trip_headsign", "direction_id", "shape_id"), trips),
        "stop_times.txt": csv(("trip_id", "arrival_time", "departure_time", "stop_id", "stop_sequence", "pickup_type", "drop_off_type", "timepoint"), times),
        "calendar.txt": csv(("service_id", *projection.WEEKDAYS, "start_date", "end_date"), calendars),
        "shapes.txt": csv(("shape_id", "shape_pt_lat", "shape_pt_lon", "shape_pt_sequence"), shapes),
        "feed_info.txt": csv(("feed_publisher_name", "feed_publisher_url", "feed_lang", "feed_start_date", "feed_end_date", "feed_version"),
            [("HomeReach fictional two-transfer fixture", "https://example.invalid/homereach-two-transfers", "en", "20261012", "20261018", FIXTURE_ID + "-" + key)]),
    }
    if case["variant"].startswith("remove_"):
        service = "TWOTRANSFER_" + case["variant"].removeprefix("remove_").upper() + "_SERVICE"
        tables["calendar_dates.txt"] = csv(("service_id", "date", "exception_type"), [(service, "20261014", "2")])
    return tables


def _source_zip(tables):
    _require(set(tables) in (set(SOURCE_MEMBERS), set(SOURCE_MEMBERS[:-1])), "Unexpected two-transfers source tables.")
    stream = BytesIO()
    with ZipFile(stream, "w", compression=ZIP_STORED) as archive:
        for name in SOURCE_MEMBERS:
            if name in tables:
                info = ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
                info.create_system, info.external_attr, info.compress_type = 3, 0o100644 << 16, ZIP_STORED
                archive.writestr(info, tables[name])
    return stream.getvalue()


def _coverage(key):
    departure = datetime.fromisoformat(CIVIL_DEPARTURE)
    latest = departure + timedelta(seconds=QUERY_WINDOW_SECONDS, minutes=MAX_TRIP_DURATION_MINUTES)
    earliest = departure.date() - timedelta(days=MAX_SOURCE_SECONDS // 86400)
    required = [(earliest + timedelta(days=i)).isoformat() for i in range((latest.date() - earliest).days + 1)]
    _require(set(required).issubset(SOURCE_DATES), "A two-transfers query omits a required service date.")
    return dict(max_source_seconds_cap=MAX_SOURCE_SECONDS, lookback_days=1,
        query_window_seconds=QUERY_WINDOW_SECONDS, max_trip_duration_minutes=MAX_TRIP_DURATION_MINUTES,
        scope="fixed_dates_without_dst_transition", all_required_dates_covered=True,
        queries=[dict(id=case["id"], civil_departure=CIVIL_DEPARTURE, latest_arrival=latest.isoformat(),
            earliest_service_date=earliest.isoformat(), latest_service_date=latest.date().isoformat(),
            required_service_dates=required, covered=True) for case in QUERY_CASES if case["projection_key"] == key])


def _build_archives(key):
    """Build raw review inputs; this does not approve or install their pins."""
    _validate_inventory()
    _require((projection.ANCHOR_DATE, projection.TIMEZONE, projection.SOURCE_DATES, projection.MAX_SOURCE_SECONDS)
             == (ANCHOR_DATE, TIMEZONE, SOURCE_DATES, 118020), "The frozen projection axis changed.")
    projection._verify_fixed_timezone()
    tables = _source(key)
    source_times = projection._rows(tables["stop_times.txt"])
    permissions._validate_permissions(source_times)
    maximum = max(projection._seconds(row[field]) for row in source_times for field in ("arrival_time", "departure_time"))
    _require(maximum <= MAX_SOURCE_SECONDS, "Two-transfers source exceeds its reviewed clock bound.")
    decisions, calendars = projection._calendar_projection(tables)
    instances, trips, times = projection._trip_projection(tables, decisions)
    permissions._validate_permissions(times)
    permissions._verify_projected_permissions(source_times, instances, times)
    count = 2 if _case(key)["variant"].startswith("remove_") else 3
    _require(len(decisions) == len(instances) == 12 and len(trips) == count
             and len({row["trip_id"] for row in trips}) == count and len(times) == 2 * count,
             "Two-transfers projection lost dated records or changed its active-trip inventory.")
    projected = {name: tables[name] for name in projection.PROJECTED_FILENAMES}
    feed, = projection._rows(tables["feed_info.txt"])
    replacements = {"calendar.txt": calendars, "trips.txt": trips, "stop_times.txt": times,
        "feed_info.txt": [dict(feed, feed_start_date="20261013", feed_end_date="20261013", feed_version=PROJECTION_ID + "-" + key)]}
    projected.update({name: projection._csv_like(tables[name], rows) for name, rows in replacements.items()})
    source, derived = _source_zip(tables), projection.projected_zip_bytes(projected)
    ledger = dict(schema_version=1, projection_id=PROJECTION_ID, fixture_kind=FIXTURE_KIND, case_id=key,
        anchor_date=ANCHOR_DATE, timezone=TIMEZONE, source_dates=list(SOURCE_DATES), max_source_seconds=maximum,
        calendar_decisions=decisions, instances=instances, coverage=_coverage(key), original_source_unchanged=True, production_ready=False)
    for role, raw, members in (("source", source, tables), ("projected", derived, projected)):
        ledger[role + "_sha256"] = hashlib.sha256(raw).hexdigest()
        ledger[role + "_table_sha256"] = projection._table_hashes(members)
    return source, derived, ledger


def _archives(key):
    values = _build_archives(key)
    for raw, pins in ((values[0], SOURCE_ZIP_SHA256), (values[1], PROJECTED_ZIP_SHA256),
                      (sidecar_bytes(values[2]), LEDGER_SHA256)):
        _require(tuple(pins) == CASE_IDS and hashlib.sha256(raw).hexdigest() == pins[key],
                 "Two-transfers input differs from its independently reviewed pin.")
    return values


def expected_ledger(key):
    return _archives(key)[2]


def _inventory(work):
    _require(work.is_dir() and not work.is_symlink(), "Expected a regular two-transfers workspace.")
    _validate_inventory()
    files, ledgers = {}, {}
    for item in SOURCE_FIXTURES:
        source, projected, ledgers[item["key"]] = _archives(item["key"])
        files[item["source_name"]], files[item["projected_name"]] = source, projected
    sidecar = sidecar_bytes(ledgers)
    _require(hashlib.sha256(sidecar).hexdigest() == SIDECAR_SHA256, "Two-transfers sidecar differs from its independent pin.")
    return files | {SIDECAR_NAME: sidecar}, ledgers


def write_fixtures(work: Path):
    """Verify the entire input inventory before exclusive output creation."""
    work = Path(work)
    files, _ = _inventory(work)
    for name in files:
        _require(not (work / name).exists() and not (work / name).is_symlink(), "An output already exists: " + name)
    for name, raw in files.items():
        with (work / name).open("xb") as output:
            output.write(raw)
    return tuple(files)


def verify_inputs(work: Path):
    work = Path(work)
    files, ledgers = _inventory(work)
    for name, expected in files.items():
        path = work / name
        _require(path.is_file() and not path.is_symlink(), "Missing or irregular two-transfers input: " + name)
        with path.open("rb") as source:
            _require(source.read(len(expected) + 1) == expected, "Changed two-transfers input: " + name)
    return ledgers
