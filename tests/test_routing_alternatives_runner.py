"""Provenance and process boundaries for the offline alternatives runner."""
from __future__ import annotations

from copy import deepcopy
import hashlib
import importlib
import json
from pathlib import Path
import subprocess
import sys

import pytest


ROOT = Path(__file__).resolve().parents[1]
WORKER = "scripts/_routing_alternatives_worker.py"
GRAPH = "scripts/routing_interstop_transfer_adapter.py"
CLOCK = "scripts/routing_interstop_chronology_adapter.py"
FROZEN = "eb654d37dedd4676e7d6b1a52651e06b1e464a62cf2637e7d271acd7b1855d30"
CASES = [f"{family}_{scenario}" for family in ("mixed", "same_day")
         for scenario in ("tight", "tight_retry", "valid", "none", "none_retry", "native_skip")]


def digest(data):
    return hashlib.sha256(data).hexdigest()


@pytest.fixture
def parent(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    monkeypatch.setattr(subprocess, "run", lambda *_a, **_kw: pytest.fail("Unexpected subprocess"))
    return importlib.import_module("run_routing_alternatives_test")


def test_source_inventory_includes_the_unchanged_boundary_and_all_five_experiment_modules(parent):
    sources = parent._source_hashes()
    prior = importlib.import_module("run_routing_boarding_boundary_test")._source_hashes()
    assert len(prior) == 44 and digest(json.dumps(prior, sort_keys=True, separators=(",", ":")).encode()) == FROZEN
    assert len(sources) == len(parent.SOURCE_PATHS) == 49
    assert prior.items() <= sources.items()
    assert sources.keys() - prior.keys() == {
        WORKER, "scripts/run_routing_alternatives_test.py", "scripts/routing_alternatives_fixture.py",
        "scripts/routing_alternatives_native.py", "scripts/routing_alternatives_oracle.py",
    }
    assert sources == {key: digest((ROOT / key).read_bytes().replace(b"\r\n", b"\n")) for key in sources}


def test_windows_newlines_are_portable_but_an_edit_to_the_reused_worker_is_refused(parent, tmp_path, monkeypatch):
    expected = parent._source_hashes()
    for key in expected:
        target = tmp_path / key
        target.parent.mkdir(exist_ok=True, parents=True)
        target.write_bytes((ROOT / key).read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    monkeypatch.setattr(parent, "ROOT", tmp_path)
    assert parent._source_hashes() == expected
    (tmp_path / "scripts/_routing_boarding_boundary_worker.py").write_bytes(b"# changed observation")
    with pytest.raises((OSError, ValueError)):
        parent._source_hashes()


def worker_report(parent, path):
    """Only include the observations that cross the parent binding boundary."""
    hashes = parent._source_hashes()
    return {
        "status": "passed", "problems": [],
        "projections": json.loads((path / parent.fixture.SIDECAR_NAME).read_bytes()),
        "queries": [{"id": name, "walking_index": {"source_sha256": hashes[GRAPH]},
                     "boarding_assessment": {"case_id": name, "chronology_source_sha256": hashes[CLOCK]}}
                    for name in CASES],
    }


@pytest.fixture
def evidence(parent, tmp_path):
    parent.fixture.write_fixtures(tmp_path)
    files = {p.name: digest(p.read_bytes()) for p in tmp_path.iterdir()}
    files["streets.osm.pbf"] = digest(parent.runner.smoke.STREET_FIXTURE.read_bytes())
    files["r5-v7.5.1-r5py-all.jar"] = "d50be106cadd7b636cfc0e209052767d7df570629f79fdf98ecd5cf5d2d89be7"
    assert len(files) == 27
    return dict(worker_report(parent, tmp_path), fixture_sha256=files, execution_source_sha256=parent._source_hashes())


def test_bindings_reconstruct_the_full_inventory_without_resetting_existing_failures(parent, evidence):
    evidence.update(status="failed", problems=["Rejected schedule"])
    before = deepcopy(evidence)
    assert parent._input_hashes(evidence["projections"]) == evidence["fixture_sha256"]
    assert parent._check_parent_bindings(evidence) == []
    assert evidence == dict(before, adapter_source_fingerprints_verified=True,
                            projection_input_fingerprints_verified=True)


@pytest.mark.parametrize("fault", [
    "missing_retry", "extra_retry", "swapped", "foreign_case", "replaced_source", "changed_survivor",
    "unbound_projection", "extra_archive", "no_sidecar", "no_jar", "no_streets",
])
def test_retry_inputs_are_bound_to_their_own_complete_staged_timetable(parent, evidence, fault):
    ledgers, files = evidence["projections"], evidence["fixture_sha256"]
    retry = ledgers["same_day_tight_retry"]
    sidecar = parent.fixture.SIDECAR_NAME
    evidence.update(projection_input_fingerprints_verified=True, adapter_source_fingerprints_verified=False)
    if fault == "missing_retry":
        del ledgers["mixed_none_retry"]
    elif fault == "extra_retry":
        ledgers["same_day_valid_retry"] = retry
    elif fault == "swapped":
        ledgers["mixed_tight_retry"] = retry
    elif fault == "foreign_case":
        retry["case_id"] = "same_day_tight"
    elif fault == "replaced_source":
        files["source-same_day_tight_retry.gtfs.zip"] = retry["source_sha256"] = "f" * 64
        files[sidecar] = digest(parent.fixture.sidecar_bytes(ledgers))
    elif fault == "changed_survivor":
        ride = next(r for r in retry["instances"] if r["active"] and r["original_trip_id"] == "INTERSTOP_BC_120")
        ride["projected_departures"][0] += 1
        # A matching checksum for the forged sidecar cannot replace regeneration.
        files[sidecar] = digest(parent.fixture.sidecar_bytes(ledgers))
    elif fault == "unbound_projection":
        files["projected-same_day_tight_retry.gtfs.zip"] = files["projected-same_day_tight.gtfs.zip"]
    elif fault == "extra_archive":
        files["projected-mixed_valid_retry.gtfs.zip"] = "a" * 64
    else:
        del files[{"no_sidecar": sidecar, "no_jar": parent.runner.smoke.ENGINE_NAME,
                   "no_streets": "streets.osm.pbf"}[fault]]
    if fault in {"missing_retry", "extra_retry", "swapped", "foreign_case", "replaced_source"}:
        with pytest.raises(ValueError):
            parent._input_hashes(ledgers)
    assert parent._check_parent_bindings(evidence)
    assert evidence["projection_input_fingerprints_verified"] is False
    assert evidence["adapter_source_fingerprints_verified"] is True


@pytest.mark.parametrize("fault", [
    "reorder", "duplicate", "truncated", "wrong_audit", "absent_audit", "graph", "clock", "worker", "coordinated",
])
def test_every_retry_is_bound_to_the_parent_case_and_local_adapters(parent, evidence, fault):
    queries = evidence["queries"]
    first, retry = queries[:2]
    evidence.update(projection_input_fingerprints_verified=False, adapter_source_fingerprints_verified=True)
    if fault == "reorder":
        queries[0], queries[1] = retry, first
    elif fault == "duplicate":
        queries[1] = first
    elif fault == "truncated":
        queries.pop()
    elif fault == "wrong_audit":
        retry["boarding_assessment"] = first["boarding_assessment"]
    elif fault == "absent_audit":
        del queries[-1]["boarding_assessment"]
    elif fault == "graph":
        retry["walking_index"]["source_sha256"] = "0" * 64
    elif fault == "clock":
        retry["boarding_assessment"]["chronology_source_sha256"] = None
    elif fault == "worker":
        del evidence["execution_source_sha256"][WORKER]
    else:
        evidence["execution_source_sha256"][CLOCK] = "a" * 64
        for query in queries:
            query["boarding_assessment"]["chronology_source_sha256"] = "a" * 64
    assert parent._check_parent_bindings(evidence)
    assert evidence["projection_input_fingerprints_verified"] is True
    assert evidence["adapter_source_fingerprints_verified"] is False


@pytest.fixture
def sandbox(parent, monkeypatch, tmp_path):
    smoke = parent.runner.smoke
    jar = tmp_path / "engine.jar"
    jar.write_bytes(b"Test-only engine placeholder")
    work_root = tmp_path / "outside"
    work_root.mkdir()
    marker = work_root / "caller-owned.txt"
    marker.write_bytes(b"do not touch")
    monkeypatch.setattr(smoke, "ENGINE_BYTES", jar.stat().st_size)
    monkeypatch.setattr(smoke, "ENGINE_SHA256", digest(jar.read_bytes()))
    monkeypatch.setattr(parent.runtime, "inspect_runtime", lambda: {"blockers": []})
    yield jar, work_root
    assert list(work_root.iterdir()) == [marker] and marker.read_bytes() == b"do not touch"


@pytest.mark.parametrize("fault", ["prerequisite", "wrong_jar", "inside_checkout"])
def test_preflight_blocks_before_writing_or_running(parent, sandbox, monkeypatch, fault):
    jar, root = sandbox
    if fault == "prerequisite":
        monkeypatch.setattr(parent.runtime, "inspect_runtime", lambda: {"blockers": ["No runtime"]})
    elif fault == "wrong_jar":
        jar.write_bytes(b"x" * jar.stat().st_size)
    else:
        root = ROOT / "scripts"
    report = parent.inspect_alternatives(jar, root)
    assert report["status"] == "blocked" and report["problems"]
    assert report["temporary_workspace_created"] is False and "queries" not in report


@pytest.mark.parametrize("fault", [
    None, "retry_tamper", "wrong_projection", "missing_audit", "reserved", "incomplete", "child_failure",
])
def test_parent_finalizes_only_verified_observations_and_cleans_up(parent, sandbox, monkeypatch, fault):
    jar, root = sandbox

    def child(path):
        assert path.parent == root and path.name.startswith("homereach-alternatives-")
        report = worker_report(parent, path)
        report["alternatives_verified"] = True
        if fault == "retry_tamper":
            (path / "projected-mixed_tight_retry.gtfs.zip").write_bytes(b"changed")
        elif fault == "wrong_projection":
            report["projections"]["mixed_tight_retry"] = report["projections"]["mixed_tight"]
        elif fault == "missing_audit":
            del report["queries"][1]["boarding_assessment"]
        elif fault == "reserved":
            report.update(stage="other", production_correction=True, routing_ready=True, case_definitions=[])
        elif fault == "incomplete":
            return {"status": "passed", "problems": []}
        elif fault == "child_failure":
            report.update(status="failed", problems=["Worker exited with code 7."])
        return report

    monkeypatch.setattr(parent, "run_worker", child)
    report = parent.inspect_alternatives(jar, root)
    assert report["temporary_workspace_created"] and report["temporary_workspace_removed"]
    assert report["protected_inputs_unchanged"] and len(report["fixture_sha256"]) == 27
    assert report["stage"] == "synthetic_alternatives" and report["synthetic_fixture_only"]
    assert report["production_correction"] is report["routing_ready"] is False
    assert report["melbourne_journeys_computed"] == report["real_project_datasets_read"] == 0
    assert [case["id"] for case in report["case_definitions"]] == CASES
    assert report["status"] == ("passed" if fault is None else "failed")
    assert report["alternatives_verified"] is (fault is None)
    assert bool(report["problems"]) is (fault is not None)
    if fault == "child_failure":
        assert report["problems"] == ["Worker exited with code 7."]


@pytest.mark.parametrize("fault", [None, "invalid_retry", "exit_code", "oversize", "nonfinite", "timeout"])
def test_isolated_worker_and_validator_contract(parent, monkeypatch, tmp_path, fault):
    raw = {"status": "completed", "retry_triggers": [{"first_id": "mixed_none", "retry_id": "mixed_none_retry"}]}
    seen = []

    def simulate(command, **kwargs):
        assert command == [sys.executable, "-I", "-B", str(ROOT / WORKER)]
        assert kwargs["cwd"] == tmp_path and kwargs["timeout"] == 480
        assert kwargs["env"] == parent.runner.smoke.child_environment(tmp_path)
        assert not kwargs["shell"]
        kwargs["stdout"].write(b"worker log")
        if fault == "timeout":
            raise subprocess.TimeoutExpired(command, 480)
        target = tmp_path / "worker-result.json"
        if fault == "oversize":
            with target.open("xb") as handle:
                handle.truncate(16_000_001)
        else:
            text = '{"retry":1e999}' if fault == "nonfinite" else json.dumps(raw)
            target.write_text(text, encoding="utf-8")
        return subprocess.CompletedProcess(command, 7 if fault == "exit_code" else 0)

    def validate(report):
        seen.append(deepcopy(report))
        return ["Invalid retry"] if fault == "invalid_retry" else []

    oracle = importlib.import_module("routing_alternatives_oracle")
    monkeypatch.setattr(oracle, "validate_alternatives", validate)
    monkeypatch.setattr(subprocess, "run", simulate)
    result = parent.run_worker(tmp_path)
    assert result["status"] == ("passed" if fault is None else "failed")
    assert seen == ([raw] if fault in (None, "invalid_retry", "exit_code") else [])
    if fault:
        assert result["problems"] and "worker log" in result["worker_log_tail"]


@pytest.mark.parametrize("status,code", [("passed", 0), ("failed", 1), ("blocked", 2)])
def test_json_cli_retains_decisions_and_retry_observations(parent, monkeypatch, capsys, status, code):
    report = {"status": status, "decisions": [{"id": "mixed_tight", "selected_trip_id": "INTERSTOP_BC_120"}],
              "queries": [{"id": "mixed_tight_retry", "rows": [{"declared": True}]}],
              "problems": [] if code == 0 else ["No result"]}

    def inspect(jar, work_root):
        assert (jar, work_root) == (Path("engine.jar"), Path("external"))
        return report

    monkeypatch.setattr(parent, "inspect_alternatives", inspect)
    assert parent.main(["--jar", "engine.jar", "--work-root", "external", "--json"]) == code
    assert json.loads(capsys.readouterr().out) == report


def test_text_summary_separates_first_refusal_from_final_selection(parent, monkeypatch, capsys):
    report = {
        "status": "passed", "problems": [], "protected_inputs_unchanged": True, "temporary_workspace_removed": True,
        "case_diagnostics": [{"id": "mixed_tight", "status": "passed", "native_path_count": 1,
                              "outcome": "rejected", "accepted_options": 0}],
        "decisions": [{"id": "mixed_tight", "outcome": "recovered", "selected_trip_id": "INTERSTOP_BC_120",
                       "options": 1}],
    }
    monkeypatch.setattr(parent, "inspect_alternatives", lambda *_: report)
    assert parent.main(["--jar", "engine.jar", "--work-root", "external"]) == 0
    summary = capsys.readouterr().out
    assert "physical outcome: rejected accepted: 0" in summary
    assert "mixed_tight recovered INTERSTOP_BC_120 1" in summary
    assert "Real Melbourne journeys computed: 0 | Routing ready: False" in summary
