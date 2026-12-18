"""Audit complete intermediate-stop schedules around one physical transfer."""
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
TRIPS = ("INTERSTOP_POSITION_FEEDER_EARLY", "INTERSTOP_POSITION_FEEDER_LATE",
         "INTERSTOP_POSITION_ONWARD")
ROUTES = ("INTERSTOP_ROUTE_POSITION_FEEDER", "INTERSTOP_ROUTE_POSITION_FEEDER",
          "INTERSTOP_ROUTE_POSITION_ONWARD")
SHAPES = ("INTERSTOP_SHAPE_POSITION_FEEDER", "INTERSTOP_SHAPE_POSITION_FEEDER",
          "INTERSTOP_SHAPE_POSITION_ONWARD")
STOP_NAMES = (("D", "A", "B_IN", "C"), ("D", "A", "B_IN", "C"),
              ("B_IN", "B_OUT", "D", "C"))
ARRIVALS = ((3300, 3810, 4199, 6600), (3360, 3870, 4259, 6660),
            (3300, 4920, 5228, 5288))
DEPARTURES = ((3300, 3840, 4229, 6600), (3360, 3900, 4289, 6660),
              (3300, 4987, 5258, 5288))
DISTANCES = (("0.000", "2000.397", "2667.196", "4667.593"),
             ("0.000", "2000.397", "2667.196", "4667.593"),
             ("0.000", "666.799", "1333.598", "2000.397"))
DATES = ("2026-10-12", "2026-10-13", "2026-10-14", "2026-10-15")
MEMBERS = ("agency.txt", "stops.txt", "routes.txt", "trips.txt", "stop_times.txt",
           "calendar.txt", "shapes.txt", "feed_info.txt")
SIDECAR = "transfer-positions-projections.json"
FILENAMES = tuple(f"transfer-positions-{role}-{family}.gtfs.zip"
                  for family in FAMILIES for role in ("source", "projected")) + (SIDECAR,)
ARCHIVE_SHA256 = {
    "mixed": {
        "source": "39e4163c4528130e01a4a06728e40eea9bb52a293b7a17a3818672bfca65d6a8",
        "projected": "e6f3971d2b0e4ce8926f00e2b8290fb40caead82685c2a7c200e963d6592f7a7",
    },
    "same_day": {
        "source": "538cda61b5d80323eee36c2bb9be5efbe789d88ec67f10a6390c2039397cc40c",
        "projected": "96314b9e15838d94ddeb8f23f01e7e2a01a4831445246e4b99861a2cc88b4b62",
    },
}
SIDECAR_SHA256 = "acfc7c352edc3fe19c67c382d1872716332fecfcf53a7f9224ac1d8030bb364e"


@pytest.fixture
def fixture(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    return importlib.import_module("routing_transfer_positions_fixture")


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


def test_six_queries_retain_bounded_two_ride_access_and_egress(fixture):
    assert fixture.ORIGIN == (.0061, .018)
    assert fixture.CASE_IDS == FAMILIES
    assert fixture.DESTINATIONS == (("d_faster", .027266), ("tied", .027270), ("c_faster", .027275))
    assert [case["id"] for case in fixture.QUERY_CASES] == [
        family + "_" + label for family in FAMILIES for label in LABELS]
    assert (fixture.QUERY_WINDOW_SECONDS, fixture.MAX_TRIP_DURATION_MINUTES,
            fixture.MAX_WALKING_SECONDS, fixture.MAX_PUBLIC_TRANSPORT_RIDES,
            fixture.ACCESS_SEARCH_SECONDS, fixture.EGRESS_SEARCH_SECONDS) == (360, 40, 1200, 2, 300, 420)
    assert fixture.request_spec("2026-10-14T01:00:00") == {
        "native_date": "2026-10-13", "from_time": 90000, "to_time": 90360}


@pytest.mark.parametrize("family", FAMILIES)
def test_archives_retain_every_stop_clock_and_shape_distance(fixture, tmp_path, family):
    fixture.write_fixtures(tmp_path)
    ledger = fixture.verify_inputs(tmp_path)[family]
    days = (["20261013"] * 2 if family == "mixed" else ["20261014"] * 2) + ["20261014"]
    for role in ("source", "projected"):
        path = tmp_path / f"transfer-positions-{role}-{family}.gtfs.zip"
        raw, tables = _tables(path)
        assert hashlib.sha256(path.read_bytes()).hexdigest() == ARCHIVE_SHA256[family][role]
        assert ledger[role + "_sha256"] == ARCHIVE_SHA256[family][role]
        assert {name: hashlib.sha256(value).hexdigest() for name, value in raw.items()} == ledger[role + "_table_sha256"]
        identifiers = list(TRIPS) if role == "source" else [
            f"HRP_{day}_{trip}" for day, trip in zip(days, TRIPS, strict=True)]
        assert [row["trip_id"] for row in tables["trips.txt"]] == identifiers
        assert [row["route_id"] for row in tables["trips.txt"]] == list(ROUTES)
        assert [row["shape_id"] for row in tables["trips.txt"]] == list(SHAPES)
        assert [row["route_id"] for row in tables["routes.txt"]] == [ROUTES[0], ROUTES[2]]
        assert all(row["route_type"] == "3" for row in tables["routes.txt"])
        assert [row["stop_id"] for row in tables["stops.txt"]] == [
            "INTERSTOP_" + name for name in ("A", "B_IN", "B_OUT", "C", "D")]
        assert {row["stop_id"]: (row["stop_lon"], row["stop_lat"]) for row in tables["stops.txt"]} == {
            "INTERSTOP_A": ("0.0060000", "0.0180000"),
            "INTERSTOP_B_IN": ("0.0120000", "0.0180000"),
            "INTERSTOP_B_OUT": ("0.0180000", "0.0180000"),
            "INTERSTOP_C": ("0.0300000", "0.0180000"),
            "INTERSTOP_D": ("0.0240000", "0.0180000"),
        }
        assert raw["stop_times.txt"].splitlines()[0] == (
            b"trip_id,arrival_time,departure_time,stop_id,stop_sequence,pickup_type,drop_off_type,timepoint,shape_dist_traveled")
        assert raw["shapes.txt"].splitlines()[0] == (
            b"shape_id,shape_pt_lat,shape_pt_lon,shape_pt_sequence,shape_dist_traveled")
        assert len(tables["shapes.txt"]) == 8
        for index, longitudes in ((0, (.024, .006, .012, .030)), (2, (.012, .018, .024, .030))):
            shape = [row for row in tables["shapes.txt"] if row["shape_id"] == SHAPES[index]]
            assert [(float(row["shape_pt_lon"]), float(row["shape_pt_lat"]), row["shape_pt_sequence"])
                    for row in shape] == [(longitude, .018, str(i))
                                          for i, longitude in enumerate(longitudes, 1)]
            assert [row["shape_dist_traveled"] for row in shape] == list(DISTANCES[index])
        for index, trip_id in enumerate(identifiers):
            times = [row for row in tables["stop_times.txt"] if row["trip_id"] == trip_id]
            assert [row["stop_id"] for row in times] == ["INTERSTOP_" + name for name in STOP_NAMES[index]]
            assert [row["stop_sequence"] for row in times] == ["1", "2", "3", "4"]
            assert all(row["pickup_type"] == row["drop_off_type"] == "0" and row["timepoint"] == "1" for row in times)
            assert [row["shape_dist_traveled"] for row in times] == list(DISTANCES[index])
            shift = 86400 if role == "projected" or family == "mixed" and index < 2 else 0
            arrivals = [_seconds(row["arrival_time"]) for row in times]
            departures = [_seconds(row["departure_time"]) for row in times]
            assert arrivals == [value + shift for value in ARRIVALS[index]]
            assert departures == [value + shift for value in DEPARTURES[index]]
            assert [d - a for a, d in zip(arrivals, departures, strict=True)] == (
                [0, 30, 30, 0] if index < 2 else [0, 67, 30, 0])
        assert len(tables["stop_times.txt"]) == 12
        feed, = tables["feed_info.txt"]
        suffix = "_projection" if role == "projected" else ""
        assert feed["feed_version"] == f"homereach_transfer_positions{suffix}_v1-{family}"
        assert (feed["feed_start_date"], feed["feed_end_date"]) == (
            ("20261013", "20261013") if role == "projected" else ("20261012", "20261018"))
        calendars = tables["calendar.txt"]
        expected_services = ["INTERSTOP_FIRST", "INTERSTOP_SECOND"] if role == "source" else [
            f"HRP_{days[0]}_INTERSTOP_FIRST", "HRP_20261014_INTERSTOP_SECOND"]
        assert [row["service_id"] for row in calendars] == expected_services
        for index, calendar in enumerate(calendars):
            weekday = "tuesday" if role == "projected" or family == "mixed" and index == 0 else "wednesday"
            assert [calendar[day] for day in ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")] == [
                "1" if day == weekday else "0" for day in
                ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")]
            assert (calendar["start_date"], calendar["end_date"]) == (
                ("20261013", "20261013") if role == "projected" else ("20261012", "20261018"))


@pytest.mark.parametrize("family", FAMILIES)
def test_all_original_dates_and_unused_prefix_suffix_clocks_are_audited(fixture, family):
    ledger = fixture.expected_ledger(family)
    assert ledger["fixture_kind"] == "transfer_positions"
    assert ledger["projection_id"] == "homereach_transfer_positions_projection_v1"
    assert ledger["anchor_date"] == "2026-10-13" and ledger["timezone"] == "Australia/Melbourne"
    assert ledger["source_dates"] == list(DATES)
    assert len(ledger["instances"]) == 12 and len(ledger["calendar_decisions"]) == 8
    assert sum(row["active"] for row in ledger["instances"]) == 3
    for row in ledger["instances"]:
        index = TRIPS.index(row["original_trip_id"])
        day = "2026-10-13" if family == "mixed" and index < 2 else "2026-10-14"
        shift = 86400 if family == "mixed" and index < 2 else 0
        assert row["active"] is (row["original_service_date"] == day)
        assert row["original_service_id"] == "INTERSTOP_" + ("FIRST" if index < 2 else "SECOND")
        assert row["original_route_id"] == ROUTES[index]
        assert row["original_stop_ids"] == ["INTERSTOP_" + name for name in STOP_NAMES[index]]
        for field, clocks in (("arrivals", ARRIVALS[index]), ("departures", DEPARTURES[index])):
            originals = [clock + shift for clock in clocks]
            assert row["original_" + field] == originals
            assert row["projected_" + field] == ([clock + 86400 for clock in clocks] if row["active"] else None)
            epoch = datetime.fromisoformat(row["original_service_date"])
            assert row["civil_" + field] == [(epoch + timedelta(seconds=clock)).isoformat() for clock in originals]
        expected_id = "HRP_" + day.replace("-", "") + "_" + TRIPS[index] if row["active"] else None
        assert row["projected_trip_id"] == expected_id
        if row["active"]:
            assert row["projected_departures"][0] < 90000
            if index < 2:
                assert row["projected_arrivals"][-1] > 90360 + 2400
    for decision in ledger["calendar_decisions"]:
        day = "2026-10-13" if family == "mixed" and decision["original_service_id"] == "INTERSTOP_FIRST" else "2026-10-14"
        assert decision["calendar_in_range"] is True and decision["calendar_exception_type"] is None
        assert decision["active"] is decision["calendar_weekday_active"] is (decision["original_service_date"] == day)
    assert ledger["max_source_seconds"] == (93060 if family == "mixed" else 6660)
    assert ledger["original_source_unchanged"] is True and ledger["production_ready"] is False
    coverage = ledger["coverage"]
    assert (coverage["max_source_seconds_cap"], coverage["lookback_days"], coverage["query_window_seconds"],
            coverage["max_trip_duration_minutes"], coverage["all_required_dates_covered"]) == (93060, 1, 360, 40, True)
    assert [q["id"] for q in coverage["queries"]] == [family + "_" + label for label in LABELS]
    assert all(q["latest_arrival"] == "2026-10-14T01:46:00" and q["covered"] is True
               and q["required_service_dates"] == ["2026-10-13", "2026-10-14"] for q in coverage["queries"])


def test_staging_is_reproducible_and_sidecar_is_pinned(fixture, tmp_path):
    assert_reproducible_inventory(fixture, tmp_path, family="transfer_positions", keys=FAMILIES,
        filenames=FILENAMES, sidecar=SIDECAR, source_count=2, sidecar_sha256=SIDECAR_SHA256)


@pytest.mark.parametrize("filename", FILENAMES)
@pytest.mark.parametrize("damage", ("missing", "appended", "symlink"))
def test_every_staged_input_requires_exact_regular_bytes(fixture, tmp_path, filename, damage):
    fixture.write_fixtures(tmp_path)
    path = tmp_path / filename
    if damage == "missing":
        path.unlink()
    elif damage == "appended":
        path.write_bytes(path.read_bytes() + b" ")
    else:
        target = tmp_path / "target"
        path.rename(target)
        try:
            path.symlink_to(target)
        except OSError:
            pytest.skip("Filesystem does not permit this symlink test")
    with pytest.raises(ValueError, match="Missing or irregular|Changed transfer-positions input"):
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
    with pytest.raises(ValueError, match="Unknown transfer-positions case"):
        fixture.expected_ledger(key)


@pytest.mark.parametrize("table,before,after", (
    ("stop_times.txt", b"25:10:29", b"25:10:00"),
    ("stop_times.txt", b"25:50:00", b"25:40:00"),
    ("stop_times.txt", b",2667.196\n", b",666.799\n"),
    ("shapes.txt", b",2000.397\n", b",2000.396\n"),
    ("shapes.txt", b"0.0300000", b"0.0301000"),
    ("calendar.txt", b"INTERSTOP_FIRST,0,1,0", b"INTERSTOP_FIRST,0,0,1"),
))
def test_source_dwell_suffix_shape_distance_and_calendar_tamper_require_review(
        fixture, monkeypatch, tmp_path, table, before, after):
    original = fixture._source
    def changed(key):
        tables = original(key)
        assert before in tables[table]
        tables[table] = tables[table].replace(before, after)
        return tables
    monkeypatch.setattr(fixture, "_source", changed)
    with pytest.raises(ValueError, match="reviewed source ZIP"):
        fixture.write_fixtures(tmp_path)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("attribute,value", (
    ("ORIGIN", (.0121, .018)), ("MAX_SOURCE_SECONDS", 93059),
    ("MAX_PUBLIC_TRANSPORT_RIDES", 1), ("SIDECAR_NAME", "../elsewhere.json"),
    ("ACCESS_SEARCH_SECONDS", 667), ("EGRESS_SEARCH_SECONDS", 668),
    ("QUERY_WINDOW_SECONDS", 361), ("MAX_TRIP_DURATION_MINUTES", 50),
    ("MAX_WALKING_SECONDS", 1201), ("PROJECTION_ID", "other_projection"),
))
def test_changed_bounds_or_output_identity_fail_before_writing(fixture, monkeypatch, tmp_path, attribute, value):
    monkeypatch.setattr(fixture, attribute, value)
    with pytest.raises(ValueError, match="input inventory"):
        fixture.write_fixtures(tmp_path)
    assert not list(tmp_path.iterdir())


def test_missing_destination_case_fails_before_writing(fixture, monkeypatch, tmp_path):
    monkeypatch.setattr(fixture, "QUERY_CASES", fixture.QUERY_CASES[:-1])
    with pytest.raises(ValueError, match="input inventory"):
        fixture.write_fixtures(tmp_path)
    assert not list(tmp_path.iterdir())


def test_redirected_archive_path_fails_before_writing(fixture, monkeypatch, tmp_path):
    monkeypatch.setitem(fixture.SOURCE_FIXTURES[-1], "source_name", "../elsewhere.zip")
    with pytest.raises(ValueError, match="input inventory"):
        fixture.write_fixtures(tmp_path)
    assert not list(tmp_path.iterdir())


def test_changed_frozen_projection_axis_fails_before_writing(fixture, monkeypatch, tmp_path):
    monkeypatch.setattr(fixture.projection, "ANCHOR_DATE", "2026-10-14")
    with pytest.raises(ValueError, match="frozen calendar projection axis"):
        fixture.write_fixtures(tmp_path)
    assert not list(tmp_path.iterdir())


def test_symlink_workspace_is_rejected(fixture, tmp_path):
    target, link = tmp_path / "target", tmp_path / "link"
    target.mkdir()
    try:
        link.symlink_to(target, target_is_directory=True)
    except OSError:
        pytest.skip("Filesystem does not permit this symlink test")
    with pytest.raises(ValueError, match="regular transfer-positions workspace"):
        fixture.write_fixtures(link)
    assert not list(target.iterdir())
