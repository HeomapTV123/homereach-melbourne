"""Replay direct and transfer observations across the isolated process boundary."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path

import pytest

from routing_retry_runner_helpers import (
    assert_recorded_sources, assert_seven_input_hashes, child_observations, cli_output,
    load_runner, replay_cli_process, simulated_engine,
)


ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "docs/evidence/routing_direct_transfer_linux_2026-12-18.json"


@pytest.fixture
def cli(monkeypatch):
    return load_runner(monkeypatch, ROOT, "run_routing_direct_transfer_test")


@pytest.fixture
def report():
    return json.loads(REPORT.read_bytes())


def test_preflight_block_cannot_launch_or_claim_direct_transfer_verification(cli, tmp_path, monkeypatch):
    jar = simulated_engine(cli, tmp_path, monkeypatch, "blocked")
    result = cli.inspect_direct_transfer(jar, tmp_path)
    assert result["status"] == "blocked" and result["problems"] == ["Missing"]
    assert result["direct_transfer_verified"] is False
    assert result["temporary_workspace_created"] is False and result["temporary_workspace_removed"]
    assert result["routing_ready"] is result["production_correction"] is False
    assert list(tmp_path.iterdir()) == [jar]


def test_frozen_eighty_three_sources_cannot_be_silently_repinned(cli, monkeypatch):
    previous = cli.frozen._source_hashes()
    assert len(previous) == 83
    assert hashlib.sha256(json.dumps(previous, sort_keys=True, separators=(",", ":")).encode()).hexdigest() == (
        "4458dff1f470ba0b5583952c0079f1fa9245ddbbb18dabb10200e4bedb321880")
    previous["scripts/routing_transfer_final_walk_adapter.py"] = "f" * 64
    monkeypatch.setattr(cli.frozen, "_source_hashes", lambda: previous)
    with pytest.raises(OSError, match="Frozen"):
        cli._source_hashes()


def test_parent_reconstructs_all_seven_staged_input_hashes(cli, tmp_path):
    assert_seven_input_hashes(cli, tmp_path)


def test_recorded_execution_keeps_all_frozen_sources_and_the_reviewed_graph(cli, report):
    assert_recorded_sources(cli, report, source_count=88)


@pytest.mark.parametrize("fault,flag", [
    ("missing-feed", "input"), ("wrong-ledger", "input"),
    ("missing-source", "source"), ("wrong-graph-source", "source"),
    ("reordered-queries", "source"), ("missing-query", "source"),
    ("different-destination", "source"), ("different-policy", "source"),
])
def test_parent_does_not_trust_claimed_fingerprint_flags(cli, report, fault, flag):
    report["input_fingerprints_verified"] = report["source_fingerprints_verified"] = True
    if fault == "missing-feed":
        del report["fixture_sha256"]["direct-transfer-projected-mixed.gtfs.zip"]
    elif fault == "wrong-ledger":
        report["projections"]["mixed"] = deepcopy(report["projections"]["same_day"])
    elif fault == "missing-source":
        del report["execution_source_sha256"]["scripts/routing_direct_transfer_adapter.py"]
    elif fault == "wrong-graph-source":
        report["queries"][0]["walking_index"]["source_sha256"] = "f" * 64
    elif fault == "reordered-queries":
        report["queries"].reverse()
    elif fault == "missing-query":
        report["queries"].pop()
    elif fault == "different-destination":
        report["queries"][0]["destination_lon"] = .027275
    else:
        report["selection_policy"] = ["ride_count", "destination_arrival", "boarding_times", "scoped_trip_ids"]
    assert cli._check_parent_bindings(report)
    assert report[flag + "_fingerprints_verified"] is False


def _child_observations(report, fault):
    fields = ("queries", "projections", "engine", "request_source_sha256", "serializer_source_sha256",
              "transfer_source_sha256", "native_queries_attempted", "networks_attempted",
              "walking_queries_attempted", "scenario_copies_attempted", "controls_read",
              "fallback_queries_attempted", "native_transit_router_modified", "selection_policy",
              "fixed_artificial_access_egress_costs", "explicit_egress_pad_seconds",
              "interstop_transfer_model", "physical_transfer_model", "itinerary_adapter",
              "walking_correction", "warnings")
    child = child_observations(report, "direct_transfer_verified", fields=fields)
    if fault in ("direct-leg", "transfer-leg"):
        query = child["queries"][0]
        rides = 1 if fault == "direct-leg" else 2
        candidate = next(item for item in query["candidates"] if len(item["scoped_trip_ids"]) == rides)
        legs = [row for row in query["rows"] if row["option"] == candidate["option"]]
        assert len(legs) == 2 * rides + 1
        query["rows"].remove(legs[-1])
    elif fault == "reserved":
        child.update(routing_ready=True, production_correction=True)
    return child


@pytest.mark.parametrize("fault", [None, "direct-leg", "transfer-leg", "reserved", "changed-feed",
                                   "timeout", "nonzero", "oversize"])
def test_cli_revalidates_both_itinerary_sizes_and_cleans_after_process_failures(
        cli, report, tmp_path, monkeypatch, capsys, fault):
    result, code = replay_cli_process(cli, report, tmp_path, monkeypatch, capsys, fault,
        _child_observations, workspace_prefix="homereach-direct-transfer-",
        changed_feed="direct-transfer-projected-mixed.gtfs.zip", verified_field="direct_transfer_verified")
    if code == 0:
        assert result["candidate_options"] == 654 and result["candidate_legs"] == 2742
        assert result["final_options"] == 264 and result["no_path_samples"] == 96
        assert result["cases_passed"] == 6 and result["protected_inputs_unchanged"]
        assert result["input_fingerprints_verified"] and result["source_fingerprints_verified"]
        assert {len(item["scoped_trip_ids"]) for query in result["queries"] for item in query["candidates"]} == {1, 2}
    assert result["status"] in cli_output(cli, monkeypatch, capsys, "inspect_direct_transfer", result, code)
