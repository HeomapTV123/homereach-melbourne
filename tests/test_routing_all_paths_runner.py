"""Replay the combined worker's observations through the CLI without Java."""
import hashlib
import importlib
import json
from pathlib import Path
import subprocess
import sys

import pytest


ROOT = Path(__file__).resolve().parents[1]
FEED = "both.gtfs.zip"
WORKER = "scripts/_routing_all_paths_worker.py"
REPORT = ROOT / "docs/evidence/routing_all_paths_linux_2026-12-13.json"


@pytest.fixture
def cli(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: pytest.fail("Unexpected process"))
    return importlib.import_module("run_routing_all_paths_test")


@pytest.fixture
def report():
    return json.loads(REPORT.read_bytes())


def test_only_the_combined_feed_can_be_loaded(cli, tmp_path):
    assert cli.write_fixtures(tmp_path) == (FEED,)
    combined = tmp_path / FEED
    assert list(tmp_path.iterdir()) == [combined]
    assert combined.read_bytes() == cli.prior.fixture.archive("both")
    cli.verify_feed(tmp_path)
    with pytest.raises(FileExistsError):
        cli.write_fixtures(tmp_path)
    control = tmp_path / "local_only.gtfs.zip"
    control.write_bytes(cli.prior.fixture.archive("local_only"))
    with pytest.raises(ValueError):
        cli.verify_feed(tmp_path)
    control.replace(combined)
    with pytest.raises(ValueError):
        cli.verify_feed(tmp_path)


def test_replay_binds_every_file_including_the_serializer_and_worker(cli, report):
    sources = report["execution_source_sha256"]
    previous = cli.prior._source_hashes()
    assert len(sources) == 73 and previous.items() <= sources.items()
    assert sources.keys() - previous.keys() == {
        WORKER, "scripts/routing_all_paths_adapter.py", "scripts/routing_all_paths_oracle.py",
        "scripts/run_routing_all_paths_test.py"}
    assert sources == cli._source_hashes()
    assert cli._check_parent_bindings(report) == []
    assert cli.validate_result(report) == []


def test_final_walk_changes_break_the_frozen_inventory(cli, monkeypatch):
    original = cli.runner.execution_source_hashes

    def modify(root, paths):
        result = original(root, paths)
        if "scripts/routing_final_walk_fixture.py" in result:
            result["scripts/routing_final_walk_fixture.py"] = "b" * 64
        return result

    monkeypatch.setattr(cli.runner, "execution_source_hashes", modify)
    with pytest.raises(OSError):
        cli._source_hashes()


@pytest.mark.parametrize("alter,flag", [
    (lambda r: r["fixture_sha256"].pop(FEED), "input"),
    (lambda r: r["fixture_sha256"].update({"express_only.gtfs.zip": "a" * 64}), "input"),
    (lambda r: r["execution_source_sha256"].pop(WORKER), "source"),
    (lambda r: r["networks"][0]["walking_index"].update(source_sha256="a" * 64), "source"),
    (lambda r: r["networks"].append(r["networks"][0]), "source"),
    (lambda r: r["networks"][0].update(id="local_only"), "source"),
], ids=["missing-feed", "extra-feed", "missing-worker", "wrong-map", "extra-network", "wrong-network"])
def test_parent_rejects_inconsistent_claims(cli, report, alter, flag):
    alter(report)
    assert cli._check_parent_bindings(report)
    assert report[f"{flag}_fingerprints_verified"] is False


def _worker_result(report, fault):
    """Supply only the worker observations. The CLI must reconstruct all totals."""
    child = {k: report[k] for k in (
        "networks", "engine", "native_queries_attempted", "single_service_searches", "walking_correction",
        "itinerary_adapter", "serializer_source_sha256", "request_source_sha256", "explicit_egress_pad_seconds",
        "native_transit_router_modified", "fixed_artificial_access_egress_costs", "warnings")}
    child["status"] = "completed"
    if fault == "missing-leg":
        child["networks"][0]["queries"][0]["rows"].pop()
    elif fault == "reserved":
        child.update(routing_ready=True, production_correction=True)
    return json.dumps(child)


@pytest.mark.parametrize("fault,code", [
    (None, 0), ("blocked", 2), ("missing-leg", 1), ("mutated-feed", 1),
    ("reserved", 1), ("nonzero", 1), ("timeout", 1), ("oversized", 1),
])
def test_cli_validates_the_worker_and_cleans_its_workspace(cli, report, tmp_path, monkeypatch, capsys,
                                                          fault, code):
    blockers = ["No JVM"] if fault == "blocked" else []
    monkeypatch.setattr(cli.prior.runtime, "inspect_runtime", lambda: {"blockers": blockers})
    engine = tmp_path / "test engine.jar"
    engine.write_bytes(b"fake engine")
    smoke = cli.runner.smoke
    monkeypatch.setattr(smoke, "ENGINE_BYTES", engine.stat().st_size)
    monkeypatch.setattr(smoke, "ENGINE_SHA256", hashlib.sha256(engine.read_bytes()).hexdigest())

    def replay(command, *, cwd, shell, env, timeout, **kwargs):
        assert not blockers and not shell and cwd.parent == tmp_path
        assert command == [sys.executable, "-I", "-B", str(ROOT / WORKER)]
        assert env == smoke.child_environment(cwd)
        cli.verify_feed(cwd)
        assert timeout == 240
        if fault == "timeout":
            raise subprocess.TimeoutExpired(command, timeout)
        if fault == "mutated-feed":
            (cwd / FEED).write_bytes(b"replaced")
        raw = _worker_result(report, fault)
        if fault == "oversized":
            raw = raw.ljust(6_000_001)
        (cwd / "worker-result.json").write_text(raw, encoding="utf-8")
        return subprocess.CompletedProcess(command, int(fault == "nonzero"))

    monkeypatch.setattr(subprocess, "run", replay)
    args = ["--jar", str(engine), "--work-root", str(tmp_path)]
    assert cli.main([*args, "--json"]) == code
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == ("passed", "failed", "blocked")[code]
    assert result["all_paths_verified"] is (code == 0)
    assert bool(result["problems"]) is (code != 0)
    assert result["routing_ready"] is result["production_correction"] is False
    assert result["temporary_workspace_created"] is (not blockers)
    assert result["temporary_workspace_removed"] and list(tmp_path.iterdir()) == [engine]
    if code == 0:
        assert result["candidate_options"] == 195 and result["final_options"] == 114
        assert result["protected_inputs_unchanged"] and result["stage"] == "synthetic_all_paths"
    if fault == "oversized":
        assert "exceeds" in result["problems"][0]
    monkeypatch.setattr(cli, "inspect_all_paths", lambda *_: result)
    assert cli.main(args) == code
    assert result["status"] in capsys.readouterr().out
