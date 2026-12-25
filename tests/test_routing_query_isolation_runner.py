"""Offline process, input and source bindings for shared-network retries."""
from __future__ import annotations

from pathlib import Path

import pytest

pytest.register_assert_rewrite("routing_retry_runner_helpers")
import routing_retry_runner_helpers as helpers
from routing_retry_runner_helpers import digest


ROOT = Path(__file__).resolve().parents[1]
WORKER = "scripts/_routing_query_isolation_worker.py"
GRAPH = "scripts/routing_interstop_transfer_adapter.py"
CLOCK = "scripts/routing_interstop_chronology_adapter.py"
CASES = [f"{family}_{scenario}" for family in ("mixed", "same_day")
         for scenario in ("tight", "valid", "none", "native_skip")]
RETRIES = ["mixed_tight", "mixed_none", "same_day_tight", "same_day_none"]


@pytest.fixture
def parent(monkeypatch):
    return helpers.load_runner(monkeypatch, ROOT, "run_routing_query_isolation_test")


def test_inventory_freezes_previous_49_sources_but_permits_windows_newlines(parent, monkeypatch, tmp_path):
    sources = parent._source_hashes()
    prior = parent.prior._source_hashes()
    assert len(sources) == len(parent.SOURCE_PATHS) == 52 and len(prior) == 49
    assert prior.items() <= sources.items()
    assert sources.keys() - prior.keys() == {
        WORKER, "scripts/run_routing_query_isolation_test.py", "scripts/routing_query_isolation_oracle.py"}
    helpers.copy_sources_with_windows_newlines(ROOT, sources, tmp_path)
    monkeypatch.setattr(parent, "ROOT", tmp_path)
    assert parent._source_hashes() == sources
    (tmp_path / "scripts/routing_alternatives_native.py").write_bytes(b"# changed native search")
    with pytest.raises(OSError, match="Frozen alternatives"):
        parent._source_hashes()


def test_only_original_feeds_are_staged_and_the_sidecar_is_exact(parent, tmp_path):
    names = parent.write_fixtures(tmp_path)
    table = parent.read_sidecar(tmp_path)
    assert list(table) == CASES
    assert names == (*(f"{kind}-{case}.gtfs.zip" for case in CASES for kind in ("source", "projected")),
                     "alternatives-projections.json")
    assert set(names) == {p.name for p in tmp_path.iterdir()}
    for key in RETRIES:
        assert any(r["active"] and r["original_trip_id"] == "INTERSTOP_BC_60" for r in table[key]["instances"])
    with pytest.raises(FileExistsError):
        parent.write_fixtures(tmp_path)
    path = tmp_path / names[-1]
    path.write_bytes(path.read_bytes() + b" ")
    with pytest.raises(ValueError, match="sidecar"):
        parent.read_sidecar(tmp_path)


def child_report(parent, path):
    return helpers.bound_child_report(parent, path, CASES, RETRIES,
                                      "query_isolation_verified", controls_per_retry=3)


@pytest.fixture
def evidence(parent, tmp_path):
    return helpers.staged_evidence(parent, tmp_path, parent.write_fixtures, child_report)


@pytest.mark.parametrize("fault", ["missing", "added_retry", "swapped", "altered", "jar", "street", "extra_feed"])
def test_parent_rebuilds_ledgers_even_if_sidecar_digest_agrees(parent, evidence, fault):
    files, audits = evidence["fixture_sha256"], evidence["projections"]
    assert parent._input_hashes(audits) == files
    if fault == "missing":
        del audits["mixed_valid"]
    elif fault == "added_retry":
        audits["mixed_none_retry"] = parent.fixture.expected_ledger("mixed_none_retry")
    elif fault == "swapped":
        audits["mixed_tight"] = audits["same_day_tight"]
    elif fault == "altered":
        bus = next(r for r in audits["mixed_tight"]["instances"]
                   if r["active"] and r["original_trip_id"] == "INTERSTOP_BC_60")
        bus["active"] = False
    elif fault == "extra_feed":
        files["projected-mixed_tight_retry.gtfs.zip"] = "0" * 64
    else:
        del files[parent.runner.smoke.ENGINE_NAME if fault == "jar" else "streets.osm.pbf"]
    files[parent.fixture.SIDECAR_NAME] = digest(parent.fixture.sidecar_bytes(audits))
    assert parent._check_parent_bindings(evidence)
    assert evidence["projection_input_fingerprints_verified"] is False
    assert evidence["adapter_source_fingerprints_verified"] is True


@pytest.mark.parametrize("fault", [
    "order", "fewer", "retry_order", "duplicate_retry", "missing_retry", "wrong_case", "wrong_audit",
    "extra_control", "missing_control", "control_hash", "graph_hash", "clock_hash", "source_hash",
])
def test_all_searches_and_controls_bound_to_original_cases_and_local_sources(parent, evidence, fault):
    queries, retries = evidence["queries"], evidence["retries"]
    retry = retries[-1]
    if fault == "order":
        queries.reverse()
    elif fault == "fewer":
        queries.pop()
    elif fault == "retry_order":
        retries.reverse()
    elif fault == "duplicate_retry":
        retries.append(retry)
    elif fault == "missing_retry":
        retries.pop()
    elif fault == "wrong_case":
        retry["query"]["id"] = retry["id"] + "_retry"
    elif fault == "wrong_audit":
        retry["query"]["boarding_assessment"] = queries[0]["boarding_assessment"]
    elif fault == "extra_control":
        retry["controls"].append(retry["controls"][0])
    elif fault == "missing_control":
        retry["controls"].pop()
    elif fault == "control_hash":
        retry["controls"][-1]["walking_index"]["source_sha256"] = "f" * 64
    elif fault == "graph_hash":
        del retry["query"]["walking_index"]
    elif fault == "clock_hash":
        queries[-1]["boarding_assessment"]["chronology_source_sha256"] = None
    else:
        evidence["execution_source_sha256"][WORKER] = "a" * 64
    assert parent._check_parent_bindings(evidence)
    assert evidence["projection_input_fingerprints_verified"] is True
    assert evidence["adapter_source_fingerprints_verified"] is False


@pytest.mark.parametrize("fault", [None, "blocked", "reserved", "mutated", "incomplete", "child_failure"])
def test_parent_enforces_scope_and_removes_only_its_own_workspace(parent, tmp_path, monkeypatch, fault):
    jar = helpers.simulated_engine(parent, tmp_path, monkeypatch, fault)
    helpers.install_child_result(
        parent, tmp_path, monkeypatch, fault, child_report,
        prefix="homereach-query-isolation-", mutated_feed="projected-same_day_tight.gtfs.zip")
    report = parent.inspect_isolation(jar, tmp_path)
    helpers.assert_parent_lifecycle(
        report, jar, tmp_path, fault, stage="synthetic_query_isolation", cases=CASES,
        verified_field="query_isolation_verified", input_count=19)


@pytest.mark.parametrize("fault", [None, "invalid", "nonzero", "timeout", "oversize"])
def test_isolated_worker_uses_the_query_oracle_and_bounded_report(parent, tmp_path, monkeypatch, fault):
    raw = {"status": "completed", "retries": [{"id": "mixed_none"}]}
    helpers.assert_isolated_worker(
        parent, ROOT, tmp_path, monkeypatch, fault, worker=WORKER,
        oracle="routing_query_isolation_oracle", validator="validate_isolation",
        raw=raw, invalid_message="Invalid control")


@pytest.mark.parametrize("status,code", [("passed", 0), ("failed", 1), ("blocked", 2)])
def test_cli_retains_observations_and_reports_retries(parent, monkeypatch, capsys, status, code):
    report = {"status": status, "problems": [], "protected_inputs_unchanged": True, "temporary_workspace_removed": True,
              "retries": [{"id": "mixed_tight"}], "retries_checked": 4, "controls_checked": 12,
              "decisions": [{"id": "mixed_tight", "outcome": "recovered", "retried": True,
                             "selected_trip_id": "INTERSTOP_BC_120", "options": 38}]}
    summary = helpers.cli_output(parent, monkeypatch, capsys, "inspect_isolation", report, code)
    assert "mixed_tight recovered INTERSTOP_BC_120 38 retried: True" in summary
    assert "Retries checked: 4 Passenger controls: 12" in summary
    assert "Real Melbourne journeys computed: 0 | Routing ready: False" in summary
