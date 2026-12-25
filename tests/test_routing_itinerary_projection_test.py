"""Exercise the serialized experiment's evidence and process boundaries.

These tests use disposable fixture bytes and declared child results. They never
load an R5 engine or claim that a mocked process validates a real itinerary.
The separate native report supplies that evidence.
"""
from __future__ import annotations

import builtins
from contextlib import contextmanager
from copy import deepcopy
import hashlib
import importlib
import json
from pathlib import Path
import shutil
import socket
import subprocess
import sys
from types import SimpleNamespace
from zipfile import ZipFile

import pytest


ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def prohibit_engine_and_network(monkeypatch):
    original_import = builtins.__import__

    def import_guard(name, *args, **kwargs):
        if name.split(".")[0] in {"r5py", "jpype", "java", "geopandas", "rasterio"}:
            raise AssertionError("Orchestration tests must not load a native runtime")
        return original_import(name, *args, **kwargs)

    def network_guard(*args, **kwargs):
        raise AssertionError("Orchestration tests must not open a network connection")

    monkeypatch.setattr(builtins, "__import__", import_guard)
    monkeypatch.setattr(socket, "create_connection", network_guard)
    monkeypatch.setattr(socket.socket, "connect", network_guard)


@pytest.fixture
def parent(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    previous = sys.dont_write_bytecode
    try:
        return importlib.import_module("run_routing_itinerary_projection_test")
    finally:
        sys.dont_write_bytecode = previous


@pytest.fixture
def worker(parent):
    previous = sys.dont_write_bytecode
    try:
        return importlib.import_module("_routing_itinerary_projection_worker")
    finally:
        sys.dont_write_bytecode = previous


def hashes(work):
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in work.iterdir() if p.is_file()}


@pytest.fixture
def staged(parent, tmp_path):
    names = parent._write_fixtures(tmp_path)
    audit = json.loads((tmp_path / parent.SIDECAR_NAME).read_text(encoding="utf-8"))
    return SimpleNamespace(work=tmp_path, names=names, report={
        "status": "passed", "problems": [], "projection": audit,
        "fixture_sha256": hashes(tmp_path),
    })


def test_staging_binds_one_frozen_source_derived_archive_and_complete_sidecar(parent, staged):
    assert set(staged.names) == {parent.SOURCE_NAME, parent.PROJECTED_NAME, parent.SIDECAR_NAME}
    assert parent._check_staged_projection_evidence(staged.report) == []
    source = staged.work / parent.SOURCE_NAME
    derived = staged.work / parent.PROJECTED_NAME
    assert source.read_bytes() != derived.read_bytes()
    assert staged.report["projection"]["source_sha256"] == (
        "581f81b650f152e21a03a89f50714e9a330e55110d552a5bb641cc3552bafd33")
    _, replay = parent.projection.prepare_projection(source, fixture_kind="service_day")
    assert replay == staged.report["projection"]


def test_fixture_staging_preserves_existing_caller_owned_source(parent, tmp_path):
    path = tmp_path / parent.SOURCE_NAME
    path.write_bytes(b"caller-owned source; never replace")
    with pytest.raises(FileExistsError):
        parent._write_fixtures(tmp_path)
    assert path.read_bytes() == b"caller-owned source; never replace"
    assert list(tmp_path.iterdir()) == [path]


@pytest.mark.parametrize("mutation", [
    "source_hash", "projected_hash", "sidecar_hash", "sidecar_mapping",
    "missing_projection", "missing_fingerprints", "missing_sidecar_fingerprint",
    "malformed_projection", "malformed_fingerprints", "nonfinite_ledger",
])
def test_returned_evidence_must_bind_to_every_parent_owned_input(parent, staged, mutation):
    report = staged.report
    if mutation == "source_hash":
        report["projection"]["source_sha256"] = "0" * 64
    elif mutation == "projected_hash":
        report["projection"]["projected_sha256"] = "0" * 64
    elif mutation == "sidecar_hash":
        report["fixture_sha256"][parent.SIDECAR_NAME] = "0" * 64
    elif mutation == "sidecar_mapping":
        # The two archive digests still agree; the full ledger must also agree
        # with the sidecar bytes that the parent staged before running a child.
        report["projection"]["instances"][0]["original_service_date"] = "2026-10-14"
    elif mutation == "missing_projection":
        del report["projection"]
    elif mutation == "missing_fingerprints":
        del report["fixture_sha256"]
    elif mutation == "missing_sidecar_fingerprint":
        del report["fixture_sha256"][parent.SIDECAR_NAME]
    elif mutation == "malformed_projection":
        report["projection"] = []
    elif mutation == "malformed_fingerprints":
        report["fixture_sha256"] = []
    else:
        report["projection"]["unknown_value"] = float("nan")
    assert parent._check_staged_projection_evidence(report)


def test_case_success_requires_both_walking_and_projection_acceptance(parent, monkeypatch):
    report = {"queries": [{"rows": [{"departure_time": "2026-10-14T01:05:00"}]}]}
    raw = deepcopy(report["queries"])
    invoked = []

    def walking_acceptance(value):
        assert value is report
        invoked.append("walking")
        value["case_diagnostics"] = [
            {"id": "walking_fails", "status": "failed"},
            {"id": "projection_fails", "status": "passed"},
            {"id": "both_pass", "status": "passed"},
        ]
        return ["walking geometry failed"]

    def projection_acceptance(value):
        assert value is report
        invoked.append("projection")
        value["itinerary_projection_diagnostics"] = [
            {"id": "walking_fails", "status": "passed"},
            {"id": "projection_fails", "status": "failed"},
            {"id": "both_pass", "status": "passed"},
        ]
        return ["clock alignment failed"]

    monkeypatch.setattr(parent.baseline, "validate_result", walking_acceptance)
    monkeypatch.setattr(parent.oracle, "validate_projection_itineraries", projection_acceptance)
    assert set(parent.validate_result(report)) == {"walking geometry failed", "clock alignment failed"}
    assert invoked == ["walking", "projection"]
    assert report["cases_passed"] == 1
    assert report["queries"] == raw


def test_query_failure_keeps_its_restored_clock_audit_and_original_civil_query(worker, monkeypatch):
    audit = {"applied": True, "restored": False}

    @contextmanager
    def alignment(*args):
        try:
            yield audit
        finally:
            audit["restored"] = True

    def failed_query(*args, **kwargs):
        raise RuntimeError("controlled serializer failure")

    monkeypatch.setattr(worker, "align_projected_requests", alignment)
    monkeypatch.setattr(worker, "_query", failed_query)
    case = next(c for c in worker.fixture.CASES if c["id"] == "previous_service_25h")
    result = worker._observe_case(SimpleNamespace(r5py=object()), object(), None, None, case)
    assert result["id"] == "previous_service_25h"
    assert result["departure"] == "2026-10-14T01:00:00"
    assert result["clock_alignment"] == {"applied": True, "restored": True}
    assert result["error"] == "RuntimeError: controlled serializer failure"
    assert "rows" not in result


@pytest.mark.parametrize("mutation", [
    "source_table", "projected_archive", "missing_ledger", "forged_calendar",
    "numeric_boolean", "duplicate_key", "oversized", "nonfinite",
])
def test_worker_rejects_inconsistent_projection_before_engine_import(
        parent, worker, staged, monkeypatch, mutation):
    work, report = staged.work, staged.report
    monkeypatch.setattr(worker.native, "verify_engine_inputs", lambda path: None)
    before = hashes(work)
    assert worker.verify_inputs(work) == report["projection"]
    assert hashes(work) == before
    sidecar = work / parent.SIDECAR_NAME
    if mutation == "source_table":
        path = work / parent.SOURCE_NAME
        with ZipFile(path) as archive:
            tables = {name: archive.read(name) for name in archive.namelist()}
        with ZipFile(path, "w") as archive:
            for name, value in tables.items():
                archive.writestr(name, value + (b"\n" if name == "stop_times.txt" else b""))
    elif mutation == "projected_archive":
        path = work / parent.PROJECTED_NAME
        path.write_bytes(path.read_bytes() + b"unreviewed bytes")
    elif mutation == "missing_ledger":
        sidecar.unlink()
    elif mutation == "duplicate_key":
        sidecar.write_text('{"anchor_date":"2026-10-13","anchor_date":"2026-10-13"}', encoding="utf-8")
    elif mutation == "oversized":
        sidecar.write_bytes(b" " * 1_000_001)
    elif mutation == "nonfinite":
        sidecar.write_text('{"value":NaN}', encoding="utf-8")
    else:
        audit = deepcopy(report["projection"])
        if mutation == "numeric_boolean":
            audit["original_source_unchanged"] = 1
        else:
            audit["calendar_decisions"] = []
        sidecar.write_text(json.dumps(audit), encoding="utf-8")
    imported = []
    monkeypatch.setattr(worker.native, "initialize_engine", lambda *args: imported.append(True))
    with pytest.raises((OSError, ValueError)):
        worker.execute(work, {})
    assert imported == []


@pytest.fixture
def fake_inputs(parent, tmp_path, monkeypatch):
    checkout = tmp_path / "checkout"
    for name in parent.SOURCE_PATHS:
        destination = checkout / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, destination)
    street = checkout / "tests/fixtures/routing_smoke/streets.osm.pbf"
    street.parent.mkdir(parents=True)
    shutil.copyfile(parent.smoke.STREET_FIXTURE, street)
    jar = tmp_path / "fixture-engine.jar"
    jar.write_bytes(b"This test never loads a native engine.")
    work_root = tmp_path / "external-work"
    work_root.mkdir()
    (work_root / "caller-owned.txt").write_text("preserve", encoding="utf-8")
    monkeypatch.setattr(parent, "ROOT", checkout)
    monkeypatch.setattr(parent.smoke, "ROOT", checkout)
    monkeypatch.setattr(parent.smoke, "STREET_FIXTURE", street)
    monkeypatch.setattr(parent.smoke, "ENGINE_BYTES", jar.stat().st_size)
    monkeypatch.setattr(parent.smoke, "ENGINE_SHA256", hashlib.sha256(jar.read_bytes()).hexdigest())
    monkeypatch.setattr(parent.runtime, "inspect_runtime", lambda: {"status": "prerequisites_passed", "blockers": []})
    return SimpleNamespace(jar=jar, street=street, checkout=checkout, work_root=work_root)


@pytest.mark.parametrize("mutation", [None, "staged_sidecar", "returned_sidecar", "parent_scope"])
def test_real_lifecycle_preserves_inputs_and_rejects_untrusted_child_metadata(
        parent, worker, fake_inputs, monkeypatch, mutation):
    source_hashes = parent._source_hashes()
    original_files = {p: p.read_bytes() for p in (fake_inputs.jar, fake_inputs.street)}

    def declared_child(work):
        assert work.parent == fake_inputs.work_root
        assert not work.is_relative_to(fake_inputs.checkout)
        audit = worker.verify_inputs(work)
        result = {"status": "passed", "problems": [], "projection": audit}
        if mutation == "staged_sidecar":
            path = work / parent.SIDECAR_NAME
            path.write_bytes(path.read_bytes() + b"\n")
        elif mutation == "returned_sidecar":
            audit["calendar_decisions"] = []
        elif mutation == "parent_scope":
            result.update(routing_ready=True, production_correction=True,
                          execution_source_sha256={"forged": "hash"})
        return result

    monkeypatch.setattr(parent, "run_worker", declared_child)
    result = parent.inspect_itinerary_projection(fake_inputs.jar, fake_inputs.work_root)
    assert result["status"] == ("passed" if mutation is None else "failed"), result["problems"]
    assert result["routing_ready"] is False
    assert result["production_correction"] is False
    assert result["execution_source_sha256"] == source_hashes
    assert result["protected_inputs_unchanged"] is True
    assert result["temporary_workspace_created"] is result["temporary_workspace_removed"] is True
    assert {p: p.read_bytes() for p in original_files} == original_files
    assert sorted(p.name for p in fake_inputs.work_root.iterdir()) == ["caller-owned.txt"]
    assert (fake_inputs.work_root / "caller-owned.txt").read_text() == "preserve"
    if mutation in {"returned_sidecar", "parent_scope"}:
        assert result["problems"]


def test_nonzero_child_exit_cannot_be_hidden_by_passing_validators(parent, monkeypatch, tmp_path):
    def process(command, **kwargs):
        assert command == [sys.executable, "-I", "-B", str(parent.WORKER)]
        assert kwargs["timeout"] == parent.TIMEOUT_SECONDS
        assert kwargs["cwd"] == tmp_path and kwargs["shell"] is False
        (tmp_path / "worker-result.json").write_text('{"status":"completed"}', encoding="utf-8")
        return subprocess.CompletedProcess(command, 7)

    monkeypatch.setattr(parent.runner.subprocess, "run", process)
    monkeypatch.setattr(parent, "validate_result", lambda report: [])
    result = parent.run_worker(tmp_path)
    assert result["status"] == "failed"
    assert any("code 7" in problem for problem in result["problems"])


def test_timeout_retains_diagnostic_log(parent, monkeypatch, tmp_path):
    def process(command, **kwargs):
        kwargs["stdout"].write(b"controlled serializer timeout\n")
        kwargs["stdout"].flush()
        raise subprocess.TimeoutExpired(command, kwargs["timeout"])

    monkeypatch.setattr(parent.runner.subprocess, "run", process)
    result = parent.run_worker(tmp_path)
    assert result["status"] == "failed"
    assert "controlled serializer timeout" in result["worker_log_tail"]


@pytest.mark.parametrize("status,code", [("passed", 0), ("failed", 1), ("blocked", 2)])
def test_cli_preserves_complete_report_and_exit_code(parent, monkeypatch, capsys, status, code):
    report = {"status": status, "problems": [], "routing_ready": False}
    monkeypatch.setattr(parent, "inspect_itinerary_projection", lambda *args: deepcopy(report))
    assert parent.main(["--jar", "engine.jar", "--work-root", "external", "--json"]) == code
    assert json.loads(capsys.readouterr().out) == report
