"""Offline process, input and source bindings for shared-network retries."""
from __future__ import annotations

import hashlib
import importlib
import json
from pathlib import Path
import subprocess
import sys

import pytest


ROOT = Path(__file__).resolve().parents[1]
WORKER = "scripts/_routing_query_isolation_worker.py"
GRAPH = "scripts/routing_interstop_transfer_adapter.py"
CLOCK = "scripts/routing_interstop_chronology_adapter.py"
CASES = [f"{family}_{scenario}" for family in ("mixed", "same_day")
         for scenario in ("tight", "valid", "none", "native_skip")]
RETRIES = ["mixed_tight", "mixed_none", "same_day_tight", "same_day_none"]


def digest(data):
    return hashlib.sha256(data).hexdigest()


@pytest.fixture
def parent(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    monkeypatch.setattr(subprocess, "run", lambda *_a, **_kw: pytest.fail("Unexpected subprocess"))
    return importlib.import_module("run_routing_query_isolation_test")


def test_inventory_freezes_previous_49_sources_but_permits_windows_newlines(parent, monkeypatch, tmp_path):
    sources = parent._source_hashes()
    prior = parent.prior._source_hashes()
    assert len(sources) == len(parent.SOURCE_PATHS) == 52 and len(prior) == 49
    assert prior.items() <= sources.items()
    assert sources.keys() - prior.keys() == {
        WORKER, "scripts/run_routing_query_isolation_test.py", "scripts/routing_query_isolation_oracle.py"}
    for key in sources:
        (tmp_path / key).parent.mkdir(parents=True, exist_ok=True)
        raw = (ROOT / key).read_bytes().replace(b"\r\n", b"\n")
        assert digest(raw) == sources[key]
        (tmp_path / key).write_bytes(raw.replace(b"\n", b"\r\n"))
    monkeypatch.setattr(parent, "ROOT", tmp_path)
    assert parent._source_hashes() == sources
    (tmp_path / "scripts/routing_alternatives_native.py").write_bytes(b"# changed native search")
    with pytest.raises(OSError, match="Frozen alternatives"):
        parent._source_hashes()


def test_only_original_feeds_are_staged_and_the_sidecar_is_exact(parent, tmp_path):
    names = parent.write_fixtures(tmp_path)
    table = parent.read_sidecar(tmp_path)
    assert list(table) == CASES
    assert names == (*(f"{kind}-{case}.gtfs.zip" for case in CASES for kind in ("source", "projected")),
                     "alternatives-projections.json")
    assert set(names) == {p.name for p in tmp_path.iterdir()}
    for key in RETRIES:
        assert any(r["active"] and r["original_trip_id"] == "INTERSTOP_BC_60" for r in table[key]["instances"])
    with pytest.raises(FileExistsError):
        parent.write_fixtures(tmp_path)
    path = tmp_path / names[-1]
    path.write_bytes(path.read_bytes() + b" ")
    with pytest.raises(ValueError, match="sidecar"):
        parent.read_sidecar(tmp_path)


def child_report(parent, path):
    """Only the fields checked by the parent. The oracle checks routing semantics."""
    sources = parent._source_hashes()

    def walk():
        return {"walking_index": {"source_sha256": sources[GRAPH]}}

    def query(name):
        return dict(walk(), id=name,
                    boarding_assessment={"case_id": name, "chronology_source_sha256": sources[CLOCK]})

    return {
        "status": "passed", "problems": [], "query_isolation_verified": True,
        "projections": json.loads((path / parent.fixture.SIDECAR_NAME).read_bytes()),
        "queries": [query(key) for key in CASES],
        "retries": [{"id": key, "query": query(key), "controls": [walk() for _ in range(3)]} for key in RETRIES],
    }


@pytest.fixture
def evidence(parent, tmp_path):
    names = parent.write_fixtures(tmp_path)
    files = {name: digest((tmp_path / name).read_bytes()) for name in names}
    files["streets.osm.pbf"] = digest(parent.runner.smoke.STREET_FIXTURE.read_bytes())
    files["r5-v7.5.1-r5py-all.jar"] = "d50be106cadd7b636cfc0e209052767d7df570629f79fdf98ecd5cf5d2d89be7"
    return dict(child_report(parent, tmp_path), fixture_sha256=files, execution_source_sha256=parent._source_hashes())


@pytest.mark.parametrize("fault", ["missing", "added_retry", "swapped", "altered", "jar", "street", "extra_feed"])
def test_parent_rebuilds_ledgers_even_if_sidecar_digest_agrees(parent, evidence, fault):
    files, audits = evidence["fixture_sha256"], evidence["projections"]
    assert parent._input_hashes(audits) == files
    if fault == "missing":
        del audits["mixed_valid"]
    elif fault == "added_retry":
        audits["mixed_none_retry"] = parent.fixture.expected_ledger("mixed_none_retry")
    elif fault == "swapped":
        audits["mixed_tight"] = audits["same_day_tight"]
    elif fault == "altered":
        bus = next(r for r in audits["mixed_tight"]["instances"]
                   if r["active"] and r["original_trip_id"] == "INTERSTOP_BC_60")
        bus["active"] = False
    elif fault == "extra_feed":
        files["projected-mixed_tight_retry.gtfs.zip"] = "0" * 64
    else:
        del files[parent.runner.smoke.ENGINE_NAME if fault == "jar" else "streets.osm.pbf"]
    files[parent.fixture.SIDECAR_NAME] = digest(parent.fixture.sidecar_bytes(audits))
    assert parent._check_parent_bindings(evidence)
    assert evidence["projection_input_fingerprints_verified"] is False
    assert evidence["adapter_source_fingerprints_verified"] is True


@pytest.mark.parametrize("fault", [
    "order", "fewer", "retry_order", "duplicate_retry", "missing_retry", "wrong_case", "wrong_audit",
    "extra_control", "missing_control", "control_hash", "graph_hash", "clock_hash", "source_hash",
])
def test_all_searches_and_controls_bound_to_original_cases_and_local_sources(parent, evidence, fault):
    queries, retries = evidence["queries"], evidence["retries"]
    retry = retries[-1]
    if fault == "order":
        queries.reverse()
    elif fault == "fewer":
        queries.pop()
    elif fault == "retry_order":
        retries.reverse()
    elif fault == "duplicate_retry":
        retries.append(retry)
    elif fault == "missing_retry":
        retries.pop()
    elif fault == "wrong_case":
        retry["query"]["id"] = retry["id"] + "_retry"
    elif fault == "wrong_audit":
        retry["query"]["boarding_assessment"] = queries[0]["boarding_assessment"]
    elif fault == "extra_control":
        retry["controls"].append(retry["controls"][0])
    elif fault == "missing_control":
        retry["controls"].pop()
    elif fault == "control_hash":
        retry["controls"][-1]["walking_index"]["source_sha256"] = "f" * 64
    elif fault == "graph_hash":
        del retry["query"]["walking_index"]
    elif fault == "clock_hash":
        queries[-1]["boarding_assessment"]["chronology_source_sha256"] = None
    else:
        evidence["execution_source_sha256"][WORKER] = "a" * 64
    assert parent._check_parent_bindings(evidence)
    assert evidence["projection_input_fingerprints_verified"] is True
    assert evidence["adapter_source_fingerprints_verified"] is False


@pytest.mark.parametrize("fault", [None, "blocked", "reserved", "mutated", "incomplete", "child_failure"])
def test_parent_enforces_scope_and_removes_only_its_own_workspace(parent, tmp_path, monkeypatch, fault):
    jar = tmp_path / "engine.jar"
    jar.write_bytes(b"test-only placeholder")
    smoke = parent.runner.smoke
    monkeypatch.setattr(smoke, "ENGINE_BYTES", jar.stat().st_size)
    monkeypatch.setattr(smoke, "ENGINE_SHA256", digest(jar.read_bytes()))
    monkeypatch.setattr(parent.runtime, "inspect_runtime", lambda: {"blockers": ["Missing"] if fault == "blocked" else []})

    def execute(path):
        assert path.parent == tmp_path and path.name.startswith("homereach-query-isolation-")
        report = child_report(parent, path)
        if fault == "reserved":
            report.update(stage="other", production_correction=True, routing_ready=True, case_definitions=[])
        elif fault == "mutated":
            (path / "projected-same_day_tight.gtfs.zip").write_bytes(b"changed")
        elif fault == "incomplete":
            del report["retries"]
        elif fault == "child_failure":
            report.update(status="failed", problems=["Worker exited with code 7."])
        return report

    monkeypatch.setattr(parent, "run_worker", execute)
    report = parent.inspect_isolation(jar, tmp_path)
    assert list(tmp_path.iterdir()) == [jar] and jar.read_bytes() == b"test-only placeholder"
    assert report["temporary_workspace_removed"] and report["temporary_workspace_created"] == (fault != "blocked")
    assert report["stage"] == "synthetic_query_isolation" and report["synthetic_fixture_only"]
    assert report["production_correction"] is report["routing_ready"] is False
    assert report["melbourne_journeys_computed"] == report["real_project_datasets_read"] == 0
    assert [case["id"] for case in report["case_definitions"]] == CASES
    assert report["query_isolation_verified"] is (fault is None)
    assert report["status"] == {None: "passed", "blocked": "blocked"}.get(fault, "failed")
    assert bool(report["problems"]) is (fault is not None)
    if fault != "blocked":
        assert len(report["fixture_sha256"]) == 19 and report["protected_inputs_unchanged"]


@pytest.mark.parametrize("fault", [None, "invalid", "nonzero", "timeout", "oversize"])
def test_isolated_worker_uses_the_query_oracle_and_bounded_report(parent, tmp_path, monkeypatch, fault):
    raw = {"status": "completed", "retries": [{"id": "mixed_none"}]}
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
        return ["Invalid control"] if fault == "invalid" else []

    oracle = importlib.import_module("routing_query_isolation_oracle")
    monkeypatch.setattr(oracle, "validate_isolation", validate)
    monkeypatch.setattr(subprocess, "run", simulate)
    result = parent.run_worker(tmp_path)
    assert result["status"] == ("passed" if fault is None else "failed")
    assert seen == ([] if fault in ("timeout", "oversize") else [raw])


@pytest.mark.parametrize("status,code", [("passed", 0), ("failed", 1), ("blocked", 2)])
def test_cli_retains_observations_and_reports_retries(parent, monkeypatch, capsys, status, code):
    report = {"status": status, "problems": [], "protected_inputs_unchanged": True, "temporary_workspace_removed": True,
              "retries": [{"id": "mixed_tight"}], "retries_checked": 4, "controls_checked": 12,
              "decisions": [{"id": "mixed_tight", "outcome": "recovered", "retried": True,
                             "selected_trip_id": "INTERSTOP_BC_120", "options": 38}]}
    monkeypatch.setattr(parent, "inspect_isolation", lambda *_: report)
    args = ["--jar", "engine.jar", "--work-root", "external"]
    assert parent.main([*args, "--json"]) == code
    assert json.loads(capsys.readouterr().out) == report
    assert parent.main(args) == code
    summary = capsys.readouterr().out
    assert "mixed_tight recovered INTERSTOP_BC_120 38 retried: True" in summary
    assert "Retries checked: 4 Passenger controls: 12" in summary
    assert "Real Melbourne journeys computed: 0 | Routing ready: False" in summary
