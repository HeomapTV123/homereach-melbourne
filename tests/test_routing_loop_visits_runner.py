"""Bind the bounded loop experiment and retain evidence at process failures."""
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest

from routing_retry_runner_helpers import (
    child_observations, cli_output, digest, load_runner, replay_cli_process, simulated_engine,
)


ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def cli(monkeypatch):
    return load_runner(monkeypatch, ROOT, "run_routing_loop_visits_test")


def _bound_queries(cli):
    sources = cli._source_hashes()
    return [dict(id=case["id"], projection_key=case["projection_key"], family=case["family"],
        permission_variant=case["permission_variant"], destination_lon=case["destination_lon"],
        departure=case["civil_departure"], origin_lon=.0061,
        native_control=dict(request=dict(from_lon=.0061, from_lat=.018, to_lon=.027270, to_lat=.018)),
        walking_index=dict(source_sha256=sources["scripts/routing_transfer_final_walk_scopes.py"]))
        for case in cli.fixture.QUERY_CASES]


@pytest.fixture
def bindings(cli, tmp_path):
    files = cli.fixture.write_fixtures(tmp_path)
    inputs = {name: digest((tmp_path / name).read_bytes()) for name in files}
    inputs.update({cli.runner.smoke.ENGINE_NAME: cli.runner.smoke.ENGINE_SHA256,
                   "streets.osm.pbf": cli.runner.smoke.STREET_SHA256})
    return dict(projections=cli.fixture.verify_inputs(tmp_path), fixture_sha256=inputs,
        execution_source_sha256=cli._source_hashes(), selection_policy=list(cli.SELECTION_POLICY),
        queries=_bound_queries(cli))


def test_preflight_block_stops_before_staging_or_starting_a_process(cli, tmp_path, monkeypatch):
    jar = simulated_engine(cli, tmp_path, monkeypatch, "blocked")
    result = cli.inspect_loop_visits(jar, tmp_path)
    assert result["status"] == "blocked" and result["problems"] == ["Missing"]
    assert result["stage"] == "synthetic_loop_visits" and result["loop_visits_verified"] is False
    assert result["temporary_workspace_created"] is False and result["temporary_workspace_removed"]
    assert result["routing_ready"] is result["production_correction"] is False
    assert list(tmp_path.iterdir()) == [jar]


def test_frozen_103_source_inventory_cannot_be_repinned(cli, monkeypatch):
    previous = cli.frozen._source_hashes()
    assert len(previous) == 103
    fingerprint = hashlib.sha256(json.dumps(previous, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    assert fingerprint == "a2f03b7e9268d2db7e62df6b6812483eb4cda95356be88d46698597dd99bf9d0"
    current = cli._source_hashes()
    assert len(current) == len(cli.SOURCE_PATHS) == len(set(cli.SOURCE_PATHS)) == 108
    assert previous.items() <= current.items()
    assert current.keys() - previous.keys() == {
        "scripts/routing_loop_visits_fixture.py", "scripts/routing_loop_visits_adapter.py",
        "scripts/routing_loop_visits_oracle.py", "scripts/_routing_loop_visits_worker.py",
        "scripts/run_routing_loop_visits_test.py"}
    previous["scripts/routing_stop_permissions_adapter.py"] = "f" * 64
    monkeypatch.setattr(cli.frozen, "_source_hashes", lambda: previous)
    with pytest.raises(OSError, match="Frozen stop-permission"):
        cli._source_hashes()


def test_parent_reconstructs_all_23_inputs_and_ten_query_bindings(cli, bindings):
    assert len(bindings["fixture_sha256"]) == 23
    assert len(bindings["queries"]) == 10
    assert cli._input_hashes(bindings["projections"]) == bindings["fixture_sha256"]
    assert cli._check_parent_bindings(bindings) == []
    assert bindings["input_fingerprints_verified"] and bindings["source_fingerprints_verified"]


@pytest.mark.parametrize("path,value,flag", [
    (("fixture_sha256", "loop-visits-projected-mixed_open.gtfs.zip"), "f" * 64, "input"),
    (("projections", "mixed_open", "source_sha256"), "f" * 64, "input"),
    (("execution_source_sha256", "scripts/routing_loop_visits_adapter.py"), "f" * 64, "source"),
    (("queries", 0, "id"), "mixed_late_pickup", "source"),
    (("queries", 0, "family"), "same_day", "source"),
    (("queries", 0, "permission_variant"), "late_pickup", "source"),
    (("queries", 0, "projection_key"), "mixed_late_pickup", "source"),
    (("queries", 0, "destination_lon"), .027275, "source"),
    (("queries", 0, "departure"), "2026-10-14T01:00:01", "source"),
    (("queries", 0, "origin_lon"), .0121, "source"),
    (("queries", 0, "native_control", "request", "from_lon"), .0121, "source"),
    (("queries", 0, "native_control", "request", "from_lat"), .019, "source"),
    (("queries", 0, "native_control", "request", "to_lon"), .027275, "source"),
    (("queries", 0, "native_control", "request", "to_lat"), .019, "source"),
    (("queries", 0, "walking_index", "source_sha256"), "f" * 64, "source"),
    (("selection_policy",), ["destination_arrival"], "source"),
])
def test_parent_rejects_rebound_inputs_sources_and_visits(cli, bindings, path, value, flag):
    bindings.update(input_fingerprints_verified=True, source_fingerprints_verified=True)
    item = bindings
    for key in path[:-1]:
        item = item[key]
    item[path[-1]] = value
    assert cli._check_parent_bindings(bindings)
    assert bindings[flag + "_fingerprints_verified"] is False


@pytest.mark.parametrize("change", ["missing", "extra", "reordered"])
def test_parent_requires_the_complete_ordered_ten_case_inventory(cli, bindings, change):
    queries = bindings["queries"]
    if change == "missing":
        queries.pop()
    elif change == "extra":
        queries.append(deepcopy(queries[0]))
    else:
        queries.reverse()
    assert cli._check_parent_bindings(bindings)
    assert not bindings["source_fingerprints_verified"]


def test_validator_dispatches_to_the_independent_loop_oracle(cli, monkeypatch):
    seen, raw = [], {"queries": [{"observed": "unchanged"}]}

    def validate(actual):
        assert actual is raw
        seen.append(deepcopy(actual))
        actual["loop_visits_verified"] = False
        return ["Independent oracle rejected the report"]

    monkeypatch.setitem(sys.modules, "routing_loop_visits_oracle", SimpleNamespace(validate_loop_visits=validate))
    assert cli.validate_result(raw) == ["Independent oracle rejected the report"]
    assert seen == [{"queries": [{"observed": "unchanged"}]}]


@pytest.mark.parametrize("fault", [None, "nonzero", "timeout-before-report", "timeout-after-report",
    "validator-rejects", "validator-raises", "missing", "malformed", "nonobject", "oversize", "at-limit", "launch"])
def test_process_failures_preserve_bounded_partial_raw_reports(cli, tmp_path, monkeypatch, fault):
    samples = [dict(departure_seconds=3600, chains=[[{"visit": 3}], [{"visit": 3}]])]
    raw = dict(status="completed", queries=[dict(native_control=dict(samples=samples))], loop_visits_verified=True)
    calls, validated = [], []

    def process(command, **options):
        calls.append(command)
        assert command == [sys.executable, "-I", "-B", str(cli.WORKER)]
        assert options["cwd"] == tmp_path and options["timeout"] == 480
        assert options["env"] == cli.runner.smoke.child_environment(tmp_path)
        assert options["stdin"] is subprocess.DEVNULL and options["shell"] is options["check"] is False
        if fault == "launch":
            raise OSError("Injected process creation failure")
        if fault == "timeout-before-report":
            raise subprocess.TimeoutExpired(command, 480)
        path = tmp_path / "worker-result.json"
        if fault not in ("missing",):
            if fault == "oversize":
                with path.open("wb") as stream:
                    stream.truncate(24_000_001)
            elif fault == "malformed":
                path.write_bytes(b"{broken json")
            elif fault == "nonobject":
                path.write_bytes(b"[]")
            else:
                payload = json.dumps(raw).encode()
                path.write_bytes(payload + (b" " * (24_000_000 - len(payload)) if fault == "at-limit" else b""))
        if fault == "timeout-after-report":
            raise subprocess.TimeoutExpired(command, 480)
        return subprocess.CompletedProcess(command, 7 if fault == "nonzero" else 0)

    def validate(report):
        validated.append(deepcopy(report))
        report["cases_passed"] = 1
        if fault == "validator-raises":
            raise RuntimeError("Injected validator failure")
        return ["Independent validation rejected a native visit"] if fault == "validator-rejects" else []

    monkeypatch.setattr(subprocess, "run", process)
    monkeypatch.setattr(cli, "validate_result", validate)
    result = cli.run_worker(tmp_path)
    success = fault in (None, "at-limit")
    assert result["status"] == ("passed" if success else "failed")
    assert result["loop_visits_verified"] is success
    assert len(calls) == 1 and bool(result["problems"]) is (not success)
    readable = fault not in ("timeout-before-report", "missing", "malformed", "nonobject", "oversize", "launch")
    assert validated == ([raw] if readable else [])
    if readable:
        assert result["queries"] == raw["queries"]
        assert result["cases_passed"] == 1
    else:
        assert "queries" not in result
    if fault == "oversize":
        assert any("exceeds" in problem for problem in result["problems"])
    if fault and fault.startswith("timeout"):
        assert any("480 seconds" in problem for problem in result["problems"])
    if fault == "validator-raises":
        assert any("RuntimeError: Injected validator failure" in problem for problem in result["problems"])


@pytest.mark.parametrize("fault", [None, "nonzero", "timeout", "invalid", "validator-error", "reserved", "changed-feed"])
def test_real_parent_stages_only_reviewed_inputs_and_cleans_after_child_failures(
        cli, tmp_path, monkeypatch, capsys, fault):
    jar = simulated_engine(cli, tmp_path, monkeypatch, fault)
    work_root = tmp_path / "independent work"
    work_root.mkdir()
    queries = _bound_queries(cli)
    raw_marker = [dict(chains=[[{"stop": 4, "board_stop_position": 3}],
                               [{"stop": 4, "board_stop_position": 3}]])]
    queries[0]["native_control"]["samples"] = raw_marker
    calls = []

    def process(command, **options):
        work = options["cwd"]
        calls.append(command)
        assert work.parent == work_root and work.name.startswith("homereach-loop-visits-")
        assert command == [sys.executable, "-I", "-B", str(cli.WORKER)]
        assert options["env"] == cli.runner.smoke.child_environment(work) and options["timeout"] == 480
        assert len(list(work.glob("*.gtfs.zip"))) == 20
        ledgers = cli.fixture.verify_inputs(work)
        assert len(ledgers) == 10
        child = dict(status="completed", queries=deepcopy(queries), projections=ledgers,
            selection_policy=list(cli.SELECTION_POLICY), loop_visits_verified=False)
        if fault == "reserved":
            child.update(production_correction=True, routing_ready=True)
        if fault == "changed-feed":
            (work / "loop-visits-projected-mixed_stay_aboard.gtfs.zip").write_bytes(b"changed after native loading")
        (work / "worker-result.json").write_text(json.dumps(child))
        if fault == "timeout":
            raise subprocess.TimeoutExpired(command, 480)
        return subprocess.CompletedProcess(command, 7 if fault == "nonzero" else 0)

    def validate(report):
        assert report["queries"] == queries
        report["loop_visits_verified"] = True
        if fault == "validator-error":
            raise ValueError("Injected validator error with raw observations retained")
        return ["Invalid position-bound journey"] if fault == "invalid" else []

    monkeypatch.setattr(subprocess, "run", process)
    monkeypatch.setattr(cli, "validate_result", validate)
    code = int(fault is not None)
    assert cli.main(["--jar", str(jar), "--work-root", str(work_root), "--json"]) == code
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == ("failed" if code else "passed")
    assert result["loop_visits_verified"] is (not code)
    assert result["queries"][0]["native_control"]["samples"] == raw_marker
    assert result["temporary_workspace_created"] and result["temporary_workspace_removed"]
    assert result["protected_inputs_unchanged"] and not list(work_root.iterdir())
    assert jar.read_bytes() == b"test-only placeholder" and len(calls) == 1
    assert result["routing_ready"] is result["production_correction"] is False
    assert len(result["fixture_sha256"]) == 23 and len(result["execution_source_sha256"]) == 108
    if fault is None:
        assert result["input_fingerprints_verified"] and result["source_fingerprints_verified"]
    elif fault == "reserved":
        assert any("replace parent metadata" in problem for problem in result["problems"])
    elif fault == "changed-feed":
        assert any("staged input changed" in problem for problem in result["problems"])


@pytest.mark.parametrize("status,code", [("passed", 0), ("failed", 1), ("blocked", 2)])
def test_cli_keeps_partial_queries_in_json_and_reports_verdict_in_text(cli, monkeypatch, capsys, status, code):
    result = dict(status=status, problems=[] if code == 0 else ["Diagnostic could not finish"],
        loop_visits_verified=code == 0, cases_passed=1, native_duplicate_paths_observed=True,
        queries=[dict(native_control=dict(samples=[dict(chains=[[1], [1]])]))])
    text = cli_output(cli, monkeypatch, capsys, "inspect_loop_visits", result, code)
    assert status in text and "native_duplicate_paths_observed = True" in text


@pytest.mark.parametrize("fault", [None, "missing-duplicate"])
def test_real_cli_replays_complete_native_evidence_and_retains_rejected_duplicate_changes(
        cli, tmp_path, monkeypatch, capsys, fault):
    evidence = Path(os.environ.get("HOMEREACH_LOOP_VISITS_ORACLE_REPORT",
        ROOT / "docs/evidence/routing_loop_visits_linux_2026-12-20.json"))
    report = json.loads(evidence.read_bytes())
    assert report["status"] == "passed" and report["execution_source_sha256"] == cli._source_hashes()
    derived = ("native_samples", "native_options", "native_unique_options", "native_duplicate_options",
        "native_permitted_options", "native_forbidden_options", "unfiltered_candidate_options", "excluded_options",
        "candidate_options", "candidate_legs", "added_options", "final_options", "no_path_samples",
        "selected_timetable_options", "selected_late_boardings", "selected_late_alightings", "selected_loop_journeys",
        "loop_visits_verified", "native_stop_permissions_respected", "native_duplicate_paths_observed",
        "cases_passed", "case_diagnostics")
    observed = []

    def observations(record, failure):
        child = child_observations(record, "loop_visits_verified")
        for field in derived:
            child.pop(field, None)
        if failure == "missing-duplicate":
            child["queries"][0]["native_control"]["samples"][0]["chains"].pop(2)
        observed.append(deepcopy(child["queries"]))
        return child

    result, code = replay_cli_process(cli, report, tmp_path, monkeypatch, capsys, fault, observations,
        workspace_prefix="homereach-loop-visits-", changed_feed="loop-visits-projected-mixed_open.gtfs.zip",
        verified_field="loop_visits_verified", archive_count=20)
    assert result["queries"] == observed[0]
    assert result["execution_source_sha256"] == report["execution_source_sha256"]
    if code == 0:
        assert {field: result[field] for field in derived} == {field: report[field] for field in derived}
        assert result["input_fingerprints_verified"] and result["source_fingerprints_verified"]
        assert result["protected_inputs_unchanged"]
    else:
        assert len(result["queries"][0]["native_control"]["samples"][0]["chains"]) == 4
        assert any("Loop-visit validation failed" in problem for problem in result["problems"])
