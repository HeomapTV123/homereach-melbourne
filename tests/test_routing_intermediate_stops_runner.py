"""Revalidate intermediate positions across the isolated process boundary."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import subprocess
import sys

import pytest

from routing_retry_runner_helpers import cli_output, load_runner, simulated_engine


ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "docs/evidence/routing_intermediate_stops_linux_2026-12-18.json"


@pytest.fixture
def cli(monkeypatch):
    return load_runner(monkeypatch, ROOT, "run_routing_intermediate_stops_test")


@pytest.fixture
def report():
    return json.loads(REPORT.read_bytes())


def test_preflight_block_cannot_launch_or_claim_intermediate_stop_verification(cli, tmp_path, monkeypatch):
    jar = simulated_engine(cli, tmp_path, monkeypatch, "blocked")
    result = cli.inspect_intermediate_stops(jar, tmp_path)
    assert result["status"] == "blocked" and result["problems"] == ["Missing"]
    assert result["stage"] == "synthetic_intermediate_stops" and result["intermediate_stops_verified"] is False
    assert result["temporary_workspace_created"] is False and result["temporary_workspace_removed"]
    assert result["routing_ready"] is result["production_correction"] is False
    assert list(tmp_path.iterdir()) == [jar]


def test_frozen_eighty_eight_sources_cannot_be_silently_repinned(cli, monkeypatch):
    previous = cli.frozen._source_hashes()
    assert len(previous) == 88
    assert hashlib.sha256(json.dumps(previous, sort_keys=True, separators=(",", ":")).encode()).hexdigest() == (
        "1566bf983a9fafbab0a95c0921765ba87263e96805eda97a86f6885d1482bb08")
    previous["scripts/routing_direct_transfer_adapter.py"] = "f" * 64
    monkeypatch.setattr(cli.frozen, "_source_hashes", lambda: previous)
    with pytest.raises(OSError, match="Frozen"):
        cli._source_hashes()


def test_parent_reconstructs_all_seven_staged_input_hashes(cli, tmp_path):
    files = cli.fixture.write_fixtures(tmp_path)
    ledgers = cli.fixture.verify_inputs(tmp_path)
    expected = {name: hashlib.sha256((tmp_path / name).read_bytes()).hexdigest() for name in files}
    expected.update({cli.runner.smoke.ENGINE_NAME: cli.runner.smoke.ENGINE_SHA256,
                     "streets.osm.pbf": cli.runner.smoke.STREET_SHA256})
    assert len(expected) == 7 and cli._input_hashes(ledgers) == expected
    ledgers["mixed"]["source_sha256"] = "a" * 64
    with pytest.raises(ValueError, match="ledgers"):
        cli._input_hashes(ledgers)


def test_recorded_execution_keeps_all_frozen_sources_and_the_reviewed_graph(cli, report):
    previous, current = cli.frozen._source_hashes(), cli._source_hashes()
    assert len(current) == 93 and previous.items() <= current.items()
    assert current.keys() - previous.keys() == set(cli.NEW_SOURCES)
    assert report["execution_source_sha256"] == current
    assert report["fixture_sha256"] == cli._input_hashes(report["projections"])
    assert cli._check_parent_bindings(report) == []
    assert cli.validate_result(report) == []


@pytest.mark.parametrize("fault,flag", [
    ("missing-feed", "input"), ("wrong-ledger", "input"),
    ("missing-source", "source"), ("wrong-graph-source", "source"),
    ("reordered-queries", "source"), ("missing-query", "source"),
    ("different-destination", "source"), ("different-origin", "source"),
    ("different-native-origin", "source"), ("different-native-latitude", "source"),
    ("missing-native-request", "source"), ("different-policy", "source"),
])
def test_parent_does_not_trust_claimed_fingerprint_flags(cli, report, fault, flag):
    report["input_fingerprints_verified"] = report["source_fingerprints_verified"] = True
    if fault == "missing-feed":
        del report["fixture_sha256"]["intermediate-stops-projected-mixed.gtfs.zip"]
    elif fault == "wrong-ledger":
        report["projections"]["mixed"] = deepcopy(report["projections"]["same_day"])
    elif fault == "missing-source":
        del report["execution_source_sha256"]["scripts/routing_intermediate_stops_adapter.py"]
    elif fault == "wrong-graph-source":
        report["queries"][0]["walking_index"]["source_sha256"] = "f" * 64
    elif fault == "reordered-queries":
        report["queries"].reverse()
    elif fault == "missing-query":
        report["queries"].pop()
    elif fault == "different-destination":
        report["queries"][0]["destination_lon"] = .027275
    elif fault == "different-origin":
        report["queries"][0]["origin_lon"] = .0061
    elif fault == "different-native-origin":
        report["queries"][0]["native_control"]["request"]["from_lon"] = .0061
    elif fault == "different-native-latitude":
        report["queries"][0]["native_control"]["request"]["from_lat"] = .019
    elif fault == "missing-native-request":
        del report["queries"][0]["native_control"]["request"]
    else:
        report["selection_policy"] = ["destination_arrival", "ride_count", "boarding_times", "scoped_trip_ids"]
    assert cli._check_parent_bindings(report)
    assert report[flag + "_fingerprints_verified"] is False


def _child_observations(report, fault):
    parent_fields = {
        "schema_version", "status", "synthetic_fixture_only", "real_project_datasets_read",
        "melbourne_journeys_computed", "routing_ready", "temporary_workspace_created",
        "temporary_workspace_removed", "protected_inputs_unchanged", "problems", "started_at_utc",
        "stage", "production_correction", "date_service_projection_used", "fixed_fixture_walking_correction",
        "runtime_inventory", "execution_source_sha256", "fixture_sha256", "elapsed_seconds",
        "input_fingerprints_verified", "source_fingerprints_verified",
    }
    child = {name: deepcopy(value) for name, value in report.items() if name not in parent_fields}
    child.update(status="completed", intermediate_stops_verified=False,
                 candidate_options=-999, candidate_legs=-999, case_diagnostics=["untrusted"])
    if fault == "missing-leg":
        query = child["queries"][0]
        candidate = query["candidates"][0]
        legs = [row for row in query["rows"] if row["option"] == candidate["option"]]
        assert len(legs) == 3
        query["rows"].remove(legs[-1])
    elif fault in ("boarding-position", "alighting-position"):
        sample = next(item for item in child["queries"][0]["native_control"]["samples"] if item["chains"])
        field = "board_stop_position" if fault == "boarding-position" else "alight_stop_position"
        sample["chains"][0][1][field] = 0
    elif fault == "reserved":
        child.update(routing_ready=True, production_correction=True)
    return child


@pytest.mark.parametrize("fault", [None, "missing-leg", "boarding-position", "alighting-position",
                                   "reserved", "changed-feed", "timeout", "nonzero", "oversize"])
def test_cli_revalidates_positions_and_cleans_after_process_failures(
        cli, report, tmp_path, monkeypatch, capsys, fault):
    jar = simulated_engine(cli, tmp_path, monkeypatch, fault)
    work_root = tmp_path / "independent work"
    work_root.mkdir()
    called = []

    def child_process(command, **options):
        called.append(command)
        work = options["cwd"]
        assert command == [sys.executable, "-I", "-B", str(cli.WORKER)]
        assert work.parent == work_root and work.name.startswith("homereach-intermediate-stops-")
        assert options["env"] == cli.runner.smoke.child_environment(work)
        assert options["stdin"] is subprocess.DEVNULL and options["shell"] is options["check"] is False
        assert options["timeout"] == 480
        assert cli.fixture.verify_inputs(work) == report["projections"]
        assert len(list(work.glob("*.gtfs.zip"))) == 4
        if fault == "timeout":
            raise subprocess.TimeoutExpired(command, 480)
        if fault == "changed-feed":
            (work / "intermediate-stops-projected-mixed.gtfs.zip").write_bytes(b"changed after loading")
        with (work / "worker-result.json").open("xb") as output:
            if fault == "oversize":
                output.truncate(12_000_001)
            else:
                output.write(json.dumps(_child_observations(report, fault), allow_nan=False).encode())
        return subprocess.CompletedProcess(command, int(fault == "nonzero"))

    monkeypatch.setattr(subprocess, "run", child_process)
    code = int(fault is not None)
    assert cli.main(["--jar", str(jar), "--work-root", str(work_root), "--json"]) == code
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == ("failed" if code else "passed")
    assert result["intermediate_stops_verified"] is (not code) and bool(result["problems"]) is bool(code)
    assert len(called) == 1 and result["temporary_workspace_created"]
    assert result["temporary_workspace_removed"] and not list(work_root.iterdir())
    assert jar.read_bytes() == b"test-only placeholder"
    assert result["routing_ready"] is result["production_correction"] is False
    if code == 0:
        assert result["candidate_options"] == 1176 and result["candidate_legs"] == 3528
        assert result["native_options"] == 648 and result["added_options"] == 528
        assert result["final_options"] == 324 and result["no_path_samples"] == 36
        assert result["cases_passed"] == 6 and result["protected_inputs_unchanged"]
        assert result["input_fingerprints_verified"] and result["source_fingerprints_verified"]
        assert {tuple(item["board_stop_positions"]) for query in result["queries"]
                for item in query["candidates"]} == {(1,)}
        assert {tuple(item["alight_stop_positions"]) for query in result["queries"]
                for item in query["candidates"]} == {(3,), (4,)}
    elif fault in ("reserved", "oversize", "changed-feed"):
        message = {"reserved": "replace parent metadata", "oversize": "exceeds", "changed-feed": "staged input changed"}[fault]
        assert any(message in problem for problem in result["problems"])
    assert result["status"] in cli_output(cli, monkeypatch, capsys, "inspect_intermediate_stops", result, code)
