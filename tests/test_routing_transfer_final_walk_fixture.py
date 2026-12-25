"""Check the staged clocks, terminal geography, and original service dates."""
from __future__ import annotations

import csv
import hashlib
import importlib
from io import StringIO
from pathlib import Path
from zipfile import ZipFile

import pytest

pytest.register_assert_rewrite("routing_projection_fixture_helpers")
from routing_projection_fixture_helpers import assert_reproducible_inventory


KEYS = ("mixed", "same_day")
SIDECAR = "transfer-final-walk-projections.json"
FILENAMES = tuple(f"{role}-{key}.gtfs.zip" for key in KEYS for role in ("source", "projected")) + (SIDECAR,)
TRIPS = ("INTERSTOP_AB_EARLY", "INTERSTOP_AB_LATE", "INTERSTOP_BC_61", "INTERSTOP_BC_120")
STOPS = (("INTERSTOP_A", 0.006), ("INTERSTOP_B_IN", 0.012), ("INTERSTOP_B_OUT", 0.018),
         ("INTERSTOP_C", 0.030), ("INTERSTOP_D", 0.024))
DESTINATIONS = (("slower", 0.027266), ("tied", 0.027270), ("faster", 0.027275))
CLOCKS = ("01:04:00", "01:09:59", "01:05:00", "01:10:00",
          "01:22:08", "01:27:08", "01:23:07", "01:28:08")
WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
TABLES = ("agency.txt", "stops.txt", "routes.txt", "trips.txt", "stop_times.txt",
          "calendar.txt", "shapes.txt", "feed_info.txt")


@pytest.fixture
def fixture(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    return importlib.import_module("routing_transfer_final_walk_fixture")


def _tables(path):
    with ZipFile(path) as archive:
        assert tuple(archive.namelist()) == TABLES
        assert all(item.date_time == (2026, 1, 1, 0, 0, 0) and item.compress_type == 0
                   for item in archive.infolist())
        raw = {name: archive.read(name) for name in TABLES}
    return raw, {name: list(csv.DictReader(StringIO(value.decode("utf-8")))) for name, value in raw.items()}


def test_six_queries_reuse_two_feeds_and_keep_endpoint_searches_bounded(fixture):
    assert fixture.CASE_IDS == KEYS
    assert fixture.DESTINATIONS == DESTINATIONS
    assert fixture.QUERY_CASES == tuple(
        {"id": f"{key}_{label}", "family": "transfer_final_walk", "projection_key": key,
         "civil_departure": "2026-10-14T01:00:00", "destination_lon": longitude}
        for key in KEYS for label, longitude in DESTINATIONS)
    assert fixture.ORIGIN == (0.0061, 0.018)
    assert fixture.STOP_COORDINATES == {name: (longitude, 0.018) for name, longitude in STOPS}
    assert (fixture.QUERY_WINDOW_SECONDS, fixture.MAX_TRIP_DURATION_MINUTES,
            fixture.MAX_WALKING_SECONDS, fixture.ACCESS_SEARCH_SECONDS, fixture.EGRESS_SEARCH_SECONDS) == (
                360, 40, 1200, 300, 420)
    assert fixture.request_spec("2026-10-14T01:00:00") == {
        "native_date": "2026-10-13", "from_time": 90000, "to_time": 90360}


@pytest.mark.parametrize("key", KEYS)
def test_archives_keep_original_dates_and_use_distinct_onward_terminals(fixture, tmp_path, key):
    fixture.write_fixtures(tmp_path)
    ledger = fixture.verify_inputs(tmp_path)[key]
    for role in ("source", "projected"):
        path = tmp_path / f"{role}-{key}.gtfs.zip"
        raw, tables = _tables(path)
        assert hashlib.sha256(path.read_bytes()).hexdigest() == ledger[role + "_sha256"]
        assert {name: hashlib.sha256(value).hexdigest() for name, value in raw.items()} == ledger[role + "_table_sha256"]
        assert [(row["stop_id"], float(row["stop_lon"]), float(row["stop_lat"])) for row in tables["stops.txt"]] == [
            (name, longitude, 0.018) for name, longitude in STOPS]
        assert [(row["route_id"], row["route_type"]) for row in tables["routes.txt"]] == [
            ("INTERSTOP_ROUTE_AB", "3"), ("INTERSTOP_ROUTE_BC", "3"), ("INTERSTOP_ROUTE_BD", "3")]
        trips = tables["trips.txt"]
        assert [row["route_id"] for row in trips] == [
            "INTERSTOP_ROUTE_AB", "INTERSTOP_ROUTE_AB", "INTERSTOP_ROUTE_BD", "INTERSTOP_ROUTE_BC"]
        assert [row["shape_id"] for row in trips] == [
            "INTERSTOP_SHAPE_AB", "INTERSTOP_SHAPE_AB", "INTERSTOP_SHAPE_BD", "INTERSTOP_SHAPE_BC"]
        days = ["20261013" if key == "mixed" else "20261014"] * 2 + ["20261014"] * 2
        expected_ids = list(TRIPS) if role == "source" else [
            f"HRP_{day}_{trip}" for day, trip in zip(days, TRIPS, strict=True)]
        assert [row["trip_id"] for row in trips] == expected_ids
        assert [row["trip_id"] for row in tables["stop_times.txt"]] == [trip for trip in expected_ids for _ in range(2)]
        assert [row["stop_id"] for row in tables["stop_times.txt"]] == [
            "INTERSTOP_A", "INTERSTOP_B_IN", "INTERSTOP_A", "INTERSTOP_B_IN",
            "INTERSTOP_B_OUT", "INTERSTOP_D", "INTERSTOP_B_OUT", "INTERSTOP_C"]
        clocks = ["25" + clock[2:] if role == "projected" or (key == "mixed" and index < 4) else clock
                  for index, clock in enumerate(CLOCKS)]
        for field in ("arrival_time", "departure_time"):
            assert [row[field] for row in tables["stop_times.txt"]] == clocks
        assert all(row["pickup_type"] == row["drop_off_type"] == "0" for row in tables["stop_times.txt"])
        assert [row["stop_sequence"] for row in tables["stop_times.txt"]] == ["1", "2"] * 4
        assert [(row["shape_id"], int(row["shape_pt_sequence"]), float(row["shape_pt_lon"]), float(row["shape_pt_lat"]))
                for row in tables["shapes.txt"]] == [
            ("INTERSTOP_SHAPE_" + name, index, longitude, 0.018)
            for name, points in (("AB", (0.006, 0.012)), ("BC", (0.018, 0.024, 0.030)), ("BD", (0.018, 0.024)))
            for index, longitude in enumerate(points, 1)]
        calendar = tables["calendar.txt"]
        expected_services = ["INTERSTOP_FIRST", "INTERSTOP_SECOND"]
        if role == "projected":
            expected_services = [f"HRP_{days[index * 2]}_{service}" for index, service in enumerate(expected_services)]
        assert [row["service_id"] for row in calendar] == expected_services
        for index, row in enumerate(calendar):
            active_day = "tuesday" if role == "projected" or (key == "mixed" and index == 0) else "wednesday"
            assert [row[day] for day in WEEKDAYS] == ["1" if day == active_day else "0" for day in WEEKDAYS]
            assert (row["start_date"], row["end_date"]) == (
                ("20261013", "20261013") if role == "projected" else ("20261012", "20261018"))
        feed, = tables["feed_info.txt"]
        version = "homereach_transfer_final_walk" + ("_projection" if role == "projected" else "")
        assert feed["feed_version"] == f"{version}_v1-{key}"


@pytest.mark.parametrize("key", KEYS)
def test_ledger_preserves_service_identity_and_covers_every_forty_minute_query(fixture, key):
    ledger = fixture.expected_ledger(key)
    assert (ledger["case_id"], ledger["projection_id"], ledger["fixture_kind"], ledger["anchor_date"], ledger["timezone"]) == (
        key, "homereach_transfer_final_walk_projection_v1", "transfer_final_walk", "2026-10-13", "Australia/Melbourne")
    assert ledger["source_dates"] == ["2026-10-12", "2026-10-13", "2026-10-14", "2026-10-15"]
    assert ledger["max_source_seconds"] == (90600 if key == "mixed" else 5288)
    assert ledger["original_source_unchanged"] is True and ledger["production_ready"] is False
    assert len(ledger["instances"]) == 16 and len(ledger["calendar_decisions"]) == 8
    active = [row for row in ledger["instances"] if row["active"]]
    assert [row["original_trip_id"] for row in active] == list(TRIPS)
    assert [row["original_service_date"] for row in active] == [
        "2026-10-13" if key == "mixed" else "2026-10-14"] * 2 + ["2026-10-14"] * 2
    assert [row["projected_arrivals"] for row in active] == [
        [90240, 90599], [90300, 90600], [91328, 91628], [91387, 91688]]
    assert all(row["projected_arrivals"] == row["projected_departures"] for row in active)
    assert [clock for row in active for clock in row["civil_arrivals"]] == ["2026-10-14T" + clock for clock in CLOCKS]
    assert [row["original_stop_ids"] for row in active] == [
        ["INTERSTOP_A", "INTERSTOP_B_IN"], ["INTERSTOP_A", "INTERSTOP_B_IN"],
        ["INTERSTOP_B_OUT", "INTERSTOP_D"], ["INTERSTOP_B_OUT", "INTERSTOP_C"]]
    assert [bus["projected_departures"][0] - feeder["projected_arrivals"][1] - 667
            for feeder in active[:2] for bus in active[2:]] == [62, 121, 61, 120]
    assert active[3]["projected_arrivals"][1] - active[2]["projected_arrivals"][1] == 60
    assert ledger["coverage"] == {
        "max_source_seconds_cap": 90600, "lookback_days": 1, "query_window_seconds": 360,
        "max_trip_duration_minutes": 40, "scope": "fixed_non_dst_fixture_dates", "all_required_dates_covered": True,
        "queries": [{"id": f"{key}_{label}", "civil_departure": "2026-10-14T01:00:00",
                     "latest_arrival": "2026-10-14T01:46:00", "earliest_service_date": "2026-10-13",
                     "latest_service_date": "2026-10-14", "required_service_dates": ["2026-10-13", "2026-10-14"],
                     "covered": True} for label, _ in DESTINATIONS]}


def test_inventory_is_exact_and_reproducible(fixture, tmp_path):
    assert_reproducible_inventory(
        fixture, tmp_path, family="transfer_final_walk", keys=KEYS, filenames=FILENAMES,
        sidecar=SIDECAR, source_count=2,
        sidecar_sha256="b5b1d630d0a1997b513ca39284f89e3f6e790dad1b26bf1d1cc21b102b0d75c0")


@pytest.mark.parametrize("filename", FILENAMES)
@pytest.mark.parametrize("damage", ["missing", "appended"])
def test_all_inputs_are_verified_before_routing(fixture, tmp_path, filename, damage):
    fixture.write_fixtures(tmp_path)
    path = tmp_path / filename
    if damage == "missing":
        path.unlink()
    else:
        path.write_bytes(path.read_bytes() + b" ")
    with pytest.raises(ValueError, match="Missing or irregular|Changed transfer final walk input"):
        fixture.verify_inputs(tmp_path)


@pytest.mark.parametrize("filename", FILENAMES)
def test_no_existing_input_is_overwritten(fixture, tmp_path, filename):
    path = tmp_path / filename
    path.write_bytes(b"existing")
    with pytest.raises(FileExistsError):
        fixture.write_fixtures(tmp_path)
    assert path.read_bytes() == b"existing"


@pytest.mark.parametrize("key", ["mixed_valid", "same_day_slower", "../mixed", False, None])
def test_unreviewed_feeds_are_rejected(fixture, key):
    with pytest.raises(ValueError, match="Unknown transfer final walk case"):
        fixture.expected_ledger(key)


@pytest.mark.parametrize("field", ["source_name", "projected_name", "key", "case_id", "fixture_kind"])
def test_inventory_cannot_redirect_staged_inputs(fixture, monkeypatch, tmp_path, field):
    monkeypatch.setitem(fixture.SOURCE_FIXTURES[-1], field, "../elsewhere")
    with pytest.raises(ValueError, match="input inventory"):
        fixture.write_fixtures(tmp_path)
    assert not list(tmp_path.iterdir())


def test_changed_terminal_clock_requires_new_reviewed_source_pin(fixture, monkeypatch, tmp_path):
    original = fixture._source

    def changed_source(key):
        tables = original(key)
        tables["stop_times.txt"] = tables["stop_times.txt"].replace(b"01:28:08", b"01:28:09")
        return tables

    monkeypatch.setattr(fixture, "_source", changed_source)
    with pytest.raises(ValueError, match="generator differs from its reviewed source ZIP"):
        fixture.write_fixtures(tmp_path)
    assert not list(tmp_path.iterdir())


def test_omitted_boundary_query_is_rejected_before_staging(fixture, monkeypatch, tmp_path):
    monkeypatch.setattr(fixture, "QUERY_CASES", fixture.QUERY_CASES[:-1])
    with pytest.raises(ValueError, match="input inventory"):
        fixture.write_fixtures(tmp_path)
    assert not list(tmp_path.iterdir())
