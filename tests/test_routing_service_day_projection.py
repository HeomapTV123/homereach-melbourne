"""Independent calendar/clock examples and preservation guards for projection."""
from __future__ import annotations

import csv
from datetime import datetime
import hashlib
import importlib.util
from io import StringIO
from pathlib import Path
import sys
from zipfile import ZIP_STORED, ZipFile

import pytest


ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("routing_projection_under_test", ROOT / "scripts/routing_service_day_projection.py")
m = importlib.util.module_from_spec(spec)
old_path = sys.path.copy()
try:
    sys.path.insert(0, str(ROOT / "scripts"))
    spec.loader.exec_module(m)
finally:
    sys.path[:] = old_path


TRANSFER_CASES = (
    "mixed_day_transfer", "same_day_transfer", "mixed_remove_first", "mixed_remove_second",
    "mixed_impossible_connection", "same_day_remove_first", "same_day_remove_second",
    "same_day_impossible_connection",
)
# Values are independently declared examples, not generated from projector code.
SERVICE_DAY_TRIPS = (
    ("SD_TRIP_DAY", "SD_TUESDAY", 29100, 29400, "2026-10-13", 29100, 29400),
    ("SD_TRIP_WEDNESDAY", "SD_WEDNESDAY", 32700, 33000, "2026-10-14", 119100, 119400),
    ("SD_TRIP_ADDED_DAY", "SD_ADDED", 36300, 36600, "2026-10-13", 36300, 36600),
    ("SD_TRIP_REMOVED_DAY", "SD_REMOVED", 39900, 40200, None, None, None),
    ("SD_TRIP_CROSS", "SD_TUESDAY", 86280, 86580, "2026-10-13", 86280, 86580),
    ("SD_TRIP_24", "SD_TUESDAY", 87300, 87600, "2026-10-13", 87300, 87600),
    ("SD_TRIP_25", "SD_TUESDAY", 90300, 90600, "2026-10-13", 90300, 90600),
    ("SD_TRIP_32", "SD_TUESDAY", 117720, 118020, "2026-10-13", 117720, 118020),
    ("SD_TRIP_ADDED", "SD_ADDED", 93900, 94200, "2026-10-13", 93900, 94200),
    ("SD_TRIP_REMOVED", "SD_REMOVED", 97500, 97800, None, None, None),
)


def rows(table):
    return list(csv.DictReader(StringIO(table.decode("utf-8"))))


def source_fixture(tmp_path, key="service_day"):
    source = tmp_path / (key + ".zip")
    if key == "service_day":
        m.service_day.write_gtfs(source)
    else:
        case = next(case for case in m.transfer.CASES if case["id"] == key)
        m.transfer.write_gtfs(source, case)
    return source


def kwargs(key):
    return {"fixture_kind": "service_day" if key == "service_day" else "transfer",
            "case_id": None if key == "service_day" else key}


def test_boundary_projection_keeps_all_original_service_instances_and_exclusions(tmp_path):
    source = source_fixture(tmp_path)
    before = source.read_bytes()
    tables, audit = m.prepare_projection(source, fixture_kind="service_day")
    assert source.read_bytes() == before
    assert audit["source_sha256"] == hashlib.sha256(before).hexdigest()
    assert audit["original_source_unchanged"] is True
    assert audit["production_ready"] is False
    assert audit["max_source_seconds"] == 118020
    assert audit["source_dates"] == ["2026-10-12", "2026-10-13", "2026-10-14", "2026-10-15"]
    assert len(audit["instances"]) == 40
    active = [item for item in audit["instances"] if item["active"]]
    assert len(active) == 8
    for trip_id, service_id, original_start, original_end, service_date, start, end in SERVICE_DAY_TRIPS:
        trip_instances = [item for item in audit["instances"] if item["original_trip_id"] == trip_id]
        assert len(trip_instances) == 4
        for item in trip_instances:
            assert item["original_service_id"] == service_id
            assert item["original_arrivals"] == [original_start, original_end]
            assert item["original_departures"] == [original_start, original_end]
            assert item["original_stop_ids"] == ["SMOKE_WEST", "SMOKE_EAST"]
            expected_active = item["original_service_date"] == service_date
            assert item["active"] is expected_active
            if expected_active:
                assert item["projected_arrivals"] == [start, end]
                assert item["projected_departures"] == [start, end]
                assert item["projected_trip_id"] == "HRP_" + service_date.replace("-", "") + "_" + trip_id
            else:
                assert item["projected_trip_id"] is None
                assert item["projected_service_id"] is None
                assert item["projected_arrivals"] is None
                assert item["projected_departures"] is None
    after_32 = next(item for item in active if item["original_trip_id"] == "SD_TRIP_32")
    assert after_32["civil_departures"] == ["2026-10-14T08:42:00", "2026-10-14T08:47:00"]
    crossing = next(item for item in active if item["original_trip_id"] == "SD_TRIP_CROSS")
    assert crossing["civil_arrivals"] == ["2026-10-13T23:58:00", "2026-10-14T00:03:00"]
    assert "calendar_dates.txt" not in tables
    assert {row["trip_id"] for row in rows(tables["trips.txt"])} == {item["projected_trip_id"] for item in active}


def test_calendar_exceptions_are_applied_to_original_dates_not_anchor(tmp_path):
    tables, audit = m.prepare_projection(source_fixture(tmp_path), fixture_kind="service_day")
    assert len(audit["calendar_decisions"]) == 16
    decisions = {(item["original_service_id"], item["original_service_date"]): item
                 for item in audit["calendar_decisions"]}
    added = decisions[("SD_ADDED", "2026-10-13")]
    assert added["calendar_weekday_active"] is False
    assert added["calendar_exception_type"] == 1
    assert added["active"] is True
    removed = decisions[("SD_REMOVED", "2026-10-13")]
    assert removed["calendar_weekday_active"] is True
    assert removed["calendar_exception_type"] == 2
    assert removed["active"] is False
    assert decisions[("SD_ADDED", "2026-10-14")]["active"] is False
    assert decisions[("SD_WEDNESDAY", "2026-10-14")]["active"] is True
    assert all(not item["active"] for item in decisions.values()
               if item["original_service_date"] in {"2026-10-12", "2026-10-15"})
    calendar = rows(tables["calendar.txt"])
    assert {row["service_id"] for row in calendar} == {
        "HRP_20261013_SD_TUESDAY", "HRP_20261013_SD_ADDED", "HRP_20261014_SD_WEDNESDAY"}
    assert all(row["start_date"] == row["end_date"] == "20261013" for row in calendar)
    assert all(row["tuesday"] == "1" and all(row[day] == "0" for day in
               ("monday", "wednesday", "thursday", "friday", "saturday", "sunday")) for row in calendar)


@pytest.mark.parametrize("identifier", TRANSFER_CASES)
def test_mixed_and_same_day_transfers_share_native_axis_preserving_original_identity(tmp_path, identifier):
    tables, audit = m.prepare_projection(source_fixture(tmp_path, identifier), **kwargs(identifier))
    assert len(audit["calendar_decisions"]) == 8
    assert len(audit["instances"]) == 8
    active = {item["original_trip_id"]: item for item in audit["instances"] if item["active"]}
    expected = {"TRANSFER_AB", "TRANSFER_BC"}
    if "remove_first" in identifier:
        expected.remove("TRANSFER_AB")
    if "remove_second" in identifier:
        expected.remove("TRANSFER_BC")
    assert set(active) == expected
    if "TRANSFER_AB" in active:
        first = active["TRANSFER_AB"]
        assert first["projected_arrivals"] == [90300, 90600]
        assert first["civil_departures"] == ["2026-10-14T01:05:00", "2026-10-14T01:10:00"]
        if identifier.startswith("mixed"):
            assert first["original_service_date"] == "2026-10-13"
            assert first["original_departures"] == [90300, 90600]
        else:
            assert first["original_service_date"] == "2026-10-14"
            assert first["original_departures"] == [3900, 4200]
    if "TRANSFER_BC" in active:
        second = active["TRANSFER_BC"]
        assert second["original_service_date"] == "2026-10-14"
        assert second["projected_departures"] == ([90540, 90840] if "impossible" in identifier else [90900, 91200])
    assert len(rows(tables["trips.txt"])) == len(expected)
    assert len(rows(tables["stop_times.txt"])) == 2 * len(expected)
    assert all(":" not in row["trip_id"] for row in rows(tables["trips.txt"]))


def test_projection_coverage_includes_previous_date_and_cross_midnight_horizon(tmp_path):
    _, audit = m.prepare_projection(source_fixture(tmp_path), fixture_kind="service_day")
    coverage = audit["coverage"]
    assert coverage["max_source_seconds_cap"] == 118020
    assert coverage["lookback_days"] == 1
    assert coverage["query_window_seconds"] == 360
    assert coverage["max_trip_duration_minutes"] == 30
    assert coverage["all_required_dates_covered"] is True
    queries = {item["id"]: item for item in coverage["queries"]}
    assert len(queries) == 12
    assert queries["same_date_must_not_wrap"]["required_service_dates"] == ["2026-10-12", "2026-10-13"]
    assert queries["midnight_crossing"]["required_service_dates"] == ["2026-10-12", "2026-10-13", "2026-10-14"]
    assert queries["midnight_crossing"]["latest_arrival"] == "2026-10-14T00:26:00"
    assert queries["inactive_date"]["required_service_dates"] == ["2026-10-14", "2026-10-15"]
    assert queries["inactive_date"]["latest_arrival"] == "2026-10-15T01:36:00"


@pytest.mark.parametrize(("civil", "start"), [
    ("2026-10-13T01:00:00", 3600), ("2026-10-13T08:00:00", 28800),
    ("2026-10-13T23:50:00", 85800), ("2026-10-14T00:10:00", 87000),
    ("2026-10-14T01:00:00", 90000), ("2026-10-14T08:37:00", 117420),
    ("2026-10-14T09:00:00", 118800), ("2026-10-15T01:00:00", 176400),
])
def test_native_query_offsets_preserve_civil_instants_without_modulo(civil, start):
    assert m.request_spec(civil) == {"native_date": "2026-10-13", "from_time": start, "to_time": start + 360}


@pytest.mark.parametrize("value", [
    "2026-10-04T01:00:00", "2026-04-05T02:30:00", "2026-10-14T01:01:00",
    "2026-10-14T01:00:00+11:00", "2026-10-14 01:00:00", " 2026-10-14T01:00:00",
    "2026-10-16T01:00:00", None, 90000, datetime(2026, 10, 14, 1),
])
def test_unknown_queries_and_dst_examples_are_rejected(value):
    with pytest.raises(ValueError, match="fixed reviewed civil"):
        m.request_spec(value)


@pytest.mark.parametrize("key", ("service_day", *TRANSFER_CASES))
def test_projected_outputs_are_deterministic_exclusive_and_preserve_originals(tmp_path, key):
    source = source_fixture(tmp_path, key)
    before = source.read_bytes()
    first, second = tmp_path / "first.zip", tmp_path / "second.zip"
    audit = m.project_fixture(source, first, **kwargs(key))
    other = m.project_fixture(source, second, **kwargs(key))
    assert audit == other
    assert first.read_bytes() == second.read_bytes()
    assert source.read_bytes() == before
    assert hashlib.sha256(first.read_bytes()).hexdigest() == audit["projected_sha256"]
    with ZipFile(source) as original, ZipFile(first) as projected:
        assert projected.namelist() == ["agency.txt", "stops.txt", "routes.txt", "trips.txt",
                                       "stop_times.txt", "calendar.txt", "shapes.txt", "feed_info.txt"]
        for name in ("agency.txt", "stops.txt", "routes.txt", "shapes.txt"):
            assert projected.read(name) == original.read(name)
        for entry in projected.infolist():
            assert entry.date_time == (2026, 1, 1, 0, 0, 0)
            assert entry.create_system == 3
            assert entry.compress_type == ZIP_STORED
    with pytest.raises(FileExistsError):
        m.project_fixture(source, first, **kwargs(key))
    with pytest.raises(FileExistsError):
        m.project_fixture(source, source, **kwargs(key))
    assert source.read_bytes() == before


@pytest.mark.parametrize(("name", "replacement"), [
    ("agency.txt", b"agency_id,agency_timezone\nX,Australia/Sydney\n"),
    ("stop_times.txt", b"trip_id,arrival_time\nX,48:00:00\n"),
    ("calendar.txt", b"service_id,start_date,end_date\nX,20261004,20261004\n"),
    ("calendar_dates.txt", b"service_id,date,exception_type\nSD_REMOVED,20261013,1\n"),
    ("frequencies.txt", b"trip_id,start_time,end_time,headway_secs\nX,00:00:00,48:00:00,600\n"),
    ("transfers.txt", b"from_stop_id,to_stop_id,transfer_type\nA,B,0\n"),
    ("../outside.txt", b"unreviewed"),
])
def test_unreviewed_source_data_and_members_are_rejected_before_output(tmp_path, name, replacement):
    source = tmp_path / "unreviewed.zip"
    tables = m.service_day.gtfs_tables()
    tables[name] = replacement
    with ZipFile(source, "w") as archive:
        for member, value in tables.items():
            archive.writestr(member, value)
    destination = tmp_path / "must-not-exist.zip"
    with pytest.raises(ValueError, match="Source fixture"):
        m.project_fixture(source, destination, fixture_kind="service_day")
    assert not destination.exists()


def test_duplicate_archive_member_is_rejected(tmp_path):
    source = source_fixture(tmp_path)
    with pytest.warns(UserWarning, match="Duplicate name"):
        with ZipFile(source, "a") as archive:
            archive.writestr("agency.txt", m.service_day.gtfs_tables()["agency.txt"])
    with pytest.raises(ValueError, match="duplicate members"):
        m.prepare_projection(source, fixture_kind="service_day")


def test_frozen_generator_changes_are_not_implicitly_approved(tmp_path, monkeypatch):
    source = source_fixture(tmp_path)
    changed = m.service_day.gtfs_tables()
    changed["feed_info.txt"] += b"\n"
    monkeypatch.setattr(m.service_day, "gtfs_tables", lambda: changed)
    with pytest.raises(ValueError, match="frozen fixture generator"):
        m.prepare_projection(source, fixture_kind="service_day")


def test_detects_original_source_change_during_preparation(tmp_path, monkeypatch):
    source = source_fixture(tmp_path)
    original_read = m._read_source
    reads = 0

    def changing_read(path):
        nonlocal reads
        reads += 1
        value = original_read(path)
        return value if reads == 1 else value + b"changed"

    monkeypatch.setattr(m, "_read_source", changing_read)
    with pytest.raises(ValueError, match="Original source changed"):
        m.prepare_projection(source, fixture_kind="service_day")


@pytest.mark.parametrize("specification", [
    {"fixture_kind": "production"}, {"fixture_kind": "service_day", "case_id": "daytime_control"},
    {"fixture_kind": "transfer"}, {"fixture_kind": "transfer", "case_id": "unknown"},
])
def test_invalid_fixture_specification_is_rejected(tmp_path, specification):
    with pytest.raises(ValueError):
        m.prepare_projection(source_fixture(tmp_path), **specification)


def test_source_file_size_and_type_are_bounded(tmp_path):
    source = tmp_path / "too-large.zip"
    source.write_bytes(b"x" * 1_000_001)
    with pytest.raises(ValueError, match="size bound"):
        m.prepare_projection(source, fixture_kind="service_day")
    with pytest.raises(ValueError, match="regular source"):
        m.prepare_projection(tmp_path, fixture_kind="service_day")


def test_execution_specifications_keep_all_frozen_cases_and_stable_archive_names():
    cases = m.case_definitions()
    assert len(cases) == 20
    assert [case["id"] for case in cases[:8]] == list(TRANSFER_CASES)
    assert all(case["family"] == "transfer" and case["projection_key"] == case["id"] for case in cases[:8])
    assert all(case["family"] == case["projection_key"] == "service_day" for case in cases[8:])
    assert len({case["id"] for case in cases}) == 20
    assert len(m.SOURCE_FIXTURES) == 9
    for entry in m.SOURCE_FIXTURES:
        assert entry["source_name"] == "source-" + entry["key"] + ".gtfs.zip"
        assert entry["projected_name"] == "projected-" + entry["key"] + ".gtfs.zip"
