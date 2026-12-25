"""Replay both calendar families and challenge the selective search and its audit."""
from copy import deepcopy
import importlib
import json
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "docs/evidence/routing_valid_alternatives_linux_2026-12-12.json"


@pytest.fixture(scope="module")
def evidence():
    return json.loads(REPORT.read_bytes())


@pytest.fixture
def worker(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    return importlib.import_module("_routing_valid_alternatives_worker")


@pytest.fixture
def oracle(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    return importlib.import_module("routing_valid_alternatives_oracle")


def test_recompute_all_summaries_without_worker_or_java(oracle, worker, evidence, monkeypatch):
    def unexpected(*args):
        pytest.fail("Replay must not call live code")
    for owner, key in [(worker, "_screen"), (worker, "_select"), (worker.selection, "merge"),
                       (worker.native, "initialize_engine")]:
        monkeypatch.setattr(owner, key, unexpected)
    data = deepcopy(evidence)
    for key in list(data)[list(data).index("valid_alternatives_verified"):]:
        if key != "elapsed_seconds":
            del data[key]
    data["status"] = "completed"
    assert oracle.validate_valid_alternatives(data) == []
    assert worker.runner._check_parent_bindings(data) == []
    data["status"] = "passed"
    assert oracle.prior.four_stop.strict._equal(data, evidence)
    assert [data[k] for k in ("cases_passed", "retries_checked", "searches_avoided", "original_options",
            "baseline_suboptimal_options", "improved_options", "retained_options", "no_native_samples",
            "final_options")] == [8, 4, 4, 304, 152, 152, 152, 176, 304]


@pytest.mark.parametrize("case", range(8))
def test_observed_choices_and_private_search_cost(worker, evidence, case, monkeypatch):
    original = evidence["queries"][case]
    gain = (60, 1, 0, -1)[case % 4]
    first = worker.selection.merge(original)
    before = deepcopy(first)
    name = original["id"]
    assert first["samples"] == evidence["baseline_samples"][case]["samples"]
    assert worker._screen(original, first) == evidence["screening"][case]
    report = {key: [] for key in ("queries", "screening", "baseline_samples", "retries", "merged")}

    def private(_engine, _network, _report, _case, query, excluded):
        assert gain > 0 and query is original
        assert excluded == f"projected-{name}.gtfs:HRP_20261014_INTERSTOP_BC_61"
        return next(r for r in evidence["retries"] if r["id"] == name)

    monkeypatch.setattr(worker.mixed, "_observe", lambda *_args: original)
    monkeypatch.setattr(worker.mixed, "_retry", private)
    worker._case(None, None, report, {"id": name})
    assert len(report["retries"]) == int(gain > 0)
    retry = report["retries"][0]["query"] if report["retries"] else None
    result = worker._select(first, report["screening"][0], retry)
    assert result == report["merged"][0] == evidence["merged"][case]
    assert first == before
    assert len(result["rows"]) == 190
    for old, new in zip(first["samples"], result["samples"], strict=True):
        if old["final_option"] is None or gain <= 0:
            assert old == new
            continue
        assert new["source"] == "retry" and new["outcome"] == "improved"
        assert old["scoped_trip_ids"][0] == new["scoped_trip_ids"][0]
        assert new["scoped_trip_ids"][1].endswith("_BC_120")
        offset = new["final_option"] * 5
        assert (worker._arrival(first["rows"][offset:offset+5]) -
                worker._arrival(result["rows"][offset:offset+5])).total_seconds() == gain


@pytest.mark.parametrize("case", range(8))
@pytest.mark.parametrize("gain", [-1, 0, 1, 60])
def test_screen_depends_on_schedules_not_case_labels_or_order(worker, evidence, case, gain):
    query = deepcopy(evidence["queries"][case])
    baseline = worker.selection.merge(query)
    catalog = query["native_catalog_before"]["schedules"]
    catalog[-1]["arrivals"][1] = catalog[-1]["departures"][1] = 91628 - gain
    catalog.reverse()
    screen = worker._screen(query, baseline)
    assert screen["scheduled_gain_seconds"] == gain
    assert screen["search_required"] is (gain > 0)


@pytest.mark.parametrize("fault", ["scope", "duplicate", "stop", "frequency", "arrival", "tie_departure",
                                   "service", "inactive", "route", "rejected", "missing", "different_case"])
def test_disallow_unsupported_schedules_before_search(worker, evidence, fault):
    query = deepcopy(evidence["queries"][0])
    baseline = worker.selection.merge(query)
    rides = query["native_catalog_before"]["schedules"]
    last = rides[-1]
    if fault == "scope":
        last["scoped_trip_id"] = "other.gtfs:" + last["trip_id"]
    elif fault == "duplicate":
        last.update(rides[-2])
    elif fault == "stop":
        last["stop_ids"].reverse()
    elif fault == "frequency":
        last["frequency_based"] = True
    elif fault == "arrival":
        last["arrivals"][1] = 91568.0
    elif fault == "tie_departure":
        last["departures"][0] = rides[-2]["departures"][0]
    elif fault == "service":
        last["service_code"] = 0
    elif fault == "inactive":
        query["active_service_bits"] = [0]
    elif fault == "route":
        last["route_id"] = "elsewhere"
    elif fault == "rejected":
        query["boarding_assessment"]["outcome"] = "mixed"
    elif fault == "missing":
        rides.pop()
    else:
        baseline["id"] = "same_day_express"
    with pytest.raises(ValueError):
        worker._screen(query, baseline)


def test_select_validates_pair_and_compares_final_arrival(worker, evidence):
    first = worker.selection.merge(evidence["queries"][0])
    retry = deepcopy(evidence["retries"][0]["query"])
    screen = evidence["screening"][0]
    with pytest.raises(ValueError, match="Missing or unnecessary"):
        worker._select(first, screen, None)
    with pytest.raises(ValueError, match="Missing or unnecessary"):
        worker._select(first, dict(screen, search_required=False), retry)
    # Unit-level counterexample: a terminal advantage lost to a longer final
    # walk cannot justify replacement. The full oracle also checks that walk.
    for leg in retry["boarding_assessment"]["corrected_rows"][4::5]:
        leg["travel_time_seconds"] += 60
    assert worker._select(first, screen, retry) == first
    retry["id"] = "mixed_tied"
    with pytest.raises(ValueError, match="Wrong private"):
        worker._select(first, screen, retry)


@pytest.mark.parametrize("path,value", [
    (("routing_ready",), 0), (("production_correction",), True), (("temporary_workspace_removed",), False),
    (("protected_inputs_unchanged",), False), (("real_project_datasets_read",), 1),
    (("scenario_copies_attempted",), 8), (("queries_attempted",), 12.0),
    (("case_definitions", 0, "family"), "competing_arrivals"),
    (("projections", "mixed_express", "instances", 3, "original_arrivals", 1), 5228),
    (("queries", 0, "native_catalog_before", "schedules", 3, "arrivals", 1), 91628),
    (("queries", 0, "boarding_assessment", "outcome"), "mixed"),
    (("screening", 0, "search_required"), 1), (("screening", 0, "scheduled_gain_seconds"), 1),
    (("screening", 2, "search_required"), True), (("screening", 0, "alternative_trip"), "BC_61"),
    (("baseline_samples", 0, "samples", 0, "outcome"), "improved"),
    (("baseline_samples", 0, "samples", 27, "source"), "retry"),
    (("retries", 0, "id"), "mixed_tied"), (("retries", 0, "excluded_scoped_trip_id"), "wrong_feed"),
    (("retries", 0, "isolation", "base_catalog_unchanged"), 1),
    (("retries", 0, "query", "native_control", "samples", 0, "chains", 0, 3, "time"), 91628),
    (("retries", 0, "query", "boarding_assessment", "corrected_rows", 3, "travel_time_seconds"), 300.0),
    (("merged", 0, "samples", 0, "source_option"), True),
    (("merged", 0, "samples", 0, "source"), "original"),
    (("merged", 0, "samples", 27, "scoped_trip_ids", 0), "other.gtfs:HRP_20261014_INTERSTOP_AB_LATE"),
    (("merged", 0, "samples", 59, "outcome"), "improved"),
    (("merged", 0, "rows", 4, "travel_time_seconds"), 72.0),
    (("merged", 0, "rows", 3, "wait_time_seconds"), 60.0),
    (("merged", 0, "rows", 2, "geometry"), None),
    (("merged", 2, "samples", 0, "source"), "retry"),
])
def test_replay_detects_altered_evidence(oracle, evidence, path, value):
    data = evidence.copy()
    node = data
    for key in path[:-1]:
        node[key] = node[key].copy()
        node = node[key]
    assert node[path[-1]] != value or type(node[path[-1]]) != type(value)
    node[path[-1]] = value
    assert oracle.validate_valid_alternatives(data)
    assert data["valid_alternatives_verified"] is False


def test_replay_refuses_complete_physically_valid_but_slower_journey(oracle, worker, evidence):
    data = dict(evidence, merged=evidence["merged"].copy())
    data["merged"][0] = worker.selection.merge(data["queries"][0])
    problems = oracle.validate_valid_alternatives(data)
    assert problems and "Optimal final decisions" in problems[0]
