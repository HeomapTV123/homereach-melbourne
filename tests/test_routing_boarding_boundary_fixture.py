"""Timetable and projection checks for the fictional 59/60/61-second boundary."""
from __future__ import annotations

import csv
import hashlib
import importlib
from io import StringIO
from pathlib import Path
from zipfile import ZipFile

import pytest


# Expected clocks on the source day and on the previous-day projected axis.
# Keep these independent of the helper that writes the CSV tables.
CASES = {
    "mixed_gap_59": ("2026-10-13", ("25:05:00", "25:10:00"), "01:22:06", "01:27:06", 91326),
    "mixed_gap_60": ("2026-10-13", ("25:05:00", "25:10:00"), "01:22:07", "01:27:07", 91327),
    "mixed_gap_61": ("2026-10-13", ("25:05:00", "25:10:00"), "01:22:08", "01:27:08", 91328),
    "same_day_gap_59": ("2026-10-14", ("01:05:00", "01:10:00"), "01:22:06", "01:27:06", 91326),
    "same_day_gap_60": ("2026-10-14", ("01:05:00", "01:10:00"), "01:22:07", "01:27:07", 91327),
    "same_day_gap_61": ("2026-10-14", ("01:05:00", "01:10:00"), "01:22:08", "01:27:08", 91328),
}
DAYS = ["2026-10-12", "2026-10-13", "2026-10-14", "2026-10-15"]


@pytest.fixture
def boundary(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    return importlib.import_module("routing_boarding_boundary_fixture")


def rows(data):
    return list(csv.DictReader(StringIO(data.decode("utf-8"))))


def source(boundary, tmp_path, index=0):
    path = tmp_path / "input.gtfs.zip"
    boundary.write_gtfs(path, boundary.CASES[index])
    return path


@pytest.mark.parametrize("key", CASES)
def test_only_second_bus_clocks_and_feed_version_change(boundary, key):
    day, first, departure, arrival, _ = CASES[key]
    parent = boundary.interstop
    template = parent.CASES[0 if day == "2026-10-13" else 1]
    previous = parent.gtfs_tables(template)
    current = boundary.gtfs_tables(next(c for c in boundary.CASES if c["id"] == key))
    assert parent.gtfs_tables(template) == previous
    assert set(current) == set(previous) == {
        "agency.txt", "calendar.txt", "trips.txt", "routes.txt", "shapes.txt", "stops.txt",
        "stop_times.txt", "feed_info.txt",
    }
    expected = previous.copy()
    expected["stop_times.txt"] = (
        previous["stop_times.txt"].replace(b"01:23:00", departure.encode()).replace(b"01:28:00", arrival.encode())
    )
    expected["feed_info.txt"] = previous["feed_info.txt"].replace(
        ("homereach_interstop_transfer_v1-" + template["id"]).encode(),
        ("homereach_boarding_boundary_v1-" + key).encode(),
    )
    assert current == expected
    times = rows(current["stop_times.txt"])
    assert [r["stop_id"] for r in times] == ["INTERSTOP_A", "INTERSTOP_B_IN", "INTERSTOP_B_OUT", "INTERSTOP_C"]
    for field in ("arrival_time", "departure_time"):
        assert [r[field] for r in times] == [*first, departure, arrival]
    assert boundary.WALKING_CONTROLS == parent.WALKING_CONTROLS


@pytest.mark.parametrize("key", CASES)
def test_projected_departure_and_original_service_dates(boundary, key, tmp_path):
    day, _, departure, arrival, projected = CASES[key]
    path = source(boundary, tmp_path, list(CASES).index(key))
    before = path.read_bytes()
    tables, audit = boundary.prepare_projection(path, case_id=key)
    assert before == path.read_bytes()
    assert audit["source_sha256"] == hashlib.sha256(before).hexdigest()
    assert audit["fixture_kind"] == "boarding_boundary"
    assert audit["projection_id"] == "homereach_boarding_boundary_projection_v1"
    assert audit["case_id"] == key and audit["anchor_date"] == "2026-10-13"
    assert audit["original_source_unchanged"] is True and audit["production_ready"] is False
    assert audit["timezone"] == "Australia/Melbourne" and audit["source_dates"] == DAYS
    assert audit["max_source_seconds"] == (90600 if day == "2026-10-13" else projected + 300 - 86400)
    assert audit["coverage"]["max_source_seconds_cap"] == 90600
    assert audit["coverage"]["queries"] == [{
        "id": key, "civil_departure": "2026-10-14T01:00:00", "latest_arrival": "2026-10-14T01:36:00",
        "earliest_service_date": "2026-10-13", "latest_service_date": "2026-10-14",
        "required_service_dates": ["2026-10-13", "2026-10-14"], "covered": True,
    }]
    assert len(audit["calendar_decisions"]) == len(audit["instances"]) == 8
    expected = [(d, service, d == active_day) for d in DAYS for service, active_day in
                (("INTERSTOP_FIRST", day), ("INTERSTOP_SECOND", "2026-10-14"))]
    for records in (audit["calendar_decisions"], audit["instances"]):
        assert [(r["original_service_date"], r["original_service_id"], r["active"]) for r in records] == expected
    active = [r for r in audit["instances"] if r["active"]]
    a, b = active
    assert a["projected_departures"] == a["projected_arrivals"] == [90300, 90600]
    assert b["projected_departures"] == b["projected_arrivals"] == [projected, projected + 300]
    assert b["civil_departures"] == ["2026-10-14T" + departure, "2026-10-14T" + arrival]
    assert b["projected_departures"][0] - a["projected_arrivals"][1] - 667 == int(key[-2:])
    assert [r["trip_id"] for r in rows(tables["trips.txt"])] == [
        "HRP_" + day.replace("-", "") + "_INTERSTOP_AB", "HRP_20261014_INTERSTOP_BC"]
    projected_times = rows(tables["stop_times.txt"])
    assert [r["departure_time"] for r in projected_times] == [
        "25:05:00", "25:10:00", "25" + departure[2:], "25" + arrival[2:]]
    assert all(r["departure_time"] == r["arrival_time"] for r in projected_times)


def test_exact_staged_inventory_replays_in_fresh_workspace(boundary, tmp_path):
    assert boundary.CASES == tuple(
        {"id": key, "projection_key": key, "civil_departure": "2026-10-14T01:00:00",
         "family": "boarding_boundary"} for key in CASES)
    sidecar = "boarding-boundary-projections.json"
    expected = tuple(f"{role}-{key}.gtfs.zip" for key in CASES for role in ("source", "projected")) + (sidecar,)
    one, two = tmp_path / "one", tmp_path / "two"
    one.mkdir()
    two.mkdir()
    assert boundary.write_fixtures(one) == boundary.write_fixtures(two) == expected
    assert {p.name: p.read_bytes() for p in one.iterdir()} == {name: (two / name).read_bytes() for name in expected}
    raw = (one / sidecar).read_bytes()
    assert hashlib.sha256(raw).hexdigest() == "5f9c2533b406b3067bf02e3f815d633fb94206fe49f71b3a454dfc0def445898"
    ledger = boundary.read_sidecar(one)
    assert boundary.sidecar_bytes(ledger) == raw
    for key in CASES:
        tables, rebuilt = boundary.prepare_projection(one / f"source-{key}.gtfs.zip", case_id=key)
        assert ledger[key] == rebuilt
        projected = one / f"projected-{key}.gtfs.zip"
        assert hashlib.sha256(projected.read_bytes()).hexdigest() == rebuilt["projected_sha256"]
        with ZipFile(projected) as z:
            assert {member: z.read(member) for member in z.namelist()} == tables


@pytest.mark.parametrize("field,value", [
    ("id", "mixed_day_transfer"), ("family", "interstop_transfer"), ("id", True),
    ("projection_key", "same_day_gap_60"), ("civil_departure", "2026-10-14T01:00:01"),
    ("expected_result", "passed"),
])
def test_case_identity_is_closed(boundary, tmp_path, field, value):
    path = tmp_path / "never-written.zip"
    with pytest.raises(ValueError):
        boundary.write_gtfs(path, {**boundary.CASES[0], field: value})
    assert not path.exists()


@pytest.mark.parametrize("field", ["source_name", "projected_name", "key", "case_id"])
def test_staging_never_follows_forged_names(boundary, tmp_path, monkeypatch, field):
    monkeypatch.setitem(boundary.SOURCE_FIXTURES[0], field, "../elsewhere")
    with pytest.raises(ValueError, match="inventory"):
        boundary.write_fixtures(tmp_path)
    assert not list(tmp_path.iterdir())


def test_original_family_and_boundary_sources_are_not_interchangeable(boundary, tmp_path):
    earlier = boundary.interstop
    old = tmp_path / "earlier.zip"
    earlier.write_gtfs(old, earlier.CASES[0])
    new = source(boundary, tmp_path)
    with pytest.raises(ValueError, match="source ZIP"):
        boundary.prepare_projection(old, case_id="mixed_gap_59")
    with pytest.raises(ValueError, match="source table"):
        earlier.prepare_projection(new, case_id="mixed_day_transfer")
    with pytest.raises(ValueError, match="fixture family"):
        boundary.prepare_projection(new, case_id="mixed_gap_59", fixture_kind="interstop_transfer")


@pytest.mark.parametrize("bad_id", ["mixed_gap_60", "mixed_gap_58", "same_day_gap_59", None, True])
def test_wrong_source_binding_is_rejected(boundary, tmp_path, bad_id):
    path = source(boundary, tmp_path)
    with pytest.raises(ValueError):
        boundary.prepare_projection(path, case_id=bad_id)


@pytest.mark.parametrize("change", ["one_second", "zip_comment", "truncated", "oversized"])
def test_tampering_is_detected_before_destination_creation(boundary, tmp_path, change):
    path = source(boundary, tmp_path)
    if change == "one_second":
        tables = boundary.gtfs_tables(boundary.CASES[0])
        tables["stop_times.txt"] = tables["stop_times.txt"].replace(b"01:22:06", b"01:22:07")
        path.write_bytes(boundary.projected_zip_bytes(tables))
    elif change == "zip_comment":
        with ZipFile(path, "a") as z:
            z.comment = b"Same table data, altered container"
    elif change == "truncated":
        path.write_bytes(path.read_bytes()[:-1])
    else:
        path.write_bytes(b"0" * 1_000_001)
    destination = tmp_path / "projected.zip"
    with pytest.raises(ValueError, match="source ZIP"):
        boundary.project_fixture(path, destination, case_id="mixed_gap_59")
    assert not destination.exists()


def test_clock_drift_cannot_repin_itself(boundary, tmp_path, monkeypatch):
    monkeypatch.setitem(boundary._DEPARTURES, "60", "01:22:08")
    with pytest.raises(ValueError, match="generator differs"):
        source(boundary, tmp_path, index=1)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("module,setting,value", [
    ("interstop", "CIVIL_DEPARTURE", "2026-10-13T01:00:00"),
    ("interstop", "MAX_SOURCE_SECONDS", 118020),
    ("interstop", "QUERY_WINDOW_SECONDS", 300),
    ("projection", "SOURCE_DATES", ("2026-10-14",)),
    ("projection", "TIMEZONE", "UTC"),
    ("projection", "ANCHOR_DATE", "2026-10-14"),
])
def test_shared_calendar_and_query_changes_fail_closed(boundary, tmp_path, monkeypatch, module, setting, value):
    original = source(boundary, tmp_path)
    monkeypatch.setattr(getattr(boundary, module), setting, value)
    with pytest.raises(ValueError, match="calendar and query axis"):
        boundary.prepare_projection(original, case_id="mixed_gap_59")


@pytest.mark.parametrize("name", [
    "source-mixed_gap_59.gtfs.zip", "projected-same_day_gap_61.gtfs.zip", "boarding-boundary-projections.json"])
def test_existing_files_are_never_replaced(boundary, tmp_path, name):
    path = tmp_path / name
    path.write_bytes(b"keep me")
    with pytest.raises(FileExistsError):
        boundary.write_fixtures(tmp_path)
    assert path.read_bytes() == b"keep me"


@pytest.mark.parametrize("bad", ["[]", "{}", " " * 1_000_001], ids=["array", "missing", "oversized"])
def test_sidecar_requires_complete_bounded_mapping(boundary, tmp_path, bad):
    (tmp_path / boundary.SIDECAR_NAME).write_bytes(bad.encode())
    with pytest.raises(ValueError):
        boundary.read_sidecar(tmp_path)


@pytest.mark.parametrize("injected", ['{"x":true,"x":false}', "NaN", "Infinity", "-Infinity", "1e1000"])
def test_nested_ambiguous_or_nonfinite_values_are_refused(boundary, tmp_path, injected):
    pairs = [f'"{key}":{{}}' for key in CASES]
    pairs[0] = '"mixed_gap_59":' + injected
    (tmp_path / boundary.SIDECAR_NAME).write_bytes(("{" + ",".join(pairs) + "}").encode())
    with pytest.raises(ValueError, match="Duplicate|Nonfinite"):
        boundary.read_sidecar(tmp_path)


def test_symlinked_inputs_are_refused(boundary, tmp_path):
    boundary.write_fixtures(tmp_path)
    link = tmp_path / "linked"
    link.mkdir()
    try:
        for name in ("source-mixed_gap_59.gtfs.zip", boundary.SIDECAR_NAME):
            (link / name).symlink_to(tmp_path / name)
    except OSError:
        pytest.skip("Filesystem does not permit symlinks")
    with pytest.raises(ValueError, match="regular"):
        boundary.read_sidecar(link)
    with pytest.raises(ValueError, match="regular"):
        boundary.prepare_projection(link / "source-mixed_gap_59.gtfs.zip", case_id="mixed_gap_59")
