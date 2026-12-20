"""Literal loop-visit expectations and mutation tests of actual native evidence.

The report fixture always reads a native capture; it never constructs expected
native paths with the fixture or adapter. Its optional environment override
allows the same tests to review a scratch capture before publication.
"""
from copy import deepcopy
import ast
import importlib
import json
import os
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = Path(os.environ.get("HOMEREACH_LOOP_VISITS_ORACLE_REPORT",
    ROOT / "docs/evidence/routing_loop_visits_linux_2026-12-20.json"))
FAMILIES = ("mixed", "same_day")
VARIANTS = ("open", "late_pickup", "late_dropoff", "stay_aboard", "no_pickup")
OFFSETS = (4, 11, 16, 20, 27, 31, 39, 43, 50, 55, 62, 69, 77, 81, 88, 96, 103, 111, 117, 121,
    127, 130, 136, 144, 151, 157, 162, 168, 171, 178, 184, 189, 192, 197, 201, 205, 213, 221,
    229, 233, 241, 247, 254, 257, 263, 267, 270, 276, 282, 288, 296, 301, 305, 312, 320, 327, 334, 342, 349, 357)
PHYSICAL_TOTALS = dict(native_samples=600, unfiltered_candidate_options=3250,
    excluded_options=1690, candidate_options=1560, candidate_legs=7800, final_options=304,
    no_path_samples=296, selected_late_boardings=76, selected_late_alightings=228, selected_loop_journeys=152)
# Reviewed after the first complete native probe: each feasible sample keeps
# the early available feeder and raw interval multiplicities 1, 2, 2.
EXPECTED_TOTALS = dict(PHYSICAL_TOTALS, native_options=1900, native_unique_options=1140,
    native_duplicate_options=760, native_permitted_options=988, native_forbidden_options=912,
    added_options=1028, selected_timetable_options=152)
DERIVED = ("native_samples", "native_options", "native_unique_options", "native_duplicate_options",
    "native_permitted_options", "native_forbidden_options", "unfiltered_candidate_options", "excluded_options",
    "candidate_options", "candidate_legs", "added_options", "final_options", "no_path_samples",
    "selected_timetable_options", "selected_late_boardings", "selected_late_alightings", "selected_loop_journeys",
    "loop_visits_verified", "native_stop_permissions_respected", "native_duplicate_paths_observed",
    "cases_passed", "case_diagnostics")


@pytest.fixture(scope="module")
def oracle():
    with pytest.MonkeyPatch.context() as patches:
        patches.syspath_prepend(str(ROOT / "scripts"))
        yield importlib.import_module("routing_loop_visits_oracle")


@pytest.fixture(scope="module")
def evidence(oracle):
    assert EVIDENCE.is_file(), "A fresh loop-visit native capture is required: " + str(EVIDENCE)
    report = json.loads(EVIDENCE.read_bytes())
    assert report["status"] == "passed" and report["loop_visits_verified"] is True
    baseline = deepcopy(report)
    assert oracle.validate_loop_visits(baseline) == []
    assert baseline == report, "Mutation tests require independently verified, replayable native evidence."
    return report


def _query(report, variant="open", family="mixed"):
    return next(query for query in report["queries"] if query["id"] == family + "_" + variant)


def _onward(collection):
    return next(row for row in collection if row["route_id"].endswith("ONWARD"))


def _reject(oracle, report):
    problems = oracle.validate_loop_visits(report)
    assert problems
    assert report["loop_visits_verified"] is False
    assert report["native_stop_permissions_respected"] is False
    return problems


def _candidate(query, board=1, alight=4):
    return next(row for row in query["candidates"]
                if row["board_stop_positions"][1] == board and row["alight_stop_positions"][1] == alight)


def _raw_chain(query, board=3, alight=4):
    return next(chain for chain in query["native_control"]["samples"][0]["chains"]
                if (chain[3]["board_stop_position"], chain[3]["alight_stop_position"]) == (board, alight))


def test_oracle_only_imports_standard_library_and_frozen_independent_oracles():
    tree = ast.parse((ROOT / "scripts/routing_loop_visits_oracle.py").read_text())
    imports = {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    imports.update(alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names)
    allowed = {"__future__", "collections", "copy", "datetime", "hashlib", "json", "math",
               "routing_stop_permissions_oracle", "routing_transfer_positions_oracle"}
    assert imports <= allowed
    assert {"routing_stop_permissions_oracle", "routing_transfer_positions_oracle"} <= imports
    assert not any(isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                   and node.func.id in ("__import__", "exec", "eval") for node in ast.walk(tree))


@pytest.mark.parametrize("family", FAMILIES)
def test_literal_six_visit_ledger_covers_all_original_dates_and_clocks(oracle, family):
    ledger = oracle.expected_instances(family)
    assert len(ledger) == 12 and sum(row["active"] for row in ledger) == 3
    onward = [row for row in ledger if row["original_route_id"].endswith("ONWARD")]
    assert [row["original_service_date"] for row in onward] == ["2026-10-12", "2026-10-13", "2026-10-14", "2026-10-15"]
    for row in onward:
        assert row["original_stop_ids"] == ["INTERSTOP_" + stop for stop in ("B_IN", "B_OUT", "D", "B_OUT", "D", "C")]
        assert row["original_arrivals"] == [3300, 4920, 5228, 5328, 5448, 5538]
        assert row["original_departures"] == [3300, 4987, 5258, 5388, 5478, 5538]
        assert row["civil_arrivals"][4] == row["original_service_date"] + "T01:30:48"
        if row["active"]:
            assert row["projected_arrivals"] == [89700, 91320, 91628, 91728, 91848, 91938]
            assert row["projected_departures"] == [89700, 91387, 91658, 91788, 91878, 91938]
        else:
            assert row["projected_arrivals"] is None and row["projected_departures"] is None


@pytest.mark.parametrize("family", FAMILIES)
def test_literal_forward_intervals_keep_both_feeders_and_strict_minute_boundaries(oracle, family):
    active = [row for row in oracle.expected_instances(family) if row["active"]]
    egress = {"INTERSTOP_D": 364, "INTERSTOP_C": 304}
    counts, feeder_count = [], {}
    for offset in OFFSETS:
        choices = oracle.feasible_journeys(90000 + offset, active, egress)
        intervals = [(choice[2], choice[3]) for choice in choices]
        counts.append(len(choices))
        assert set(intervals) <= {(1, 2), (1, 4), (1, 5), (3, 4), (3, 5)}
        for first, _, _, _ in choices:
            feeder_count[first["original_trip_id"]] = feeder_count.get(first["original_trip_id"], 0) + 1
    assert counts == [10] * 27 + [5] * 11 + [0] * 22
    assert sum(counts) == 325
    assert sorted(feeder_count.values()) == [135, 190]
    assert len(oracle.feasible_journeys(90167, active, egress)) == 10
    assert len(oracle.feasible_journeys(90168, active, egress)) == 5
    assert len(oracle.feasible_journeys(90227, active, egress)) == 5
    assert oracle.feasible_journeys(90228, active, egress) == []


def test_all_twenty_two_fields_replay_exactly_without_changing_raw_evidence(oracle, evidence):
    report = deepcopy(evidence)
    assert len(DERIVED) == 22 and set(DERIVED) == set(oracle.DERIVED_FIELDS)
    for field in DERIVED:
        report.pop(field)
    assert oracle.validate_loop_visits(report) == []
    assert report == evidence
    assert {field: report[field] for field in EXPECTED_TOTALS} == EXPECTED_TOTALS
    assert report["cases_passed"] == 10
    assert report["loop_visits_verified"] is True
    assert report["native_stop_permissions_respected"] is False
    assert report["native_duplicate_paths_observed"] is True
    assert len(report["fixture_sha256"]) == 23 and len(report["execution_source_sha256"]) == 108
    assert sum(len(ledger["instances"]) for ledger in report["projections"].values()) == 120
    assert sum(ride["active"] for ledger in report["projections"].values() for ride in ledger["instances"]) == 30


def test_parent_fingerprint_flags_and_oracle_fields_replay_independently(oracle, evidence):
    runner = importlib.import_module("run_routing_loop_visits_test")
    report = deepcopy(evidence)
    for field in DERIVED:
        report[field] = "untrusted claim"
    report["input_fingerprints_verified"] = report["source_fingerprints_verified"] = False
    assert runner._check_parent_bindings(report) == []
    assert oracle.validate_loop_visits(report) == []
    assert report == evidence


def test_every_raw_sample_preserves_the_source_reviewed_duplicate_visit_inventory(evidence):
    for query in evidence["queries"]:
        samples = query["native_control"]["samples"]
        assert [sample["departure_seconds"] for sample in samples] == [90000 + offset for offset in OFFSETS]
        for index, sample in enumerate(samples):
            chains = sample["chains"]
            assert len(chains) == (5 if index < 38 else 0)
            if chains:
                assert [chain[1]["trip"] for chain in chains] == [0 if index < 27 else 1] * 5
                assert [(chain[3]["board_stop_position"], chain[3]["alight_stop_position"]) for chain in chains] == [
                    (1, 2), (3, 4), (3, 4), (3, 5), (3, 5)]


@pytest.mark.parametrize("variant,forbidden,added,timetable_winners", [
    ("open", 0, 211, 0), ("late_pickup", 38, 54, 0), ("late_dropoff", 38, 184, 38),
    ("stay_aboard", 190, 65, 38), ("no_pickup", 190, 0, 0),
])
def test_native_duplicates_remain_distinct_from_logical_added_choices(evidence, variant, forbidden, added, timetable_winners):
    for family in FAMILIES:
        result = next(row for row in evidence["case_diagnostics"] if row["id"] == family + "_" + variant)
        assert result["native_options"] == 190 and result["native_unique_options"] == 114
        assert result["native_duplicate_options"] == 76
        assert result["native_forbidden_options"] == forbidden
        assert result["native_permitted_options"] == 190 - forbidden
        assert result["added_options"] == added
        assert result["selected_timetable_options"] == timetable_winners


@pytest.mark.parametrize("variant,count,excluded,late_board,late_alight,loops", [
    ("open", 325, 0, 0, 0, 0), ("late_pickup", 130, 195, 38, 38, 0),
    ("late_dropoff", 260, 65, 0, 38, 38), ("stay_aboard", 65, 260, 0, 38, 38),
    ("no_pickup", 0, 325, 0, 0, 0),
])
def test_each_variant_has_literal_physical_counts(oracle, evidence, variant, count, excluded, late_board, late_alight, loops):
    for family in FAMILIES:
        query = _query(evidence, variant, family)
        active = oracle._projection(query["id"], family, evidence["projections"][query["id"]])
        result = oracle._query(query, active)
        assert result["unfiltered_candidate_options"] == 325
        assert result["candidate_options"] == count and result["candidate_legs"] == 5 * count
        assert result["excluded_options"] == excluded
        assert result["final_options"] == (38 if count else 0)
        assert result["no_path_samples"] == (22 if count else 60)
        assert result["selected_late_boardings"] == late_board
        assert result["selected_late_alightings"] == late_alight
        assert result["selected_loop_journeys"] == loops


def test_stay_aboard_uses_first_pickup_second_dropoff_and_keeps_all_three_traversals(evidence):
    for family in FAMILIES:
        query = _query(evidence, "stay_aboard", family)
        winner = query["decisions"][0]
        assert winner["board_stop_positions"] == [1, 1] and winner["alight_stop_positions"] == [2, 4]
        assert winner["origin"] == "timetable" and winner["native_path_indices"] == []
        assert winner["arrival_with_pad"] == 92272
        rows = query["rows"][winner["row_start"]:winner["row_start"] + 5]
        assert rows[3]["geometry"] == dict(type="LineString",
            coordinates=[[.018, .018], [.024, .018], [.018, .018], [.024, .018]])
        assert rows[3]["travel_time_seconds"] == 461.0
        assert rows[3]["wait_time_seconds"] == 121.0
        assert rows[3]["departure_time"] == "2026-10-14T01:23:07"
        assert rows[4]["departure_time"] == "2026-10-14T01:31:48"
        assert abs(rows[3]["distance_m"] - 2005.6778887260687) < 1e-6
        permission = _onward(query["stop_permissions_before"])
        assert permission["pickups"][3] == permission["dropoffs"][2] == "NONE"
        assert permission["pickups"][1] == permission["dropoffs"][4] == "SCHEDULED"


@pytest.mark.parametrize("value", ["CALL_AGENCY", "COORDINATE_WITH_DRIVER", "", "BOGUS", None, 0, False])
def test_even_unused_native_permissions_require_supported_explicit_values(oracle, evidence, value):
    report = deepcopy(evidence)
    query = _query(report)
    _onward(query["stop_permissions_before"])["pickups"][0] = value
    query["stop_permissions_after"] = deepcopy(query["stop_permissions_before"])
    _reject(oracle, report)


@pytest.mark.parametrize("fault", ["after-drift", "collapse-stops", "collapse-permissions", "wrong-visit-rule",
    "missing-pattern", "duplicate-pattern", "added-position", "bool-pattern", "extra-field"])
def test_permission_vectors_retain_every_position_and_source_rule(oracle, evidence, fault):
    report = deepcopy(evidence)
    query = _query(report, "late_pickup")
    row = _onward(query["stop_permissions_before"])
    if fault == "after-drift":
        _onward(query["stop_permissions_after"])["pickups"][3] = "NONE"
    elif fault == "collapse-stops":
        row["stop_ids"], row["stop_indices"] = row["stop_ids"][:3] + row["stop_ids"][5:], row["stop_indices"][:3] + row["stop_indices"][5:]
    elif fault == "collapse-permissions":
        row["pickups"] = row["pickups"][:3] + row["pickups"][5:]
        row["dropoffs"] = row["dropoffs"][:3] + row["dropoffs"][5:]
    elif fault == "wrong-visit-rule":
        row["pickups"][1], row["pickups"][3] = row["pickups"][3], row["pickups"][1]
    elif fault == "missing-pattern":
        query["stop_permissions_before"].pop()
    elif fault == "duplicate-pattern":
        query["stop_permissions_before"][1] = deepcopy(query["stop_permissions_before"][0])
    elif fault == "added-position":
        row["pickups"].append("SCHEDULED")
    elif fault == "bool-pattern":
        row["pattern_index"] = False
    else:
        row["verified"] = True
    if fault != "after-drift":
        query["stop_permissions_after"] = deepcopy(query["stop_permissions_before"])
    _reject(oracle, report)


@pytest.mark.parametrize("state,field,value", [(0, "time", 90017), (1, "board_time", 90210),
    (1, "alight_stop_position", 3), (1, "round", True), (2, "time", 91266), (2, "stop", 1),
    (3, "board_time", 91728), (3, "board_stop_position", 1), (3, "alight_stop_position", 2),
    (3, "stop", 3), (4, "time", 92272), (4, "egress_mode", None)])
def test_forbidden_native_paths_still_require_all_five_correct_states(oracle, evidence, state, field, value):
    report = deepcopy(evidence)
    chain = _raw_chain(_query(report, "no_pickup"))
    chain[state][field] = value
    _reject(oracle, report)


@pytest.mark.parametrize("fault", ["missing-duplicate", "extra-duplicate", "hide-all", "replace-visit",
    "replace-feeder", "empty-sample", "over-cap"])
def test_raw_native_paths_keep_reviewed_identities_multiplicities_and_empty_samples(oracle, evidence, fault):
    report = deepcopy(evidence)
    query = _query(report, "no_pickup")
    samples = query["native_control"]["samples"]
    chains = samples[0]["chains"]
    if fault == "missing-duplicate":
        chains.pop()
    elif fault == "extra-duplicate":
        chains.append(deepcopy(chains[-1]))
    elif fault == "hide-all":
        for sample in samples:
            sample["chains"].clear()
        query["native_permission_findings"].clear()
        query["native_identity_groups"].clear()
    elif fault == "replace-visit":
        _raw_chain(query)[3]["board_stop_position"] = 1
    elif fault == "replace-feeder":
        later = next(sample for sample in samples if sample["departure_seconds"] == 90168)
        samples[0]["chains"] = deepcopy(later["chains"])
        for chain in samples[0]["chains"]:
            chain[0]["time"] = 90016
    elif fault == "empty-sample":
        samples.pop()
    else:
        chains.extend(deepcopy(chains[-1]) for _ in range(11))
    _reject(oracle, report)


@pytest.mark.parametrize("collection", ["candidates", "decisions", "excluded_candidates", "native_identity_groups"])
@pytest.mark.parametrize("fault", ["missing-index", "duplicate-index", "wrong-index", "singular-field"])
def test_plural_native_provenance_binds_all_duplicate_indices(oracle, evidence, collection, fault):
    report = deepcopy(evidence)
    query = _query(report, "no_pickup" if collection == "excluded_candidates" else "late_pickup")
    row = next(row for row in query[collection] if len(row["native_path_indices"]) > 1)
    if fault == "missing-index":
        row["native_path_indices"].pop()
    elif fault == "duplicate-index":
        row["native_path_indices"].append(row["native_path_indices"][-1])
    elif fault == "wrong-index":
        row["native_path_indices"][0] = 0
    else:
        row["native_path_index"] = row.pop("native_path_indices")[0]
    _reject(oracle, report)


@pytest.mark.parametrize("fault", ["wrong-departure", "wrong-trip", "wrong-board-visit", "wrong-alight-visit",
    "missing-group", "duplicate-group", "extra-field", "bool-index"])
def test_native_groups_keep_the_full_identity_and_exact_schema(oracle, evidence, fault):
    report = deepcopy(evidence)
    query = _query(report)
    groups = query["native_identity_groups"]
    row = next(row for row in groups if row["board_stop_positions"] == [1, 3])
    if fault == "wrong-departure":
        row["departure_seconds"] += 1
    elif fault == "wrong-trip":
        row["scoped_trip_ids"][0] += "_FOREIGN"
    elif fault == "wrong-board-visit":
        row["board_stop_positions"][1] = 1
    elif fault == "wrong-alight-visit":
        row["alight_stop_positions"][1] = 2
    elif fault == "missing-group":
        groups.pop()
    elif fault == "duplicate-group":
        groups.append(deepcopy(groups[-1]))
    elif fault == "extra-field":
        row["complete"] = True
    else:
        row["native_path_indices"][0] = True
    _reject(oracle, report)


@pytest.mark.parametrize("fault", ["missing-finding", "missing-exclusion", "duplicate-exclusion", "wrong-action",
    "wrong-visit", "wrong-order", "arrival-in-finding", "missing-exclusion-arrival"])
def test_every_raw_finding_and_logical_exclusion_retains_its_complete_action(oracle, evidence, fault):
    report = deepcopy(evidence)
    query = _query(report, "no_pickup")
    findings, exclusions = query["native_permission_findings"], query["excluded_candidates"]
    if fault == "missing-finding":
        findings.pop()
    elif fault == "missing-exclusion":
        exclusions.pop()
    elif fault == "duplicate-exclusion":
        exclusions.append(deepcopy(exclusions[-1]))
    elif fault == "wrong-action":
        findings[0]["violations"][0]["action"] = "dropoff"
    elif fault == "wrong-visit":
        findings[-1]["violations"][0]["stop_position"] = 1
    elif fault == "wrong-order":
        findings[:2] = reversed(findings[:2])
    elif fault == "arrival-in-finding":
        findings[0]["arrival_with_pad"] = exclusions[0]["arrival_with_pad"]
    else:
        exclusions[0].pop("arrival_with_pad")
    _reject(oracle, report)


@pytest.mark.parametrize("fault", ["collapse-loop", "reverse-hops", "union-geometry", "bus-distance", "omit-dwell",
    "wrong-board-clock", "native-transfer-rounding", "no-pad", "double-pad", "row-owner", "orphan-row"])
def test_loop_rows_preserve_order_distance_clock_and_candidate_ownership(oracle, evidence, fault):
    report = deepcopy(evidence)
    query = _query(report)
    candidate = _candidate(query)
    start = candidate["row_start"]
    bus, final = query["rows"][start + 3], query["rows"][start + 4]
    if fault == "collapse-loop":
        bus["geometry"]["coordinates"] = [[.018, .018], [.024, .018]]
    elif fault == "reverse-hops":
        bus["geometry"]["coordinates"].reverse()
    elif fault == "union-geometry":
        bus["geometry"] = dict(type="MultiLineString", coordinates=[[[.018, .018], [.024, .018]]])
    elif fault == "bus-distance":
        bus["distance_m"] = 668.5592962420229
    elif fault == "omit-dwell":
        bus["travel_time_seconds"] -= 60.0
    elif fault == "wrong-board-clock":
        bus["departure_time"] = "2026-10-14T01:22:00"
    elif fault == "native-transfer-rounding":
        query["rows"][start + 2]["travel_time_seconds"] = 666.0
    elif fault == "no-pad":
        final["departure_time"] = "2026-10-14T01:30:48"
    elif fault == "double-pad":
        final["departure_time"] = "2026-10-14T01:32:48"
    elif fault == "row-owner":
        bus["option"] = 0
    else:
        query["rows"].append(deepcopy(bus))
    _reject(oracle, report)


@pytest.mark.parametrize("fault", ["wrong-board-same-stop", "wrong-alight-same-stop", "backward-interval",
    "wrong-winner", "native-label", "compact-option", "compact-row", "missing-empty", "invented-empty"])
def test_candidate_identity_selection_and_empty_outcomes_bind_actual_visit_positions(oracle, evidence, fault):
    report = deepcopy(evidence)
    query = _query(report)
    row = _candidate(query)
    if fault == "wrong-board-same-stop":
        row["board_stop_positions"][1] = 3
    elif fault == "wrong-alight-same-stop":
        row["alight_stop_positions"][1] = 2
    elif fault == "backward-interval":
        row["board_stop_positions"][1], row["alight_stop_positions"][1] = 3, 2
    elif fault == "wrong-winner":
        query["decisions"][0] = deepcopy(row)
    elif fault == "native-label":
        row["origin"] = "native"
    elif fault == "compact-option":
        row["option"] = 0
    elif fault == "compact-row":
        row["row_start"] = 0
    elif fault == "missing-empty":
        query["decisions"].pop()
    else:
        query["decisions"][0] = dict(query["decisions"][-1], departure_seconds=90004)
    _reject(oracle, report)


def test_catalog_permission_and_raw_chain_reordering_preserves_semantics_and_all_indices(oracle, evidence):
    report = deepcopy(evidence)
    for query in report["queries"]:
        for phase in ("before", "after"):
            catalog = query["native_catalog_" + phase]
            for collection in ("stops", "services", "schedules"):
                catalog[collection].reverse()
            query["stop_permissions_" + phase].reverse()
        lengths = {}
        for sample in query["native_control"]["samples"]:
            sample["chains"].reverse()
            lengths[sample["departure_seconds"]] = len(sample["chains"])
        for collection in ("candidates", "decisions", "excluded_candidates", "native_identity_groups"):
            for row in query[collection]:
                count = lengths[row["departure_seconds"]]
                row["native_path_indices"] = sorted(count - 1 - index for index in row["native_path_indices"])
        for row in query["native_permission_findings"]:
            row["native_path_index"] = lengths[row["departure_seconds"]] - 1 - row["native_path_index"]
        query["native_permission_findings"].sort(key=lambda row: (row["departure_seconds"], row["native_path_index"]))
        query["native_identity_groups"].sort(key=lambda row: (row["departure_seconds"], row["native_path_indices"][0]))
    assert oracle.validate_loop_visits(report) == []
    assert {field: report[field] for field in DERIVED} == {field: evidence[field] for field in DERIVED}


@pytest.mark.parametrize("fault", ["source-archive", "projected-archive", "source-table", "projected-table",
    "inactive-instance", "active-instance", "calendar", "coverage", "original-clock", "collapsed-visits", "instance-count"])
def test_all_source_projection_dates_tables_and_inactive_visits_are_independently_bound(oracle, evidence, fault):
    report = deepcopy(evidence)
    ledger = report["projections"]["mixed_open"]
    if fault.endswith("archive"):
        ledger[fault.split("-")[0] + "_sha256"] = "0" * 64
    elif fault.endswith("table"):
        ledger[fault.split("-")[0] + "_table_sha256"]["stop_times.txt"] = "0" * 64
    elif fault == "inactive-instance":
        next(row for row in ledger["instances"] if not row["active"])["active"] = True
    elif fault == "active-instance":
        next(row for row in ledger["instances"] if row["active"])["projected_trip_id"] += "_FOREIGN"
    elif fault == "calendar":
        ledger["calendar_decisions"][0]["active"] = not ledger["calendar_decisions"][0]["active"]
    elif fault == "coverage":
        ledger["coverage"]["queries"][0]["covered"] = False
    elif fault == "original-clock":
        next(row for row in ledger["instances"] if row["original_route_id"].endswith("ONWARD"))["original_arrivals"][4] -= 220
    elif fault == "collapsed-visits":
        next(row for row in ledger["instances"] if row["original_route_id"].endswith("ONWARD"))["original_stop_ids"].pop(3)
    else:
        ledger["instances"].pop()
    with pytest.raises(oracle.previous.ERRORS):
        oracle._projection("mixed_open", "mixed", ledger)
    _reject(oracle, report)


@pytest.mark.parametrize("path,value", [
    (("walking_correction", "origin", "restored"), False),
    (("walking_correction", "origin", "helper_loader_closed"), False),
    (("walking_correction", "origin", "routers_created"), 79),
    (("walking_correction", "origin", "states_registered"), 89),
    (("walking_correction", "origin", "reverse_states_rebuilt"), 19),
    (("walking_correction", "geometry", "segments_constructed"), 89),
    (("walking_correction", "geometry", "native_costs_preserved"), False),
    (("itinerary_adapter", "restored"), False), (("itinerary_adapter", "legs_snapshotted"), 7801),
    (("native_queries_attempted",), 9), (("networks_attempted",), 9), (("walking_queries_attempted",), 49),
    (("scenario_copies_attempted",), 1), (("fallback_queries_attempted",), 1),
    (("native_transit_router_modified",), True), (("explicit_egress_pad_seconds",), 0),
    (("permission_policy",), "ignore_repeated_positions"), (("engine", "jvm_started"), False),
    (("engine", "java_version"), "17.0.0"), (("engine", "max_heap_bytes"), 2 ** 31),
])
def test_runtime_scope_restoration_and_physical_walk_inventory_are_required(oracle, evidence, path, value):
    report = deepcopy(evidence)
    target = report
    for field in path[:-1]:
        target = target[field]
    target[path[-1]] = value
    _reject(oracle, report)


@pytest.mark.parametrize("fault", ["input-missing", "input-extra", "input-wrong", "sidecar-pin", "source-missing",
    "source-extra", "new-source-wrong", "frozen-source-wrong", "parent-false", "scope-ready", "temporary-leak"])
def test_all_23_inputs_and_108_sources_are_bound_separately_from_success_claims(oracle, evidence, fault):
    report = deepcopy(evidence)
    if fault == "input-missing":
        report["fixture_sha256"].pop("loop-visits-source-mixed_open.gtfs.zip")
    elif fault == "input-extra":
        report["fixture_sha256"]["unreviewed.zip"] = "0" * 64
    elif fault == "input-wrong":
        report["fixture_sha256"]["loop-visits-projected-same_day_no_pickup.gtfs.zip"] = "0" * 64
    elif fault == "sidecar-pin":
        report["fixture_sha256"]["loop-visits-projections.json"] = "0" * 64
    elif fault == "source-missing":
        report["execution_source_sha256"].pop("scripts/routing_loop_visits_oracle.py")
    elif fault == "source-extra":
        report["execution_source_sha256"]["unreviewed.py"] = "0" * 64
    elif fault == "new-source-wrong":
        report["execution_source_sha256"]["scripts/routing_loop_visits_adapter.py"] = "0" * 64
    elif fault == "frozen-source-wrong":
        report["execution_source_sha256"]["scripts/routing_transfer_positions_oracle.py"] = "0" * 64
    elif fault == "parent-false":
        report["input_fingerprints_verified"] = False
    elif fault == "scope-ready":
        report["routing_ready"] = True
    else:
        report["temporary_workspace_removed"] = False
    _reject(oracle, report)


@pytest.mark.parametrize("fault", ["changed", "missing", "symlink"])
def test_parent_source_pins_check_current_regular_file_bytes(oracle, evidence, tmp_path, monkeypatch, fault):
    for name in evidence["execution_source_sha256"]:
        destination = tmp_path / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes((ROOT / name).read_bytes())
    target = tmp_path / "scripts/routing_loop_visits_oracle.py"
    if fault == "changed":
        target.write_bytes(target.read_bytes() + b"\n# changed source\n")
    else:
        target.unlink()
        if fault == "symlink":
            try:
                target.symlink_to(ROOT / "scripts/routing_loop_visits_oracle.py")
            except OSError:
                pytest.skip("Filesystem does not permit this symlink test")
    monkeypatch.setattr(oracle, "ROOT", tmp_path)
    _reject(oracle, deepcopy(evidence))


@pytest.mark.parametrize("report", [None, [], "passed", 1, {}, {"status": "completed"}])
def test_malformed_report_returns_problems_instead_of_success(oracle, report):
    assert oracle.validate_loop_visits(report)
