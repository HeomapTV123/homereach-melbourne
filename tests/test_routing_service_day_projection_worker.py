"""Reject inconsistent projections before any native dependency is imported."""
from __future__ import annotations

import builtins
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import socket
import sys
from zipfile import ZipFile

import pytest


ROOT = Path(__file__).resolve().parents[1]
old_path, old_bytecode = sys.path.copy(), sys.dont_write_bytecode
try:
    sys.path.insert(0, str(ROOT / "scripts"))
    import _routing_service_day_projection_worker as m
finally:
    sys.path[:] = old_path
    sys.dont_write_bytecode = old_bytecode


@pytest.fixture(autouse=True)
def forbid_native_and_network(monkeypatch):
    original = builtins.__import__
    def import_guard(name, *args, **kwargs):
        if name.split(".")[0] in {"r5py", "jpype", "java", "geopandas", "rasterio"}:
            raise AssertionError("Unit tests must not load native packages")
        return original(name, *args, **kwargs)
    def network_guard(*args, **kwargs):
        raise AssertionError("Unit tests must not open the network")
    monkeypatch.setattr(builtins, "__import__", import_guard)
    monkeypatch.setattr(socket.socket, "connect", network_guard)
    monkeypatch.setattr(socket, "create_connection", network_guard)


@pytest.fixture
def prepared(tmp_path, monkeypatch):
    monkeypatch.setattr(m.native, "verify_engine_inputs", lambda work: None)
    audits = {}
    for source in m.projection.SOURCE_FIXTURES:
        original = tmp_path / source["source_name"]
        if source["fixture_kind"] == "service_day":
            m.service_day.write_gtfs(original)
        else:
            case = next(c for c in m.transfer.CASES if c["id"] == source["case_id"])
            m.transfer.write_gtfs(original, case)
        audits[source["key"]] = m.projection.project_fixture(
            original, tmp_path / source["projected_name"],
            fixture_kind=source["fixture_kind"], case_id=source["case_id"])
    (tmp_path / m.projection.PROJECTIONS_FILENAME).write_text(json.dumps(audits), encoding="utf-8")
    return tmp_path, audits


def file_hashes(work):
    return {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in work.iterdir()}


def test_worker_reconstructs_all_nine_ledgers_without_writing_inputs(prepared):
    work, audits = prepared
    before = file_hashes(work)
    result = m.verify_inputs(work)
    assert result == audits
    assert len(result) == 9
    assert file_hashes(work) == before


@pytest.mark.parametrize("tamper", ["source", "projected", "missing_ledger", "forged_calendar", "numeric_boolean", "duplicate_key", "oversized"])
def test_worker_rejects_tampered_evidence_before_engine_initialization(prepared, monkeypatch, tamper):
    work, audits = prepared
    sidecar = work / m.projection.PROJECTIONS_FILENAME
    if tamper == "source":
        path = work / "source-mixed_day_transfer.gtfs.zip"
        with ZipFile(path) as archive:
            tables = {name: archive.read(name) for name in archive.namelist()}
        with ZipFile(path, "w") as archive:
            for name, value in tables.items():
                archive.writestr(name, value + (b"\n" if name == "stop_times.txt" else b""))
    elif tamper == "projected":
        path = work / "projected-service_day.gtfs.zip"
        path.write_bytes(path.read_bytes() + b"changed")
    elif tamper == "duplicate_key":
        sidecar.write_text('{"service_day": {}, "service_day": {}}', encoding="utf-8")
    elif tamper == "oversized":
        sidecar.write_bytes(b" " * 1_000_001)
    else:
        changed = deepcopy(audits)
        if tamper == "missing_ledger":
            changed.pop("service_day")
        elif tamper == "numeric_boolean":
            changed["service_day"]["original_source_unchanged"] = 1
        else:
            changed["service_day"]["calendar_decisions"] = []
        sidecar.write_text(json.dumps(changed), encoding="utf-8")
    initialized = []
    monkeypatch.setattr(m.native, "initialize_engine", lambda *args: initialized.append(True))
    with pytest.raises(ValueError):
        m.execute(work, {})
    assert initialized == []


def test_worker_runs_twenty_fresh_native_queries_without_oracle_expectations(prepared, monkeypatch):
    work, audits = prepared
    marker, calls = object(), []
    monkeypatch.setattr(m.native, "initialize_engine", lambda *args: marker)
    def record(engine, path, report, **kwargs):
        assert engine is marker and path == work
        calls.append(kwargs)
    monkeypatch.setattr(m.native, "run_native_case", record)
    report = {}
    m.execute(work, report)
    assert report["status"] == "completed"
    assert report["projections"] == audits
    assert len(calls) == 20
    assert [call["case"]["id"] for call in calls[:8]] == [case["id"] for case in m.transfer.CASES]
    assert calls[0]["clock_spec"] == {"native_date": "2026-10-13", "from_time": 90000, "to_time": 90360}
    assert calls[-1]["clock_spec"] == {"native_date": "2026-10-13", "from_time": 176400, "to_time": 176760}
    for i, call in enumerate(calls):
        assert "expected_trip_ids" not in call["case"]
        assert call["max_rides"] == (2 if i < 8 else 1)
        assert call["max_minutes"] == (30 if i < 8 else 20)
        assert call["clock_spec"]["native_date"] == "2026-10-13"
        assert call["timetable_name"] == f"projected-{call['case']['projection_key']}.gtfs.zip"
        assert call["stop_ids"] == (("TRANSFER_A", "TRANSFER_B", "TRANSFER_C") if i < 8
                                     else ("SMOKE_WEST", "SMOKE_EAST"))
