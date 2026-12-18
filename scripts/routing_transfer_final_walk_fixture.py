"""Two service-date feeds whose onward buses end on opposite sides of a home.

The original two feeders and their walking transfer remain unchanged. The
01:22:08 bus ends at the new D stop, while the 01:23:07 bus reaches C exactly
one minute later. Three real destination positions test both sides of the
destination-arrival tie without changing either bus timetable.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

from routing_competing_arrivals_fixture import _version
import routing_interstop_transfer_fixture as interstop
import routing_mixed_feasibility_fixture as mixed
import routing_service_day_projection as projection


FIXTURE_ID = "homereach_transfer_final_walk_v1"
PROJECTION_ID = "homereach_transfer_final_walk_projection_v1"
FIXTURE_KIND = "transfer_final_walk"
SIDECAR_NAME = "transfer-final-walk-projections.json"
CIVIL_DEPARTURE = interstop.CIVIL_DEPARTURE
ORIGIN = interstop.ORIGIN
QUERY_WINDOW_SECONDS = 360
MAX_TRIP_DURATION_MINUTES = 40
MAX_WALKING_SECONDS = 1200
ACCESS_SEARCH_SECONDS = 300
EGRESS_SEARCH_SECONDS = 420
STOP_COORDINATES = dict(interstop.STOP_COORDINATES, INTERSTOP_D=(0.024, 0.018))
DESTINATIONS = (("slower", 0.027266), ("tied", 0.027270), ("faster", 0.027275))
sidecar_bytes = interstop.sidecar_bytes
request_spec = interstop.request_spec
_require = interstop._require

_TEMPLATES = {"mixed": "mixed_valid", "same_day": "same_day_valid"}
CASE_IDS = tuple(_TEMPLATES)
SOURCE_ZIP_SHA256 = {
    "mixed": "3d6d3ad95f43c9f3a14ddd119be7c8444621f678c069b82c41021506a2762c0a",
    "same_day": "c13a908dac196bea1e89218f167a531d37ae9f556b18fcc834de5b20e41c489e",
}


def _case(key):
    _require(type(key) is str and key in _TEMPLATES, "Unknown transfer final walk case.")
    return {"id": key, "family": FIXTURE_KIND, "civil_departure": CIVIL_DEPARTURE, "projection_key": key}


def _files(key):
    return {"key": key, "fixture_kind": FIXTURE_KIND, "case_id": key,
            "source_name": f"source-{key}.gtfs.zip", "projected_name": f"projected-{key}.gtfs.zip"}


def _query_cases():
    return tuple(dict(_case(key), id=f"{key}_{label}", destination_lon=longitude)
                 for key in CASE_IDS for label, longitude in DESTINATIONS)


CASES = tuple(_case(key) for key in CASE_IDS)
SOURCE_FIXTURES = tuple(_files(key) for key in CASE_IDS)
QUERY_CASES = _query_cases()


def _source(key):
    _case(key)
    template = _TEMPLATES[key]
    tables = mixed.gtfs_tables(mixed._case(template))
    mixed._source_bytes(tables, template)
    stops = projection._rows(tables["stops.txt"])
    stops.append(dict(stop_id="INTERSTOP_D", stop_name="Fictional D",
                      stop_lat="0.0180000", stop_lon="0.0240000", location_type="0"))
    routes = projection._rows(tables["routes.txt"])
    onward, = [row for row in routes if row["route_id"] == "INTERSTOP_ROUTE_BC"]
    routes.append(dict(onward, route_id="INTERSTOP_ROUTE_BD", route_short_name="INTERSTOP_ROUTE_BD"))
    trips = projection._rows(tables["trips.txt"])
    earlier, = [row for row in trips if row["trip_id"] == "INTERSTOP_BC_61"]
    earlier.update(route_id="INTERSTOP_ROUTE_BD", shape_id="INTERSTOP_SHAPE_BD")
    times = projection._rows(tables["stop_times.txt"])
    for row in times:
        if row["trip_id"] == "INTERSTOP_BC_61" and row["stop_sequence"] == "2":
            row["stop_id"] = "INTERSTOP_D"
        if row["trip_id"] == "INTERSTOP_BC_120" and row["stop_sequence"] == "2":
            row.update(arrival_time="01:28:08", departure_time="01:28:08")
    shapes = projection._rows(tables["shapes.txt"])
    shapes.extend(dict(shape_id="INTERSTOP_SHAPE_BD", shape_pt_lat="0.0180000",
                       shape_pt_lon=longitude, shape_pt_sequence=str(index))
                  for index, longitude in enumerate(("0.0180000", "0.0240000"), 1))
    for name, rows in (("stops.txt", stops), ("routes.txt", routes), ("trips.txt", trips),
                       ("stop_times.txt", times), ("shapes.txt", shapes)):
        tables[name] = projection._csv_like(tables[name], rows)
    _version(tables, FIXTURE_ID + "-" + key)
    return tables


def _coverage(key):
    departure = datetime.fromisoformat(CIVIL_DEPARTURE)
    latest = departure + timedelta(seconds=QUERY_WINDOW_SECONDS, minutes=MAX_TRIP_DURATION_MINUTES)
    earliest = departure.date() - timedelta(days=interstop.MAX_SOURCE_SECONDS // 86400)
    required = [(earliest + timedelta(days=index)).isoformat()
                for index in range((latest.date() - earliest).days + 1)]
    _require(set(required).issubset(interstop.SOURCE_DATES),
             "Transfer final walk projection omits a required service date.")
    return {"max_source_seconds_cap": interstop.MAX_SOURCE_SECONDS, "lookback_days": 1,
            "query_window_seconds": QUERY_WINDOW_SECONDS,
            "max_trip_duration_minutes": MAX_TRIP_DURATION_MINUTES,
            "scope": "fixed_non_dst_fixture_dates", "all_required_dates_covered": True,
            "queries": [{"id": case["id"], "civil_departure": CIVIL_DEPARTURE,
                         "latest_arrival": latest.isoformat(), "earliest_service_date": earliest.isoformat(),
                         "latest_service_date": latest.date().isoformat(), "required_service_dates": required,
                         "covered": True} for case in QUERY_CASES if case["projection_key"] == key]}


def _archives(key):
    tables = _source(key)
    original = interstop.projected_zip_bytes(tables)
    _require(interstop._digest(original) == SOURCE_ZIP_SHA256[key],
             "Transfer final walk generator differs from its reviewed source ZIP.")
    projected, ledger = mixed._project(_TEMPLATES[key], tables, original)
    _version(projected, PROJECTION_ID + "-" + key)
    derived = interstop.projected_zip_bytes(projected)
    ledger.update(case_id=key, projection_id=PROJECTION_ID, fixture_kind=FIXTURE_KIND,
                  coverage=_coverage(key), projected_sha256=interstop._digest(derived),
                  projected_table_sha256=interstop._table_hashes(projected))
    return original, derived, ledger


def expected_ledger(key: str) -> dict:
    """Reconstruct the calendar ledger without trusting the staged archives."""
    return _archives(key)[2]


def _inventory(work):
    _require(work.is_dir() and not work.is_symlink(), "Expected a regular transfer final walk workspace.")
    _require(CASE_IDS == tuple(_TEMPLATES) == tuple(SOURCE_ZIP_SHA256)
             and CASES == tuple(_case(key) for key in CASE_IDS)
             and SOURCE_FIXTURES == tuple(_files(key) for key in CASE_IDS)
             and DESTINATIONS == (("slower", 0.027266), ("tied", 0.027270), ("faster", 0.027275))
             and QUERY_CASES == _query_cases(), "Changed transfer final walk input inventory.")
    files, ledgers = {}, {}
    for item in SOURCE_FIXTURES:
        key = item["key"]
        source, projected, ledgers[key] = _archives(key)
        files[item["source_name"]] = source
        files[item["projected_name"]] = projected
    files[SIDECAR_NAME] = sidecar_bytes(ledgers)
    return files, ledgers


def write_fixtures(work: Path) -> tuple[str, ...]:
    """Stage two original/projected feeds and their complete calendar ledger."""
    files, _ = _inventory(Path(work))
    for name, raw in files.items():
        with (Path(work) / name).open("xb") as handle:
            handle.write(raw)
    return tuple(files)


def verify_inputs(work: Path) -> dict:
    """Require byte-exact archives and ledger before any native route query."""
    work = Path(work)
    files, ledgers = _inventory(work)
    for name, expected in files.items():
        path = work / name
        _require(path.is_file() and not path.is_symlink(), "Missing or irregular transfer final walk input: " + name)
        with path.open("rb") as handle:
            _require(handle.read(len(expected) + 1) == expected, "Changed transfer final walk input: " + name)
    return ledgers
