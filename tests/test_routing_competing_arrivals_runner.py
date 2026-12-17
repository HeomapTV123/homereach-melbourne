"""Bind six timetables and eight private searches without starting Java."""
from __future__ import annotations

from pathlib import Path

import pytest

pytest.register_assert_rewrite("routing_retry_runner_helpers")
import routing_retry_runner_helpers as helpers


ROOT = Path(__file__).resolve().parents[1]
WORKER = "scripts/_routing_competing_arrivals_worker.py"
CASES = [f"{family}_{kind}" for family in ("mixed", "same_day") for kind in ("faster", "tied", "slower")]
RETRIES = ["mixed_faster", "mixed_faster", "mixed_tied", "mixed_slower",
           "same_day_faster", "same_day_faster", "same_day_tied", "same_day_slower"]


@pytest.fixture
def parent(monkeypatch):
    return helpers.load_runner(monkeypatch, ROOT, "run_routing_competing_arrivals_test")


def test_freeze_mixed_feasibility_and_hash_all_four_new_files(parent, monkeypatch, tmp_path):
    sources = parent._source_hashes()
    previous = parent.prior._source_hashes()
    assert len(sources) == len(parent.SOURCE_PATHS) == 61 and len(previous) == 57
    assert previous.items() <= sources.items()
    assert sources.keys() - previous.keys() == {
        WORKER, "scripts/routing_competing_arrivals_fixture.py",
        "scripts/run_routing_competing_arrivals_test.py", "scripts/routing_competing_arrivals_oracle.py"}
    helpers.copy_sources_with_windows_newlines(ROOT, sources, tmp_path)
    monkeypatch.setattr(parent, "ROOT", tmp_path)
    assert parent._source_hashes() == sources
    (tmp_path / "scripts/routing_mixed_feasibility_selection.py").write_bytes(b"# changed private retry")
    with pytest.raises(OSError, match="Frozen mixed feasibility"):
        parent._source_hashes()


def child_report(parent, path):
    return helpers.bound_child_report(parent, path, CASES, RETRIES,
                                      "competing_arrivals_verified")


@pytest.fixture
def evidence(parent, tmp_path):
    return helpers.staged_evidence(parent, tmp_path, parent.fixture.write_fixtures, child_report)


def test_original_timetables_supply_all_retries(parent, evidence):
    assert list(parent.CASE_IDS) == CASES
    assert list(parent.RETRY_IDS) == RETRIES
    files = evidence["fixture_sha256"]
    assert set(files) == {
        *(f"{prefix}-{case}.gtfs.zip" for case in CASES for prefix in ("source", "projected")),
        "streets.osm.pbf", "r5-v7.5.1-r5py-all.jar", "competing-arrivals-projections.json"}
    assert parent._input_hashes(evidence["projections"]) == files
    assert parent._check_parent_bindings(evidence) == []
    assert evidence["adapter_source_fingerprints_verified"] is True
    assert evidence["projection_input_fingerprints_verified"] is True


@pytest.mark.parametrize("fault", [
    "missing_ledger", "retry_ledger", "swapped", "misplaced_source", "inactive", "first_ride", "last_arrival",
    "added_file", "source", "projected", "street", "jar", "missing_sidecar",
])
def test_reattest_original_timetables_even_if_worker_forges_matching_hashes(parent, evidence, monkeypatch, fault):
    helpers.tamper_arrival_timetable(parent, evidence, monkeypatch, fault,
                                    last_trip_id="INTERSTOP_BC_150")
    assert parent._check_parent_bindings(evidence)
    assert evidence["projection_input_fingerprints_verified"] is False
    assert evidence["adapter_source_fingerprints_verified"] is True


@pytest.mark.parametrize("fault", [
    "order", "fewer", "retry_order", "duplicate_retry", "missing_retry", "extra_retry", "wrong_case",
    "wrong_audit", "graph", "retry_graph", "clock", "retry_clock", "worker", "oracle", "unexpected_module",
])
def test_bind_original_and_retry_observations_to_expected_cases_and_adapters(parent, evidence, fault):
    helpers.tamper_arrival_observations(
        evidence, fault, worker=WORKER, oracle="scripts/routing_competing_arrivals_oracle.py",
        wrong_case="same_day_faster")
    assert parent._check_parent_bindings(evidence)
    assert evidence["projection_input_fingerprints_verified"] is True
    assert evidence["adapter_source_fingerprints_verified"] is False


@pytest.mark.parametrize("index", range(8))
def test_omitting_adapter_evidence_fails_even_for_adjacent_retries(parent, evidence, index):
    retry = evidence["retries"][index]
    assert retry["id"] == RETRIES[index]
    del retry["query"]["boarding_assessment"]["chronology_source_sha256"]
    assert parent._check_parent_bindings(evidence)
    assert evidence["adapter_source_fingerprints_verified"] is False


@pytest.mark.parametrize("fault", [None, "blocked", "reserved", "mutated", "incomplete", "child_failure"])
def test_parent_retains_scope_and_cleans_up(parent, tmp_path, monkeypatch, fault):
    jar = helpers.simulated_engine(parent, tmp_path, monkeypatch, fault)
    helpers.install_child_result(
        parent, tmp_path, monkeypatch, fault, child_report,
        prefix="homereach-competing-arrivals-", mutated_feed="projected-same_day_faster.gtfs.zip")
    report = parent.inspect_competing_arrivals(jar, tmp_path)
    helpers.assert_parent_lifecycle(
        report, jar, tmp_path, fault, stage="synthetic_competing_arrivals", cases=CASES,
        verified_field="competing_arrivals_verified", input_count=15)
    assert all(case["family"] == "competing_arrivals" for case in report["case_definitions"])
    assert report["date_service_projection_used"] and report["fixed_fixture_walking_correction"]


@pytest.mark.parametrize("fault", [None, "invalid", "nonzero", "timeout", "oversize"])
def test_worker_runs_in_isolation_and_only_accepts_validated_results(parent, tmp_path, monkeypatch, fault):
    raw = {"status": "completed", "retries": [{"id": "mixed_tied"}]}
    helpers.assert_isolated_worker(
        parent, ROOT, tmp_path, monkeypatch, fault, worker=WORKER,
        oracle="routing_competing_arrivals_oracle", validator="validate_competing_arrivals",
        raw=raw, invalid_message="Invalid departure choice")


@pytest.mark.parametrize("status,code", [("passed", 0), ("failed", 1), ("blocked", 2)])
def test_cli_reports_distinct_journey_outcomes(parent, monkeypatch, capsys, status, code):
    report = {"status": status, "problems": [], "protected_inputs_unchanged": True, "temporary_workspace_removed": True,
              "cases_passed": 6, "retries_checked": 8, "retained_options": 13, "recovered_options": 5,
              "baseline_suboptimal_options": 3, "improved_options": 3, "no_native_samples": 1,
              "final_options": 18, "retries": [{"id": "mixed_faster"}]}
    summary = helpers.cli_output(parent, monkeypatch, capsys, "inspect_competing_arrivals", report, code).splitlines()
    for expected in ("Cases passed: 6", "Retries checked: 8", "Retained options: 13", "Recovered options: 5",
                     "No native samples: 1", "Final options: 18", "Baseline suboptimal options: 3",
                     "Improved options: 3"):
        assert expected in summary
    assert "Real Melbourne journeys computed: 0 | Routing ready: False" in summary
