"""Check every clock against the original fully feasible two-feeder timetable."""
from __future__ import annotations

import csv
import hashlib
import importlib
from io import StringIO
from pathlib import Path
from zipfile import ZipFile

import pytest


DAYS = {"mixed": ("2026-10-13", "25"), "same_day": ("2026-10-14", "01")}
LAST_CLOCK = {
    "express": ("01:26:08", 91568),
    "faster": ("01:27:07", 91627),
    "tied": ("01:27:08", 91628),
    "slower": ("01:27:09", 91629),
}
KEYS = tuple(f"{day}_{case}" for day in DAYS for case in LAST_CLOCK)
SIDECAR = "valid-alternatives-projections.json"
FILENAMES = tuple(f"{role}-{key}.gtfs.zip" for key in KEYS for role in ("source", "projected")) + (SIDECAR,)


@pytest.fixture
def fixture(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    return importlib.import_module("routing_valid_alternatives_fixture")


def _rows(raw):
    return list(csv.DictReader(StringIO(raw.decode("utf-8"))))


def _digest(raw):
    return hashlib.sha256(raw).hexdigest()


@pytest.mark.parametrize("family", DAYS)
@pytest.mark.parametrize("scenario", LAST_CLOCK)
def test_only_final_ride_changes_in_source_and_projection(fixture, tmp_path, family, scenario):
    key = f"{family}_{scenario}"
    day, hour = DAYS[family]
    last, seconds = LAST_CLOCK[scenario]
    fixture.write_fixtures(tmp_path)
    ledger = fixture.verify_inputs(tmp_path)[key]
    assert ledger == fixture.expected_ledger(key)
    assert ledger["case_id"] == ledger["coverage"]["queries"][0]["id"] == key
    assert ledger["projection_id"] == "homereach_valid_alternatives_projection_v1"
    assert ledger["fixture_kind"] == "valid_alternatives"
    assert ledger["original_source_unchanged"] is True and ledger["production_ready"] is False
    assert ledger["max_source_seconds"] == (90600 if family == "mixed" else max(5228, seconds - 86400))

    prior = fixture.mixed
    template = family + "_valid"
    tables = prior.gtfs_tables(prior._case(template))
    old = prior.expected_ledger(template)
    assert ledger["calendar_decisions"] == old["calendar_decisions"]
    for role in ("source", "projected"):
        archive = tmp_path / f"{role}-{key}.gtfs.zip"
        assert _digest(archive.read_bytes()) == ledger[role + "_sha256"]
        with ZipFile(archive) as z:
            assert len(z.namelist()) == len(tables) and set(z.namelist()) == set(tables)
            hashes = {name: _digest(z.read(name)) for name in z.namelist()}
            assert hashes == ledger[role + "_table_sha256"]
            assert {name for name in hashes if hashes[name] != old[role + "_table_sha256"][name]} == {
                "feed_info.txt", "stop_times.txt"}
            feed, = _rows(z.read("feed_info.txt"))
            expected = "homereach_valid_alternatives" + ("_projection" if role == "projected" else "")
            assert feed["feed_version"] == f"{expected}_v1-{key}"
            times = _rows(z.read("stop_times.txt"))
            if role == "source":
                assert ledger["source_sha256"] == fixture.SOURCE_ZIP_SHA256[key]
                unchanged = _rows(tables["stop_times.txt"])
                unchanged[-1].update(arrival_time=last, departure_time=last)
                assert times == unchanged
            clocks = [hour + t for t in (":04:00", ":09:59", ":05:00", ":10:00")]
            clocks.extend(["01:22:08", "01:27:08", "01:23:07", last])
            if role == "projected":
                clocks = ["25" + t[2:] for t in clocks]
            for field in ("arrival_time", "departure_time"):
                assert [row[field] for row in times] == clocks

    active = [r for r in ledger["instances"] if r["active"]]
    assert len(ledger["instances"]) == 16
    assert [r["original_service_date"] for r in active] == [day, day] + ["2026-10-14"] * 2
    assert [r["original_trip_id"] for r in active] == [
        "INTERSTOP_AB_EARLY", "INTERSTOP_AB_LATE", "INTERSTOP_BC_61", "INTERSTOP_BC_120"]
    assert [r["projected_arrivals"] for r in active] == [
        [90240, 90599], [90300, 90600], [91328, 91628], [91387, seconds]]
    # Both feeders can take both buses under the strict physical boarding rule.
    gaps = [bus["projected_departures"][0] - feeder["projected_arrivals"][1] - 667
            for feeder in active[:2] for bus in active[2:]]
    assert gaps == [62, 121, 61, 120]
    assert active[2]["projected_arrivals"][1] - active[3]["projected_arrivals"][1] == {
        "express": 60, "faster": 1, "tied": 0, "slower": -1}[scenario]
    for current, previous in zip(ledger["instances"], old["instances"], strict=True):
        if previous["original_trip_id"] == "INTERSTOP_BC_120":
            for name in ("arrivals", "departures"):
                previous["original_" + name][1] = seconds - 86400
                previous["civil_" + name][1] = previous["original_service_date"] + "T" + last
                if previous["active"]:
                    previous["projected_" + name][1] = seconds
        assert current == previous


def test_inventory_is_exact_and_reproducible(fixture, tmp_path):
    assert fixture.CASES == tuple({"id": key, "family": "valid_alternatives", "projection_key": key,
                                   "civil_departure": "2026-10-14T01:00:00"} for key in KEYS)
    assert tuple(fixture.SOURCE_ZIP_SHA256) == KEYS
    assert len(set(fixture.SOURCE_ZIP_SHA256.values())) == 8
    first, second = tmp_path / "one", tmp_path / "two"
    first.mkdir()
    second.mkdir()
    assert fixture.write_fixtures(first) == fixture.write_fixtures(second) == FILENAMES
    assert {p.name for p in first.iterdir()} == set(FILENAMES)
    assert all((first / name).read_bytes() == (second / name).read_bytes() for name in FILENAMES)
    ledgers = fixture.verify_inputs(first)
    assert tuple(ledgers) == KEYS
    raw = (first / SIDECAR).read_bytes()
    assert fixture.sidecar_bytes(ledgers) == raw
    assert _digest(raw) == "3087c9080f8bdcf1fec7d4e29ba90be6e2c6718c541bdec90ffbb3ce36431785"


@pytest.mark.parametrize("filename", FILENAMES)
def test_each_staged_input_is_checked_before_routing(fixture, tmp_path, filename):
    fixture.write_fixtures(tmp_path)
    path = tmp_path / filename
    raw = path.read_bytes()
    path.write_bytes(raw.replace(b"01:26:08", b"01:26:09") if filename == SIDECAR else raw + b" ")
    assert path.read_bytes() != raw
    with pytest.raises(ValueError, match="Changed valid alternatives input"):
        fixture.verify_inputs(tmp_path)


@pytest.mark.parametrize("filename", [FILENAMES[0], FILENAMES[-2], SIDECAR])
def test_no_overwrite(fixture, tmp_path, filename):
    path = tmp_path / filename
    path.write_bytes(b"existing")
    with pytest.raises(FileExistsError):
        fixture.write_fixtures(tmp_path)
    assert path.read_bytes() == b"existing"


@pytest.mark.parametrize("key", ["mixed_recover", "same_day_valid", "same_day_fast", False])
def test_rejects_other_timelines(fixture, key):
    with pytest.raises(ValueError, match="Unknown valid alternatives"):
        fixture.expected_ledger(key)


def test_generator_cannot_change_duration_without_new_pin(fixture, monkeypatch):
    monkeypatch.setitem(fixture._CASES, "mixed_faster", ("mixed_valid", 241))
    with pytest.raises(ValueError, match="generator differs"):
        fixture.expected_ledger("mixed_faster")


@pytest.mark.parametrize("field", ["source_name", "projected_name", "case_id", "key", "fixture_kind"])
def test_inventory_cannot_redirect_paths(fixture, monkeypatch, tmp_path, field):
    monkeypatch.setitem(fixture.SOURCE_FIXTURES[-1], field, "../elsewhere")
    with pytest.raises(ValueError, match="inventory"):
        fixture.write_fixtures(tmp_path)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("role", ["source", "projected"])
def test_same_case_name_from_previous_experiment_cannot_be_substituted(fixture, tmp_path, role):
    other = importlib.import_module("routing_competing_arrivals_fixture")
    first, second = tmp_path / "previous", tmp_path / "valid"
    first.mkdir()
    second.mkdir()
    other.write_fixtures(first)
    fixture.write_fixtures(second)
    name = f"{role}-mixed_faster.gtfs.zip"
    (second / name).write_bytes((first / name).read_bytes())
    with pytest.raises(ValueError, match="Changed valid alternatives input"):
        fixture.verify_inputs(second)


def test_missing_case_does_not_leave_partial_staged_inputs(fixture, monkeypatch, tmp_path):
    monkeypatch.delitem(fixture.SOURCE_ZIP_SHA256, "same_day_slower")
    with pytest.raises(ValueError, match="inventory"):
        fixture.write_fixtures(tmp_path)
    assert not list(tmp_path.iterdir())
