"""Replay parent input and adapter checks without invoking Java or any real router."""
from __future__ import annotations

import hashlib
import importlib
import json
from pathlib import Path
import subprocess
import sys

import pytest


ROOT = Path(__file__).resolve().parents[1]
WORKER = "scripts/_routing_mixed_feasibility_worker.py"
SELECTOR = "scripts/routing_mixed_feasibility_selection.py"
CASES = [f"{family}_{kind}" for family in ("mixed", "same_day") for kind in ("recover", "exhausted", "valid")]
RETRIES = ["mixed_recover", "mixed_exhausted", "same_day_recover", "same_day_exhausted"]


def digest(data):
    return hashlib.sha256(data).hexdigest()


@pytest.fixture
def parent(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    monkeypatch.setattr(subprocess, "run", lambda *_a, **_kw: pytest.fail("Unexpected subprocess"))
    return importlib.import_module("run_routing_mixed_feasibility_test")


def test_freeze_query_isolation_and_hash_all_five_new_files(parent, monkeypatch, tmp_path):
    sources = parent._source_hashes()
    previous = parent.prior._source_hashes()
    assert len(sources) == len(parent.SOURCE_PATHS) == 57 and len(previous) == 52
    assert previous.items() <= sources.items()
    assert sources.keys() - previous.keys() == {
        WORKER, SELECTOR, "scripts/routing_mixed_feasibility_fixture.py",
        "scripts/run_routing_mixed_feasibility_test.py", "scripts/routing_mixed_feasibility_oracle.py"}
    for key, expected in sources.items():
        raw = (ROOT / key).read_bytes().replace(b"\r\n", b"\n")
        assert digest(raw) == expected
        (tmp_path / key).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / key).write_bytes(raw.replace(b"\n", b"\r\n"))
    monkeypatch.setattr(parent, "ROOT", tmp_path)
    assert parent._source_hashes() == sources
    (tmp_path / "scripts/_routing_query_isolation_worker.py").write_bytes(b"# changed private retry")
    with pytest.raises(OSError, match="Frozen query isolation"):
        parent._source_hashes()


def child_report(parent, path):
    """A simulated worker after successful validation, limited to parent-bound evidence."""
    sources = parent._source_hashes()

    def query(name):
        return {"id": name, "walking_index": {"source_sha256": sources["scripts/routing_interstop_transfer_adapter.py"]},
                "boarding_assessment": {"case_id": name, "chronology_source_sha256":
                                        sources["scripts/routing_interstop_chronology_adapter.py"]}}

    return {
        "status": "passed", "problems": [], "mixed_feasibility_verified": True,
        "projections": json.loads((path / parent.fixture.SIDECAR_NAME).read_bytes()),
        "queries": [query(key) for key in CASES],
        "retries": [{"id": key, "query": query(key)} for key in RETRIES],
    }


@pytest.fixture
def evidence(parent, tmp_path):
    names = parent.fixture.write_fixtures(tmp_path)
    files = {name: digest((tmp_path / name).read_bytes()) for name in names}
    files["streets.osm.pbf"] = digest(parent.runner.smoke.STREET_FIXTURE.read_bytes())
    files["r5-v7.5.1-r5py-all.jar"] = "d50be106cadd7b636cfc0e209052767d7df570629f79fdf98ecd5cf5d2d89be7"
    return dict(child_report(parent, tmp_path), fixture_sha256=files, execution_source_sha256=parent._source_hashes())


def test_original_timetables_supply_all_retries(parent, evidence):
    files = evidence["fixture_sha256"]
    assert set(files) == {
        *(f"{prefix}-{case}.gtfs.zip" for case in CASES for prefix in ("source", "projected")),
        "streets.osm.pbf", "r5-v7.5.1-r5py-all.jar", "mixed-feasibility-projections.json"}
    assert parent._input_hashes(evidence["projections"]) == files
    assert parent._check_parent_bindings(evidence) == []
    assert evidence["adapter_source_fingerprints_verified"] is True
    assert evidence["projection_input_fingerprints_verified"] is True


@pytest.mark.parametrize("fault", [
    "missing_ledger", "retry_ledger", "swapped", "commitment", "inactive", "first_ride", "added_file",
    "source", "projected", "street", "jar", "missing_sidecar",
])
def test_reattest_original_timetables_even_if_worker_forges_matching_hashes(parent, evidence, monkeypatch, fault):
    files, audits = evidence["fixture_sha256"], evidence["projections"]
    if fault == "missing_ledger":
        del audits["same_day_exhausted"]
    elif fault == "retry_ledger":
        audits["mixed_recover_retry"] = audits["mixed_recover"]
    elif fault == "swapped":
        audits["mixed_recover"] = audits["same_day_recover"]
    elif fault == "commitment":
        replacement = parent.fixture.SOURCE_ZIP_SHA256.copy()
        replacement["mixed_recover"] = "0" * 64
        monkeypatch.setattr(parent.fixture, "SOURCE_ZIP_SHA256", replacement)
    elif fault == "inactive":
        rows = audits["mixed_valid"]["instances"]
        rows.remove(next(r for r in rows if not r["active"]))
    elif fault == "first_ride":
        rows = audits["mixed_recover"]["instances"]
        early = next(r for r in rows if r["active"] and r["original_trip_id"] == "INTERSTOP_AB_EARLY")
        early["projected_arrivals"][1] += 1
    elif fault == "added_file":
        files["projected-mixed_recover_retry.gtfs.zip"] = "0" * 64
    elif fault in ("source", "projected"):
        files[f"{fault}-mixed_recover.gtfs.zip"] = "0" * 64
        audits["mixed_recover"][fault + "_sha256"] = "0" * 64
    elif fault in ("street", "jar"):
        del files["streets.osm.pbf" if fault == "street" else parent.runner.smoke.ENGINE_NAME]
    files[parent.fixture.SIDECAR_NAME] = digest(parent.fixture.sidecar_bytes(audits))
    if fault == "missing_sidecar":
        del files[parent.fixture.SIDECAR_NAME]
    assert parent._check_parent_bindings(evidence)
    assert evidence["projection_input_fingerprints_verified"] is False
    assert evidence["adapter_source_fingerprints_verified"] is True


@pytest.mark.parametrize("fault", [
    "order", "fewer", "retry_order", "duplicate_retry", "missing_retry", "valid_retry", "wrong_case",
    "wrong_audit", "graph", "retry_graph", "clock", "retry_clock", "worker", "selector", "unexpected_module",
])
def test_bind_original_and_retry_observations_to_expected_cases_and_adapters(parent, evidence, fault):
    queries, retries = evidence["queries"], evidence["retries"]
    last = retries[-1]
    if fault == "order":
        queries.reverse()
    elif fault == "fewer":
        queries.pop()
    elif fault == "retry_order":
        retries.reverse()
    elif fault == "duplicate_retry":
        retries[1] = retries[0]
    elif fault == "missing_retry":
        retries.pop()
    elif fault == "valid_retry":
        retries.append({"id": "same_day_valid", "query": queries[-1]})
    elif fault == "wrong_case":
        last["query"]["id"] = "same_day_recover"
    elif fault == "wrong_audit":
        last["query"]["boarding_assessment"] = queries[0]["boarding_assessment"]
    elif fault in ("graph", "retry_graph", "clock", "retry_clock"):
        query = last["query"] if fault.startswith("retry_") else queries[-1]
        if fault.endswith("graph"):
            del query["walking_index"]
        else:
            query["boarding_assessment"]["chronology_source_sha256"] = None
    else:
        key = {"worker": WORKER, "selector": SELECTOR, "unexpected_module": "scripts/other.py"}[fault]
        evidence["execution_source_sha256"][key] = "a" * 64
    assert parent._check_parent_bindings(evidence)
    assert evidence["projection_input_fingerprints_verified"] is True
    assert evidence["adapter_source_fingerprints_verified"] is False


@pytest.mark.parametrize("fault", [None, "blocked", "reserved", "mutated", "incomplete", "child_failure"])
def test_parent_retains_scope_and_cleans_up(parent, tmp_path, monkeypatch, fault):
    jar = tmp_path / "engine.jar"
    jar.write_bytes(b"test-only placeholder")
    smoke = parent.runner.smoke
    monkeypatch.setattr(smoke, "ENGINE_BYTES", jar.stat().st_size)
    monkeypatch.setattr(smoke, "ENGINE_SHA256", digest(jar.read_bytes()))
    monkeypatch.setattr(parent.runtime, "inspect_runtime", lambda: {"blockers": ["Missing"] if fault == "blocked" else []})

    def execute(path):
        assert path.parent == tmp_path and path.name.startswith("homereach-mixed-feasibility-")
        report = child_report(parent, path)
        if fault == "reserved":
            report.update(stage="other", production_correction=True, routing_ready=True, case_definitions=[])
        elif fault == "mutated":
            (path / "projected-same_day_recover.gtfs.zip").write_bytes(b"changed")
        elif fault == "incomplete":
            del report["retries"]
        elif fault == "child_failure":
            report.update(status="failed", problems=["Worker exited with code 7."])
        return report

    monkeypatch.setattr(parent, "run_worker", execute)
    report = parent.inspect_mixed_feasibility(jar, tmp_path)
    assert list(tmp_path.iterdir()) == [jar] and jar.read_bytes() == b"test-only placeholder"
    assert report["temporary_workspace_removed"] and report["temporary_workspace_created"] == (fault != "blocked")
    assert report["stage"] == "synthetic_mixed_feasibility" and report["synthetic_fixture_only"]
    assert report["production_correction"] is report["routing_ready"] is False
    assert report["melbourne_journeys_computed"] == report["real_project_datasets_read"] == 0
    assert [case["id"] for case in report["case_definitions"]] == CASES
    assert report["mixed_feasibility_verified"] is (fault is None)
    assert report["status"] == {None: "passed", "blocked": "blocked"}.get(fault, "failed")
    assert bool(report["problems"]) is (fault is not None)
    if fault != "blocked":
        assert len(report["fixture_sha256"]) == 15 and report["protected_inputs_unchanged"]


@pytest.mark.parametrize("fault", [None, "invalid", "nonzero", "timeout", "oversize"])
def test_worker_runs_in_isolation_and_only_accepts_validated_results(parent, tmp_path, monkeypatch, fault):
    raw = {"status": "completed", "retries": [{"id": "mixed_exhausted"}]}
    seen = []

    def simulate(command, **kwargs):
        assert command == [sys.executable, "-I", "-B", str(ROOT / WORKER)]
        assert kwargs["cwd"] == tmp_path and kwargs["timeout"] == 480
        assert kwargs["env"] == parent.runner.smoke.child_environment(tmp_path) and not kwargs["shell"]
        if fault == "timeout":
            raise subprocess.TimeoutExpired(command, 480)
        with (tmp_path / "worker-result.json").open("xb") as output:
            if fault == "oversize":
                output.truncate(16_000_001)
            else:
                output.write(json.dumps(raw).encode())
        return subprocess.CompletedProcess(command, 1 if fault == "nonzero" else 0)

    def validate(report):
        seen.append(dict(report))
        return ["Invalid departure choice"] if fault == "invalid" else []

    oracle = importlib.import_module("routing_mixed_feasibility_oracle")
    monkeypatch.setattr(oracle, "validate_mixed_feasibility", validate)
    monkeypatch.setattr(subprocess, "run", simulate)
    result = parent.run_worker(tmp_path)
    assert result["status"] == ("passed" if fault is None else "failed")
    assert seen == ([] if fault in ("timeout", "oversize") else [raw])


@pytest.mark.parametrize("status,code", [("passed", 0), ("failed", 1), ("blocked", 2)])
def test_cli_reports_distinct_journey_outcomes(parent, monkeypatch, capsys, status, code):
    report = {"status": status, "problems": [], "protected_inputs_unchanged": True, "temporary_workspace_removed": True,
              "cases_passed": 6, "retries_checked": 4, "retained_options": 13, "recovered_options": 5,
              "no_feasible_options": 3, "no_native_samples": 1, "final_options": 18, "retries": [{"id": "mixed_recover"}]}
    monkeypatch.setattr(parent, "inspect_mixed_feasibility", lambda *_: report)
    args = ["--jar", "engine.jar", "--work-root", "external"]
    assert parent.main([*args, "--json"]) == code
    assert json.loads(capsys.readouterr().out) == report
    assert parent.main(args) == code
    summary = capsys.readouterr().out.splitlines()
    for expected in ("Cases passed: 6", "Retries checked: 4", "Retained options: 13", "Recovered options: 5",
                     "No feasible options: 3", "No native samples: 1", "Final options: 18"):
        assert expected in summary
    assert "Real Melbourne journeys computed: 0 | Routing ready: False" in summary
