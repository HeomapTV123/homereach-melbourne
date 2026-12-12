"""Test the three-stop experiment's input and disposable-process boundaries.

These tests use real synthetic archive bytes and deliberately declared child
observations. They prohibit engine imports and networking; only a separately
captured native run can establish that the returned journeys are correct.
"""
from __future__ import annotations

import builtins
from contextlib import contextmanager
from copy import deepcopy
import datetime
import hashlib
import importlib
import json
from pathlib import Path
import shutil
import socket
import subprocess
import sys
from types import SimpleNamespace
import warnings
from zipfile import ZipFile

import pytest


ROOT = Path(__file__).resolve().parents[1]
CASE_IDS = (
    "mixed_day_transfer", "same_day_transfer", "mixed_remove_first",
    "mixed_remove_second", "mixed_impossible_connection", "same_day_remove_first",
    "same_day_remove_second", "same_day_impossible_connection",
)
ADAPTER_PATH = "scripts/routing_transfer_itinerary_adapter.py"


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
        return importlib.import_module("run_routing_transfer_itinerary_test")
    finally:
        sys.dont_write_bytecode = previous


@pytest.fixture
def worker(parent):
    previous = sys.dont_write_bytecode
    try:
        return importlib.import_module("_routing_transfer_itinerary_worker")
    finally:
        sys.dont_write_bytecode = previous


def hashes(work):
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in work.iterdir() if p.is_file()}


def declared_adapter_queries(digest):
    return [{"id": identifier, "walking_index": {"source_sha256": digest}}
            for identifier in CASE_IDS]


@pytest.fixture
def staged(parent, tmp_path):
    names = parent._write_fixtures(tmp_path)
    audits = parent.fixture.read_sidecar(tmp_path)
    sources = parent._source_hashes()
    return SimpleNamespace(work=tmp_path, names=names, report={
        "status": "passed", "problems": [], "projections": audits,
        "fixture_sha256": hashes(tmp_path), "execution_source_sha256": sources,
        "queries": declared_adapter_queries(sources[ADAPTER_PATH]),
    })


def test_staging_contains_exactly_eight_original_projected_pairs_and_one_sidecar(parent, staged):
    expected = {f"{kind}-{identifier}.gtfs.zip"
                for identifier in CASE_IDS for kind in ("source", "projected")}
    expected.add("transfer-itinerary-projections.json")
    assert len(staged.names) == len(set(staged.names)) == 17
    assert set(staged.names) == set(staged.report["fixture_sha256"]) == expected
    assert set(staged.report["projections"]) == set(CASE_IDS)
    assert tuple(c["id"] for c in parent.fixture.CASES) == CASE_IDS
    assert all(c["family"] == "transfer" and c["projection_key"] == c["id"]
               and c["civil_departure"] == "2026-10-14T01:00:00"
               for c in parent.fixture.CASES)
    assert parent._check_staged_projection_evidence(staged.report) == []
    assert parent._check_adapter_source_evidence(staged.report) == []
    before = hashes(staged.work)
    for identifier in CASE_IDS:
        source = staged.work / f"source-{identifier}.gtfs.zip"
        projected = staged.work / f"projected-{identifier}.gtfs.zip"
        assert source.read_bytes() != projected.read_bytes()
        _, replay = parent.fixture.projection.prepare_projection(
            source, fixture_kind="transfer", case_id=identifier)
        assert replay == staged.report["projections"][identifier]
    assert hashes(staged.work) == before


def test_staging_is_reproducible_and_retains_complete_canonical_sidecar(parent, staged, tmp_path):
    second = tmp_path / "second"
    second.mkdir()
    assert parent._write_fixtures(second) == staged.names
    assert hashes(second) == staged.report["fixture_sha256"]
    raw = (staged.work / parent.SIDECAR_NAME).read_bytes()
    assert raw == parent.fixture.sidecar_bytes(staged.report["projections"])
    assert raw.endswith(b"\n")


@pytest.mark.parametrize("filename", [
    "source-mixed_day_transfer.gtfs.zip", "projected-mixed_day_transfer.gtfs.zip",
    "transfer-itinerary-projections.json",
])
def test_staging_never_replaces_existing_caller_bytes(parent, tmp_path, filename):
    path = tmp_path / filename
    path.write_bytes(b"caller-owned bytes")
    with pytest.raises(FileExistsError):
        parent._write_fixtures(tmp_path)
    assert path.read_bytes() == b"caller-owned bytes"


@pytest.mark.parametrize("mutation", [
    "source_hash", "projected_hash", "source_hash_type", "projected_hash_missing",
    "missing_source_fingerprint", "missing_projected_fingerprint", "sidecar_hash",
    "missing_sidecar_fingerprint", "changed_calendar", "changed_service_date",
    "missing_case", "extra_case", "malformed_case", "missing_projections",
    "malformed_projections", "missing_fingerprints", "malformed_fingerprints",
    "nonfinite_ledger", "nonserializable_ledger",
])
def test_every_ledger_and_archive_is_bound_to_parent_owned_bytes(parent, staged, mutation):
    report = staged.report
    key = CASE_IDS[0]
    audit = report["projections"][key]
    if mutation == "source_hash":
        audit["source_sha256"] = "0" * 64
    elif mutation == "projected_hash":
        audit["projected_sha256"] = "0" * 64
    elif mutation == "source_hash_type":
        audit["source_sha256"] = 0
    elif mutation == "projected_hash_missing":
        del audit["projected_sha256"]
    elif mutation == "missing_source_fingerprint":
        del report["fixture_sha256"][f"source-{key}.gtfs.zip"]
    elif mutation == "missing_projected_fingerprint":
        del report["fixture_sha256"][f"projected-{key}.gtfs.zip"]
    elif mutation == "sidecar_hash":
        report["fixture_sha256"][parent.SIDECAR_NAME] = "0" * 64
    elif mutation == "missing_sidecar_fingerprint":
        del report["fixture_sha256"][parent.SIDECAR_NAME]
    elif mutation == "changed_calendar":
        audit["calendar_decisions"] = []
    elif mutation == "changed_service_date":
        audit["instances"][0]["original_service_date"] = "2026-10-15"
    elif mutation == "missing_case":
        del report["projections"][key]
    elif mutation == "extra_case":
        report["projections"]["unreviewed"] = deepcopy(audit)
    elif mutation == "malformed_case":
        report["projections"][key] = []
    elif mutation.startswith("missing_"):
        del report["projections" if mutation == "missing_projections" else "fixture_sha256"]
    elif mutation.startswith("malformed_"):
        report["projections" if mutation == "malformed_projections" else "fixture_sha256"] = []
    else:
        audit["unreviewed"] = float("nan") if mutation == "nonfinite_ledger" else object()
    assert parent._check_staged_projection_evidence(report)


@pytest.mark.parametrize("mutation", [
    "missing_sources", "malformed_sources", "missing_digest", "short_digest",
    "numeric_digest", "missing_queries", "malformed_queries", "short_queries",
    "extra_query", "malformed_query", "missing_index", "malformed_index",
    "missing_query_digest", "wrong_query_digest",
])
def test_every_query_index_audit_is_bound_to_the_parent_adapter_source(parent, staged, mutation):
    report = staged.report
    if mutation == "missing_sources":
        del report["execution_source_sha256"]
    elif mutation == "malformed_sources":
        report["execution_source_sha256"] = []
    elif mutation == "missing_digest":
        del report["execution_source_sha256"][ADAPTER_PATH]
    elif mutation in {"short_digest", "numeric_digest"}:
        report["execution_source_sha256"][ADAPTER_PATH] = "a" * 63 if mutation == "short_digest" else 1
    elif mutation == "missing_queries":
        del report["queries"]
    elif mutation == "malformed_queries":
        report["queries"] = {}
    elif mutation == "short_queries":
        report["queries"].pop()
    elif mutation == "extra_query":
        report["queries"].append(deepcopy(report["queries"][0]))
    elif mutation == "malformed_query":
        report["queries"][0] = []
    elif mutation == "missing_index":
        del report["queries"][0]["walking_index"]
    elif mutation == "malformed_index":
        report["queries"][0]["walking_index"] = []
    elif mutation == "missing_query_digest":
        del report["queries"][0]["walking_index"]["source_sha256"]
    else:
        report["queries"][0]["walking_index"]["source_sha256"] = "0" * 64
    assert parent._check_adapter_source_evidence(report)


@pytest.mark.parametrize("payload", [
    b'{"case":{},"case":{}}', b'{"case":{"source":1,"source":1}}',
    b'{"value":NaN}', b'{"value":Infinity}', b'{"value":-Infinity}',
    b'{"value":1e999}', b'{"value":-1e999}', b'[]', b'null', b'42',
    b'"text"', b'{', b'{"value":"\xff"}',
])
def test_sidecar_parser_rejects_ambiguous_nonfinite_or_nonobject_json(parent, tmp_path, payload):
    (tmp_path / parent.SIDECAR_NAME).write_bytes(payload)
    with pytest.raises((ValueError, UnicodeError)):
        parent.fixture.read_sidecar(tmp_path)


def test_sidecar_size_limit_is_inclusive_and_bounded(parent, tmp_path):
    path = tmp_path / parent.SIDECAR_NAME
    limit = parent.fixture.SIDECAR_LIMIT_BYTES
    path.write_bytes(b"{}" + b" " * (limit - 2))
    assert parent.fixture.read_sidecar(tmp_path) == {}
    path.write_bytes(path.read_bytes() + b" ")
    with pytest.raises(ValueError, match="size bound"):
        parent.fixture.read_sidecar(tmp_path)


@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
def test_sidecar_writer_cannot_publish_nonfinite_numbers(parent, value):
    with pytest.raises(ValueError):
        parent.fixture.sidecar_bytes({"value": value})


def test_worker_replays_all_staged_ledgers_without_mutating_inputs(parent, worker, staged, monkeypatch):
    calls = []
    monkeypatch.setattr(worker.native, "verify_engine_inputs", lambda work: calls.append(work))
    before = hashes(staged.work)
    assert worker.verify_inputs(staged.work) == staged.report["projections"]
    assert calls == [staged.work]
    assert hashes(staged.work) == before


@pytest.mark.parametrize("mutation", [
    "source_table", "source_missing", "projected_archive", "projected_missing",
    "projected_extra_member", "missing_sidecar", "missing_ledger", "extra_ledger",
    "forged_source_digest", "forged_projected_digest", "forged_calendar",
    "numeric_boolean", "duplicate_key", "oversized", "nonfinite",
])
def test_worker_rejects_changed_inputs_before_native_initialization(
        parent, worker, staged, monkeypatch, mutation):
    work = staged.work
    monkeypatch.setattr(worker.native, "verify_engine_inputs", lambda path: None)
    assert worker.verify_inputs(work) == staged.report["projections"]
    source = work / f"source-{CASE_IDS[0]}.gtfs.zip"
    projected = work / f"projected-{CASE_IDS[0]}.gtfs.zip"
    sidecar = work / parent.SIDECAR_NAME
    if mutation == "source_table":
        with ZipFile(source) as archive:
            tables = {name: archive.read(name) for name in archive.namelist()}
        with ZipFile(source, "w") as archive:
            for name, value in tables.items():
                archive.writestr(name, value + (b"\n" if name == "stop_times.txt" else b""))
    elif mutation == "source_missing":
        source.unlink()
    elif mutation == "projected_archive":
        projected.write_bytes(projected.read_bytes() + b"unreviewed trailing bytes")
    elif mutation == "projected_missing":
        projected.unlink()
    elif mutation == "projected_extra_member":
        with ZipFile(projected, "a") as archive:
            archive.writestr("unreviewed.txt", b"changed input")
    elif mutation == "missing_sidecar":
        sidecar.unlink()
    elif mutation == "duplicate_key":
        sidecar.write_text('{"case":{},"case":{}}', encoding="utf-8")
    elif mutation == "oversized":
        sidecar.write_bytes(b" " * (parent.fixture.SIDECAR_LIMIT_BYTES + 1))
    elif mutation == "nonfinite":
        sidecar.write_text('{"value":1e999}', encoding="utf-8")
    else:
        audits = deepcopy(staged.report["projections"])
        if mutation == "missing_ledger":
            del audits[CASE_IDS[0]]
        elif mutation == "extra_ledger":
            audits["extra"] = deepcopy(audits[CASE_IDS[0]])
        elif mutation == "forged_source_digest":
            audits[CASE_IDS[0]]["source_sha256"] = "0" * 64
        elif mutation == "forged_projected_digest":
            audits[CASE_IDS[0]]["projected_sha256"] = "0" * 64
        elif mutation == "forged_calendar":
            audits[CASE_IDS[0]]["calendar_decisions"] = []
        else:
            audits[CASE_IDS[0]]["original_source_unchanged"] = 1
        sidecar.write_bytes(parent.fixture.sidecar_bytes(audits))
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
    street.parent.mkdir(parents=True, exist_ok=True)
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
    monkeypatch.setattr(parent.runtime, "inspect_runtime", lambda: {
        "status": "prerequisites_passed", "blockers": []})
    return SimpleNamespace(jar=jar, street=street, checkout=checkout, work_root=work_root)


def accepted_child(parent, worker, work):
    return {"status": "passed", "problems": [], "projections": worker.verify_inputs(work),
            "queries": declared_adapter_queries(parent._source_hashes()[ADAPTER_PATH])}


def assert_clean(inputs):
    assert sorted(p.name for p in inputs.work_root.iterdir()) == ["caller-owned.txt"]
    assert (inputs.work_root / "caller-owned.txt").read_text() == "preserve"


@pytest.mark.parametrize("mutation", [
    None, "staged_sidecar", "staged_source", "staged_projected", "staged_jar",
    "returned_ledger", "returned_adapter_source", "missing_adapter_audit", "parent_scope",
])
def test_lifecycle_cleans_up_and_never_accepts_forged_child_provenance(
        parent, worker, fake_inputs, monkeypatch, mutation):
    sources = parent._source_hashes()
    originals = {path: path.read_bytes() for path in (fake_inputs.jar, fake_inputs.street)}

    def child(work):
        assert work.parent == fake_inputs.work_root
        assert work.name.startswith("homereach-transfer-itinerary-")
        assert not work.is_relative_to(fake_inputs.checkout)
        assert all((work / name).is_dir() for name in ("tmp", "cache", "config"))
        report = accepted_child(parent, worker, work)
        staged_names = {
            "staged_sidecar": parent.SIDECAR_NAME,
            "staged_source": f"source-{CASE_IDS[0]}.gtfs.zip",
            "staged_projected": f"projected-{CASE_IDS[0]}.gtfs.zip",
            "staged_jar": parent.smoke.ENGINE_NAME,
        }
        if mutation in staged_names:
            path = work / staged_names[mutation]
            path.write_bytes(path.read_bytes() + b"\n")
        elif mutation == "returned_ledger":
            report["projections"][CASE_IDS[0]]["calendar_decisions"] = []
        elif mutation == "returned_adapter_source":
            report["queries"][0]["walking_index"]["source_sha256"] = "0" * 64
        elif mutation == "missing_adapter_audit":
            del report["queries"][0]["walking_index"]
        elif mutation == "parent_scope":
            report.update(routing_ready=True, production_correction=True,
                          execution_source_sha256={"forged": "hash"})
        return report

    monkeypatch.setattr(parent, "run_worker", child)
    report = parent.inspect_transfer_itineraries(fake_inputs.jar, fake_inputs.work_root)
    assert report["status"] == ("passed" if mutation is None else "failed"), report["problems"]
    assert report["routing_ready"] is report["production_correction"] is False
    assert report["execution_source_sha256"] == sources
    assert len(report["fixture_sha256"]) == 19
    assert report["protected_inputs_unchanged"] is True
    assert report["temporary_workspace_created"] is report["temporary_workspace_removed"] is True
    assert {path: path.read_bytes() for path in originals} == originals
    assert_clean(fake_inputs)
    if mutation is None:
        assert report["projection_input_fingerprints_verified"] is True
        assert report["adapter_source_fingerprints_verified"] is True
        assert report["problems"] == []


@pytest.mark.parametrize("failure", ["runtime", "jar", "street", "work_inside_checkout", "work_missing"])
def test_preflight_block_never_launches_worker_or_claims_input_verification(
        parent, fake_inputs, monkeypatch, failure):
    work_root = fake_inputs.work_root
    if failure == "runtime":
        monkeypatch.setattr(parent.runtime, "inspect_runtime", lambda: {
            "status": "blocked", "blockers": ["Missing reviewed runtime."]})
    elif failure == "jar":
        fake_inputs.jar.write_bytes(b"unreviewed engine")
    elif failure == "street":
        fake_inputs.street.write_bytes(b"unreviewed street")
    elif failure == "work_inside_checkout":
        work_root = fake_inputs.checkout
    else:
        work_root = fake_inputs.work_root / "missing"
    invoked = []
    monkeypatch.setattr(parent, "run_worker", lambda *args: invoked.append(True))
    report = parent.inspect_transfer_itineraries(fake_inputs.jar, work_root)
    assert report["status"] == "blocked"
    assert report["problems"] and not invoked
    assert report["temporary_workspace_created"] is False
    assert report["temporary_workspace_removed"] is True
    assert "projection_input_fingerprints_verified" not in report
    assert "adapter_source_fingerprints_verified" not in report
    assert_clean(fake_inputs)


@pytest.mark.parametrize("failure", ["fixture_writer", "worker_oserror", "worker_valueerror"])
def test_operational_failures_after_workspace_creation_are_failed_and_cleaned(
        parent, fake_inputs, monkeypatch, failure):
    def fail(*args):
        error_type = ValueError if failure == "worker_valueerror" else OSError
        raise error_type("controlled operational failure")

    monkeypatch.setattr(parent, "_write_fixtures" if failure == "fixture_writer" else "run_worker", fail)
    report = parent.inspect_transfer_itineraries(fake_inputs.jar, fake_inputs.work_root)
    assert report["status"] == "failed"
    assert any("controlled operational failure" in p for p in report["problems"])
    assert report["temporary_workspace_created"] is report["temporary_workspace_removed"] is True
    assert report["protected_inputs_unchanged"] is True
    assert_clean(fake_inputs)


@pytest.mark.parametrize("target", ["jar", "street", "execution_source", "deleted_original"])
def test_original_input_or_execution_source_changes_cannot_be_hidden_by_child_success(
        parent, worker, fake_inputs, monkeypatch, target):
    def child(work):
        report = accepted_child(parent, worker, work)
        path = (fake_inputs.jar if target in {"jar", "deleted_original"} else
                fake_inputs.street if target == "street" else fake_inputs.checkout / ADAPTER_PATH)
        if target == "deleted_original":
            path.unlink()
        else:
            path.write_bytes(path.read_bytes() + b"changed")
        return report

    monkeypatch.setattr(parent, "run_worker", child)
    report = parent.inspect_transfer_itineraries(fake_inputs.jar, fake_inputs.work_root)
    assert report["status"] == "failed"
    assert report["protected_inputs_unchanged"] is not True
    assert report["temporary_workspace_removed"] is True
    assert any("original input" in p.lower() for p in report["problems"])
    assert_clean(fake_inputs)


def test_incomplete_cleanup_is_a_failure_even_when_observations_pass(
        parent, worker, fake_inputs, monkeypatch):
    work = fake_inputs.work_root / "homereach-transfer-itinerary-retained"

    @contextmanager
    def retained_workspace(**kwargs):
        assert kwargs == {"prefix": parent.WORKSPACE_PREFIX, "dir": fake_inputs.work_root}
        work.mkdir()
        yield str(work)

    monkeypatch.setattr(parent.runner.tempfile, "TemporaryDirectory", retained_workspace)
    monkeypatch.setattr(parent, "run_worker", lambda work: accepted_child(parent, worker, work))
    report = parent.inspect_transfer_itineraries(fake_inputs.jar, fake_inputs.work_root)
    assert report["status"] == "failed"
    assert report["temporary_workspace_removed"] is False
    assert any("cleanup did not complete" in p for p in report["problems"])
    shutil.rmtree(work)
    assert_clean(fake_inputs)


def test_validator_passes_actual_observations_to_independent_oracle(parent, monkeypatch):
    report = {"queries": [{"id": "declared", "rows": [{"travel_time_seconds": 300.0}]}]}
    original = deepcopy(report)
    observed = []

    def oracle(value):
        observed.append(value)
        return ["independent rejection"]

    monkeypatch.setattr(parent.oracle, "validate_transfer_itineraries", oracle)
    assert parent.validate_result(report) == ["independent rejection"]
    assert observed == [report] and observed[0] is report
    assert report == original


@pytest.mark.parametrize("returncode,problems", [(0, []), (7, []), (0, ["oracle rejected data"])])
def test_process_uses_isolation_limits_and_both_exit_and_oracle_acceptance(
        parent, monkeypatch, tmp_path, returncode, problems):
    child = {"status": "completed", "queries": [{"rows": [{"value": 1.25}]}]}

    def process(command, **kwargs):
        assert command == [sys.executable, "-I", "-B", str(parent.WORKER)]
        assert kwargs["cwd"] == tmp_path
        assert kwargs["timeout"] == 480
        assert kwargs["stdin"] is subprocess.DEVNULL
        assert kwargs["stderr"] is subprocess.STDOUT
        assert kwargs["shell"] is kwargs["check"] is False
        assert kwargs["env"] == parent.smoke.child_environment(tmp_path)
        kwargs["stdout"].write(b"controlled process log\n")
        (tmp_path / "worker-result.json").write_text(json.dumps(child), encoding="utf-8")
        return subprocess.CompletedProcess(command, returncode)

    def validate(report):
        assert report == child
        return list(problems)

    monkeypatch.setattr(parent.runner.subprocess, "run", process)
    monkeypatch.setattr(parent, "validate_result", validate)
    report = parent.run_worker(tmp_path)
    assert report["status"] == ("failed" if returncode or problems else "passed")
    assert report["queries"] == child["queries"]
    if returncode:
        assert any("code 7" in p for p in report["problems"])
    if returncode or problems:
        assert "controlled process log" in report["worker_log_tail"]


@pytest.mark.parametrize("payload", [None, "", "{", "[]", "null", '{"value":NaN}',
                                     '{"value":Infinity}', '{"value":1e999}'])
def test_missing_malformed_or_nonfinite_worker_reports_fail_without_oracle_acceptance(
        parent, monkeypatch, tmp_path, payload):
    def process(command, **kwargs):
        if payload is not None:
            (tmp_path / "worker-result.json").write_text(payload, encoding="utf-8")
        return subprocess.CompletedProcess(command, 0)

    validated = []
    monkeypatch.setattr(parent.runner.subprocess, "run", process)
    monkeypatch.setattr(parent, "validate_result", lambda report: validated.append(report) or [])
    report = parent.run_worker(tmp_path)
    assert report["status"] == "failed"
    assert not validated
    assert any("Cannot validate worker report" in p for p in report["problems"])


def test_worker_report_size_limit_is_enforced_before_validation(parent, monkeypatch, tmp_path):
    monkeypatch.setattr(parent, "REPORT_LIMIT_BYTES", 32)

    def process(command, **kwargs):
        (tmp_path / "worker-result.json").write_text('{"padding":"' + "x" * 33 + '"}')
        return subprocess.CompletedProcess(command, 0)

    validated = []
    monkeypatch.setattr(parent.runner.subprocess, "run", process)
    monkeypatch.setattr(parent, "validate_result", lambda report: validated.append(report) or [])
    report = parent.run_worker(tmp_path)
    assert report["status"] == "failed" and not validated
    assert any("exceeds the fixed experiment limit" in p for p in report["problems"])


@pytest.mark.parametrize("error_type", [ValueError, TypeError, KeyError, OverflowError])
def test_validator_exception_produces_failed_report_with_log(parent, monkeypatch, tmp_path, error_type):
    def process(command, **kwargs):
        (tmp_path / "worker-result.json").write_text('{"status":"completed"}')
        kwargs["stdout"].write(b"diagnostic context\n")
        return subprocess.CompletedProcess(command, 0)

    def reject(report):
        raise error_type("controlled invalid observation")

    monkeypatch.setattr(parent.runner.subprocess, "run", process)
    monkeypatch.setattr(parent, "validate_result", reject)
    report = parent.run_worker(tmp_path)
    assert report["status"] == "failed"
    assert "diagnostic context" in report["worker_log_tail"]
    assert any("controlled invalid observation" in p for p in report["problems"])


def test_timeout_keeps_bounded_diagnostic_log(parent, monkeypatch, tmp_path):
    def process(command, **kwargs):
        kwargs["stdout"].write(b"x" * 13_000 + b"controlled transfer timeout\n")
        kwargs["stdout"].flush()
        raise subprocess.TimeoutExpired(command, kwargs["timeout"])

    monkeypatch.setattr(parent.runner.subprocess, "run", process)
    report = parent.run_worker(tmp_path)
    assert report["status"] == "failed"
    assert report["problems"] == ["Worker exceeded 480 seconds."]
    assert len(report["worker_log_tail"].encode()) <= 12_000
    assert report["worker_log_tail"].endswith("controlled transfer timeout\n")


@pytest.mark.parametrize("walking", [False, True])
def test_query_uses_actual_walk_searches_and_two_bus_limit(worker, walking):
    calls = []
    sentinel = object()

    def itinerary(network, **kwargs):
        calls.append((network, kwargs))
        return sentinel

    engine = SimpleNamespace(
        gpd=SimpleNamespace(GeoDataFrame=lambda data, **kwargs: {"data": data, **kwargs}),
        Point=lambda *coordinate: coordinate,
        r5py=SimpleNamespace(DetailedItineraries=itinerary,
                            TransportMode=SimpleNamespace(WALK="walk", BUS="bus")),
    )
    network = object()
    assert worker._query(engine, network, (0.0061, 0.018), (0.0299, 0.018),
                         "2026-10-14T01:00:00", walking=walking) is sentinel
    assert calls[0][0] is network
    args = calls[0][1]
    assert args["departure"] == datetime.datetime(2026, 10, 14, 1)
    assert args["departure_time_window"] == datetime.timedelta(seconds=360)
    assert args["transport_modes"] == ["walk" if walking else "bus"]
    assert args["access_modes"] == args["egress_modes"] == ["walk"]
    assert args["max_time"] == datetime.timedelta(minutes=90 if walking else 30)
    assert args["max_time_walking"] == datetime.timedelta(minutes=90 if walking else 5)
    assert args["max_public_transport_rides"] == 2
    assert args["speed_walking"] == worker.native.smoke.WALK_SPEED_KMH
    assert args["snap_to_network"] is False
    assert args["origins"] == {"data": {"id": ["synthetic_origin"]},
                               "geometry": [(0.0061, 0.018)], "crs": "EPSG:4326"}
    assert args["destinations"] == {"data": {"id": ["synthetic_destination"]},
                                    "geometry": [(0.0299, 0.018)], "crs": "EPSG:4326"}


@pytest.fixture
def observed_case(worker, monkeypatch):
    events, audits = [], {}
    active = SimpleNamespace(get=lambda index: True, nextSetBit=lambda start: -1)
    transit = SimpleNamespace(services=[object()], getActiveServicesForDate=lambda date: active)
    network = SimpleNamespace(timezone=worker.transfer.TIMEZONE,
                              transit_layer=SimpleNamespace(_transit_layer=transit))
    engine = SimpleNamespace(r5py=SimpleNamespace(TransportNetwork=lambda *a, **k: network),
                             LocalDate=SimpleNamespace(parse=lambda date: date))
    monkeypatch.setattr(worker, "native_catalog", lambda layer: {"unchanged_catalog": True})
    monkeypatch.setattr(worker.native, "transfer_inventory", lambda layer: [{"unchanged_transfers": True}])

    def scope(name):
        @contextmanager
        def scoped(*args):
            audit = audits[name] = {"applied": True, "restored": False}
            events.append("enter_" + name)
            try:
                yield audit
            finally:
                audit["restored"] = True
                events.append("exit_" + name)
        return scoped

    monkeypatch.setattr(worker, "correct_transfer_fixture_index", scope("index"))
    monkeypatch.setattr(worker, "bounded_transfer_walk_searches", scope("limits"))
    monkeypatch.setattr(worker, "align_transfer_projected_requests", scope("clock"))

    def control(engine, network, definition, departure):
        events.append(definition["id"])
        return {"id": definition["id"], "departure": departure, "rows": []}

    def query(*args, **kwargs):
        events.append("query")
        return SimpleNamespace(crs="EPSG:4326")

    monkeypatch.setattr(worker, "_walking_control", control)
    monkeypatch.setattr(worker, "_query", query)
    monkeypatch.setattr(worker, "records", lambda frame, **kwargs: [{"unmodified_observation": True}])
    return SimpleNamespace(engine=engine, network=network, active=active, events=events, audits=audits)


@pytest.mark.parametrize("failure", [None, "walking", "query", "network_timezone", "active_bits"])
def test_case_observation_keeps_counts_and_restores_scopes_when_queries_fail(
        worker, observed_case, tmp_path, monkeypatch, failure):
    fixture = observed_case
    if failure in {"walking", "query"}:
        def fail(*args, **kwargs):
            raise RuntimeError("controlled query failure")
        monkeypatch.setattr(worker, "_walking_control" if failure == "walking" else "_query", fail)
    elif failure == "network_timezone":
        fixture.network.timezone = "Etc/UTC"
    elif failure == "active_bits":
        fixture.active.nextSetBit = lambda start: start
    report = {"networks_attempted": 0, "walking_queries_attempted": 0, "queries_attempted": 0}
    result = worker._observe_case(fixture.engine, tmp_path, report,
                                  worker.fixture.CASES[0], "projected-test.gtfs.zip")
    assert result["id"] == "mixed_day_transfer"
    assert result["departure"] == "2026-10-14T01:00:00"
    assert report["networks_attempted"] == 1
    assert report["walking_queries_attempted"] == (1 if failure == "walking" else
                                                   0 if failure in {"network_timezone", "active_bits"} else 4)
    assert report["queries_attempted"] == (1 if failure in {None, "query"} else 0)
    assert all(audit["restored"] is True for audit in fixture.audits.values())
    if failure:
        assert "error" in result and "rows" not in result
    else:
        assert result["rows"] == [{"unmodified_observation": True}]
        assert [c["id"] for c in result["walking_controls"]] == ["direct", "access", "transfer_stop", "egress"]
        assert fixture.events == ["enter_index", "direct", "access", "transfer_stop", "egress",
                                  "enter_limits", "enter_clock", "query", "exit_clock", "exit_limits", "exit_index"]
    if failure not in {"network_timezone", "active_bits"}:
        assert result["native_catalog_after"] == result["native_catalog_before"]
        assert result["street_transfers_after"] == result["street_transfers_before"]


@pytest.mark.parametrize("fail_case", [False, True])
def test_execute_verifies_inputs_before_native_start_and_restores_outer_scopes(
        worker, monkeypatch, tmp_path, fail_case):
    events, audits = [], {}
    ledgers = {"declared": "only process-boundary data"}

    def verify(work):
        events.append("verify")
        return ledgers

    def initialize(work, report):
        assert report["projections"] is ledgers
        events.append("initialize")
        return SimpleNamespace(r5py=object())

    def scope(name):
        @contextmanager
        def scoped(*args):
            audit = audits[name] = {"restored": False}
            events.append("enter_" + name)
            try:
                yield audit
            finally:
                audit["restored"] = True
                events.append("exit_" + name)
        return scoped

    def observe(engine, work, report, case, timetable):
        assert timetable == f"projected-{case['id']}.gtfs.zip"
        events.append(case["id"])
        if fail_case:
            raise RuntimeError("controlled observation failure")
        return {"id": case["id"]}

    monkeypatch.setattr(worker, "verify_inputs", verify)
    monkeypatch.setattr(worker.native, "initialize_engine", initialize)
    monkeypatch.setattr(worker, "isolate_cached_legs", scope("legs"))
    monkeypatch.setattr(worker, "correct_street_origins", scope("origin"))
    monkeypatch.setattr(worker, "correct_street_geometries", scope("geometry"))
    monkeypatch.setattr(worker, "_observe_case", observe)
    report = {"status": "failed", "queries": []}
    if fail_case:
        with pytest.raises(RuntimeError, match="controlled observation failure"):
            worker.execute(tmp_path, report)
        assert report["status"] == "failed"
    else:
        worker.execute(tmp_path, report)
        assert report["status"] == "completed"
        assert [q["id"] for q in report["queries"]] == list(CASE_IDS)
    assert events[:5] == ["verify", "initialize", "enter_legs", "enter_origin", "enter_geometry"]
    assert events[-3:] == ["exit_geometry", "exit_origin", "exit_legs"]
    assert all(a["restored"] for a in audits.values())


@pytest.mark.parametrize("invalid_directory", ["wrong_prefix", "inside_checkout"])
def test_worker_refuses_launch_outside_disposable_external_directory(
        worker, tmp_path, monkeypatch, invalid_directory):
    work = tmp_path / ("ordinary-directory" if invalid_directory == "wrong_prefix"
                       else "homereach-transfer-itinerary-inside")
    work.mkdir()
    if invalid_directory == "inside_checkout":
        monkeypatch.setattr(worker.native.smoke, "ROOT", tmp_path)
    monkeypatch.chdir(work)
    executed = []
    monkeypatch.setattr(worker, "execute", lambda *args: executed.append(True))
    with pytest.raises(ValueError, match="Use run_routing_transfer_itinerary_test.py"):
        worker.main()
    assert not executed and not (work / "worker-result.json").exists()


@pytest.mark.parametrize("outcome,code", [("completed", 0), ("failed", 1), ("exception", 1)])
def test_worker_main_records_operational_errors_warnings_and_explicit_scope(
        worker, tmp_path, monkeypatch, outcome, code):
    work = tmp_path / "homereach-transfer-itinerary-main"
    work.mkdir()
    monkeypatch.chdir(work)

    def execute(path, report):
        assert path == work
        assert report["fixed_artificial_access_egress_costs"] is False
        assert report["native_transit_router_modified"] is False
        assert report["transit_itinerary_serialization_used"] is True
        assert report["interstop_transfer_model"] == "unchanged_native_street_transfers"
        assert report["physical_transfer_model"] == "same_stop_B_zero_distance"
        warnings.warn("second warning")
        warnings.warn("first warning")
        warnings.warn("second warning")
        if outcome == "exception":
            raise RuntimeError("controlled worker failure")
        report["status"] = outcome

    monkeypatch.setattr(worker, "execute", execute)
    assert worker.main() == code
    report = json.loads((work / "worker-result.json").read_text())
    assert report["warnings"] == ["first warning", "second warning"]
    assert report["status"] == ("completed" if outcome == "completed" else "failed")
    if outcome == "exception":
        assert report["error"] == "RuntimeError: controlled worker failure"


def test_worker_never_overwrites_existing_result_file(worker, tmp_path, monkeypatch):
    work = tmp_path / "homereach-transfer-itinerary-existing"
    work.mkdir()
    monkeypatch.chdir(work)
    path = work / "worker-result.json"
    path.write_bytes(b"caller-owned result")
    monkeypatch.setattr(worker, "execute", lambda work, report: report.update(status="completed"))
    with pytest.raises(FileExistsError):
        worker.main()
    assert path.read_bytes() == b"caller-owned result"


@pytest.mark.parametrize("status,code", [("passed", 0), ("failed", 1), ("blocked", 2)])
def test_json_cli_preserves_complete_report_and_exit_status(parent, monkeypatch, capsys, status, code):
    report = {"status": status, "problems": [], "routing_ready": False,
              "queries": [{"id": "declared", "rows": [{"label": "Đăng", "seconds": 12.0}]}]}
    calls = []

    def inspect(jar, work_root):
        calls.append((jar, work_root))
        return deepcopy(report)

    monkeypatch.setattr(parent, "inspect_transfer_itineraries", inspect)
    assert parent.main(["--jar", "engine.jar", "--work-root", "external", "--json"]) == code
    assert json.loads(capsys.readouterr().out) == report
    assert calls == [(Path("engine.jar"), Path("external"))]


@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
def test_json_cli_refuses_nonfinite_output(parent, monkeypatch, value):
    monkeypatch.setattr(parent, "inspect_transfer_itineraries", lambda *args: {
        "status": "passed", "problems": [], "unreviewed": value})
    with pytest.raises(ValueError):
        parent.main(["--jar", "engine.jar", "--work-root", "external", "--json"])


def test_text_cli_retains_bounded_scope_and_failure_details(parent, monkeypatch, capsys):
    report = {"status": "failed", "problems": ["Controlled failure."], "cases_passed": 7,
              "protected_inputs_unchanged": True, "temporary_workspace_removed": True,
              "case_diagnostics": [{"id": "mixed_day_transfer", "status": "failed", "options_checked": 0}]}
    monkeypatch.setattr(parent, "inspect_transfer_itineraries", lambda *args: report)
    assert parent.main(["--jar", "engine.jar", "--work-root", "external"]) == 1
    output = capsys.readouterr().out
    assert "Eight fictional three-stop cases" in output
    assert "Same-stop B connection" in output
    assert "Controlled failure." in output
    assert "mixed_day_transfer: failed | itineraries: 0" in output
    assert "Routing ready: False" in output


@pytest.mark.parametrize("arguments", [[], ["--jar", "engine.jar"], ["--work-root", "external"]])
def test_cli_requires_explicit_engine_and_external_work_root(parent, arguments):
    with pytest.raises(SystemExit) as error:
        parent.main(arguments)
    assert error.value.code == 2
