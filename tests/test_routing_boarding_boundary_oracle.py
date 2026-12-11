"""Exercise the physical check without importing native packages or Linux evidence.

One declared feasible departure per positive native case avoids treating the
38 options observed in one real run as a fixed acceptance criterion.
"""
from copy import deepcopy
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import routing_boarding_boundary_oracle as oracle
import test_routing_boarding_boundary_native as declared
import test_routing_interstop_chronology_oracle as chronology
import test_routing_interstop_transfer_oracle as original


CHRONOLOGY = "d1a99703133f707fa0f40501389393b17bb01aaabf8c7c6784fb9dbc0c02f3a1"
REASON = ("Physical transfer violates strict 60-second boarding slack"
          "; no itinerary is filtered or rescheduled.")


def _attributes(rows, name):
    values = chronology._extras(rows)
    for value in values:
        if value["feed"]:
            value["feed"] = f"projected-{name}.gtfs"
    return values


def _assessment(query, gap):
    rows, name = query["rows"], query["id"]
    accepted, changes, refused = [], [], []
    if gap == 60:
        refused.append({"option": 0, "reason": REASON})
    if gap == 61:
        accepted = deepcopy(rows)
        accepted[2].update(departure_time="2026-10-14T01:10:00", wait_time_seconds=0.0)
        accepted[3]["wait_time_seconds"] = 61.0
        changes.append({
            "option": 0, "raw_transfer_departure": "2026-10-14T01:11:00",
            "corrected_transfer_departure": "2026-10-14T01:10:00",
            "raw_transfer_arrival": "2026-10-14T01:22:07",
            "corrected_transfer_arrival": "2026-10-14T01:21:07",
            "raw_transfer_wait_seconds": 59.0, "corrected_transfer_wait_seconds": 0.0,
            "raw_bus_wait_seconds": 62.0, "corrected_bus_wait_seconds": 61.0,
            "physical_transfer_seconds": 667.0, "native_transfer_seconds": 666,
        })
    return {
        "case_id": name, "outcome": {59: "no_native_path", 60: "rejected", 61: "accepted"}[gap],
        "raw_options": int(gap != 59), "native_transfer_seconds": 666,
        "raw_leg_extras": _attributes(rows, name), "corrected_leg_extras": _attributes(accepted, name),
        "rejections": refused, "modifications": changes, "corrected_rows": accepted,
        "original_trips_unchanged": True, "serialized_rows_match_cache": True,
        "request_unchanged": True, "planner_bindings_unchanged": True,
        "chronology_source_sha256": CHRONOLOGY, "upstream_source_sha256": deepcopy(chronology.SOURCE_HASHES),
    }


@pytest.fixture(scope="module")
def inventory(tmp_path_factory):
    report = original.make_report(tmp_path_factory.mktemp("earlier"))
    queries, projections = declared.declarations(tmp_path_factory.mktemp("boarding"))
    for query, gap in zip(queries, [59, 60, 61] * 2, strict=True):
        query["boarding_assessment"] = _assessment(query, gap)
    report.update(queries=queries, projections=projections, networks_attempted=6, queries_attempted=6,
                  native_queries_attempted=6, walking_queries_attempted=24,
                  explicit_egress_pad_seconds=60, boarding_model="post_serialization_whole_query")
    report["itinerary_adapter"]["legs_snapshotted"] = 20
    report["walking_correction"]["origin"].update(
        routers_created=40, states_registered=40, origins_initialized=40, reverse_states_rebuilt=12)
    report["walking_correction"]["geometry"]["segments_constructed"] = 40
    return report


@pytest.fixture
def report(inventory):
    return deepcopy(inventory)


def _fails(report, case=None):
    issues = oracle.validate_boarding_boundary(report)
    assert issues and report["cases_passed"] < 6
    assert report["boarding_boundary_verified"] is False
    if case is not None:
        detail = report["case_diagnostics"][case]
        assert detail["native_status"] == "passed"
        assert detail["physical_status"] == "failed" and detail["problems"]
        assert any(problem.startswith(detail["id"] + ": ") for problem in issues)


def test_complete_replay_including_physical_refusals(report, inventory):
    report.update(accepted_options=99, cases_passed=-1, case_diagnostics=[{}])
    assert oracle.validate_boarding_boundary(report) == []
    assert report["queries"] == inventory["queries"]
    assert report["projections"] == inventory["projections"]
    assert report["boarding_boundary_verified"] is True
    assert report["cases_passed"] == report["native_cases_passed"] == report["physical_cases_passed"] == 6
    assert report["native_samples"] == 360
    assert report["native_paths"] == report["options_checked"] == 4
    assert report["accepted_options"] == report["rejected_options"] == report["no_native_path_cases"] == 2
    cases = report["case_diagnostics"]
    assert [d["outcome"] for d in cases] == ["no_native_path", "rejected", "accepted"] * 2
    assert [d["physical_boarding_allowed"] for d in cases] == [False, False, True] * 2
    for d in cases:
        assert d["native_gap_seconds"] == d["physical_gap_seconds"] + 1
        assert len(d["identity_bindings"]) == d["options_checked"] * 2
        assert len(d["original_duration_accounts"]) == d["options_checked"]
        assert len(d["accepted_duration_accounts"]) == d["accepted_options"]
        assert all(a["accounted_minus_elapsed_seconds"] == 60 for a in d["original_duration_accounts"])
        assert all(a["accounted_minus_elapsed_seconds"] == 0 for a in d["accepted_duration_accounts"])
    saved = deepcopy(report)
    assert oracle.validate_boarding_boundary(report) == [] and report == saved


@pytest.mark.parametrize("key,value", [
    ("status", "failed"), ("error", ""), ("problems", ["earlier failure"]),
    ("networks_attempted", 5), ("native_queries_attempted", 0), ("queries_attempted", 7),
    ("walking_queries_attempted", 23), ("native_transit_router_modified", True),
    ("fixed_artificial_access_egress_costs", True), ("explicit_egress_pad_seconds", 0),
    ("boarding_model", "filter_options"), ("request_source_sha256", {}),
    ("transfer_source_sha256", {}), ("routing_ready", True), ("production_correction", True),
    ("synthetic_fixture_only", False), ("real_project_datasets_read", False),
    ("melbourne_journeys_computed", 1), ("protected_inputs_unchanged", False),
    ("temporary_workspace_removed", False), ("case_definitions", []), ("stage", "real"),
    ("queries", {}), ("projections", []), ("engine", None),
])
def test_scope_cannot_be_overridden_by_totals(report, key, value):
    report.update(cases_passed=6, boarding_boundary_verified=True)
    report[key] = value
    _fails(report)


@pytest.mark.parametrize("path,value", [
    (("engine", "r5py"), "1.1.6"), (("engine", "java_version"), "22.0.0"),
    (("engine", "max_heap_bytes"), True), (("engine", "max_heap_bytes"), 2**31),
    (("engine", "classpath_verified"), False), (("engine", "python_routing_jobs"), True),
    (("itinerary_adapter", "restored"), False), (("itinerary_adapter", "legs_snapshotted"), 10),
    (("walking_correction", "origin", "routers_created"), 39),
    (("walking_correction", "origin", "reverse_states_rebuilt"), 10),
    (("walking_correction", "geometry", "segments_constructed"), 38),
    (("walking_correction", "origin", "helper_loader_closed"), False),
    (("walking_correction", "geometry", "native_costs_preserved"), False),
])
def test_runtime_and_counters(report, path, value):
    item = report
    for key in path[:-1]:
        item = item[key]
    item[path[-1]] = value
    _fails(report)


@pytest.mark.parametrize("case", range(6))
def test_no_case_can_be_substituted(report, case):
    report["queries"][case] = deepcopy(report["queries"][(case + 3) % 6])
    _fails(report)


@pytest.mark.parametrize("case", [0, 1, 2])
@pytest.mark.parametrize("key,value", [
    ("upstream_source_sha256", {}), ("chronology_source_sha256", "0" * 64), ("raw_options", True),
    ("request_unchanged", 1), ("planner_bindings_unchanged", False), ("original_trips_unchanged", False),
    ("serialized_rows_match_cache", False), ("native_transfer_seconds", 667), ("outcome", "unknown"),
    ("case_id", "alternate"), ("unaudited", []), ("corrected_rows", None),
])
def test_physical_audit_always_required(report, case, key, value):
    report["queries"][case]["boarding_assessment"][key] = value
    _fails(report, case)


@pytest.mark.parametrize("case", [1, 2, 4, 5])
@pytest.mark.parametrize("segment,key,value", [
    (0, "departure_time", "2026-10-14T01:00:28"), (0, "segment", False),
    (1, "route_id", "INTERSTOP_ROUTE_BC"), (1, "wait_time_seconds", 1.0),
    (2, "departure_time", "2026-10-14T01:10:00"), (2, "travel_time_seconds", 666.0),
    (2, "wait_time_seconds", 60.0), (2, "distance_m", 667.0), (2, "geometry", {}),
    (3, "wait_time_seconds", 1.0), (3, "departure_time", "2026-10-14T01:22:07.000005"),
    (3, "start_stop_id", "INTERSTOP_B_IN"), (4, "wait_time_seconds", 60.0),
    (4, "distance_m", float("inf")),
])
def test_raw_options_are_checked_even_if_rejected(report, case, segment, key, value):
    report["queries"][case]["rows"][segment][key] = value
    _fails(report, case)


@pytest.mark.parametrize("case", [1, 4])
@pytest.mark.parametrize("ledger", [[], [{"option": 0, "reason": "unknown"}],
    [{"option": False, "reason": REASON}], [{"option": 0, "reason": REASON}] * 2])
def test_equality_requires_the_precise_refusal_for_each_option(report, case, ledger):
    report["queries"][case]["boarding_assessment"]["rejections"] = ledger
    _fails(report, case)


def test_no_path_cannot_fabricate_a_physical_rejection(report):
    report["queries"][0]["boarding_assessment"]["rejections"] = [{"option": 0, "reason": REASON}]
    _fails(report, 0)


def test_equality_must_not_publish_any_copy(report):
    query = report["queries"][1]
    query["boarding_assessment"].update(corrected_rows=deepcopy(query["rows"]),
                                       corrected_leg_extras=_attributes(query["rows"], query["id"]))
    _fails(report, 1)


@pytest.mark.parametrize("case", [1, 2])
def test_no_silent_filtering_even_with_rewritten_totals(report, case):
    q = report["queries"][case]
    q["rows"] = []
    q["boarding_assessment"] = _assessment(q, 59)
    report["itinerary_adapter"]["legs_snapshotted"] -= 5
    report["walking_correction"]["geometry"]["segments_constructed"] -= 1
    for key in ("routers_created", "states_registered", "origins_initialized"):
        report["walking_correction"]["origin"][key] -= 1
    _fails(report, case)


@pytest.mark.parametrize("collection,index,key,value", [
    ("corrected_rows", 0, "option", 1), ("corrected_rows", 1, "agency_id", None),
    ("corrected_rows", 2, "departure_time", "2026-10-14T01:10:01"),
    ("corrected_rows", 2, "travel_time_seconds", 666.0), ("corrected_rows", 3, "wait_time_seconds", 62.0),
    ("corrected_rows", 4, "departure_time", "2026-10-14T01:27:08"),
    ("corrected_leg_extras", 2, "arrival_time", "2026-10-14T01:22:07"),
    ("raw_leg_extras", 1, "feed", "projected-mixed_gap_60.gtfs"),
    ("raw_leg_extras", 2, "class_name", "TransitLeg"),
    ("modifications", 0, "physical_transfer_seconds", 666.0),
    ("modifications", 0, "corrected_bus_wait_seconds", 60.0),
])
def test_acceptance_is_limited_to_the_reviewed_changes(report, collection, index, key, value):
    report["queries"][2]["boarding_assessment"][collection][index][key] = value
    _fails(report, 2)


@pytest.mark.parametrize("name", ["raw_leg_extras", "corrected_rows", "corrected_leg_extras", "modifications"])
def test_incomplete_accepted_evidence(report, name):
    report["queries"][5]["boarding_assessment"][name].pop()
    _fails(report, 5)


@pytest.mark.parametrize("payload", [None, [], 0, "passed", {}])
def test_malformed_outer_report_fails(payload):
    assert oracle.validate_boarding_boundary(payload)
