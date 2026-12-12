"""Independent examples and hostile-input guards for the four-stop sources.

These tests establish deterministic source and projection boundaries. They do
not import an engine or claim that a native or serialized journey succeeds.
"""
from __future__ import annotations

import builtins
import csv
from copy import deepcopy
import hashlib
import importlib
from io import StringIO
import json
from pathlib import Path
import socket
import warnings
import xml.etree.ElementTree as ET
from zipfile import ZIP_STORED, ZipFile

import pytest


ROOT = Path(__file__).resolve().parents[1]
CASE_IDS = (
    "mixed_day_transfer", "same_day_transfer", "mixed_remove_first",
    "mixed_remove_second", "mixed_too_short_walk", "same_day_remove_first",
    "same_day_remove_second", "same_day_too_short_walk",
)
SOURCE_DATES = ("2026-10-12", "2026-10-13", "2026-10-14", "2026-10-15")
# First original departure/arrival/date; second original departure/arrival;
# removed service/date. These expectations do not call the generator.
EXAMPLES = {
    "mixed_day_transfer": (90300, 90600, "2026-10-13", 4980, 5280, None),
    "same_day_transfer": (3900, 4200, "2026-10-14", 4980, 5280, None),
    "mixed_remove_first": (90300, 90600, "2026-10-13", 4980, 5280, ("INTERSTOP_FIRST", "20261013")),
    "mixed_remove_second": (90300, 90600, "2026-10-13", 4980, 5280, ("INTERSTOP_SECOND", "20261014")),
    "mixed_too_short_walk": (90300, 90600, "2026-10-13", 4320, 4620, None),
    "same_day_remove_first": (3900, 4200, "2026-10-14", 4980, 5280, ("INTERSTOP_FIRST", "20261014")),
    "same_day_remove_second": (3900, 4200, "2026-10-14", 4980, 5280, ("INTERSTOP_SECOND", "20261014")),
    "same_day_too_short_walk": (3900, 4200, "2026-10-14", 4320, 4620, None),
}


@pytest.fixture(autouse=True)
def no_native_runtime_or_network(monkeypatch):
    original = builtins.__import__

    def guarded_import(name, *args, **kwargs):
        if name.split(".")[0] in {"r5py", "jpype", "java", "geopandas", "rasterio"}:
            raise AssertionError("Fixture tests must not import the native engine")
        return original(name, *args, **kwargs)

    def guarded_network(*args, **kwargs):
        raise AssertionError("Fixture tests must not open a network connection")

    monkeypatch.setattr(builtins, "__import__", guarded_import)
    monkeypatch.setattr(socket, "create_connection", guarded_network)
    monkeypatch.setattr(socket.socket, "connect", guarded_network)


@pytest.fixture
def fixture(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    return importlib.import_module("routing_interstop_transfer_fixture")


def rows(value):
    return list(csv.DictReader(StringIO(value.decode("utf-8"))))


def seconds(value):
    hours, minutes, secs = map(int, value.split(":"))
    return hours * 3600 + minutes * 60 + secs


def source(fixture, tmp_path, identifier="mixed_day_transfer"):
    path = tmp_path / (identifier + ".gtfs.zip")
    fixture.write_gtfs(path, next(case for case in fixture.CASES if case["id"] == identifier))
    return path


def archive(path, tables):
    with ZipFile(path, mode="w", compression=ZIP_STORED) as output:
        for name, value in tables.items():
            output.writestr(name, value)


def hashes(work):
    return {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in work.iterdir()}


def test_four_distinct_stops_use_existing_grid_nodes_and_separate_bus_shapes(fixture):
    raw = (ROOT / "tests/fixtures/routing_smoke/streets.osm").read_bytes()
    assert hashlib.sha256(raw).hexdigest() == "d6244955cb3a5e85fce78833749350bce47cf657b963374c74eb23ab78c64f3c"
    grid = {(float(node.attrib["lon"]), float(node.attrib["lat"])) for node in ET.fromstring(raw).findall("node")}
    expected = {"INTERSTOP_A": (0.006, 0.018), "INTERSTOP_B_IN": (0.012, 0.018),
                "INTERSTOP_B_OUT": (0.018, 0.018), "INTERSTOP_C": (0.030, 0.018)}
    tables = fixture.gtfs_tables(fixture.CASES[0])
    actual = {row["stop_id"]: (float(row["stop_lon"]), float(row["stop_lat"])) for row in rows(tables["stops.txt"])}
    assert actual == expected == fixture.STOP_COORDINATES
    assert len(set(actual.values())) == 4
    assert set(actual.values()).issubset(grid)
    shapes = rows(tables["shapes.txt"])
    assert [(row["shape_id"], row["shape_pt_lon"]) for row in shapes] == [
        ("INTERSTOP_SHAPE_AB", "0.0060000"), ("INTERSTOP_SHAPE_AB", "0.0120000"),
        ("INTERSTOP_SHAPE_BC", "0.0180000"), ("INTERSTOP_SHAPE_BC", "0.0240000"),
        ("INTERSTOP_SHAPE_BC", "0.0300000"),
    ]
    assert "transfers.txt" not in tables
    assert "pathways.txt" not in tables
    assert fixture.WALKING_CONTROLS == (
        {"id": "direct", "origin": (0.0061, 0.018), "destination": (0.0299, 0.018)},
        {"id": "access", "origin": (0.0061, 0.018), "destination": (0.006, 0.018)},
        {"id": "transfer", "origin": (0.012, 0.018), "destination": (0.018, 0.018)},
        {"id": "egress", "origin": (0.030, 0.018), "destination": (0.0299, 0.018)},
    )


@pytest.mark.parametrize("identifier", CASE_IDS)
def test_original_tables_keep_independent_clocks_calendars_and_bus_stop_pairs(fixture, identifier):
    first, first_end, first_date, second, second_end, removal = EXAMPLES[identifier]
    tables = fixture.gtfs_tables(next(case for case in fixture.CASES if case["id"] == identifier))
    times = rows(tables["stop_times.txt"])
    assert [row["stop_id"] for row in times] == ["INTERSTOP_A", "INTERSTOP_B_IN", "INTERSTOP_B_OUT", "INTERSTOP_C"]
    assert [row["trip_id"] for row in times] == ["INTERSTOP_AB", "INTERSTOP_AB", "INTERSTOP_BC", "INTERSTOP_BC"]
    assert [row["stop_sequence"] for row in times] == ["1", "2", "1", "2"]
    assert [seconds(row["arrival_time"]) for row in times] == [first, first_end, second, second_end]
    assert [seconds(row["departure_time"]) for row in times] == [first, first_end, second, second_end]
    calendars = rows(tables["calendar.txt"])
    days = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
    assert [[row[day] for day in days] for row in calendars] == [
        ["0", "1" if first_date == "2026-10-13" else "0", "0" if first_date == "2026-10-13" else "1", "0", "0", "0", "0"],
        ["0", "0", "1", "0", "0", "0", "0"],
    ]
    assert all(row["start_date"] == "20261012" and row["end_date"] == "20261018" for row in calendars)
    if removal:
        assert rows(tables["calendar_dates.txt"]) == [{"service_id": removal[0], "date": removal[1], "exception_type": "2"}]
    else:
        assert "calendar_dates.txt" not in tables
    # The negative connection still leaves two minutes after first arrival;
    # there is no negative schedule gap that could explain it away.
    assert second - 4200 == (120 if "too_short" in identifier else 780)


@pytest.mark.parametrize("identifier", CASE_IDS)
def test_projection_keeps_complete_original_calendar_and_instance_ledger(fixture, tmp_path, identifier):
    first, first_end, first_date, second, second_end, removal = EXAMPLES[identifier]
    original = source(fixture, tmp_path, identifier)
    before = original.read_bytes()
    tables, audit = fixture.prepare_projection(original, case_id=identifier)
    assert original.read_bytes() == before
    assert audit["source_sha256"] == hashlib.sha256(before).hexdigest()
    assert audit["projection_id"] == "homereach_interstop_service_instance_projection_v1"
    assert audit["fixture_kind"] == "interstop_transfer"
    assert audit["case_id"] == identifier
    assert audit["original_source_unchanged"] is True and audit["production_ready"] is False
    assert audit["source_dates"] == list(SOURCE_DATES)
    assert audit["anchor_date"] == "2026-10-13" and audit["timezone"] == "Australia/Melbourne"
    assert audit["max_source_seconds"] == max(first_end, second_end)
    assert len(audit["calendar_decisions"]) == len(audit["instances"]) == 8
    assert len(rows(tables["trips.txt"])) == (1 if removal else 2)
    assert "calendar_dates.txt" not in tables
    expected_trips = {
        "INTERSTOP_AB": ("INTERSTOP_FIRST", first_date, [first, first_end], [90300, 90600], ["INTERSTOP_A", "INTERSTOP_B_IN"]),
        "INTERSTOP_BC": ("INTERSTOP_SECOND", "2026-10-14", [second, second_end], [86400 + second, 86400 + second_end], ["INTERSTOP_B_OUT", "INTERSTOP_C"]),
    }
    for item in audit["instances"]:
        service, active_date, raw_times, projected_times, stop_ids = expected_trips[item["original_trip_id"]]
        active = item["original_service_date"] == active_date and (not removal or removal[0] != service)
        assert item["original_service_id"] == service
        assert item["original_stop_ids"] == stop_ids
        assert item["original_arrivals"] == item["original_departures"] == raw_times
        assert item["active"] is active
        if active:
            prefix = "HRP_" + active_date.replace("-", "") + "_"
            assert item["projected_trip_id"] == prefix + item["original_trip_id"]
            assert item["projected_service_id"] == prefix + service
            assert item["projected_arrivals"] == item["projected_departures"] == projected_times
            assert item["civil_arrivals"] == item["civil_departures"]
            assert all(value.startswith("2026-10-14T01:") for value in item["civil_arrivals"])
        else:
            assert all(item[key] is None for key in ("projected_trip_id", "projected_service_id", "projected_arrivals", "projected_departures"))
    for decision in audit["calendar_decisions"]:
        service, day = decision["original_service_id"], decision["original_service_date"]
        weekday_active = day == (first_date if service == "INTERSTOP_FIRST" else "2026-10-14")
        excepted = bool(removal and (service, day.replace("-", "")) == removal)
        assert decision["calendar_in_range"] is True
        assert decision["calendar_weekday_active"] is weekday_active
        assert decision["calendar_exception_type"] == (2 if excepted else None)
        assert decision["active"] is (weekday_active and not excepted)
    for row in rows(tables["calendar.txt"]):
        assert row["start_date"] == row["end_date"] == "20261013"
        assert row["tuesday"] == "1"
        assert all(row[day] == "0" for day in ("monday", "wednesday", "thursday", "friday", "saturday", "sunday"))
    coverage = audit["coverage"]
    assert coverage == {
        "max_source_seconds_cap": 90600, "lookback_days": 1, "query_window_seconds": 360,
        "max_trip_duration_minutes": 30, "scope": "fixed_non_dst_fixture_dates", "all_required_dates_covered": True,
        "queries": [{"id": identifier, "civil_departure": "2026-10-14T01:00:00",
                     "latest_arrival": "2026-10-14T01:36:00", "earliest_service_date": "2026-10-13",
                     "latest_service_date": "2026-10-14", "required_service_dates": ["2026-10-13", "2026-10-14"],
                     "covered": True}],
    }
    with ZipFile(original) as zipped:
        for name in ("agency.txt", "stops.txt", "routes.txt", "shapes.txt"):
            assert tables[name] == zipped.read(name)
    assert audit["projected_sha256"] == hashlib.sha256(fixture.projected_zip_bytes(tables)).hexdigest()


def test_staging_and_sidecar_replay_are_deterministic_and_complete(fixture, tmp_path):
    one, two = tmp_path / "one", tmp_path / "two"
    one.mkdir()
    two.mkdir()
    names = fixture.write_fixtures(one)
    assert fixture.write_fixtures(two) == names
    assert hashes(one) == hashes(two)
    expected = {f"{kind}-{identifier}.gtfs.zip" for identifier in CASE_IDS for kind in ("source", "projected")}
    expected.add("interstop-transfer-projections.json")
    assert len(names) == 17 and set(names) == expected
    assert tuple(case["id"] for case in fixture.CASES) == CASE_IDS
    assert tuple(item["case_id"] for item in fixture.SOURCE_FIXTURES) == CASE_IDS
    audits = fixture.read_sidecar(one)
    assert set(audits) == set(CASE_IDS)
    assert (one / fixture.SIDECAR_NAME).read_bytes() == fixture.sidecar_bytes(audits)
    before = hashes(one)
    for identifier in CASE_IDS:
        tables, replay = fixture.prepare_projection(one / f"source-{identifier}.gtfs.zip", case_id=identifier)
        assert audits[identifier] == replay
        assert (one / f"projected-{identifier}.gtfs.zip").read_bytes() == fixture.projected_zip_bytes(tables)
    assert hashes(one) == before


@pytest.mark.parametrize("kind", ["source", "projected", "sidecar"])
def test_exclusive_writers_preserve_existing_caller_bytes(fixture, tmp_path, kind):
    name = {"source": "source-mixed_day_transfer.gtfs.zip", "projected": "projected-mixed_day_transfer.gtfs.zip",
            "sidecar": "interstop-transfer-projections.json"}[kind]
    path = tmp_path / name
    path.write_bytes(b"caller-owned bytes")
    with pytest.raises(FileExistsError):
        fixture.write_fixtures(tmp_path)
    assert path.read_bytes() == b"caller-owned bytes"


@pytest.mark.parametrize("change", ["unknown", "extra", "clock", "family", "projection_key", "boolean"])
def test_generator_rejects_altered_execution_case(fixture, change):
    case = deepcopy(fixture.CASES[0])
    if change == "unknown":
        case["id"] = "unknown"
    elif change == "extra":
        case["expected_success"] = True
    elif change == "clock":
        case["civil_departure"] = "2026-10-14T01:00:01"
    elif change == "family":
        case["family"] = "transfer"
    elif change == "projection_key":
        case["projection_key"] = "same_day_transfer"
    else:
        case["id"] = True
    with pytest.raises(ValueError, match="fixture case"):
        fixture.gtfs_tables(case)


@pytest.mark.parametrize("change", ["same_size_edit", "size_edit", "missing_member", "extra_member", "duplicate_member"])
def test_source_archive_changes_fail_before_projection_output(fixture, tmp_path, change):
    tables = fixture.gtfs_tables(fixture.CASES[0])
    if change == "same_size_edit":
        tables["stop_times.txt"] = tables["stop_times.txt"].replace(b"25:10:00", b"25:11:00")
    elif change == "size_edit":
        tables["stops.txt"] += b"\n"
    elif change == "missing_member":
        del tables["shapes.txt"]
    elif change == "extra_member":
        tables["../caller-file"] = b"unsupported member"
    path = tmp_path / "bad.zip"
    archive(path, tables)
    if change == "duplicate_member":
        with warnings.catch_warnings(), ZipFile(path, "a") as output:
            warnings.simplefilter("ignore", UserWarning)
            output.writestr("agency.txt", tables["agency.txt"])
    destination = tmp_path / "projected.zip"
    with pytest.raises(ValueError, match="source (table|ZIP)"):
        fixture.project_fixture(path, destination, case_id="mixed_day_transfer")
    assert not destination.exists()


def test_generator_drift_does_not_approve_itself(fixture, tmp_path, monkeypatch):
    real = fixture.gtfs_tables

    def changed(case):
        tables = real(case)
        tables["shapes.txt"] += b"\n"
        return tables

    monkeypatch.setattr(fixture, "gtfs_tables", changed)
    path = source(fixture, tmp_path)
    with pytest.raises(ValueError, match="reviewed table fingerprint"):
        fixture.prepare_projection(path, case_id="mixed_day_transfer")


def test_new_source_cap_is_checked_even_below_old_helpers_larger_cap(fixture, tmp_path, monkeypatch):
    tables = fixture.gtfs_tables(fixture.CASES[0])
    tables["stop_times.txt"] = tables["stop_times.txt"].replace(b"25:10:00", b"25:10:01")
    monkeypatch.setattr(fixture, "gtfs_tables", lambda case: tables)
    table_hashes = {name: hashlib.sha256(value).hexdigest() for name, value in sorted(tables.items())}
    manifest = hashlib.sha256(json.dumps(table_hashes, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    monkeypatch.setitem(fixture.SOURCE_MANIFEST_SHA256, "mixed_day_transfer", manifest)
    path = source(fixture, tmp_path)
    with pytest.raises(ValueError, match="25:10:00 bound"):
        fixture.prepare_projection(path, case_id="mixed_day_transfer")


def test_old_and_new_projector_whitelists_remain_separate(fixture, tmp_path):
    new_source = source(fixture, tmp_path)
    with pytest.raises(ValueError, match="Source fixture table"):
        fixture.projection.prepare_projection(new_source, fixture_kind="transfer", case_id="mixed_day_transfer")
    old_source = tmp_path / "old.zip"
    fixture.projection.transfer.write_gtfs(old_source, fixture.projection.transfer.CASES[0])
    with pytest.raises(ValueError, match="Four-stop source table"):
        fixture.prepare_projection(old_source, case_id="mixed_day_transfer")
    with pytest.raises(ValueError, match="separate four-stop fixture family"):
        fixture.prepare_projection(new_source, case_id="mixed_day_transfer", fixture_kind="transfer")


@pytest.mark.parametrize("name,value", [
    ("ANCHOR_DATE", "2026-10-14"), ("SOURCE_DATES", ("2026-10-13", "2026-10-14")),
    ("TIMEZONE", "Etc/UTC"), ("MAX_SOURCE_SECONDS", 118021),
])
def test_shared_helpers_require_the_frozen_calendar_axis(fixture, tmp_path, monkeypatch, name, value):
    path = source(fixture, tmp_path)
    monkeypatch.setattr(fixture.projection, name, value)
    with pytest.raises(ValueError, match="frozen axis"):
        fixture.prepare_projection(path, case_id="mixed_day_transfer")


@pytest.mark.parametrize("identifier", [None, True, "unknown", "mixed_impossible_connection"])
def test_unknown_projection_identity_is_rejected(fixture, tmp_path, identifier):
    path = source(fixture, tmp_path)
    with pytest.raises(ValueError, match="projection identity"):
        fixture.prepare_projection(path, case_id=identifier)


def test_request_spec_is_fixed_to_the_reviewed_extended_axis(fixture):
    assert fixture.request_spec("2026-10-14T01:00:00") == {
        "native_date": "2026-10-13", "from_time": 90000, "to_time": 90360,
    }
    for value in (None, True, "2026-10-13T01:00:00", "2026-10-14T01:00:01", "2026-10-14T01:00:00+11:00"):
        with pytest.raises(ValueError, match="fixed four-stop civil query"):
            fixture.request_spec(value)


@pytest.mark.parametrize("raw", [b'[]', b'{"a":1,"a":2}', b'{"x":{"y":1,"y":2}}',
                                 b'{"x":NaN}', b'{"x":Infinity}', b'{"x":-Infinity}', b'{"x":1e9999}'])
def test_sidecar_rejects_ambiguous_or_nonfinite_json(fixture, tmp_path, raw):
    (tmp_path / fixture.SIDECAR_NAME).write_bytes(raw)
    with pytest.raises(ValueError):
        fixture.read_sidecar(tmp_path)


def test_bounded_reads_reject_oversized_source_and_sidecar(fixture, tmp_path):
    path = tmp_path / "large.zip"
    path.write_bytes(b"x" * 1_000_001)
    with pytest.raises(ValueError, match="source ZIP exceeds"):
        fixture.prepare_projection(path, case_id="mixed_day_transfer")
    (tmp_path / fixture.SIDECAR_NAME).write_bytes(b" " * 1_000_001)
    with pytest.raises(ValueError, match="sidecar exceeds"):
        fixture.read_sidecar(tmp_path)


def test_readers_refuse_symlinked_source_or_sidecar(fixture, tmp_path):
    path = source(fixture, tmp_path)
    linked = tmp_path / "source-link.zip"
    try:
        linked.symlink_to(path)
    except OSError:
        pytest.skip("Filesystem does not permit this symlink test")
    with pytest.raises(ValueError, match="regular four-stop source"):
        fixture.prepare_projection(linked, case_id="mixed_day_transfer")
    raw_sidecar = tmp_path / "raw.json"
    raw_sidecar.write_text("{}", encoding="utf-8")
    (tmp_path / fixture.SIDECAR_NAME).symlink_to(raw_sidecar)
    with pytest.raises(ValueError, match="regular four-stop sidecar"):
        fixture.read_sidecar(tmp_path)
