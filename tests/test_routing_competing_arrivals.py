"""Offline regressions for the observed one-second overtaking counterexample."""
from copy import deepcopy
import importlib
import json
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "docs/evidence/routing_competing_arrivals_linux_2026-12-12.json"


@pytest.fixture(scope="module")
def evidence():
    return json.loads(REPORT.read_bytes())


@pytest.fixture
def worker(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    return importlib.import_module("_routing_competing_arrivals_worker")


@pytest.fixture
def oracle(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    return importlib.import_module("routing_competing_arrivals_oracle")


def test_offline_replay_regenerates_all_decisions_and_summary(oracle, worker, evidence, monkeypatch):
    def never(*_args):
        pytest.fail("Replay must be independent of the live selection and JVM")
    for owner, key in ((worker.selection, "merge"), (worker, "_select"), (worker.native, "initialize_engine")):
        monkeypatch.setattr(owner, key, never)
    data = deepcopy(evidence)
    for key in list(data)[list(data).index("competing_arrivals_verified"):]:
        if key != "elapsed_seconds":
            del data[key]
    data["status"] = "completed"
    assert oracle.validate_competing_arrivals(data) == []
    assert worker.runner._check_parent_bindings(data) == []
    data["status"] = "passed"
    assert oracle.prior.four_stop.strict._equal(data, evidence)
    assert [data[k] for k in ("cases_passed", "retries_checked", "retained_options", "recovered_options",
            "no_native_samples", "final_options", "baseline_suboptimal_options", "improved_options")] == [
                6, 8, 162, 66, 132, 228, 22, 22]


@pytest.mark.parametrize("case", range(6))
def test_worker_selects_observed_options_by_arrival(worker, evidence, case):
    original = evidence["queries"][case]
    name = original["id"]
    retries = [item["query"] for item in evidence["retries"] if item["id"] == name]
    baseline = worker.selection.merge(original, retries[0])
    before = deepcopy(baseline)
    assert baseline["samples"] == evidence["single_retry_samples"][case]["samples"]
    faster = name.endswith("_faster")
    to_remove = worker._overtaken(retries[0], baseline)
    assert to_remove == (f"projected-{name}.gtfs:HRP_20261014_INTERSTOP_BC_120" if faster else None)
    final = worker._select(original, baseline, retries[1] if faster else None)
    assert baseline == before
    assert final == evidence["merged"][case]
    assert len(final["rows"]) == 190
    assert sum(a != b for a, b in zip(final["samples"], before["samples"], strict=True)) == (11 if faster else 0)
    for old, new in zip(before["samples"], final["samples"], strict=True):
        if old == new:
            continue
        assert old["outcome"] == new["outcome"] == "recovered"
        assert old["scoped_trip_ids"][0] == new["scoped_trip_ids"][0]
        assert old["scoped_trip_ids"][1].endswith("_120")
        assert new["scoped_trip_ids"][1].endswith("_150")
        start = new["final_option"] * 5
        assert (worker._arrival(before["rows"][start:start+5]) -
                worker._arrival(final["rows"][start:start+5])).total_seconds() == 1


@pytest.mark.parametrize("case", range(6))
@pytest.mark.parametrize("start", [90167, 90168, 90227, 90228])
def test_strict_boundaries_and_ties_use_calendar_not_catalog_order(oracle, evidence, case, start):
    name = oracle.CASE_IDS[case]
    active = [r for r in evidence["projections"][name]["instances"] if r["active"]]
    pair = oracle._rank(start, active[:2] + list(reversed(active[2:])), 12, 667)
    if start == 90228:
        assert pair is None
    else:
        assert pair[0]["original_trip_id"] == ("INTERSTOP_AB_EARLY" if start < 90168 else "INTERSTOP_AB_LATE")
        gap = 60 if start < 90168 else 150 if name.endswith("_faster") else 120
        assert pair[1]["original_trip_id"] == "INTERSTOP_BC_" + str(gap)


@pytest.mark.parametrize("fault", ["missing", "wrong_corridor", "frequency", "duplicate_time",
                                   "wrong_selected", "ambiguous_id"])
def test_worker_rejects_unreviewed_competition(worker, evidence, fault):
    retry = deepcopy(evidence["retries"][0]["query"])
    baseline = deepcopy(evidence["single_retry_samples"][0])
    schedules = retry["native_catalog_before"]["schedules"]
    if fault == "missing":
        schedules.pop()
    elif fault == "wrong_corridor":
        schedules[-1]["stop_ids"].reverse()
    elif fault == "frequency":
        schedules[-1]["frequency_based"] = True
    elif fault == "duplicate_time":
        schedules[-1]["departures"][0] = schedules[-2]["departures"][0]
    elif fault == "ambiguous_id":
        schedules[-1]["scoped_trip_id"] = schedules[-2]["scoped_trip_id"]
    else:
        baseline["samples"][27]["scoped_trip_ids"][1] = schedules[-1]["scoped_trip_id"]
    with pytest.raises(ValueError):
        worker._overtaken(retry, baseline)


@pytest.mark.parametrize("path,replacement", [
    (("routing_ready",), True), (("production_correction",), 0), (("melbourne_journeys_computed",), 1),
    (("protected_inputs_unchanged",), False), (("temporary_workspace_removed",), False),
    (("case_definitions", 0, "family"), "mixed_feasibility"), (("scenario_copies_attempted",), 6),
    (("itinerary_adapter", "legs_snapshotted"), 2655), (("native_queries_attempted",), 14.0),
    (("retries", 0, "id"), "mixed_tied"), (("retries", 1, "excluded_scoped_trip_id"), "other"),
    (("retries", 1, "isolation", "base_catalog_unchanged"), False),
    (("retries", 0, "isolation", "shared_surviving_schedules"), 1),
    (("retries", 1, "query", "native_catalog_before", "schedules", 2, "arrivals", 1), 91687),
    (("retries", 1, "query", "native_control", "samples", 0, "chains", 0, 3, "time"), 91687),
    (("retries", 0, "query", "boarding_assessment", "corrected_rows", 3, "travel_time_seconds"), 269.0),
    (("queries", 0, "boarding_assessment", "rejections"), []),
    (("projections", "mixed_faster", "instances", 4, "original_arrivals", 1), 5287),
    (("single_retry_samples", 0, "samples", 27, "source"), "second_retry"),
    (("single_retry_samples", 0, "samples", 27, "scoped_trip_ids"), []),
    (("merged", 0, "samples", 27, "source"), "retry"),
    (("merged", 0, "samples", 27, "source_option"), True),
    (("merged", 0, "samples", 0, "scoped_trip_ids", 0), "other:HRP_20261014_INTERSTOP_AB_EARLY"),
    (("merged", 0, "samples", 59, "outcome"), "recovered"),
    (("merged", 0, "rows", 139, "departure_time"), "2026-10-14T01:29:07"),
    (("merged", 0, "rows", 138, "travel_time_seconds"), 270.0),
    (("merged", 0, "rows", 137, "wait_time_seconds"), 59.0),
    (("merged", 1, "samples", 27, "source"), "second_retry"),
])
def test_replay_refuses_altered_evidence(oracle, evidence, path, replacement):
    # Copy only the path being mutated. The validator regenerates top-level totals.
    data = evidence.copy()
    node = data
    for key in path[:-1]:
        node[key] = node[key].copy()
        node = node[key]
    assert node[path[-1]] != replacement or type(node[path[-1]]) is not type(replacement)
    node[path[-1]] = replacement
    assert oracle.validate_competing_arrivals(data)
    assert data["competing_arrivals_verified"] is False


def test_fully_consistent_single_case_grid_change_still_fails(oracle, evidence):
    data = deepcopy(evidence)
    for query in [data["queries"][1], data["retries"][2]["query"]]:
        sample = query["native_control"]["samples"][-1]
        sample.update(departure_seconds=90358, derived_civil_departure="2026-10-14T01:05:58")
    for key in ("single_retry_samples", "merged"):
        data[key][1]["samples"][-1]["departure_seconds"] = 90358
    problems = oracle.validate_competing_arrivals(data)
    assert problems and "Matched samples" in problems[0]


def test_consistent_but_second_best_itinerary_fails(oracle, worker, evidence):
    data = deepcopy(evidence)
    data["merged"][0] = worker.selection.merge(data["queries"][0], data["retries"][0]["query"])
    problems = oracle.validate_competing_arrivals(data)
    assert problems and "Best observed choices" in problems[0]
