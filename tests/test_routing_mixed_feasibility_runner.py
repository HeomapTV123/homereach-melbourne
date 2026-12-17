"""Replay parent input and adapter checks without invoking Java or any real router."""
from __future__ import annotations

from pathlib import Path

import pytest

pytest.register_assert_rewrite("routing_retry_runner_helpers")
import routing_retry_runner_helpers as helpers
from routing_retry_runner_helpers import digest


ROOT = Path(__file__).resolve().parents[1]
WORKER = "scripts/_routing_mixed_feasibility_worker.py"
SELECTOR = "scripts/routing_mixed_feasibility_selection.py"
CASES = [f"{family}_{kind}" for family in ("mixed", "same_day") for kind in ("recover", "exhausted", "valid")]
RETRIES = ["mixed_recover", "mixed_exhausted", "same_day_recover", "same_day_exhausted"]


@pytest.fixture
def parent(monkeypatch):
    return helpers.load_runner(monkeypatch, ROOT, "run_routing_mixed_feasibility_test")


def test_freeze_query_isolation_and_hash_all_five_new_files(parent, monkeypatch, tmp_path):
    sources = parent._source_hashes()
    previous = parent.prior._source_hashes()
    assert len(sources) == len(parent.SOURCE_PATHS) == 57 and len(previous) == 52
    assert previous.items() <= sources.items()
    assert sources.keys() - previous.keys() == {
        WORKER, SELECTOR, "scripts/routing_mixed_feasibility_fixture.py",
        "scripts/run_routing_mixed_feasibility_test.py", "scripts/routing_mixed_feasibility_oracle.py"}
    helpers.copy_sources_with_windows_newlines(ROOT, sources, tmp_path)
    monkeypatch.setattr(parent, "ROOT", tmp_path)
    assert parent._source_hashes() == sources
    (tmp_path / "scripts/_routing_query_isolation_worker.py").write_bytes(b"# changed private retry")
    with pytest.raises(OSError, match="Frozen query isolation"):
        parent._source_hashes()


def child_report(parent, path):
    return helpers.bound_child_report(parent, path, CASES, RETRIES,
                                      "mixed_feasibility_verified")


@pytest.fixture
def evidence(parent, tmp_path):
    return helpers.staged_evidence(parent, tmp_path, parent.fixture.write_fixtures, child_report)


def test_original_timetables_supply_all_retries(parent, evidence):
    files = evidence["fixture_sha256"]
    assert set(files) == {
        *(f"{prefix}-{case}.gtfs.zip" for case in CASES for prefix in ("source", "projected")),
        "streets.osm.pbf", "r5-v7.5.1-r5py-all.jar", "mixed-feasibility-projections.json"}
    assert parent._input_hashes(evidence["projections"]) == files
    assert parent._check_parent_bindings(evidence) == []
    assert evidence["adapter_source_fingerprints_verified"] is True
    assert evidence["projection_input_fingerprints_verified"] is True


@pytest.mark.parametrize("fault", [
    "missing_ledger", "retry_ledger", "swapped", "commitment", "inactive", "first_ride", "added_file",
    "source", "projected", "street", "jar", "missing_sidecar",
])
def test_reattest_original_timetables_even_if_worker_forges_matching_hashes(parent, evidence, monkeypatch, fault):
    files, audits = evidence["fixture_sha256"], evidence["projections"]
    if fault == "missing_ledger":
        del audits["same_day_exhausted"]
    elif fault == "retry_ledger":
        audits["mixed_recover_retry"] = audits["mixed_recover"]
    elif fault == "swapped":
        audits["mixed_recover"] = audits["same_day_recover"]
    elif fault == "commitment":
        replacement = parent.fixture.SOURCE_ZIP_SHA256.copy()
        replacement["mixed_recover"] = "0" * 64
        monkeypatch.setattr(parent.fixture, "SOURCE_ZIP_SHA256", replacement)
    elif fault == "inactive":
        rows = audits["mixed_valid"]["instances"]
        rows.remove(next(r for r in rows if not r["active"]))
    elif fault == "first_ride":
        rows = audits["mixed_recover"]["instances"]
        early = next(r for r in rows if r["active"] and r["original_trip_id"] == "INTERSTOP_AB_EARLY")
        early["projected_arrivals"][1] += 1
    elif fault == "added_file":
        files["projected-mixed_recover_retry.gtfs.zip"] = "0" * 64
    elif fault in ("source", "projected"):
        files[f"{fault}-mixed_recover.gtfs.zip"] = "0" * 64
        audits["mixed_recover"][fault + "_sha256"] = "0" * 64
    elif fault in ("street", "jar"):
        del files["streets.osm.pbf" if fault == "street" else parent.runner.smoke.ENGINE_NAME]
    files[parent.fixture.SIDECAR_NAME] = digest(parent.fixture.sidecar_bytes(audits))
    if fault == "missing_sidecar":
        del files[parent.fixture.SIDECAR_NAME]
    assert parent._check_parent_bindings(evidence)
    assert evidence["projection_input_fingerprints_verified"] is False
    assert evidence["adapter_source_fingerprints_verified"] is True


@pytest.mark.parametrize("fault", [
    "order", "fewer", "retry_order", "duplicate_retry", "missing_retry", "valid_retry", "wrong_case",
    "wrong_audit", "graph", "retry_graph", "clock", "retry_clock", "worker", "selector", "unexpected_module",
])
def test_bind_original_and_retry_observations_to_expected_cases_and_adapters(parent, evidence, fault):
    queries, retries = evidence["queries"], evidence["retries"]
    last = retries[-1]
    if fault == "order":
        queries.reverse()
    elif fault == "fewer":
        queries.pop()
    elif fault == "retry_order":
        retries.reverse()
    elif fault == "duplicate_retry":
        retries[1] = retries[0]
    elif fault == "missing_retry":
        retries.pop()
    elif fault == "valid_retry":
        retries.append({"id": "same_day_valid", "query": queries[-1]})
    elif fault == "wrong_case":
        last["query"]["id"] = "same_day_recover"
    elif fault == "wrong_audit":
        last["query"]["boarding_assessment"] = queries[0]["boarding_assessment"]
    elif fault in ("graph", "retry_graph", "clock", "retry_clock"):
        query = last["query"] if fault.startswith("retry_") else queries[-1]
        if fault.endswith("graph"):
            del query["walking_index"]
        else:
            query["boarding_assessment"]["chronology_source_sha256"] = None
    else:
        key = {"worker": WORKER, "selector": SELECTOR, "unexpected_module": "scripts/other.py"}[fault]
        evidence["execution_source_sha256"][key] = "a" * 64
    assert parent._check_parent_bindings(evidence)
    assert evidence["projection_input_fingerprints_verified"] is True
    assert evidence["adapter_source_fingerprints_verified"] is False


@pytest.mark.parametrize("fault", [None, "blocked", "reserved", "mutated", "incomplete", "child_failure"])
def test_parent_retains_scope_and_cleans_up(parent, tmp_path, monkeypatch, fault):
    jar = helpers.simulated_engine(parent, tmp_path, monkeypatch, fault)
    helpers.install_child_result(
        parent, tmp_path, monkeypatch, fault, child_report,
        prefix="homereach-mixed-feasibility-", mutated_feed="projected-same_day_recover.gtfs.zip")
    report = parent.inspect_mixed_feasibility(jar, tmp_path)
    helpers.assert_parent_lifecycle(
        report, jar, tmp_path, fault, stage="synthetic_mixed_feasibility", cases=CASES,
        verified_field="mixed_feasibility_verified", input_count=15)


@pytest.mark.parametrize("fault", [None, "invalid", "nonzero", "timeout", "oversize"])
def test_worker_runs_in_isolation_and_only_accepts_validated_results(parent, tmp_path, monkeypatch, fault):
    raw = {"status": "completed", "retries": [{"id": "mixed_exhausted"}]}
    helpers.assert_isolated_worker(
        parent, ROOT, tmp_path, monkeypatch, fault, worker=WORKER,
        oracle="routing_mixed_feasibility_oracle", validator="validate_mixed_feasibility",
        raw=raw, invalid_message="Invalid departure choice")


@pytest.mark.parametrize("status,code", [("passed", 0), ("failed", 1), ("blocked", 2)])
def test_cli_reports_distinct_journey_outcomes(parent, monkeypatch, capsys, status, code):
    report = {"status": status, "problems": [], "protected_inputs_unchanged": True, "temporary_workspace_removed": True,
              "cases_passed": 6, "retries_checked": 4, "retained_options": 13, "recovered_options": 5,
              "no_feasible_options": 3, "no_native_samples": 1, "final_options": 18, "retries": [{"id": "mixed_recover"}]}
    summary = helpers.cli_output(parent, monkeypatch, capsys, "inspect_mixed_feasibility", report, code).splitlines()
    for expected in ("Cases passed: 6", "Retries checked: 4", "Retained options: 13", "Recovered options: 5",
                     "No feasible options: 3", "No native samples: 1", "Final options: 18"):
        assert expected in summary
    assert "Real Melbourne journeys computed: 0 | Routing ready: False" in summary
