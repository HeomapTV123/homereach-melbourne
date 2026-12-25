"""Check the original calendars and three-leg versus five-leg timetable contract."""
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


FAMILIES = ("mixed", "same_day")
DESTINATIONS = (("direct_faster", .027266), ("tied", .027270), ("transfer_faster", .027275))
TRIPS = ("INTERSTOP_AB_EARLY", "INTERSTOP_AB_LATE", "INTERSTOP_DIRECT_AD", "INTERSTOP_BC_120")
CLOCKS = ((3840, 4199), (3900, 4200), (3930, 5228), (4987, 5288))
CORRIDORS = (("A", "B_IN"), ("A", "B_IN"), ("A", "D"), ("B_OUT", "C"))
SIDECAR = "direct-transfer-projections.json"
FILENAMES = tuple(f"direct-transfer-{role}-{family}.gtfs.zip"
                  for family in FAMILIES for role in ("source", "projected")) + (SIDECAR,)
TABLES = ("agency.txt", "stops.txt", "routes.txt", "trips.txt", "stop_times.txt",
          "calendar.txt", "shapes.txt", "feed_info.txt")


@pytest.fixture
def fixture(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    return importlib.import_module("routing_direct_transfer_fixture")


def _seconds(clock):
    hours, minutes, seconds = map(int, clock.split(":"))
    return 3600 * hours + 60 * minutes + seconds


def _tables(path):
    with ZipFile(path) as zipped:
        assert tuple(zipped.namelist()) == TABLES
        assert all(item.date_time == (2026, 1, 1, 0, 0, 0) and item.compress_type == 0
                   for item in zipped.infolist())
        raw = {name: zipped.read(name) for name in TABLES}
    return raw, {name: list(csv.DictReader(StringIO(content.decode()))) for name, content in raw.items()}


def test_six_queries_reuse_the_accepted_graph_and_search_bounds(fixture):
    assert fixture.CASE_IDS == FAMILIES
    assert fixture.DESTINATIONS == DESTINATIONS
    assert fixture.QUERY_CASES == tuple(dict(id=family + "_" + label, family="direct_transfer",
        projection_key=family, civil_departure="2026-10-14T01:00:00", destination_lon=longitude)
        for family in FAMILIES for label, longitude in DESTINATIONS)
    assert fixture.ORIGIN == (.0061, .018)
    assert fixture.STOP_COORDINATES == {"INTERSTOP_" + stop: (longitude, .018)
        for stop, longitude in (("A", .006), ("B_IN", .012), ("B_OUT", .018), ("C", .030), ("D", .024))}
    assert (fixture.QUERY_WINDOW_SECONDS, fixture.MAX_TRIP_DURATION_MINUTES,
        fixture.MAX_WALKING_SECONDS, fixture.ACCESS_SEARCH_SECONDS, fixture.EGRESS_SEARCH_SECONDS) == (
            360, 40, 1200, 300, 420)


@pytest.mark.parametrize("family", FAMILIES)
def test_staged_archives_have_one_direct_service_and_two_feeders(fixture, tmp_path, family):
    fixture.write_fixtures(tmp_path)
    ledger = fixture.verify_inputs(tmp_path)[family]
    dates = ["20261013" if family == "mixed" else "20261014"] * 2 + ["20261014"] * 2
    for role in ("source", "projected"):
        archive = tmp_path / f"direct-transfer-{role}-{family}.gtfs.zip"
        raw, tables = _tables(archive)
        assert hashlib.sha256(archive.read_bytes()).hexdigest() == ledger[role + "_sha256"]
        assert {name: hashlib.sha256(value).hexdigest() for name, value in raw.items()} == ledger[role + "_table_sha256"]
        identifiers = list(TRIPS) if role == "source" else [
            f"HRP_{day}_{trip}" for day, trip in zip(dates, TRIPS, strict=True)]
        rides = tables["trips.txt"]
        assert [row["trip_id"] for row in rides] == identifiers
        assert [row["route_id"] for row in rides] == ["INTERSTOP_ROUTE_" + name for name in ("AB", "AB", "AD", "BC")]
        assert [row["shape_id"] for row in rides] == ["INTERSTOP_SHAPE_" + name for name in ("AB", "AB", "AD", "BC")]
        assert [row["route_id"] for row in tables["routes.txt"]] == ["INTERSTOP_ROUTE_" + name for name in ("AB", "BC", "AD")]
        assert all(row["route_type"] == "3" for row in tables["routes.txt"])
        times = tables["stop_times.txt"]
        assert [row["trip_id"] for row in times] == [trip for trip in identifiers for _ in range(2)]
        assert [row["stop_id"] for row in times] == ["INTERSTOP_" + stop for corridor in CORRIDORS for stop in corridor]
        expected = [clock + (86400 if role == "projected" or (family == "mixed" and index < 2) else 0)
                    for index, clocks in enumerate(CLOCKS) for clock in clocks]
        for field in ("arrival_time", "departure_time"):
            assert [_seconds(row[field]) for row in times] == expected
        assert [row["stop_sequence"] for row in times] == ["1", "2"] * 4
        assert all(row["pickup_type"] == row["drop_off_type"] == "0" for row in times)
        direct_shape = [row for row in tables["shapes.txt"] if row["shape_id"] == "INTERSTOP_SHAPE_AD"]
        assert [(float(row["shape_pt_lon"]), float(row["shape_pt_lat"]), row["shape_pt_sequence"])
                for row in direct_shape] == [(.006, .018, "1"), (.024, .018, "2")]
        assert not any(row["shape_id"] == "INTERSTOP_SHAPE_BD" for row in tables["shapes.txt"])
        feed, = tables["feed_info.txt"]
        suffix = "_projection" if role == "projected" else ""
        assert feed["feed_version"] == f"homereach_direct_transfer{suffix}_v1-{family}"


@pytest.mark.parametrize("family", FAMILIES)
def test_every_original_instance_has_the_declared_service_date_and_clock(fixture, family):
    ledger = fixture.expected_ledger(family)
    assert ledger["fixture_kind"] == "direct_transfer"
    assert ledger["projection_id"] == "homereach_direct_transfer_projection_v1"
    assert ledger["anchor_date"] == "2026-10-13" and ledger["timezone"] == "Australia/Melbourne"
    assert ledger["source_dates"] == ["2026-10-12", "2026-10-13", "2026-10-14", "2026-10-15"]
    assert len(ledger["instances"]) == 16 and len(ledger["calendar_decisions"]) == 8
    for row in ledger["instances"]:
        index = TRIPS.index(row["original_trip_id"])
        day = "2026-10-13" if family == "mixed" and index < 2 else "2026-10-14"
        assert row["active"] is (row["original_service_date"] == day)
        assert row["original_stop_ids"] == ["INTERSTOP_" + stop for stop in CORRIDORS[index]]
        clocks = [value + (86400 if family == "mixed" and index < 2 else 0) for value in CLOCKS[index]]
        assert row["original_arrivals"] == row["original_departures"] == clocks
        projected = [value + 86400 for value in CLOCKS[index]] if row["active"] else None
        assert row["projected_arrivals"] == row["projected_departures"] == projected
        assert row["original_service_id"] == "INTERSTOP_" + ("FIRST" if index < 2 else "SECOND")
    assert ledger["max_source_seconds"] == (90600 if family == "mixed" else 5288)
    coverage = ledger["coverage"]
    assert coverage["max_trip_duration_minutes"] == 40 and coverage["all_required_dates_covered"] is True
    assert [q["id"] for q in coverage["queries"]] == [family + "_" + label for label, _ in DESTINATIONS]
    assert all(q["latest_arrival"] == "2026-10-14T01:46:00" and q["covered"] is True
               and q["required_service_dates"] == ["2026-10-13", "2026-10-14"] for q in coverage["queries"])
    assert ledger["original_source_unchanged"] is True and ledger["production_ready"] is False


def test_archives_and_sidecar_are_reproducible(fixture, tmp_path):
    assert_reproducible_inventory(fixture, tmp_path, family="direct_transfer", keys=FAMILIES,
        filenames=FILENAMES, sidecar=SIDECAR, source_count=2,
        sidecar_sha256="82202147db5cae876f60e28c9919d713b3eeedbf9324d34cd9e040c791043a6d")


@pytest.mark.parametrize("filename", FILENAMES)
@pytest.mark.parametrize("damage", ["missing", "appended"])
def test_corrupt_or_missing_inputs_are_rejected(fixture, tmp_path, filename, damage):
    fixture.write_fixtures(tmp_path)
    path = tmp_path / filename
    if damage == "missing":
        path.unlink()
    else:
        path.write_bytes(path.read_bytes() + b" ")
    with pytest.raises(ValueError, match="Missing or irregular|Changed direct-transfer input"):
        fixture.verify_inputs(tmp_path)


@pytest.mark.parametrize("filename", FILENAMES)
def test_existing_staged_inputs_are_preserved(fixture, tmp_path, filename):
    path = tmp_path / filename
    path.write_bytes(b"existing")
    with pytest.raises(FileExistsError):
        fixture.write_fixtures(tmp_path)
    assert path.read_bytes() == b"existing"


@pytest.mark.parametrize("key", ["mixed_valid", "mixed_tied", "../mixed", False, None])
def test_unknown_families_are_rejected(fixture, key):
    with pytest.raises(ValueError, match="Unknown direct-transfer case"):
        fixture.expected_ledger(key)


def test_redirected_input_name_is_rejected_before_writing(fixture, monkeypatch, tmp_path):
    monkeypatch.setitem(fixture.SOURCE_FIXTURES[-1], "source_name", "../elsewhere")
    with pytest.raises(ValueError, match="input inventory"):
        fixture.write_fixtures(tmp_path)
    assert not list(tmp_path.iterdir())


def test_changed_direct_timetable_requires_a_new_reviewed_pin(fixture, monkeypatch, tmp_path):
    original = fixture._source
    def changed(key):
        tables = original(key)
        tables["stop_times.txt"] = tables["stop_times.txt"].replace(b"01:05:30", b"01:05:31")
        return tables
    monkeypatch.setattr(fixture, "_source", changed)
    with pytest.raises(ValueError, match="reviewed source ZIP"):
        fixture.write_fixtures(tmp_path)
    assert not list(tmp_path.iterdir())


def test_an_omitted_competition_case_is_rejected(fixture, monkeypatch, tmp_path):
    monkeypatch.setattr(fixture, "QUERY_CASES", fixture.QUERY_CASES[:-1])
    with pytest.raises(ValueError, match="input inventory"):
        fixture.write_fixtures(tmp_path)
    assert not list(tmp_path.iterdir())
