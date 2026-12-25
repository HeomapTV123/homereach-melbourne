"""Replay captured five-stop observations through the real isolated parent runner."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import subprocess
import sys

import pytest

from routing_retry_runner_helpers import cli_output, load_runner, simulated_engine


ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "docs/evidence/routing_transfer_final_walk_linux_2026-12-17.json"


@pytest.fixture
def cli(monkeypatch):
    return load_runner(monkeypatch, ROOT, "run_routing_transfer_final_walk_test")


@pytest.fixture
def report():
    return json.loads(REPORT.read_bytes())


def test_new_inventory_keeps_all_seventy_seven_frozen_sources(cli, report):
    previous, sources = cli.frozen._source_hashes(), cli._source_hashes()
    encoded = json.dumps(previous, sort_keys=True, separators=(",", ":")).encode()
    assert len(previous) == 77 and len(sources) == 83
    assert hashlib.sha256(encoded).hexdigest() == "e09967643ecbaa25353ee572594bc9c8d994ca46f034ea79a49f4eacb670f7f9"
    assert previous.items() <= sources.items()
    assert set(sources) - set(previous) == set(cli.NEW_SOURCES)
    assert report["execution_source_sha256"] == sources
    assert report["fixture_sha256"] == cli._input_hashes(report["projections"])
    assert len(report["fixture_sha256"]) == 7
    assert cli._check_parent_bindings(report) == []
    assert cli.validate_result(report) == []


def test_changed_old_completion_cannot_silently_repin_accepted_evidence(cli, monkeypatch):
    previous = cli.frozen._source_hashes()
    previous["scripts/routing_transfer_candidates_adapter.py"] = "f" * 64
    monkeypatch.setattr(cli.frozen, "_source_hashes", lambda: previous)
    with pytest.raises(OSError, match="Frozen"):
        cli._source_hashes()


@pytest.mark.parametrize("fault,flag", [
    ("missing-feed", "input"), ("wrong-ledger", "input"),
    ("missing-source", "source"), ("wrong-graph-source", "source"),
    ("reordered-queries", "source"), ("missing-destination", "source"),
])
def test_unbound_inputs_or_queries_fail_the_parent_check(cli, report, fault, flag):
    if fault == "missing-feed":
        del report["fixture_sha256"]["projected-mixed.gtfs.zip"]
    elif fault == "wrong-ledger":
        report["projections"]["mixed"] = deepcopy(report["projections"]["same_day"])
    elif fault == "missing-source":
        del report["execution_source_sha256"]["scripts/routing_transfer_final_walk_adapter.py"]
    elif fault == "wrong-graph-source":
        report["queries"][0]["walking_index"]["source_sha256"] = "f" * 64
    elif fault == "reordered-queries":
        report["queries"].reverse()
    else:
        report["queries"].pop()
    assert cli._check_parent_bindings(report)
    assert report[flag + "_fingerprints_verified"] is False


def _observations(report):
    fields = ("queries", "projections", "engine", "request_source_sha256", "serializer_source_sha256",
              "transfer_source_sha256", "native_queries_attempted", "networks_attempted",
              "walking_queries_attempted", "scenario_copies_attempted", "controls_read",
              "fallback_queries_attempted", "native_transit_router_modified",
              "fixed_artificial_access_egress_costs", "explicit_egress_pad_seconds",
              "interstop_transfer_model", "physical_transfer_model", "itinerary_adapter",
              "walking_correction", "warnings")
    return dict({name: deepcopy(report[name]) for name in fields if name in report}, status="completed",
                transfer_final_walk_verified=False, candidate_options=-999, case_diagnostics=["untrusted"])


@pytest.mark.parametrize("fault,code", [(None, 0), ("blocked", 2), ("missing-leg", 1),
                                       ("reserved", 1), ("changed-feed", 1), ("timeout", 1),
                                       ("nonzero", 1), ("oversize", 1)])
def test_command_revalidates_observations_and_always_cleans_up(
        cli, report, tmp_path, monkeypatch, capsys, fault, code):
    jar = simulated_engine(cli, tmp_path, monkeypatch, fault)
    work_root = tmp_path / "independent work"
    work_root.mkdir()
    called = []

    def child_process(command, **options):
        called.append(command)
        work = options["cwd"]
        assert command == [sys.executable, "-I", "-B", str(cli.WORKER)]
        assert work.parent == work_root and work.name.startswith(cli.WORKSPACE_PREFIX)
        assert options["env"] == cli.runner.smoke.child_environment(work)
        assert options["stdin"] is subprocess.DEVNULL and options["shell"] is options["check"] is False
        assert options["timeout"] == 480
        assert cli.fixture.verify_inputs(work) == report["projections"]
        assert len(list(work.glob("*.gtfs.zip"))) == 4
        if fault == "timeout":
            raise subprocess.TimeoutExpired(command, 480)
        evidence = _observations(report)
        if fault == "missing-leg":
            evidence["queries"][0]["rows"].pop()
        elif fault == "reserved":
            evidence.update(routing_ready=True, production_correction=True)
        elif fault == "changed-feed":
            (work / "projected-mixed.gtfs.zip").write_bytes(b"changed after loading")
        with (work / "worker-result.json").open("wb") as output:
            if fault == "oversize":
                output.truncate(12_000_001)
            else:
                output.write(json.dumps(evidence, allow_nan=False).encode())
        return subprocess.CompletedProcess(command, int(fault == "nonzero"))

    monkeypatch.setattr(subprocess, "run", child_process)
    args = ["--jar", str(jar), "--work-root", str(work_root), "--json"]
    assert cli.main(args) == code
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == {0: "passed", 1: "failed", 2: "blocked"}[code]
    assert result["transfer_final_walk_verified"] is (code == 0)
    assert bool(result["problems"]) is (code != 0)
    assert len(called) == int(fault != "blocked")
    assert result["temporary_workspace_created"] is (fault != "blocked")
    assert result["temporary_workspace_removed"] and list(work_root.iterdir()) == []
    assert jar.read_bytes() == b"test-only placeholder"
    assert result["routing_ready"] is result["production_correction"] is False
    if code == 0:
        assert result["candidate_options"] == 780 and result["candidate_legs"] == 3900
        assert result["final_options"] == 228 and result["no_path_samples"] == 132
        assert result["cases_passed"] == 6 and result["protected_inputs_unchanged"]
        assert result["input_fingerprints_verified"] and result["source_fingerprints_verified"]
    if fault == "reserved":
        assert any("replace parent metadata" in problem for problem in result["problems"])
    if fault == "oversize":
        assert any("exceeds" in problem for problem in result["problems"])
    output = cli_output(cli, monkeypatch, capsys, "inspect_transfer_final_walk", result, code)
    assert result["status"] in output
