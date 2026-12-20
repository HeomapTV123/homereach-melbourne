"""Repeated onward-stop visits on the accepted five-stop transfer graph.

The feeder schedules and physical stops are frozen. The onward bus revisits
B_OUT and D, retaining sparse source stop_sequence values and complete shape
distances. Permissions apply to each visit, not to the shared physical stop.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta
import hashlib
from pathlib import Path

import routing_stop_permissions_fixture as permissions
import routing_transfer_positions_fixture as prior


FIXTURE_ID = "homereach_loop_visits_v1"
PROJECTION_ID = "homereach_loop_visits_projection_v1"
FIXTURE_KIND = "loop_visits"
SIDECAR_NAME = "loop-visits-projections.json"
ANCHOR_DATE, TIMEZONE = "2026-10-13", "Australia/Melbourne"
SOURCE_DATES = ("2026-10-12", "2026-10-13", "2026-10-14", "2026-10-15")
CIVIL_DEPARTURE = "2026-10-14T01:00:00"
ORIGIN, DESTINATION_LONGITUDE = (.0061, .018), .027270
QUERY_WINDOW_SECONDS, MAX_TRIP_DURATION_MINUTES = 360, 40
MAX_WALKING_SECONDS, MAX_PUBLIC_TRANSPORT_RIDES = 1200, 2
ACCESS_SEARCH_SECONDS, EGRESS_SEARCH_SECONDS, MAX_SOURCE_SECONDS = 300, 420, 93060
FAMILIES = ("mixed", "same_day")
VARIANTS = ("open", "late_pickup", "late_dropoff", "stay_aboard", "no_pickup")
CASE_IDS = tuple(f"{family}_{variant}" for family in FAMILIES for variant in VARIANTS)
ONWARD_TRIP = "INTERSTOP_POSITION_ONWARD"
ONWARD_SHAPE = "INTERSTOP_SHAPE_POSITION_ONWARD"
ONWARD_STOPS = tuple("INTERSTOP_" + name for name in ("B_IN", "B_OUT", "D", "B_OUT", "D", "C"))
ONWARD_SEQUENCES = (10, 20, 30, 40, 50, 60)
ONWARD_ARRIVALS = (3300, 4920, 5228, 5328, 5448, 5538)
ONWARD_DEPARTURES = (3300, 4987, 5258, 5388, 5478, 5538)
ONWARD_SHAPE_METRES = ("0.000", "666.799", "1333.598", "2000.397", "2667.196", "3333.995")
PERMISSIONS = {variant: (tuple(pickup), tuple(dropoff)) for variant, pickup, dropoff in (
    ("open", "000000", "000000"),
    ("late_pickup", "010000", "000000"),
    ("late_dropoff", "000000", "001000"),
    ("stay_aboard", "000100", "001001"),
    ("no_pickup", "010100", "000000"),
)}
# Filled only after independent literal review of the complete archives/ledger.
SOURCE_ZIP_SHA256 = {
    "mixed_open": "6a18f2cb972dd9292bdb062f91a71077f8064929ce6a810048655a5ca50fdc7d",
    "mixed_late_pickup": "897562cd8d107128bedaf53e997bdbb61181543d29bbefb2a21cd29eaad71ed2",
    "mixed_late_dropoff": "3a86fada05ef1e4f8bb1717f5012cd38c5c3f013dee29362a6c1b976449b9ce3",
    "mixed_stay_aboard": "d39e3157896caf3e89b7c36165233c546ccb6148ecf309b0aea2ed61719eecf1",
    "mixed_no_pickup": "20b13c45ad6ed917b7c031533324a7cc76832dc82ee63243dd763851896682a0",
    "same_day_open": "5a5566c10f7b381e7acbe27188333975a3a09c216958291223a1785c70c41e17",
    "same_day_late_pickup": "58105b25b198fc4fa07b924d8a3109729572fab663678a80e162812284a3443c",
    "same_day_late_dropoff": "1d571d63b9ad6a6e565d91c1ffcd8b48e5130ca3c228925001e9d3d52c6839e6",
    "same_day_stay_aboard": "ad4de79e116cd9bef275d690b4e57343fc49741770d4a6fa82b1b61186282d24",
    "same_day_no_pickup": "3698cdfa1c3e45bbcee7d2ed164a716fc31fe641452a335fba2d8b840adbd23e"
}
PROJECTED_ZIP_SHA256 = {
    "mixed_open": "9459fe743899040f1a964c89dfedb313ea68daca69861cd2cf78be711a5c0d6c",
    "mixed_late_pickup": "6fabdb40ea28531c957c5ec89143d731b255445e05489981745744e60ec0b050",
    "mixed_late_dropoff": "cb5a81bb0c32b8fe496c4963412298cf8357714d4b63b963a81f00473c853717",
    "mixed_stay_aboard": "7a64b039089f0bc8beccf380a4b9ead3e3dfe27192723c5635e9b15092046257",
    "mixed_no_pickup": "9d578dddcb48fb60e9f962af02f5bbc88ecd3fe9d5db5e479d7d32ee1d544766",
    "same_day_open": "6314609924f760eebe06a93c49845cbc55e883c22d6ab0e13ebabd2fd414b114",
    "same_day_late_pickup": "555eb42df61b49f2fa371d8825054f504aa772697f5009fec72a9c1e75b13987",
    "same_day_late_dropoff": "9710a216f89d1d5294c39f9b00d2942e88fcc08150f4dec398a7d5c7af118ccc",
    "same_day_stay_aboard": "10d79ea9e44569f591afe4ea277c2db3e66d0b458ac99acd5075c88a196f0e23",
    "same_day_no_pickup": "322d978475e1787118648b5f5ab845f5df5d29148a6d159349af81b69b3e4c48"
}
LEDGER_SHA256 = {
    "mixed_open": "a5a420552918a89518abbd8fc3132b0616549d589986798f21a0238afd8c8cc9",
    "mixed_late_pickup": "b3dad5c37343a6d1ccec4a694d7d207203986b4152cf0e8cd18ea1d5a63aec3d",
    "mixed_late_dropoff": "f1f1df4e1e280b09979081f83ddc366761f5b6c97e60c1452d00913330849f8f",
    "mixed_stay_aboard": "7a89c0ecf814c7e7fd4b3b3c148a2ded558a412c9c8249697b092dfd7d07df5a",
    "mixed_no_pickup": "2409d3ca156a39f21cf5980ff1ab2a45efce5cc9bf4f5b6bfa24007b58ce31d9",
    "same_day_open": "061ffd5c502df9b8f30e2c50cc9c32913a9e8c02bef206386715d619429bb3c1",
    "same_day_late_pickup": "359f7bd181066a27654c1461c8e71a73110cc56fe5ec7fcdd6214ab14143530c",
    "same_day_late_dropoff": "8de5a8e3a7a4725d07972c819ea339040e6b6fd0e5bc4113fcb9641a7813ca76",
    "same_day_stay_aboard": "804c448a272bce48ae8aca3d44e8f490ade302a9e53994f591bc4fd056a96b4f",
    "same_day_no_pickup": "0b8448b4df7ee2ca352a9ec3b4e485f795b7fefdce88f0a4d6c043c45ab70ef7"
}
SIDECAR_SHA256 = "dce3e33afedcf78ffe3f9462b8b0579963f1ea74ad33f16e8724d19467b5b95f"
sidecar_bytes, request_spec, _require = prior.sidecar_bytes, prior.request_spec, prior._require
projection, interstop = prior.projection, prior.interstop


def _case(key):
    _require(type(key) is str and key in CASE_IDS, "Unknown loop-visits case.")
    family = next(item for item in FAMILIES if key.startswith(item + "_"))
    return dict(id=key, family=family, permission_variant=key[len(family) + 1:],
                civil_departure=CIVIL_DEPARTURE, projection_key=key)


def _files(key):
    return dict(key=key, fixture_kind=FIXTURE_KIND, case_id=key,
        source_name=f"loop-visits-source-{key}.gtfs.zip",
        projected_name=f"loop-visits-projected-{key}.gtfs.zip")


def _query_cases():
    return tuple(dict(_case(key), destination_lon=DESTINATION_LONGITUDE) for key in CASE_IDS)


CASES = tuple(_case(key) for key in CASE_IDS)
SOURCE_FIXTURES = tuple(_files(key) for key in CASE_IDS)
QUERY_CASES = _query_cases()


def _permission_vectors(variant):
    vectors = PERMISSIONS[variant]
    _require(type(vectors) is tuple and len(vectors) == 2,
             "Expected pickup/drop-off vectors for the six onward visits.")
    for vector in vectors:
        _require(type(vector) is tuple and len(vector) == 6,
                 "Every onward permission vector must retain all six visits.")
        _require(all(type(value) is str and value in ("0", "1") for value in vector),
                 "Stop permissions must be explicit canonical GTFS strings 0 or 1.")
    return vectors


def _source(key):
    case = _case(key)
    tables = prior._source(case["family"]).copy()
    basis = interstop.projected_zip_bytes(tables)
    _require(hashlib.sha256(basis).hexdigest() == prior.SOURCE_ZIP_SHA256[case["family"]],
             "The frozen transfer-positions source basis changed.")
    pickup, dropoff = _permission_vectors(case["permission_variant"])
    times, shapes = (projection._rows(tables[name]) for name in ("stop_times.txt", "shapes.txt"))
    time_template = next(row for row in times if row["trip_id"] == ONWARD_TRIP)
    shape_template = next(row for row in shapes if row["shape_id"] == ONWARD_SHAPE)
    times = [dict(row, pickup_type="0", drop_off_type="0") for row in times if row["trip_id"] != ONWARD_TRIP]
    shapes = [row for row in shapes if row["shape_id"] != ONWARD_SHAPE]
    for position, (stop, sequence, arrival, departure, distance) in enumerate(zip(
            ONWARD_STOPS, ONWARD_SEQUENCES, ONWARD_ARRIVALS, ONWARD_DEPARTURES,
            ONWARD_SHAPE_METRES, strict=True)):
        times.append(dict(time_template, stop_id=stop, stop_sequence=str(sequence),
            arrival_time=projection._clock(arrival), departure_time=projection._clock(departure),
            shape_dist_traveled=distance, pickup_type=pickup[position], drop_off_type=dropoff[position]))
        longitude, latitude = prior.STOP_COORDINATES[stop]
        shapes.append(dict(shape_template, shape_pt_lat=f"{latitude:.7f}", shape_pt_lon=f"{longitude:.7f}",
            shape_pt_sequence=str(position + 1), shape_dist_traveled=distance))
    permissions._validate_permissions(times)
    feed, = projection._rows(tables["feed_info.txt"])
    replacements = {"stop_times.txt": times, "shapes.txt": shapes,
                    "feed_info.txt": [dict(feed, feed_version=FIXTURE_ID + "-" + key)]}
    return tables | {name: projection._csv_like(tables[name], rows) for name, rows in replacements.items()}


def _dated_instances(baseline):
    """Retain all twelve original dates, replacing only the onward visit arrays."""
    result = deepcopy(baseline)
    for instance in result:
        if instance["original_trip_id"] != ONWARD_TRIP:
            continue
        instance["original_stop_ids"] = list(ONWARD_STOPS)
        epoch = datetime.fromisoformat(instance["original_service_date"])
        shift = (epoch - datetime.fromisoformat(ANCHOR_DATE)).days * 86400
        for field, clocks in (("arrivals", ONWARD_ARRIVALS), ("departures", ONWARD_DEPARTURES)):
            instance["original_" + field] = list(clocks)
            instance["civil_" + field] = [(epoch + timedelta(seconds=value)).isoformat() for value in clocks]
            instance["projected_" + field] = [value + shift for value in clocks] if instance["active"] else None
    return result


def _build_archives(key):
    case = _case(key)
    _require((projection.ANCHOR_DATE, projection.TIMEZONE, projection.SOURCE_DATES,
              projection.MAX_SOURCE_SECONDS) == (ANCHOR_DATE, TIMEZONE, SOURCE_DATES, 118020),
             "The frozen calendar projection axis changed.")
    tables = _source(key)
    source_rows = projection._rows(tables["stop_times.txt"])
    permissions._validate_permissions(source_rows)
    decisions, calendars = projection._calendar_projection(tables)
    instances, trips, times = projection._trip_projection(tables, decisions)
    permissions._validate_permissions(times)
    permissions._verify_projected_permissions(source_rows, instances, times)
    baseline = prior.expected_ledger(case["family"])
    _require(sidecar_bytes(decisions) == sidecar_bytes(baseline["calendar_decisions"])
             and sidecar_bytes(instances) == sidecar_bytes(_dated_instances(baseline["instances"])),
             "Changed loop-visits calendars or complete original dated instances.")
    _require(len(source_rows) == len(times) == 14 and len(trips) == 3,
             "Expected two four-stop feeders and one six-visit onward service.")
    maximum = max(projection._seconds(row[field]) for row in source_rows
                  for field in ("arrival_time", "departure_time"))
    _require(maximum <= MAX_SOURCE_SECONDS, "Source clock exceeds the loop-visits bound.")
    feed, = projection._rows(tables["feed_info.txt"])
    replacements = {"calendar.txt": calendars, "trips.txt": trips, "stop_times.txt": times,
        "feed_info.txt": [dict(feed, feed_start_date="20261013", feed_end_date="20261013",
                               feed_version=PROJECTION_ID + "-" + key)]}
    projected = tables | {name: projection._csv_like(tables[name], rows) for name, rows in replacements.items()}
    original, derived = (interstop.projected_zip_bytes(value) for value in (tables, projected))
    coverage = deepcopy(baseline["coverage"])
    coverage["queries"] = [dict(coverage["queries"][0], id=key)]
    ledger = dict(baseline, projection_id=PROJECTION_ID, fixture_kind=FIXTURE_KIND, case_id=key,
                  instances=instances, calendar_decisions=decisions, coverage=coverage, max_source_seconds=maximum)
    for role, raw, members in (("source", original, tables), ("projected", derived, projected)):
        ledger[role + "_sha256"] = hashlib.sha256(raw).hexdigest()
        ledger[role + "_table_sha256"] = interstop._table_hashes(members)
    return original, derived, ledger


def _archives(key):
    values = _build_archives(key)
    for role, raw, pins in (("source", values[0], SOURCE_ZIP_SHA256),
                           ("projected", values[1], PROJECTED_ZIP_SHA256)):
        _require(key in pins and hashlib.sha256(raw).hexdigest() == pins[key],
                 "Loop-visits generator differs from its reviewed " + role + " ZIP.")
    _require(key in LEDGER_SHA256 and hashlib.sha256(sidecar_bytes(values[2])).hexdigest() == LEDGER_SHA256[key],
             "Loop-visits instance records differ from their reviewed date ledger.")
    return values


def _validate_inventory():
    integer_bounds = (QUERY_WINDOW_SECONDS, MAX_TRIP_DURATION_MINUTES, MAX_WALKING_SECONDS,
                      MAX_PUBLIC_TRANSPORT_RIDES, ACCESS_SEARCH_SECONDS, EGRESS_SEARCH_SECONDS,
                      MAX_SOURCE_SECONDS, *ONWARD_SEQUENCES, *ONWARD_ARRIVALS, *ONWARD_DEPARTURES)
    _require(FAMILIES == ("mixed", "same_day") and VARIANTS == (
        "open", "late_pickup", "late_dropoff", "stay_aboard", "no_pickup")
        and CASE_IDS == tuple(f"{family}_{variant}" for family in FAMILIES for variant in VARIANTS)
        and tuple(PERMISSIONS) == VARIANTS
        and tuple(SOURCE_ZIP_SHA256) == tuple(PROJECTED_ZIP_SHA256) == tuple(LEDGER_SHA256) == CASE_IDS
        and CASES == tuple(_case(key) for key in CASE_IDS)
        and SOURCE_FIXTURES == tuple(_files(key) for key in CASE_IDS) and QUERY_CASES == _query_cases()
        and (ORIGIN, DESTINATION_LONGITUDE) == ((.0061, .018), .027270)
        and (ANCHOR_DATE, TIMEZONE, SOURCE_DATES, CIVIL_DEPARTURE) == (
            "2026-10-13", "Australia/Melbourne", ("2026-10-12", "2026-10-13", "2026-10-14", "2026-10-15"),
            "2026-10-14T01:00:00")
        and (FIXTURE_ID, PROJECTION_ID, FIXTURE_KIND, SIDECAR_NAME) == (
            "homereach_loop_visits_v1", "homereach_loop_visits_projection_v1", "loop_visits", "loop-visits-projections.json")
        and (QUERY_WINDOW_SECONDS, MAX_TRIP_DURATION_MINUTES, MAX_WALKING_SECONDS, MAX_PUBLIC_TRANSPORT_RIDES,
             ACCESS_SEARCH_SECONDS, EGRESS_SEARCH_SECONDS, MAX_SOURCE_SECONDS) == (360, 40, 1200, 2, 300, 420, 93060)
        and (ONWARD_TRIP, ONWARD_SHAPE) == ("INTERSTOP_POSITION_ONWARD", "INTERSTOP_SHAPE_POSITION_ONWARD")
        and ONWARD_STOPS == tuple("INTERSTOP_" + name for name in ("B_IN", "B_OUT", "D", "B_OUT", "D", "C"))
        and ONWARD_SEQUENCES == (10, 20, 30, 40, 50, 60)
        and ONWARD_ARRIVALS == (3300, 4920, 5228, 5328, 5448, 5538)
        and ONWARD_DEPARTURES == (3300, 4987, 5258, 5388, 5478, 5538)
        and ONWARD_SHAPE_METRES == ("0.000", "666.799", "1333.598", "2000.397", "2667.196", "3333.995")
        and all(type(value) is int for value in integer_bounds),
        "Changed loop-visits input inventory.")


def expected_ledger(key):
    _validate_inventory()
    return _archives(key)[2]


def _inventory(work):
    _require(work.is_dir() and not work.is_symlink(), "Expected a regular loop-visits workspace.")
    _validate_inventory()
    files, ledgers = {}, {}
    for item in SOURCE_FIXTURES:
        source, projected, ledgers[item["key"]] = _archives(item["key"])
        files[item["source_name"]], files[item["projected_name"]] = source, projected
    sidecar = sidecar_bytes(ledgers)
    _require(hashlib.sha256(sidecar).hexdigest() == SIDECAR_SHA256,
             "Loop-visits ledger differs from its reviewed sidecar.")
    return files | {SIDECAR_NAME: sidecar}, ledgers


def write_fixtures(work: Path):
    """Validate all twenty archives and the ledger before exclusive creation."""
    work = Path(work)
    files, _ = _inventory(work)
    for name, raw in files.items():
        with (work / name).open("xb") as output:
            output.write(raw)
    return tuple(files)


def verify_inputs(work: Path):
    work = Path(work)
    files, ledgers = _inventory(work)
    for name, expected in files.items():
        path = work / name
        _require(path.is_file() and not path.is_symlink(), "Missing or irregular loop-visits input: " + name)
        with path.open("rb") as source:
            _require(source.read(len(expected) + 1) == expected, "Changed loop-visits input: " + name)
    return ledgers
