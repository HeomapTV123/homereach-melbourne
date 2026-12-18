"""Replay all six mixed searches and detect losses at the merge boundary."""
from copy import deepcopy

import pytest

import test_routing_mixed_feasibility_observations as declared
import routing_mixed_feasibility_selection as selection


oracle = declared.oracle


@pytest.fixture(scope="module")
def inventory(tmp_path_factory):
    result = declared.previous.original.make_report(tmp_path_factory.mktemp("mixed"))
    result.update(queries=[], retries=[], merged=[], projections={}, networks_attempted=6, queries_attempted=10,
                  native_queries_attempted=10, scenario_copies_attempted=4, control_queries_attempted=0,
                  walking_queries_attempted=40, explicit_egress_pad_seconds=60,
                  boarding_model="post_serialization_per_option", retry_model="private_r5_remove_trips_scenario_copy")
    for name in oracle.CASE_IDS:
        original = declared.declared_query(name)
        result["queries"].append(original)
        result["projections"][name] = oracle.fixture.expected_ledger(name)
        fallback = None
        if not name.endswith("_valid"):
            fallback = declared.declared_query(name, retry=True)
            checks = {k: v for k, v in oracle.isolation.ISOLATION.items() if k != "control_phases"}
            result["retries"].append({"id": name, "query": fallback, "isolation": checks,
                "excluded_scoped_trip_id": f"projected-{name}.gtfs:HRP_20261014_INTERSTOP_BC_60"})
        result["merged"].append(selection.merge(original, fallback))
    # Six pairs of originals plus two pairs of retry paths and two empty retries.
    result["itinerary_adapter"]["legs_snapshotted"] = 80
    result["walking_correction"]["origin"].update(
        routers_created=76, states_registered=76, origins_initialized=76, reverse_states_rebuilt=20)
    result["walking_correction"]["geometry"]["segments_constructed"] = 76
    return result


@pytest.fixture
def report(inventory):
    return deepcopy(inventory)


def test_physical_ranking_and_all_outputs_rederived(report, inventory, monkeypatch):
    def unexpected(*args):
        pytest.fail("An independent replay must not call the selector")
    monkeypatch.setattr(selection, "merge", unexpected)
    monkeypatch.setattr(selection, "exclusion", unexpected)
    report.update(retained_options=0, final_options=-1, recovered_options=42, case_diagnostics=["invented"])
    assert oracle.validate_mixed_feasibility(report) == []
    assert report["mixed_feasibility_verified"] is True
    assert [report[key] for key in ("cases_passed", "retries_checked", "retained_options", "recovered_options",
           "no_feasible_options", "no_native_samples", "final_options", "ignored_retry_options")] == [
               6, 4, 8, 2, 2, 348, 10, 2]
    for case in report["merged"]:
        early, late, *remaining = case["samples"]
        assert early["source"] == "original" and early["outcome"] == "retained"
        assert early["scoped_trip_ids"][0].endswith("_EARLY")
        if case["id"].endswith("_recover"):
            assert late["outcome"] == "recovered" and late["source"] == "retry"
            assert late["scoped_trip_ids"][1].endswith("_BC_120")
            assert case["rows"][3]["wait_time_seconds"] == 61.0
            assert case["rows"][8]["wait_time_seconds"] == 120.0
        elif case["id"].endswith("_exhausted"):
            assert late["outcome"] == "no_feasible_connection" and len(case["rows"]) == 5
        else:
            assert late["outcome"] == "retained" and late["source"] == "original"
        assert all(s["outcome"] == "no_native_path" for s in remaining)
    assert all(report[k] == v for k, v in inventory.items())
    again = deepcopy(report)
    assert oracle.validate_mixed_feasibility(report) == [] and again == report


def _fails(r):
    r.update(mixed_feasibility_verified=True)
    assert oracle.validate_mixed_feasibility(r)
    assert r["mixed_feasibility_verified"] is False


@pytest.mark.parametrize("path,replacement", [
    (("status",), "failed"), (("error",), "bad"), (("problems",), ["bad"]),
    (("networks_attempted",), 10), (("native_queries_attempted",), 10.0),
    (("control_queries_attempted",), False), (("scenario_copies_attempted",), 5),
    (("walking_correction", "origin", "routers_created"), 77),
    (("walking_correction", "geometry", "segments_constructed"), 75),
    (("itinerary_adapter", "legs_snapshotted"), 81), (("stage",), "wrong"),
    (("production_correction",), True), (("routing_ready",), True),
    (("queries", 0, "id"), "mixed_exhausted"), (("retries", 0, "id"), "same_day_recover"),
    (("retries", 0, "excluded_scoped_trip_id"), "another.gtfs:HRP_20261014_INTERSTOP_BC_60"),
    (("retries", 1, "query", "id"), "mixed_recover"), (("retries", 0, "isolation", "distinct_network"), 1),
    (("retries", 2, "isolation", "base_catalog_unchanged"), False),
    (("retries", 3, "isolation", "shared_edge_store"), False),
    (("merged", 0, "samples", 0, "source"), "retry"), (("merged", 0, "samples", 1, "source_option"), True),
    (("merged", 0, "samples", 1, "final_option"), 0), (("merged", 0, "samples", 1, "scoped_trip_ids"), []),
    (("merged", 0, "samples", 0, "departure_seconds"), 90227),
    (("merged", 1, "samples", 1, "outcome"), "no_native_path"),
    (("merged", 1, "samples", 2, "outcome"), "no_feasible_connection"),
    (("merged", 2, "samples", 59, "final_option"), 3), (("merged", 3, "rows", 3, "wait_time_seconds"), 60.0),
    (("merged", 3, "rows", 9, "option"), 0), (("merged", 4, "rows", 2, "geometry"), None),
    (("merged", 5, "rows"), []), (("merged", 0, "unrecorded_extra"), True),
    (("merged", 0, "samples", 59, "scoped_trip_ids"), ["invented"]),
])
def test_invalid_decisions_or_scope_cannot_pass(report, path, replacement):
    obj = report
    for key in path[:-1]:
        obj = obj[key]
    obj[path[-1]] = replacement
    _fails(report)


@pytest.mark.parametrize("key", ["queries", "merged", "retries", "projections"])
def test_missing_case(report, key):
    if key == "projections":
        report[key].pop("mixed_recover")
    else:
        report[key].pop()
    _fails(report)


def test_cannot_replace_valid_early_departure_with_the_later_private_path(report):
    # This private result is physically valid, but forces a needless one-minute delay.
    saved = report["merged"][0]
    retry = report["retries"][0]["query"]["boarding_assessment"]["corrected_rows"]
    saved["rows"][:5] = [dict(r, option=0) for r in retry[5:10]]
    saved["samples"][0].update(source="retry", source_option=1, outcome="recovered")
    saved["samples"][0]["scoped_trip_ids"][1] = saved["samples"][1]["scoped_trip_ids"][1]
    _fails(report)


def test_reordered_or_repeated_merged_departure_fails(report):
    samples = report["merged"][0]["samples"]
    samples[0], samples[1] = samples[1], samples[0]
    _fails(report)
    samples[0] = samples[1]
    _fails(report)


def test_shifted_retry_grid_fails_even_when_no_passenger_can_board(report):
    sample = report["retries"][1]["query"]["native_control"]["samples"][-1]
    sample.update(departure_seconds=90290, derived_civil_departure="2026-10-14T01:04:50")
    _fails(report)


def test_invalid_shape_returns_diagnostics():
    for report in (None, [], {"status": "completed"}, {"status": "passed"}):
        assert oracle.validate_mixed_feasibility(report)
