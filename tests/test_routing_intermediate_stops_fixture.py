"""Verify the full five-stop schedules, dwell clocks and original service dates."""
from __future__ import annotations

import csv
from datetime import datetime, timedelta
import hashlib
import importlib
from io import StringIO
from pathlib import Path
from zipfile import ZipFile

import pytest


pytest.register_assert_rewrite("routing_projection_fixture_helpers")
from routing_projection_fixture_helpers import assert_reproducible_inventory


FAMILIES = ("mixed", "same_day")
LABELS = ("d_faster", "tied", "c_faster")
TRIPS = ("INTERSTOP_MULTI_EARLY", "INTERSTOP_MULTI_LATE")
ROUTE_STOPS = ("A", "B_IN", "B_OUT", "D", "C")
ARRIVALS = (3780, 3840, 4200, 5228, 5288)
DEPARTURES = (3780, 3930, 4260, 5258, 5288)
DATES = ("2026-10-12", "2026-10-13", "2026-10-14", "2026-10-15")
MEMBERS = ("agency.txt", "stops.txt", "routes.txt", "trips.txt", "stop_times.txt",
           "calendar.txt", "shapes.txt", "feed_info.txt")
SIDECAR = "intermediate-stops-projections.json"
FILENAMES = tuple(f"intermediate-stops-{role}-{family}.gtfs.zip"
                  for family in FAMILIES for role in ("source", "projected")) + (SIDECAR,)


@pytest.fixture
def fixture(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    return importlib.import_module("routing_intermediate_stops_fixture")


def test_six_queries_board_only_at_the_intermediate_stop(fixture):
    assert fixture.ORIGIN == (.0121, .018)
    assert fixture.CASE_IDS == ("mixed", "same_day")
    assert fixture.DESTINATIONS == (("d_faster", .027266), ("tied", .027270), ("c_faster", .027275))
    assert [case["id"] for case in fixture.QUERY_CASES] == [
        family + "_" + label for family in ("mixed", "same_day")
        for label in ("d_faster", "tied", "c_faster")]
    assert (fixture.QUERY_WINDOW_SECONDS, fixture.MAX_TRIP_DURATION_MINUTES,
            fixture.MAX_WALKING_SECONDS, fixture.MAX_PUBLIC_TRANSPORT_RIDES,
            fixture.ACCESS_SEARCH_SECONDS, fixture.EGRESS_SEARCH_SECONDS) == (360, 40, 1200, 1, 300, 420)


def _seconds(clock):
    hours, minutes, seconds = map(int, clock.split(":"))
    return 3600 * hours + 60 * minutes + seconds


def _tables(path):
    with ZipFile(path) as archive:
        assert tuple(archive.namelist()) == MEMBERS
        assert all(item.date_time == (2026, 1, 1, 0, 0, 0) and item.compress_type == 0
                   for item in archive.infolist())
        raw = {name: archive.read(name) for name in MEMBERS}
    return raw, {name: list(csv.DictReader(StringIO(content.decode()))) for name, content in raw.items()}


@pytest.mark.parametrize("family", FAMILIES)
def test_archives_retain_full_route_shapes_and_each_stop_dwell(fixture, tmp_path, family):
    fixture.write_fixtures(tmp_path)
    ledger = fixture.verify_inputs(tmp_path)[family]
    days = ["20261013" if family == "mixed" else "20261014", "20261014"]
    for role in ("source", "projected"):
        path = tmp_path / f"intermediate-stops-{role}-{family}.gtfs.zip"
        raw, tables = _tables(path)
        assert hashlib.sha256(path.read_bytes()).hexdigest() == ledger[role + "_sha256"]
        assert {name: hashlib.sha256(value).hexdigest() for name, value in raw.items()} == ledger[role + "_table_sha256"]
        identifiers = list(TRIPS) if role == "source" else [
            f"HRP_{day}_{trip}" for day, trip in zip(days, TRIPS, strict=True)]
        assert [row["trip_id"] for row in tables["trips.txt"]] == identifiers
        assert [row["route_id"] for row in tables["trips.txt"]] == ["INTERSTOP_ROUTE_MULTI"] * 2
        assert [row["shape_id"] for row in tables["trips.txt"]] == ["INTERSTOP_SHAPE_MULTI"] * 2
        route, = tables["routes.txt"]
        assert route["route_id"] == "INTERSTOP_ROUTE_MULTI" and route["route_type"] == "3"
        assert [row["stop_id"] for row in tables["stops.txt"]] == [
            "INTERSTOP_" + name for name in ("A", "B_IN", "B_OUT", "C", "D")]
        shapes = tables["shapes.txt"]
        assert [(float(row["shape_pt_lon"]), float(row["shape_pt_lat"]), row["shape_pt_sequence"])
                for row in shapes] == [(longitude, .018, str(i))
                                      for i, longitude in enumerate((.006, .012, .018, .024, .030), 1)]
        assert {row["shape_id"] for row in shapes} == {"INTERSTOP_SHAPE_MULTI"}
        for index, trip_id in enumerate(identifiers):
            times = [row for row in tables["stop_times.txt"] if row["trip_id"] == trip_id]
            assert [row["stop_id"] for row in times] == ["INTERSTOP_" + name for name in ROUTE_STOPS]
            assert [row["stop_sequence"] for row in times] == ["1", "2", "3", "4", "5"]
            assert all(row["pickup_type"] == row["drop_off_type"] == "0" and row["timepoint"] == "1" for row in times)
            shift = 60 * index + (86400 if role == "projected" or family == "mixed" and index == 0 else 0)
            arrivals = [_seconds(row["arrival_time"]) for row in times]
            departures = [_seconds(row["departure_time"]) for row in times]
            assert arrivals == [value + shift for value in ARRIVALS]
            assert departures == [value + shift for value in DEPARTURES]
            assert [d - a for a, d in zip(arrivals, departures, strict=True)] == [0, 90, 60, 30, 0]
        assert len(tables["stop_times.txt"]) == 10
        feed, = tables["feed_info.txt"]
        suffix = "_projection" if role == "projected" else ""
        assert feed["feed_version"] == f"homereach_intermediate_stops{suffix}_v1-{family}"


@pytest.mark.parametrize("family", FAMILIES)
def test_all_original_service_dates_and_extended_clocks_are_audited(fixture, family):
    ledger = fixture.expected_ledger(family)
    assert ledger["fixture_kind"] == "intermediate_stops"
    assert ledger["projection_id"] == "homereach_intermediate_stops_projection_v1"
    assert ledger["anchor_date"] == "2026-10-13" and ledger["timezone"] == "Australia/Melbourne"
    assert ledger["source_dates"] == list(DATES)
    assert len(ledger["instances"]) == len(ledger["calendar_decisions"]) == 8
    assert sum(row["active"] for row in ledger["instances"]) == 2
    for row in ledger["instances"]:
        index = TRIPS.index(row["original_trip_id"])
        day = "2026-10-13" if family == "mixed" and index == 0 else "2026-10-14"
        shift = index * 60 + (86400 if family == "mixed" and index == 0 else 0)
        assert row["active"] is (row["original_service_date"] == day)
        assert row["original_service_id"] == "INTERSTOP_" + ("FIRST" if index == 0 else "SECOND")
        assert row["original_route_id"] == "INTERSTOP_ROUTE_MULTI"
        assert row["original_stop_ids"] == ["INTERSTOP_" + name for name in ROUTE_STOPS]
        for field, clocks in (("arrivals", ARRIVALS), ("departures", DEPARTURES)):
            originals = [clock + shift for clock in clocks]
            projected = [clock + 86400 + 60 * index for clock in clocks] if row["active"] else None
            assert row["original_" + field] == originals
            assert row["projected_" + field] == projected
            epoch = datetime.fromisoformat(row["original_service_date"])
            assert row["civil_" + field] == [(epoch + timedelta(seconds=clock)).isoformat() for clock in originals]
        expected_id = "HRP_" + day.replace("-", "") + "_" + TRIPS[index] if row["active"] else None
        assert row["projected_trip_id"] == expected_id
    for decision in ledger["calendar_decisions"]:
        day = "2026-10-13" if family == "mixed" and decision["original_service_id"] == "INTERSTOP_FIRST" else "2026-10-14"
        assert decision["calendar_in_range"] is True and decision["calendar_exception_type"] is None
        assert decision["active"] is decision["calendar_weekday_active"] is (decision["original_service_date"] == day)
    assert ledger["max_source_seconds"] == (91688 if family == "mixed" else 5348)
    assert ledger["original_source_unchanged"] is True and ledger["production_ready"] is False
    coverage = ledger["coverage"]
    assert (coverage["max_source_seconds_cap"], coverage["lookback_days"], coverage["query_window_seconds"],
            coverage["max_trip_duration_minutes"], coverage["all_required_dates_covered"]) == (91688, 1, 360, 40, True)
    assert [q["id"] for q in coverage["queries"]] == [family + "_" + label for label in LABELS]
    assert all(q["latest_arrival"] == "2026-10-14T01:46:00" and q["covered"] is True
               and q["required_service_dates"] == ["2026-10-13", "2026-10-14"] for q in coverage["queries"])


def test_staging_is_reproducible_and_sidecar_is_pinned(fixture, tmp_path):
    assert_reproducible_inventory(fixture, tmp_path, family="intermediate_stops", keys=FAMILIES,
        filenames=FILENAMES, sidecar=SIDECAR, source_count=2,
        sidecar_sha256="9413ee0dee5f6f35e8396fc77cb0eb1b67a98dc765b9a4e759439e3ee1c9c440")


@pytest.mark.parametrize("filename", FILENAMES)
@pytest.mark.parametrize("damage", ("missing", "appended"))
def test_all_staged_inputs_are_required_without_extra_bytes(fixture, tmp_path, filename, damage):
    fixture.write_fixtures(tmp_path)
    path = tmp_path / filename
    if damage == "missing":
        path.unlink()
    else:
        path.write_bytes(path.read_bytes() + b" ")
    with pytest.raises(ValueError, match="Missing or irregular|Changed intermediate-stops input"):
        fixture.verify_inputs(tmp_path)


@pytest.mark.parametrize("filename", FILENAMES)
def test_staging_does_not_overwrite_existing_files(fixture, tmp_path, filename):
    path = tmp_path / filename
    path.write_bytes(b"existing")
    with pytest.raises(FileExistsError):
        fixture.write_fixtures(tmp_path)
    assert path.read_bytes() == b"existing"


@pytest.mark.parametrize("key", ("mixed_tied", "../mixed", None, False))
def test_only_two_declared_calendar_families_are_accepted(fixture, key):
    with pytest.raises(ValueError, match="Unknown intermediate-stops case"):
        fixture.expected_ledger(key)


@pytest.mark.parametrize("table,before,after", (
    ("stop_times.txt", b"25:05:30", b"25:05:31"),
    ("stop_times.txt", b"25:27:38", b"25:27:08"),
    ("shapes.txt", b"0.0300000", b"0.0301000"),
    ("calendar.txt", b"INTERSTOP_FIRST,0,1,0", b"INTERSTOP_FIRST,0,0,1"),
))
def test_source_clock_dwell_shape_and_calendar_changes_require_review(fixture, monkeypatch, tmp_path, table, before, after):
    original = fixture._source
    def changed(key):
        tables = original(key)
        tables[table] = tables[table].replace(before, after)
        return tables
    monkeypatch.setattr(fixture, "_source", changed)
    with pytest.raises(ValueError, match="reviewed source ZIP"):
        fixture.write_fixtures(tmp_path)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("attribute,value", (
    ("ORIGIN", (.0061, .018)), ("MAX_SOURCE_SECONDS", 90600),
    ("MAX_PUBLIC_TRANSPORT_RIDES", 2), ("SIDECAR_NAME", "../elsewhere.json"),
))
def test_changed_query_bounds_or_output_name_are_rejected_before_writing(fixture, monkeypatch, tmp_path, attribute, value):
    monkeypatch.setattr(fixture, attribute, value)
    with pytest.raises(ValueError, match="input inventory"):
        fixture.write_fixtures(tmp_path)
    assert not list(tmp_path.iterdir())


def test_a_missing_destination_case_is_rejected(fixture, monkeypatch, tmp_path):
    monkeypatch.setattr(fixture, "QUERY_CASES", fixture.QUERY_CASES[:-1])
    with pytest.raises(ValueError, match="input inventory"):
        fixture.write_fixtures(tmp_path)
    assert not list(tmp_path.iterdir())


def test_redirected_archive_path_is_rejected(fixture, monkeypatch, tmp_path):
    monkeypatch.setitem(fixture.SOURCE_FIXTURES[-1], "source_name", "../elsewhere.zip")
    with pytest.raises(ValueError, match="input inventory"):
        fixture.write_fixtures(tmp_path)
    assert not list(tmp_path.iterdir())
