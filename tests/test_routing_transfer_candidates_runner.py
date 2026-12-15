"""Exercise transfer candidate process boundaries with the recorded observations."""
import hashlib
import importlib
import json
from pathlib import Path
import subprocess
import sys

import pytest


ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "docs/evidence/routing_transfer_candidates_linux_2026-12-15.json"
WORKER = ROOT / "scripts/_routing_transfer_candidates_worker.py"


@pytest.fixture
def cli(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: pytest.fail("Unexpected external process"))
    return importlib.import_module("run_routing_transfer_candidates_test")


@pytest.fixture
def report():
    return json.loads(REPORT.read_bytes())


def test_new_evidence_retains_all_prior_sources_and_projected_inputs(cli, report):
    sources = cli._source_hashes()
    previous = cli.frozen._source_hashes()
    assert len(sources) == 77 and previous.items() <= sources.items()
    assert sources.keys() - previous.keys() == set(cli.NEW_SOURCES)
    assert report["execution_source_sha256"] == sources
    inputs = cli.transfers._input_hashes(report["projections"])
    assert len(inputs) == 19 and report["fixture_sha256"] == inputs
    assert cli._check_parent_bindings(report) == []
    assert cli.validate_result(report) == []


def test_changes_to_the_previous_adapter_break_the_frozen_inventory(cli, monkeypatch):
    previous = cli.frozen._source_hashes()
    previous["scripts/routing_all_paths_adapter.py"] = "a" * 64
    monkeypatch.setattr(cli.frozen, "_source_hashes", lambda: previous)
    with pytest.raises(OSError, match="Frozen single-ride"):
        cli._source_hashes()


@pytest.mark.parametrize("alter,flag", [
    (lambda r: r["fixture_sha256"].pop("projected-mixed_express.gtfs.zip"), "input"),
    (lambda r: r["projections"]["mixed_express"].update(case_id="same_day_express"), "input"),
    (lambda r: r["execution_source_sha256"].pop("scripts/routing_transfer_candidates_adapter.py"), "source"),
    (lambda r: r["queries"][0]["walking_index"].update(source_sha256="a" * 64), "source"),
    (lambda r: r["queries"].reverse(), "source"),
    (lambda r: r["queries"].pop(), "source"),
], ids=["missing-calendar", "wrong-ledger", "missing-adapter", "wrong-graph", "reordered", "incomplete"])
def test_parent_rejects_unbound_evidence(cli, report, alter, flag):
    alter(report)
    assert cli._check_parent_bindings(report)
    assert report[f"{flag}_fingerprints_verified"] is False


def _observations(report, fault):
    fields = ("queries", "projections", "engine", "request_source_sha256", "serializer_source_sha256",
              "transfer_source_sha256", "native_queries_attempted", "networks_attempted",
              "walking_queries_attempted", "scenario_copies_attempted", "controls_read",
              "fallback_queries_attempted", "native_transit_router_modified",
              "fixed_artificial_access_egress_costs", "explicit_egress_pad_seconds",
              "interstop_transfer_model", "physical_transfer_model", "itinerary_adapter",
              "walking_correction", "warnings")
    child = {name: report[name] for name in fields}
    child.update(status="completed", candidate_options=-1, transfer_candidates_verified=False,
                 case_diagnostics=["untrusted worker summary"])
    if fault == "missing-leg":
        child["queries"][0]["rows"].pop()
    elif fault == "scope-override":
        child.update(routing_ready=True, production_correction=True)
    return child


@pytest.mark.parametrize("fault,expected_code", [
    (None, 0), ("blocked", 2), ("missing-leg", 1), ("changed-feed", 1),
    ("scope-override", 1), ("nonzero", 1), ("timeout", 1), ("oversized", 1),
])
def test_cli_replays_observations_and_cleans_up(cli, report, tmp_path, monkeypatch, capsys,
                                             fault, expected_code):
    workspace = tmp_path / "routing work"
    workspace.mkdir()
    jar = tmp_path / "test engine.jar"
    jar.write_bytes(b"fake reviewed engine")
    smoke = cli.runner.smoke
    monkeypatch.setattr(smoke, "ENGINE_BYTES", jar.stat().st_size)
    monkeypatch.setattr(smoke, "ENGINE_SHA256", hashlib.sha256(jar.read_bytes()).hexdigest())
    blockers = ["Java unavailable"] if fault == "blocked" else []
    monkeypatch.setattr(cli.runtime, "inspect_runtime", lambda: {"blockers": blockers})
    invocations = []

    def replay(command, *, cwd, shell, env, timeout, **kwargs):
        invocations.append(command)
        assert command == [sys.executable, "-I", "-B", str(WORKER)]
        assert cwd.parent == workspace and cwd.name.startswith(cli.WORKSPACE_PREFIX)
        assert env == smoke.child_environment(cwd) and not shell and timeout == 480
        assert kwargs["stdin"] == subprocess.DEVNULL and kwargs["check"] is False
        assert cli.fixture.verify_inputs(cwd) == report["projections"]
        assert len(list(cwd.glob("*.gtfs.zip"))) == 16
        if fault == "timeout":
            raise subprocess.TimeoutExpired(command, timeout)
        if fault == "changed-feed":
            (cwd / "projected-mixed_express.gtfs.zip").write_bytes(b"changed timetable")
        raw = json.dumps(_observations(report, fault), allow_nan=False)
        if fault == "oversized":
            raw = raw.ljust(12_000_001)
        (cwd / "worker-result.json").write_text(raw, encoding="utf-8")
        return subprocess.CompletedProcess(command, int(fault == "nonzero"))

    monkeypatch.setattr(subprocess, "run", replay)
    args = ["--jar", str(jar), "--work-root", str(workspace)]
    assert cli.main([*args, "--json"]) == expected_code
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == {0: "passed", 1: "failed", 2: "blocked"}[expected_code]
    assert result["transfer_candidates_verified"] is (expected_code == 0)
    assert bool(result["problems"]) is (expected_code != 0)
    assert len(invocations) == (0 if blockers else 1)
    assert result["temporary_workspace_created"] is (not blockers)
    assert result["temporary_workspace_removed"] is True and list(workspace.iterdir()) == []
    assert jar.read_bytes() == b"fake reviewed engine"
    assert result["routing_ready"] is result["production_correction"] is False
    if expected_code == 0:
        assert result["candidate_options"] == 1040 and result["final_options"] == 304
        assert result["added_options"] == 736 and result["candidate_legs"] == 5200
        assert result["input_fingerprints_verified"] and result["source_fingerprints_verified"]
        assert result["protected_inputs_unchanged"] and len(result["case_diagnostics"]) == 8
    if fault == "scope-override":
        assert any("replace parent metadata" in problem for problem in result["problems"])
    if fault == "oversized":
        assert "exceeds" in result["problems"][0]
    monkeypatch.setattr(cli, "inspect_transfer_candidates", lambda *_: result)
    assert cli.main(args) == expected_code
    assert result["status"] in capsys.readouterr().out
