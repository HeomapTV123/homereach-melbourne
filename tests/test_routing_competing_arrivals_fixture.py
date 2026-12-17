"""Verify calendar identities, one-second controls and the staged evidence independently."""
from __future__ import annotations

import importlib
from pathlib import Path

import pytest

pytest.register_assert_rewrite("routing_projection_fixture_helpers")
from routing_projection_fixture_helpers import (
    assert_projection_archives, assert_reproducible_inventory, assert_terminal_clock_update,
)


DAYS = {"mixed": ("2026-10-13", "25"), "same_day": ("2026-10-14", "01")}
LAST_CLOCK = {"faster": ("01:28:06", 91686), "tied": ("01:28:07", 91687), "slower": ("01:28:08", 91688)}
KEYS = tuple(f"{day}_{case}" for day in DAYS for case in LAST_CLOCK)
SIDECAR = "competing-arrivals-projections.json"
FILENAMES = tuple(f"{role}-{key}.gtfs.zip" for key in KEYS for role in ("source", "projected")) + (SIDECAR,)


@pytest.fixture
def fixture(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    return importlib.import_module("routing_competing_arrivals_fixture")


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
    assert ledger["projection_id"] == "homereach_competing_arrivals_projection_v1"
    assert ledger["fixture_kind"] == "competing_arrivals"
    assert ledger["original_source_unchanged"] is True and ledger["production_ready"] is False
    assert ledger["max_source_seconds"] == (90600 if family == "mixed" else max(5287, seconds - 86400))

    prior = fixture.mixed
    template = family + "_recover"
    tables = prior.gtfs_tables(prior._case(template))
    old = prior.expected_ledger(template)
    assert ledger["calendar_decisions"] == old["calendar_decisions"]
    clocks = [hour + time for time in (":04:00", ":09:59", ":05:00", ":10:00")]
    clocks.extend(["01:22:07", "01:27:07", "01:23:07", "01:28:07", "01:23:37", last])
    assert_projection_archives(
        fixture, tmp_path, key, ledger, tables, old,
        feed_prefix="homereach_competing_arrivals", source_clocks=clocks)

    active = [r for r in ledger["instances"] if r["active"]]
    assert len(ledger["instances"]) == 20
    assert [r["original_service_date"] for r in active] == [day, day] + ["2026-10-14"] * 3
    assert [r["original_trip_id"] for r in active] == [
        "INTERSTOP_AB_EARLY", "INTERSTOP_AB_LATE", "INTERSTOP_BC_60", "INTERSTOP_BC_120", "INTERSTOP_BC_150"]
    assert [r["projected_arrivals"] for r in active] == [
        [90240, 90599], [90300, 90600], [91327, 91627], [91387, 91687], [91417, seconds]]
    assert_terminal_clock_update(
        ledger["instances"], old["instances"], trip_id="INTERSTOP_BC_150",
        final_clock=last, projected_seconds=seconds)


def test_inventory_is_exact_and_reproducible(fixture, tmp_path):
    assert_reproducible_inventory(
        fixture, tmp_path, family="competing_arrivals", keys=KEYS, filenames=FILENAMES,
        sidecar=SIDECAR, source_count=6,
        sidecar_sha256="f534874d7d5aa2f6a6ba684801744875ac748356643809337d0607d726b1a4e7")


@pytest.mark.parametrize("filename", FILENAMES)
def test_each_staged_input_is_checked_before_routing(fixture, tmp_path, filename):
    fixture.write_fixtures(tmp_path)
    path = tmp_path / filename
    raw = path.read_bytes()
    path.write_bytes(raw.replace(b"01:28:06", b"01:28:09") if filename == SIDECAR else raw + b" ")
    assert path.read_bytes() != raw
    with pytest.raises(ValueError, match="Changed competing arrivals input"):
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
    with pytest.raises(ValueError, match="Unknown competing arrivals"):
        fixture.expected_ledger(key)


def test_generator_cannot_change_duration_without_new_pin(fixture, monkeypatch):
    monkeypatch.setitem(fixture._CASES, "mixed_faster", ("mixed_recover", 270))
    with pytest.raises(ValueError, match="generator differs"):
        fixture.expected_ledger("mixed_faster")


@pytest.mark.parametrize("field", ["source_name", "projected_name", "case_id", "key", "fixture_kind"])
def test_inventory_cannot_redirect_paths(fixture, monkeypatch, tmp_path, field):
    monkeypatch.setitem(fixture.SOURCE_FIXTURES[-1], field, "../elsewhere")
    with pytest.raises(ValueError, match="inventory"):
        fixture.write_fixtures(tmp_path)
    assert not list(tmp_path.iterdir())
