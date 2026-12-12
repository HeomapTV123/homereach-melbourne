"""Check the final-walk timetables directly from the bytes R5 will consume."""
from __future__ import annotations

import csv
import hashlib
import importlib
from io import BytesIO, StringIO
from pathlib import Path
from zipfile import ZipFile

import pytest


TUESDAY = {"both": {"LOCAL", "EXPRESS"}, "local_only": {"LOCAL"}, "express_only": {"EXPRESS"}}
FILES = tuple(key + ".gtfs.zip" for key in TUESDAY)
DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


@pytest.fixture
def fixture(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    return importlib.import_module("routing_final_walk_fixture")


def _tables(raw):
    with ZipFile(BytesIO(raw)) as feed:
        assert len(feed.namelist()) == len(set(feed.namelist())) == 8
        assert "calendar_dates.txt" not in feed.namelist()
        return {name: list(csv.DictReader(StringIO(feed.read(name).decode("utf-8"))))
                for name in feed.namelist()}


@pytest.mark.parametrize("key", TUESDAY)
def test_controls_preserve_the_catalog_and_change_only_service_and_version(fixture, key):
    tables = _tables(fixture.archive(key))
    calendar = tables.pop("calendar.txt")
    assert [row["service_id"] for row in calendar] == ["LOCAL", "EXPRESS"]
    for row in calendar:
        assert (row["start_date"], row["end_date"]) == ("20261012", "20261018")
        expected = "tuesday" if row["service_id"] in TUESDAY[key] else "wednesday"
        assert [row[day] for day in DAYS] == ["1" if day == expected else "0" for day in DAYS]
    info, = tables["feed_info.txt"]
    assert info.pop("feed_version") == "homereach_final_walk_v1-" + key
    combined = _tables(fixture.archive("both"))
    del combined["calendar.txt"], combined["feed_info.txt"][0]["feed_version"]
    assert tables == combined


def test_four_connectors_two_westbound_rides_and_no_transfer(fixture):
    tables = _tables(fixture.archive("both"))
    agency, = tables["agency.txt"]
    assert (agency["agency_id"], agency["agency_timezone"]) == ("INTERSTOP", "Australia/Melbourne")
    assert [(s["stop_id"], float(s["stop_lon"]), float(s["stop_lat"])) for s in tables["stops.txt"]] == [
        ("INTERSTOP_A", 0.006, 0.018), ("INTERSTOP_B_IN", 0.012, 0.018),
        ("INTERSTOP_B_OUT", 0.018, 0.018), ("INTERSTOP_C", 0.030, 0.018)]
    assert [(r["route_id"], r["agency_id"], r["route_type"]) for r in tables["routes.txt"]] == [
        ("LOCAL", "INTERSTOP", "3"), ("EXPRESS", "INTERSTOP", "3")]
    assert [(r["trip_id"], r["route_id"], r["service_id"], r["shape_id"]) for r in tables["trips.txt"]] == [
        ("LOCAL",) * 4, ("EXPRESS",) * 4]
    times = tables["stop_times.txt"]
    assert [(r["trip_id"], r["stop_id"], int(r["stop_sequence"]), r["departure_time"]) for r in times] == [
        ("LOCAL", "INTERSTOP_C", 1, "08:04:00"), ("LOCAL", "INTERSTOP_B_OUT", 2, "08:07:00"),
        ("LOCAL", "INTERSTOP_B_IN", 3, "08:10:00"), ("EXPRESS", "INTERSTOP_C", 1, "08:05:00"),
        ("EXPRESS", "INTERSTOP_A", 2, "08:09:00")]
    assert all(r["arrival_time"] == r["departure_time"] and r["pickup_type"] == r["drop_off_type"] == "0"
               for r in times)
    lons = [0.030, 0.024, 0.018, 0.012, 0.006]
    assert [(r["shape_id"], int(r["shape_pt_sequence"]), float(r["shape_pt_lon"]), float(r["shape_pt_lat"]))
            for r in tables["shapes.txt"]] == [
        (trip, i, lon, 0.018) for trip, line in (("LOCAL", lons[:-1]), ("EXPRESS", lons))
        for i, lon in enumerate(line, 1)]


def test_repeatable_staging_with_independent_hashes(fixture, tmp_path):
    assert fixture.CASE_IDS == tuple(TUESDAY)
    assert fixture.write_fixtures(tmp_path) == FILES
    fixture.verify_inputs(tmp_path)
    for key, name in zip(TUESDAY, FILES, strict=True):
        raw = (tmp_path / name).read_bytes()
        assert raw == fixture.archive(key)
        assert hashlib.sha256(raw).hexdigest() == fixture.SOURCE_ZIP_SHA256[key]


@pytest.mark.parametrize("key", [None, False, 1, "LOCAL", "both.gtfs.zip", "../both"])
def test_only_declared_feeds_are_available(fixture, key):
    with pytest.raises(ValueError, match="Unknown final walk case"):
        fixture.archive(key)


@pytest.mark.parametrize("name", FILES)
def test_existing_feeds_are_never_replaced(fixture, tmp_path, name):
    path = tmp_path / name
    path.write_bytes(b"original")
    with pytest.raises(FileExistsError):
        fixture.write_fixtures(tmp_path)
    assert path.read_bytes() == b"original"


@pytest.mark.parametrize("name", FILES)
@pytest.mark.parametrize("damage", ["missing", "truncated", "appended", "swapped"])
def test_each_calendar_must_match_its_named_feed(fixture, tmp_path, name, damage):
    fixture.write_fixtures(tmp_path)
    path = tmp_path / name
    raw = path.read_bytes()
    if damage == "missing":
        path.unlink()
    elif damage == "swapped":
        path.write_bytes((tmp_path / FILES[FILES.index(name) - 1]).read_bytes())
    else:
        path.write_bytes(raw[:-1] if damage == "truncated" else raw + b"0")
    with pytest.raises(ValueError, match="irregular feed|Changed final walk feed"):
        fixture.verify_inputs(tmp_path)


def test_changed_generator_rejected_before_staging(fixture, tmp_path, monkeypatch):
    monkeypatch.setitem(fixture._TIMES, "EXPRESS", (("C", "08:05:00"), ("A", "08:09:01")))
    with pytest.raises(ValueError, match="differs from its reviewed archive"):
        fixture.write_fixtures(tmp_path)
    assert not list(tmp_path.iterdir())


def test_missing_control_rejected_before_staging(fixture, tmp_path, monkeypatch):
    monkeypatch.setattr(fixture, "CASE_IDS", ("both", "local_only"))
    with pytest.raises(ValueError, match="inventory"):
        fixture.write_fixtures(tmp_path)
    assert not list(tmp_path.iterdir())
