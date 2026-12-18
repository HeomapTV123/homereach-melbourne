"""Check private retry replay using declared observations and no native runtime."""
from copy import deepcopy
from datetime import timedelta
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import routing_query_isolation_oracle as oracle
import test_routing_alternatives_native as declared
import test_routing_boarding_boundary_oracle as previous


def _query(case, gap):
    # Declare the surviving compacted schedules with the original feed name.
    query = declared.declared_query(case)
    name = query["id"] = case["id"].removesuffix("_retry")
    for phase in ("before", "after"):
        catalog = query["native_catalog_" + phase]
        for stop in catalog["stops"]:
            stop["scoped_stop_id"] = f'projected-{name}.gtfs:' + stop["stop_id"]
        for ride in catalog["schedules"]:
            ride["scoped_trip_id"] = f'projected-{name}.gtfs:' + ride["trip_id"]
    audit = previous._assessment(query, 61 if gap == 120 else gap or 59)
    if gap == 120:
        audit["corrected_rows"][3]["wait_time_seconds"] = 120.0
        audit["modifications"][0].update(raw_bus_wait_seconds=121.0, corrected_bus_wait_seconds=120.0)
    query["boarding_assessment"] = audit
    return query


@pytest.fixture(scope="module")
def inventory(tmp_path_factory):
    result = previous.original.make_report(tmp_path_factory.mktemp("declared"))
    result.update(queries=[], projections={}, retries=[], networks_attempted=8, queries_attempted=12,
                  scenario_copies_attempted=4, native_queries_attempted=24, walking_queries_attempted=48,
                  control_queries_attempted=12, explicit_egress_pad_seconds=60,
                  boarding_model="post_serialization_whole_query", retry_model="private_r5_remove_trips_scenario_copy")
    for case, gap in zip(declared.native.CASES, declared.CHOICES, strict=True):
        query = _query(case, gap)
        name = query["id"]
        if case["id"].endswith("_retry"):
            result["retries"].append({
                "id": name, "query": query,
                "excluded_scoped_trip_id": f"projected-{name}.gtfs:HRP_20261014_INTERSTOP_BC_60",
                "isolation": deepcopy(oracle.ISOLATION),
                "controls": [{"base_id": name, "paths": 1} for _ in range(3)],
            })
        else:
            result["queries"].append(query)
            result["projections"][name] = declared.fixture.expected_ledger(name)
    result["itinerary_adapter"]["legs_snapshotted"] = 50
    result["walking_correction"]["origin"].update(
        routers_created=106, states_registered=106, origins_initialized=106, reverse_states_rebuilt=48)
    result["walking_correction"]["geometry"]["segments_constructed"] = 106
    return result


@pytest.fixture
def report(inventory, monkeypatch):
    # Only the independent passenger validator is substituted in this module.
    # Exercise all cross-query checks and actual two-ride validators.
    def control(record, original):
        if record["base_id"] != original["id"]:
            raise ValueError("Wrong base query")
        return record["paths"]

    monkeypatch.setattr(oracle, "_control", control, raising=False)
    return deepcopy(inventory)


def test_recompute_choices_preserving_original_feed_and_clocks(report, inventory):
    report.update(decisions=[False], recovered_options=999, controls_checked=-1, retry_diagnostics=[])
    assert oracle.validate_isolation(report) == []
    assert all(report[k] == v for k, v in inventory.items())
    assert report["query_isolation_verified"] is True
    assert report["cases_passed"] == report["native_cases_passed"] == report["physical_cases_passed"] == 8
    assert report["native_samples"] == 720
    assert report["options_checked"] == report["native_paths"] == 10
    assert (report["accepted_options"], report["rejected_options"]) == (6, 4)
    assert (report["retries_checked"], report["recovered_options"], report["no_feasible_cases"]) == (4, 2, 2)
    assert report["controls_checked"] == report["control_paths_using_excluded_trip"] == 12
    for i, day in enumerate(("2026-10-13", "2026-10-14")):
        found, valid, none, skip = report["decisions"][4*i:4*i+4]
        assert found["outcome"] == "recovered" and found["first_trip_id"] == "INTERSTOP_BC_60"
        assert found["selected_trip_id"] == "INTERSTOP_BC_120"
        assert found["boarding_time"] == "2026-10-14T01:23:07" and found["options"] == 1
        assert found["retried"] is none["retried"] is True
        assert valid["retried"] is skip["retried"] is False
        assert valid["outcome"] == skip["outcome"] == "accepted_first_search"
        assert valid["selected_trip_id"] == "INTERSTOP_BC_61" and skip["selected_trip_id"] == "INTERSTOP_BC_120"
        assert none["outcome"] == "no_feasible_connection" and none["options"] == 0
        assert none["selected_trip_id"] is none["boarding_time"] is None
        recovered, exhausted = report["retry_diagnostics"][2*i:2*i+2]
        assert recovered["scheduled_gaps_seconds"] == [120, 150]
        assert exhausted["scheduled_gaps_seconds"] == [59] and exhausted["native_path_count"] == 0
        first, second = recovered["identity_bindings"]
        assert first["original_service_date"] == day
        assert second["original_trip_id"] == "INTERSTOP_BC_120" and second["trip_index"] == 0
        assert second["projected_trip_id"] == "HRP_20261014_INTERSTOP_BC_120"
    saved = deepcopy(report)
    assert oracle.validate_isolation(report) == [] and report == saved


def _fails(report):
    report.update(query_isolation_verified=True, controls_checked=12, recovered_options=76)
    assert oracle.validate_isolation(report)
    assert report["query_isolation_verified"] is False
    assert report["decisions"] == report["retry_diagnostics"] == []
    assert report["controls_checked"] == report["recovered_options"] == report["retries_checked"] == 0


@pytest.mark.parametrize("key,value", [
    ("networks_attempted", 12), ("queries_attempted", 8), ("scenario_copies_attempted", 4.0),
    ("control_queries_attempted", 11), ("native_queries_attempted", 12), ("walking_queries_attempted", 49),
    ("retry_model", "one_fresh_synthetic_network_excluding_refused_trip"), ("retry_triggers", []),
    ("native_transit_router_modified", True), ("production_correction", True), ("fixed_artificial_access_egress_costs", True),
    ("explicit_egress_pad_seconds", 0), ("queries", []), ("retries", []), ("projections", {}),
    ("status", "passed"), ("status", "failed"), ("error", "aborted"), ("problems", ["partial"]),
    ("routing_ready", True), ("engine", None), ("temporary_workspace_removed", False),
])
def test_reject_wrong_experiment_or_missing_evidence(report, key, value):
    report[key] = value
    _fails(report)


@pytest.mark.parametrize("key", list(oracle.ISOLATION))
def test_require_all_identity_checks_and_control_order(report, key):
    audit = report["retries"][-1]["isolation"]
    audit[key] = list(reversed(audit[key])) if key == "control_phases" else 1
    _fails(report)


@pytest.mark.parametrize("path,value", [
    (("itinerary_adapter", "legs_snapshotted"), 40), (("walking_correction", "origin", "reverse_states_rebuilt"), 36),
    (("walking_correction", "origin", "routers_created"), 82),
    (("walking_correction", "geometry", "segments_constructed"), 105),
    (("engine", "max_heap_bytes"), True), (("engine", "java_version"), "17.0"),
    (("queries", 0, "boarding_assessment", "outcome"), "accepted"),
    (("queries", 0, "boarding_assessment", "rejections"), []),
    (("projections", "mixed_tight", "instances", 11, "projected_departures", 0), 91418),
    (("retries", 0, "id"), "mixed_valid"), (("retries", 2, "id"), "mixed_tight"),
    (("retries", 3, "excluded_scoped_trip_id"), "projected-same_day_none.gtfs:HRP_20261014_INTERSTOP_BC_59"),
    (("retries", 0, "excluded_scoped_trip_id"), "HRP_20261014_INTERSTOP_BC_60"),
    (("retries", 0, "excluded_scoped_trip_id"), "projected-mixed_tight_retry.gtfs:HRP_20261014_INTERSTOP_BC_60"),
    (("retries", 0, "unexpected"), True), (("retries", 0, "controls"), []),
    (("retries", 1, "controls", 1, "base_id"), "mixed_tight"), (("retries", 1, "controls", 0, "paths"), True),
    (("retries", 1, "controls", 2, "paths"), 0), (("retries", 3, "controls", 1, "paths"), 2),
])
def test_reject_invalid_scope_pairings_or_different_controls(report, path, value):
    declared.previous._change(report, path, value)
    _fails(report)


@pytest.mark.parametrize("path,value", [
    (("id",), "mixed_tight_retry"), (("native_catalog_before", "schedules", 1, "trip_index"), 1),
    (("native_catalog_before", "schedules", 2, "scoped_trip_id"), "other:HRP_20261014_INTERSTOP_BC_150"),
    (("native_catalog_after", "schedules", 1, "trip_id"), "HRP_20261014_INTERSTOP_BC_60"),
    (("native_catalog_after", "schedules", 2, "arrivals", 1), 91718), (("active_service_bits",), [1]),
    (("native_control", "samples", 0, "chains", 0, 3, "trip"), 1),
    (("native_control", "samples", 0, "chains", 0, 3, "board_time"), 91327),
    (("native_control", "samples", 0, "chains"), []), (("walking_index", "network_unchanged"), False),
    (("walking_controls", 2, "rows", 0, "travel_time_seconds"), 666.0),
    (("boarding_assessment", "outcome"), "rejected"), (("boarding_assessment", "corrected_rows"), []),
    (("boarding_assessment", "corrected_rows", 3, "wait_time_seconds"), 121.0),
    (("boarding_assessment", "raw_leg_extras", 1, "feed"), "projected-mixed_tight_retry.gtfs"),
    (("boarding_assessment", "corrected_rows", 4, "departure_time"), "2026-10-14T01:28:07"),
])
def test_retry_revalidates_complete_timetable_native_chain_and_copies(report, path, value):
    declared.previous._change(report["retries"][0]["query"], path, value)
    _fails(report)


def test_retry_cannot_change_the_departure_grid_even_for_no_path(report):
    samples = report["retries"][1]["query"]["native_control"]["samples"]
    samples[-1]["departure_seconds"] = samples[-2]["departure_seconds"] + 2
    samples[-1]["derived_civil_departure"] = (
        declared.previous.ANCHOR + timedelta(seconds=samples[-1]["departure_seconds"])).isoformat()
    _fails(report)
    assert report["cases_passed"] == 8


def test_malformed_reports():
    for value in (None, [], 42, {"status": "completed"}):
        assert oracle.validate_isolation(value)
