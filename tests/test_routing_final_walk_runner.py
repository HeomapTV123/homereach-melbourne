"""Exercise final-walk provenance, isolation and CLI behavior without JVM startup."""
import hashlib
import importlib
import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest


ROOT = Path(__file__).resolve().parents[1]
CASES = ("both", "local_only", "express_only")
GRAPH = "scripts/routing_interstop_transfer_adapter.py"


@pytest.fixture
def parent(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    monkeypatch.setattr(subprocess, "run", lambda *_a, **_kw: pytest.fail("Unexpected subprocess"))
    return importlib.import_module("run_routing_final_walk_test")


def test_exact_source_inventory_and_frozen_parent(parent, monkeypatch):
    sources = parent._source_hashes()
    previous = parent.prior._source_hashes()
    assert len(previous) == 65 and previous.items() <= sources.items()
    assert len(sources) == len(parent.SOURCE_PATHS) == 69
    assert sources.keys() - previous.keys() == {
        "scripts/routing_final_walk_fixture.py", "scripts/routing_final_walk_oracle.py",
        "scripts/_routing_final_walk_worker.py", "scripts/run_routing_final_walk_test.py",
    }
    changed = dict(sources, **{GRAPH: "0" * 64})
    monkeypatch.setattr(parent.runner, "execution_source_hashes", lambda *_: changed)
    with pytest.raises(OSError, match="Frozen"):
        parent._source_hashes()


@pytest.fixture
def evidence(parent, monkeypatch):
    sources = {GRAPH: "a" * 64, "scripts/routing_final_walk_oracle.py": "b" * 64}
    monkeypatch.setattr(parent, "_source_hashes", lambda: sources.copy())
    return {
        "fixture_sha256": parent._input_hashes(),
        "execution_source_sha256": sources.copy(),
        "networks": [{"id": key, "walking_index": {"source_sha256": sources[GRAPH]}} for key in CASES],
    }


def test_bind_all_inputs_and_networks(parent, evidence):
    smoke = parent.runner.smoke
    assert evidence["fixture_sha256"] == {
        smoke.ENGINE_NAME: smoke.ENGINE_SHA256, "streets.osm.pbf": smoke.STREET_SHA256,
        **{key + ".gtfs.zip": parent.fixture.SOURCE_ZIP_SHA256[key] for key in CASES},
    }
    assert not parent._check_parent_bindings(evidence)
    assert evidence["input_fingerprints_verified"] and evidence["source_fingerprints_verified"]


@pytest.mark.parametrize("name", [
    "both.gtfs.zip", "local_only.gtfs.zip", "express_only.gtfs.zip",
    "streets.osm.pbf", "r5-v7.5.1-r5py-all.jar", "unexpected.gtfs.zip",
])
def test_each_input_must_match_the_reviewed_bytes(parent, evidence, name):
    evidence["fixture_sha256"][name] = "0" * 64
    evidence["input_fingerprints_verified"] = True
    assert parent._check_parent_bindings(evidence)
    assert not evidence["input_fingerprints_verified"] and evidence["source_fingerprints_verified"]


@pytest.mark.parametrize("index", range(3))
@pytest.mark.parametrize("fault", ["wrong_id", "wrong_adapter", "missing", "duplicate"])
def test_each_control_must_be_present_in_order_with_its_walking_adapter(parent, evidence, index, fault):
    networks = evidence["networks"]
    if fault == "wrong_id":
        networks[index]["id"] = CASES[(index + 1) % 3]
    elif fault == "wrong_adapter":
        networks[index]["walking_index"]["source_sha256"] = "c" * 64
    elif fault == "missing":
        networks.pop(index)
    else:
        networks.append(networks[index])
    evidence["source_fingerprints_verified"] = True
    assert parent._check_parent_bindings(evidence)
    assert evidence["input_fingerprints_verified"] and not evidence["source_fingerprints_verified"]


def test_forged_graph_hash_cannot_be_attested_by_a_matching_worker_claim(parent, evidence):
    evidence["execution_source_sha256"][GRAPH] = "c" * 64
    for network in evidence["networks"]:
        network["walking_index"]["source_sha256"] = "c" * 64
    assert parent._check_parent_bindings(evidence)
    assert not evidence["source_fingerprints_verified"]


@pytest.mark.parametrize("fault", [None, "blocked", "changed", "reserved", "missing", "failed"])
def test_parent_enforces_scope_provenance_and_cleanup(parent, evidence, tmp_path, monkeypatch, fault):
    jar = tmp_path / "placeholder.jar"
    jar.write_bytes(b"dummy")
    smoke = parent.runner.smoke
    monkeypatch.setattr(smoke, "ENGINE_BYTES", jar.stat().st_size)
    monkeypatch.setattr(smoke, "ENGINE_SHA256", hashlib.sha256(jar.read_bytes()).hexdigest())
    blockers = ["Missing runtime"] if fault == "blocked" else []
    monkeypatch.setattr(parent.runtime, "inspect_runtime", lambda: {"blockers": blockers})

    def execute(work):
        assert fault != "blocked" and work.parent == tmp_path
        assert work.name.startswith("homereach-final-walk-")
        parent.fixture.verify_inputs(work)
        child = dict(status="passed", problems=[], final_walk_verified=True, networks=evidence["networks"])
        if fault == "changed":
            (work / "express_only.gtfs.zip").write_bytes(b"tampered")
        elif fault == "reserved":
            child.update(production_correction=True, source_fingerprints_verified=True, routing_ready=True)
        elif fault == "missing":
            del child["networks"]
        elif fault == "failed":
            child.update(status="failed", problems=["Invalid choice"])
        return child

    monkeypatch.setattr(parent, "run_worker", execute)
    report = parent.inspect_final_walk(jar, tmp_path)
    assert report["stage"] == "synthetic_final_walk" and report["synthetic_fixture_only"]
    assert report["fixed_fixture_walking_correction"] and not report["date_service_projection_used"]
    assert report["real_project_datasets_read"] == report["melbourne_journeys_computed"] == 0
    assert report["production_correction"] is report["routing_ready"] is False
    assert report["status"] == {None: "passed", "blocked": "blocked"}.get(fault, "failed")
    assert report["final_walk_verified"] is (fault is None)
    assert bool(report["problems"]) is (fault is not None)
    assert report["temporary_workspace_created"] is (fault != "blocked")
    assert report["temporary_workspace_removed"] and list(tmp_path.iterdir()) == [jar]
    if fault != "blocked":
        assert report["protected_inputs_unchanged"] and report["input_fingerprints_verified"]
        assert report["source_fingerprints_verified"] is (fault != "missing")


@pytest.mark.parametrize("fault", [None, "timeout", "oversize", "nonzero", "invalid"])
def test_worker_isolation_and_independent_validation(parent, monkeypatch, tmp_path, fault):
    observed = []

    def simulate(command, **kwargs):
        assert command == [sys.executable, "-I", "-B", str(ROOT / "scripts/_routing_final_walk_worker.py")]
        assert kwargs["cwd"] == tmp_path and kwargs["timeout"] == 480 and not kwargs["shell"]
        assert kwargs["env"] == parent.runner.smoke.child_environment(tmp_path)
        if fault == "timeout":
            raise subprocess.TimeoutExpired(command, kwargs["timeout"])
        with (tmp_path / "worker-result.json").open("xb") as handle:
            if fault == "oversize":
                handle.truncate(12_000_001)
            else:
                handle.write(b'{"status":"completed"}')
        return subprocess.CompletedProcess(command, int(fault == "nonzero"))

    def validate(report):
        observed.append(report["status"])
        return ["Wrong destination"] if fault == "invalid" else []

    monkeypatch.setitem(sys.modules, "routing_final_walk_oracle", SimpleNamespace(validate_final_walk=validate))
    monkeypatch.setattr(subprocess, "run", simulate)
    result = parent.run_worker(tmp_path)
    assert result["status"] == ("passed" if fault is None else "failed")
    assert observed == ([] if fault in ("timeout", "oversize") else ["completed"])


@pytest.mark.parametrize("status,code", [("passed", 0), ("failed", 1), ("blocked", 2)])
def test_cli_retains_report_and_exit_code(parent, monkeypatch, capsys, status, code):
    report = {"status": status, "final_walk_verified": status == "passed", "routing_ready": False,
              "problems": [] if status == "passed" else ["No validated result"]}
    if status == "passed":
        report.update(stop_only_mistakes=9, destination_ties=3, final_options=15)
    monkeypatch.setattr(parent, "inspect_final_walk", lambda *_: report)
    args = ["--jar", "engine.jar", "--work-root", "external files"]
    assert parent.main([*args, "--json"]) == code
    assert json.loads(capsys.readouterr().out) == report
    assert parent.main(args) == code
    text = capsys.readouterr().out
    assert status in text and "Routing ready = False" in text
    if status == "passed":
        assert "Wrong choices when comparing stops alone = 9" in text and "Ties at the destination = 3" in text
    else:
        assert "No validated result" in text
