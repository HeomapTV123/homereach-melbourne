"""Verify final choices on declared samples, without importing an R5 runtime."""
from copy import deepcopy
from datetime import timedelta
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import routing_alternatives_oracle as oracle
import test_routing_alternatives_native as declared
import test_routing_boarding_boundary_oracle as previous


@pytest.fixture(scope="module")
def inventory(tmp_path_factory):
    report = previous.original.make_report(tmp_path_factory.mktemp("first"))
    report.update(queries=[], projections={}, retry_triggers=[], networks_attempted=12, queries_attempted=12,
                  native_queries_attempted=12, walking_queries_attempted=48,
                  explicit_egress_pad_seconds=60, boarding_model="post_serialization_whole_query",
                  retry_model="one_fresh_synthetic_network_excluding_refused_trip")
    for case, gap in zip(oracle.native.CASES, declared.CHOICES, strict=True):
        name = case["id"]
        query = declared.declared_query(case)
        audit = previous._assessment(query, 61 if gap == 120 else gap or 59)
        if gap == 120:
            audit["corrected_rows"][3]["wait_time_seconds"] = 120.0
            audit["modifications"][0].update(raw_bus_wait_seconds=121.0, corrected_bus_wait_seconds=120.0)
        query["boarding_assessment"] = audit
        report["queries"].append(query)
        report["projections"][name] = declared.fixture.expected_ledger(name)
        if name.endswith("_retry"):
            report["retry_triggers"].append({"first_id": name.removesuffix("_retry"), "retry_id": name,
                                             "excluded_projected_trip_id": "HRP_20261014_INTERSTOP_BC_60"})
    report["itinerary_adapter"]["legs_snapshotted"] = 50
    report["walking_correction"]["origin"].update(
        routers_created=82, states_registered=82, origins_initialized=82, reverse_states_rebuilt=24)
    report["walking_correction"]["geometry"]["segments_constructed"] = 82
    return report


@pytest.fixture
def report(inventory):
    return deepcopy(inventory)


def test_replay_derives_all_eight_choices_and_keeps_evidence(report, inventory):
    report.update(decisions=[False], cases_passed=-1, recovered_options=1000, retries_checked=99)
    assert oracle.validate_alternatives(report) == []
    assert all(report[key] == inventory[key] for key in inventory)
    assert report["cases_passed"] == report["native_cases_passed"] == report["physical_cases_passed"] == 12
    assert report["alternatives_verified"] is True
    assert report["native_samples"] == 720
    assert report["options_checked"] == report["native_paths"] == 10
    assert (report["accepted_options"], report["rejected_options"]) == (6, 4)
    assert (report["retries_checked"], report["recovered_options"], report["no_feasible_cases"]) == (4, 2, 2)
    for offset, day in ((0, "2026-10-13"), (4, "2026-10-14")):
        found, valid, none, skip = report["decisions"][offset:offset + 4]
        assert found["outcome"] == "recovered" and found["first_trip_id"] == "INTERSTOP_BC_60"
        assert found["selected_trip_id"] == "INTERSTOP_BC_120"
        assert found["boarding_time"] == "2026-10-14T01:23:07"
        assert valid["outcome"] == skip["outcome"] == "accepted_first_search"
        assert valid["retry_id"] is skip["retry_id"] is None
        assert valid["selected_trip_id"] == "INTERSTOP_BC_61"
        assert skip["selected_trip_id"] == "INTERSTOP_BC_120"
        assert none["outcome"] == "no_feasible_connection" and none["options"] == 0
        assert none["selected_trip_id"] is none["boarding_time"] is None
        for item in report["case_diagnostics"][offset // 4 * 6:offset // 4 * 6 + 6]:
            if item["native_path_count"]:
                ab, bc = item["identity_bindings"]
                assert ab["original_service_date"] == day
                assert bc["original_trip_id"] == item["selected_trip_id"]
                assert bc["projected_trip_id"] == "HRP_20261014_" + bc["original_trip_id"]
    replay = deepcopy(report)
    assert oracle.validate_alternatives(replay) == [] and replay == report


def _fails(report):
    assert oracle.validate_alternatives(report)
    assert report["alternatives_verified"] is False and report["decisions"] == []
    assert report["recovered_options"] == report["retries_checked"] == 0


@pytest.mark.parametrize("field,value", [
    ("networks_attempted", 11), ("native_queries_attempted", 12.0), ("walking_queries_attempted", 47),
    ("queries_attempted", 0), ("explicit_egress_pad_seconds", 0), ("native_transit_router_modified", True),
    ("fixed_artificial_access_egress_costs", True), ("retry_model", "move_the_bus"),
    ("problems", 0), ("protected_inputs_unchanged", False), ("temporary_workspace_removed", False),
    ("production_correction", True), ("routing_ready", True), ("real_project_datasets_read", 1),
    ("melbourne_journeys_computed", 1), ("status", "failed"), ("error", "aborted"), ("problems", ["partial"]),
    ("queries", []), ("projections", {}), ("retry_triggers", []), ("engine", None),
])
def test_wrong_scope_fails_closed(report, field, value):
    report[field] = value
    _fails(report)


@pytest.mark.parametrize("path,value", [
    (("itinerary_adapter", "legs_snapshotted"), 49),
    (("walking_correction", "origin", "reverse_states_rebuilt"), 23),
    (("walking_correction", "origin", "routers_created"), 81),
    (("walking_correction", "geometry", "segments_constructed"), 87),
    (("engine", "max_heap_bytes"), True), (("engine", "jvm_started"), 1),
    (("engine", "sha256"), "c" * 64), (("engine", "java_version"), "17.0"),
    (("engine", "rasterio_imported"), ""), (("engine", "python_routing_jobs"), 2),
    (("retry_triggers", 0, "first_id"), "same_day_tight"),
    (("retry_triggers", 2, "retry_id"), "mixed_tight_retry"),
    (("retry_triggers", 3, "excluded_projected_trip_id"), "HRP_20261014_INTERSTOP_BC_59"),
])
def test_wrong_counters_runtime_or_pairing(report, path, value):
    declared.previous._change(report, path, value)
    _fails(report)


@pytest.mark.parametrize("case_id,path,value", [
    (0, ("case_id",), "mixed_none"), (0, ("outcome",), "accepted"), (0, ("raw_options",), True),
    (0, ("rejections",), []), (0, ("rejections", 0, "option"), False),
    (0, ("rejections", 0, "reason"), "different error"), (0, ("corrected_rows",), [{}]),
    (0, ("planner_bindings_unchanged",), False), (1, ("request_unchanged",), 1),
    (1, ("original_trips_unchanged",), False), (1, ("serialized_rows_match_cache",), False),
    (1, ("chronology_source_sha256",), "a" * 64), (1, ("upstream_source_sha256",), {}),
    (1, ("raw_leg_extras", 3, "feed"), "projected-mixed_tight.gtfs"),
    (1, ("corrected_leg_extras", 2, "arrival_time"), "2026-10-14T01:21:06"),
    (1, ("corrected_rows", 3, "departure_time"), "2026-10-14T01:23:37"),
    (1, ("corrected_rows", 3, "wait_time_seconds"), 121.0),
    (1, ("corrected_rows", 2, "travel_time_seconds"), 666.0),
    (1, ("corrected_rows", 3, "route_id"), "other"),
    (1, ("modifications", 0, "raw_bus_wait_seconds"), 120.0),
    (1, ("corrected_rows",), []), (2, ("modifications",), []), (2, ("unexpected",), 1),
    (4, ("outcome",), "rejected"), (4, ("rejections",), [{}]), (5, ("native_transfer_seconds",), 667),
])
def test_refusals_and_accepted_copies_require_precise_records(report, case_id, path, value):
    declared.previous._change(report["queries"][case_id]["boarding_assessment"], path, value)
    _fails(report)
    detail = report["case_diagnostics"][case_id]
    assert detail["native_status"] == "passed" and detail["physical_status"] == "failed"


@pytest.mark.parametrize("segment,field,value", [
    (1, "travel_time_seconds", 300.0000000000001), (1, "wait_time_seconds", 261.0000000000001),
    (0, "departure_time", "2026-10-14T01:00:26"), (1, "route_id", "other"), (2, "distance_m", 667.0),
    (2, "wait_time_seconds", 60.0), (2, "departure_time", "2026-10-14T01:10:59"),
    (3, "departure_time", "2026-10-14T01:23:07"), (3, "wait_time_seconds", 60.0),
    (4, "departure_time", "2026-10-14T01:28:07.100000"),
])
def test_even_rejected_originals_must_match_native_path(report, segment, field, value):
    report["queries"][0]["rows"][segment][field] = value
    _fails(report)


def test_retry_must_preserve_even_unroutable_departure_samples(report):
    # A different time that still misses the first bus passes per-query
    # validation but cannot establish a like-for-like exclusion experiment.
    samples = report["queries"][1]["native_control"]["samples"]
    sample = samples[-1]
    sample["departure_seconds"] = samples[-2]["departure_seconds"] + 2
    sample["derived_civil_departure"] = (
        declared.previous.ANCHOR + timedelta(seconds=sample["departure_seconds"])).isoformat()
    _fails(report)
    assert report["cases_passed"] == 12


def test_malformed_report_types():
    for value in (None, [], 42, {"status": "completed"}):
        assert oracle.validate_alternatives(value)
