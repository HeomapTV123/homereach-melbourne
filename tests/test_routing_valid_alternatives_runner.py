"""Bind eight feasible timetables and four private searches without starting Java."""
from __future__ import annotations

from pathlib import Path

import pytest

pytest.register_assert_rewrite("routing_retry_runner_helpers")
import routing_retry_runner_helpers as helpers


ROOT = Path(__file__).resolve().parents[1]
WORKER = "scripts/_routing_valid_alternatives_worker.py"
CASES = [f"{family}_{kind}" for family in ("mixed", "same_day") for kind in ("express", "faster", "tied", "slower")]
RETRIES = ["mixed_express", "mixed_faster", "same_day_express", "same_day_faster"]


@pytest.fixture
def parent(monkeypatch):
    return helpers.load_runner(monkeypatch, ROOT, "run_routing_valid_alternatives_test")


def test_freeze_competing_arrivals_and_hash_all_four_new_files(parent, monkeypatch, tmp_path):
    sources = parent._source_hashes()
    previous = parent.prior._source_hashes()
    assert len(sources) == len(parent.SOURCE_PATHS) == 65 and len(previous) == 61
    assert previous.items() <= sources.items()
    assert sources.keys() - previous.keys() == {
        WORKER, "scripts/routing_valid_alternatives_fixture.py",
        "scripts/run_routing_valid_alternatives_test.py", "scripts/routing_valid_alternatives_oracle.py"}
    helpers.copy_sources_with_windows_newlines(ROOT, sources, tmp_path)
    monkeypatch.setattr(parent, "ROOT", tmp_path)
    assert parent._source_hashes() == sources
    (tmp_path / "scripts/routing_competing_arrivals_oracle.py").write_bytes(b"# changed private retry")
    with pytest.raises(OSError, match="Frozen competing arrivals"):
        parent._source_hashes()


def child_report(parent, path):
    return helpers.bound_child_report(parent, path, CASES, RETRIES,
                                      "valid_alternatives_verified")


@pytest.fixture
def evidence(parent, tmp_path):
    return helpers.staged_evidence(parent, tmp_path, parent.fixture.write_fixtures, child_report)


def test_original_timetables_supply_all_retries(parent, evidence):
    assert list(parent.CASE_IDS) == CASES
    assert list(parent.RETRY_IDS) == RETRIES
    files = evidence["fixture_sha256"]
    assert set(files) == {
        *(f"{prefix}-{case}.gtfs.zip" for case in CASES for prefix in ("source", "projected")),
        "streets.osm.pbf", "r5-v7.5.1-r5py-all.jar", "valid-alternatives-projections.json"}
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
                                    last_trip_id="INTERSTOP_BC_120")
    assert parent._check_parent_bindings(evidence)
    assert evidence["projection_input_fingerprints_verified"] is False
    assert evidence["adapter_source_fingerprints_verified"] is True


@pytest.mark.parametrize("fault", [
    "order", "fewer", "retry_order", "duplicate_retry", "missing_retry", "extra_retry", "wrong_case",
    "wrong_audit", "graph", "retry_graph", "clock", "retry_clock", "worker", "oracle", "unexpected_module",
])
def test_bind_original_and_retry_observations_to_expected_cases_and_adapters(parent, evidence, fault):
    helpers.tamper_arrival_observations(
        evidence, fault, worker=WORKER, oracle="scripts/routing_valid_alternatives_oracle.py",
        wrong_case="same_day_tied")
    assert parent._check_parent_bindings(evidence)
    assert evidence["projection_input_fingerprints_verified"] is True
    assert evidence["adapter_source_fingerprints_verified"] is False


@pytest.mark.parametrize("key", [case for case in CASES if case not in RETRIES])
def test_even_a_well_bound_retry_for_tied_or_slower_service_fails(parent, evidence, key):
    query = next(q for q in evidence["queries"] if q["id"] == key)
    evidence["retries"][0] = {"id": key, "query": query}
    assert parent._check_parent_bindings(evidence)
    assert evidence["projection_input_fingerprints_verified"] is True
    assert evidence["adapter_source_fingerprints_verified"] is False


@pytest.mark.parametrize("index", range(len(RETRIES)))
def test_each_private_search_must_bind_adapter_evidence(parent, evidence, index):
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
        prefix="homereach-valid-alternatives-", mutated_feed="projected-same_day_faster.gtfs.zip")
    report = parent.inspect_valid_alternatives(jar, tmp_path)
    helpers.assert_parent_lifecycle(
        report, jar, tmp_path, fault, stage="synthetic_valid_alternatives", cases=CASES,
        verified_field="valid_alternatives_verified", input_count=19)
    assert all(case["family"] == "valid_alternatives" for case in report["case_definitions"])
    assert report["date_service_projection_used"] and report["fixed_fixture_walking_correction"]


@pytest.mark.parametrize("fault", [None, "invalid", "nonzero", "timeout", "oversize"])
def test_worker_runs_in_isolation_and_only_accepts_validated_results(parent, tmp_path, monkeypatch, fault):
    raw = {"status": "completed", "retries": [{"id": "mixed_express"}]}
    helpers.assert_isolated_worker(
        parent, ROOT, tmp_path, monkeypatch, fault, worker=WORKER,
        oracle="routing_valid_alternatives_oracle", validator="validate_valid_alternatives",
        raw=raw, invalid_message="Invalid departure choice")


@pytest.mark.parametrize("status,code", [("passed", 0), ("failed", 1), ("blocked", 2)])
def test_cli_reports_distinct_journey_outcomes(parent, monkeypatch, capsys, status, code):
    report = {"status": status, "problems": [], "protected_inputs_unchanged": True, "temporary_workspace_removed": True,
              "cases_passed": 8, "retries_checked": 4, "searches_avoided": 4, "original_options": 304,
              "retained_options": 152, "baseline_suboptimal_options": 152, "improved_options": 152,
              "no_native_samples": 176, "final_options": 304, "valid_alternatives_verified": status == "passed",
              "retries": [{"id": key} for key in RETRIES]}
    summary = helpers.cli_output(parent, monkeypatch, capsys, "inspect_valid_alternatives", report, code).splitlines()
    for expected in ("Cases passed: 8", "Retries checked: 4", "Searches avoided: 4", "Original options: 304",
                     "Retained options: 152", "No native samples: 176", "Final options: 304",
                     "Baseline suboptimal options: 152", "Improved options: 152",
                     f"Valid alternatives verified: {status == 'passed'}"):
        assert expected in summary
    assert "Real Melbourne journeys computed: 0 | Routing ready: False" in summary
