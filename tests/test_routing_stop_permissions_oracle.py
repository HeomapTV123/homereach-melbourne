"""Independent permission-report replay and adversarial evidence checks.

Before the first native capture, a labelled bootstrap observation projects the
accepted raw transfer-position report onto the literal new permission cases.
It supplies test inputs only: production oracle expectations never import the
new fixture, adapter, worker or runner. Once committed, the new native report
is used for every report-tampering test as well as the complete replay.
"""
from copy import deepcopy
import ast
import hashlib
import importlib
import json
import os
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = Path(os.environ.get("HOMEREACH_STOP_PERMISSIONS_ORACLE_REPORT",
    ROOT / "docs/evidence/routing_stop_permissions_linux_2026-12-20.json"))
ACCEPTED = ROOT / "docs/evidence/routing_transfer_positions_linux_2026-12-18.json"
FAMILIES = ("mixed", "same_day")
# This is test input, separately stated from the oracle's declarations.
VECTORS = {
    "open": ("0000", "0000", "0000", "0000"),
    "no_first_pickup": ("0100", "0000", "0000", "0000"),
    "no_first_dropoff": ("0000", "0010", "0000", "0000"),
    "no_onward_pickup": ("0000", "0000", "0100", "0000"),
    "no_D_alight": ("0000", "0000", "0010", "0010"),
    "no_C_alight": ("0000", "0000", "0000", "0001"),
    "no_final_alight": ("0000", "0000", "0000", "0011"),
    "unrelated_rules": ("1011", "1101", "1011", "1100"),
}
COUNTS = dict(native_samples=960, native_options=1216, native_permitted_options=456,
    native_forbidden_options=760, unfiltered_candidate_options=2080, excluded_options=1300,
    candidate_options=780, candidate_legs=3900, added_options=324, final_options=304,
    no_path_samples=656, restriction_changes_winner_samples=152,
    restriction_removes_all_options_samples=304, restricted_through_stop_journeys=76)
DERIVED = (*COUNTS, "stop_permissions_verified", "native_stop_permissions_respected", "cases_passed", "case_diagnostics")


@pytest.fixture
def oracle(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    return importlib.import_module("routing_stop_permissions_oracle")


def _substitute(value, old, new):
    if isinstance(value, str):
        return value.replace(old, new)
    if isinstance(value, list):
        return [_substitute(item, old, new) for item in value]
    if isinstance(value, dict):
        return {key: _substitute(item, old, new) for key, item in value.items()}
    return value


def _test_violation(candidate, variant, schedules):
    """Literal case actions, independent of the oracle's permission traversal."""
    actions = {"no_first_pickup": (0, "pickup", 1), "no_first_dropoff": (0, "dropoff", 2),
               "no_onward_pickup": (1, "pickup", 1)}
    alight = candidate["alight_stop_positions"][1]
    if variant == "no_D_alight" and alight == 2:
        actions[variant] = (1, "dropoff", 2)
    elif variant == "no_C_alight" and alight == 3:
        actions[variant] = (1, "dropoff", 3)
    elif variant == "no_final_alight":
        actions[variant] = (1, "dropoff", alight)
    if variant not in actions:
        return []
    ride_index, action, position = actions[variant]
    ride = schedules[candidate["scoped_trip_ids"][ride_index]]
    return [dict(ride_index=ride_index, action=action, pattern_index=ride["pattern_index"],
        trip_index=ride["trip_index"], scoped_trip_id=ride["scoped_trip_id"], stop_position=position,
        stop_index=ride["stop_indices"][position], stop_id=ride["stop_ids"][position], permission="NONE")]


@pytest.fixture(scope="module")
def bootstrap_report():
    """Reused raw native data is expressly not a fresh native execution."""
    accepted = json.loads(ACCEPTED.read_bytes())
    report = deepcopy(accepted)
    report["status"] = "completed"
    for field in ("stage", "execution_source_sha256", "fixture_sha256", "input_fingerprints_verified",
                  "source_fingerprints_verified", "transfer_positions_verified", "cases_passed", "case_diagnostics"):
        report.pop(field, None)
    report.update(queries=[], projections={}, native_queries_attempted=16, networks_attempted=16,
                  walking_queries_attempted=80, permission_policy="scheduled_pickup_and_dropoff_at_used_positions")
    # The fixture provides observed ledgers; literal reviewed pins in the oracle
    # independently verify these. No fixture value defines a test expectation.
    from importlib.util import module_from_spec, spec_from_file_location
    import sys
    prior = list(sys.path)
    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        spec = spec_from_file_location("routing_stop_permissions_fixture", ROOT / "scripts/routing_stop_permissions_fixture.py")
        fixture = module_from_spec(spec)
        spec.loader.exec_module(fixture)
        for family in FAMILIES:
            for variant, vectors in VECTORS.items():
                key = family + "_" + variant
                label = "d_faster" if variant == "no_D_alight" else "c_faster" if variant == "no_C_alight" else "tied"
                source = next(query for query in accepted["queries"] if query["id"] == family + "_" + label)
                query = _substitute(source, "transfer-positions-projected-" + family + ".gtfs:",
                                    "stop-permissions-projected-" + key + ".gtfs:")
                query.update(id=key, projection_key=key, family=family, permission_variant=variant)
                schedules = {ride["scoped_trip_id"]: ride for ride in query["native_catalog_before"]["schedules"]}
                patterns = {ride["pattern_index"]: ride for ride in schedules.values()}
                permissions = []
                for index, ride in sorted(patterns.items()):
                    offset = 0 if ride["route_id"].endswith("FEEDER") else 2
                    permissions.append(dict(pattern_index=index, route_id=ride["route_id"],
                        stop_indices=ride["stop_indices"], stop_ids=ride["stop_ids"],
                        pickups=["SCHEDULED" if value == "0" else "NONE" for value in vectors[offset]],
                        dropoffs=["SCHEDULED" if value == "0" else "NONE" for value in vectors[offset + 1]]))
                query.update(stop_permissions_before=deepcopy(permissions), stop_permissions_after=deepcopy(permissions))
                original_candidates, original_rows = query["candidates"], query["rows"]
                query.update(candidates=[], rows=[], excluded_candidates=[], native_permission_findings=[])
                for candidate in original_candidates:
                    violations = _test_violation(candidate, variant, schedules)
                    if violations:
                        fields = ("departure_seconds", "scoped_trip_ids", "boarding_seconds", "alighting_seconds",
                                  "board_stop_positions", "alight_stop_positions", "origin", "native_path_index")
                        excluded = {field: deepcopy(candidate[field]) for field in fields}
                        excluded["violations"] = violations
                        if candidate["origin"] == "native":
                            query["native_permission_findings"].append(deepcopy(excluded))
                        query["excluded_candidates"].append(dict(excluded, arrival_with_pad=candidate["arrival_with_pad"]))
                    else:
                        new = deepcopy(candidate)
                        new.update(option=len(query["candidates"]), row_start=len(query["rows"]))
                        rows = deepcopy(original_rows[candidate["row_start"]:candidate["row_start"] + 5])
                        for row in rows:
                            row["option"] = new["option"]
                        query["rows"].extend(rows)
                        query["candidates"].append(new)
                query["native_permission_findings"].sort(key=lambda row: (row["departure_seconds"], row["native_path_index"]))
                empty = deepcopy(query["decisions"][-1])
                query["decisions"] = []
                for sample in query["native_control"]["samples"]:
                    start = sample["departure_seconds"]
                    choices = [candidate for candidate in query["candidates"] if candidate["departure_seconds"] == start]
                    # Candidate order already supplies dated feeder/position tie
                    # keys from accepted observations; only destination finish
                    # can change which permitted entry wins.
                    winner = min(choices, key=lambda candidate: candidate["arrival_with_pad"]) if choices else dict(empty, departure_seconds=start)
                    query["decisions"].append(deepcopy(winner))
                report["queries"].append(query)
                report["projections"][key] = fixture.expected_ledger(key)
    finally:
        sys.path[:] = prior
    report["walking_correction"]["origin"].update(routers_created=128, origins_initialized=128,
        reverse_states_rebuilt=32, states_registered=144)
    report["walking_correction"]["geometry"]["segments_constructed"] = 144
    return report


@pytest.fixture(scope="module")
def evidence(bootstrap_report):
    return json.loads(EVIDENCE.read_bytes()) if EVIDENCE.is_file() else bootstrap_report


def _query(report, variant="open", family="mixed"):
    return next(query for query in report["queries"] if query["id"] == family + "_" + variant)


def _reject(oracle, report):
    problems = oracle.validate_stop_permissions(report)
    assert problems
    assert report["stop_permissions_verified"] is False
    assert report["native_stop_permissions_respected"] is False


def _permissions(query, route="FEEDER"):
    return next(row for row in query["stop_permissions_before"] if row["route_id"].endswith(route))


def test_oracle_imports_only_frozen_expectations_and_standard_library():
    tree = ast.parse((ROOT / "scripts/routing_stop_permissions_oracle.py").read_text())
    imports = {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    imports.update(alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names)
    assert imports == {"__future__", "copy", "hashlib", "json", "routing_transfer_positions_oracle"}


def test_bootstrap_rebuilds_all_eighteen_fields_without_modifying_raw_observations(oracle, bootstrap_report):
    report = deepcopy(bootstrap_report)
    raw = deepcopy((report["queries"], report["projections"]))
    assert len(DERIVED) == 18 and set(oracle.TOTALS) == set(COUNTS)
    for field in DERIVED:
        report[field] = "untrusted derived claim"
    assert oracle.validate_stop_permissions(report) == []
    assert {field: report[field] for field in COUNTS} == COUNTS
    assert report["cases_passed"] == 16
    assert report["stop_permissions_verified"] is True
    assert report["native_stop_permissions_respected"] is False
    assert (report["queries"], report["projections"]) == raw


@pytest.mark.skipif(not EVIDENCE.is_file(), reason="The new native capture has not been written yet.")
def test_fresh_native_evidence_replays_exactly_with_all_raw_findings(oracle, evidence):
    report = deepcopy(evidence)
    for field in DERIVED:
        report.pop(field)
    assert oracle.validate_stop_permissions(report) == []
    assert report == evidence
    assert {field: report[field] for field in COUNTS} == COUNTS
    assert report["stop_permissions_verified"] is True
    assert report["native_stop_permissions_respected"] is False
    assert len(report["execution_source_sha256"]) == 103
    assert len(report["fixture_sha256"]) == 35
    assert sum(len(ledger["instances"]) for ledger in report["projections"].values()) == 192
    assert sum(ride["active"] for ledger in report["projections"].values() for ride in ledger["instances"]) == 48


@pytest.mark.parametrize("variant,count,excluded,native_bad,winners,changed,removed,through", [
    ("open", 130, 0, 0, 38, 0, 0, 0),
    ("no_first_pickup", 0, 130, 76, 0, 0, 38, 0),
    ("no_first_dropoff", 0, 130, 76, 0, 0, 38, 0),
    ("no_onward_pickup", 0, 130, 76, 0, 0, 38, 0),
    ("no_D_alight", 65, 65, 38, 38, 38, 0, 38),
    ("no_C_alight", 65, 65, 38, 38, 38, 0, 0),
    ("no_final_alight", 0, 130, 76, 0, 0, 38, 0),
    ("unrelated_rules", 130, 0, 0, 38, 0, 0, 0),
])
def test_each_variant_has_independently_derived_counts(oracle, evidence, variant, count, excluded, native_bad,
                                                    winners, changed, removed, through):
    for family in FAMILIES:
        query = _query(evidence, variant, family)
        active = oracle._projection(query["id"], family, evidence["projections"][query["id"]])
        result = oracle._query(query, active)
        assert result == dict(id=family + "_" + variant, family=family, permission_variant=variant,
            native_samples=60, native_options=76, native_permitted_options=76 - native_bad,
            native_forbidden_options=native_bad, unfiltered_candidate_options=130, excluded_options=excluded,
            candidate_options=count, candidate_legs=5 * count, added_options=count - (76 - native_bad),
            final_options=winners, no_path_samples=60 - winners, restriction_changes_winner_samples=changed,
            restriction_removes_all_options_samples=removed, restricted_through_stop_journeys=through)


@pytest.mark.parametrize("family", FAMILIES)
def test_forbidden_d_actions_preserve_full_through_ride_geometry_dwell_and_one_pad(evidence, family):
    query = _query(evidence, "no_D_alight", family)
    winner = query["decisions"][0]
    assert winner["end_stop_id"] == "INTERSTOP_C" and winner["arrival_with_pad"] == 92052
    assert winner["origin"] == "native" and winner["alight_stop_positions"] == [2, 3]
    rows = query["rows"][:5]
    assert rows[3]["travel_time_seconds"] == 301.0
    assert rows[3]["geometry"]["coordinates"] == [[.018, .018], [.024, .018], [.030, .018]]
    assert rows[3]["wait_time_seconds"] == 121.0 and rows[3]["departure_time"] == "2026-10-14T01:23:07"
    assert rows[4]["departure_time"] == "2026-10-14T01:29:08"
    assert all(record["violations"][0]["action"] == "dropoff" for record in query["excluded_candidates"])
    assert all(record["violations"][0]["stop_position"] == 2 for record in query["excluded_candidates"])
    assert query["native_hops_before"] == query["native_hops_after"]
    onboard = next(ride for ride in query["native_catalog_before"]["schedules"] if ride["route_id"].endswith("ONWARD"))
    assert onboard["departures"][2] - onboard["arrivals"][2] == 30
    assert onboard["stop_indices"] == [1, 2, 4, 3]


def test_unrelated_opposite_actions_and_unused_positions_keep_every_choice(evidence):
    for family in FAMILIES:
        query = _query(evidence, "unrelated_rules", family)
        assert len(query["candidates"]) == 130 and query["excluded_candidates"] == []
        assert query["native_permission_findings"] == []
        assert _permissions(query)["pickups"] == ["NONE", "SCHEDULED", "NONE", "NONE"]
        assert _permissions(query)["dropoffs"] == ["NONE", "NONE", "SCHEDULED", "NONE"]
        assert sum(item["origin"] == "native" for item in query["decisions"]) == 38


def test_all_304_winners_are_bound_to_real_native_paths_with_legal_used_actions(evidence):
    winners = 0
    for query in evidence["queries"]:
        samples = {sample["departure_seconds"]: sample for sample in query["native_control"]["samples"]}
        permissions = {pattern["pattern_index"]: pattern for pattern in query["stop_permissions_before"]}
        for decision in query["decisions"]:
            if decision["option"] is None:
                continue
            winners += 1
            assert decision["origin"] == "native"
            chain = samples[decision["departure_seconds"]]["chains"][decision["native_path_index"]]
            for ride_index, state in enumerate((chain[1], chain[3])):
                pattern = permissions[state["pattern"]]
                board, alight = decision["board_stop_positions"][ride_index], decision["alight_stop_positions"][ride_index]
                assert (state["board_stop_position"], state["alight_stop_position"]) == (board, alight)
                assert pattern["pickups"][board] == pattern["dropoffs"][alight] == "SCHEDULED"
    assert winners == 304


@pytest.mark.parametrize("value", ["CALL_AGENCY", "COORDINATE_WITH_DRIVER", "", "BOGUS", None, 0, 1, False, True])
@pytest.mark.parametrize("field,position", [("pickups", 0), ("dropoffs", 3)])
def test_conditional_unknown_and_non_string_unused_permissions_are_rejected(oracle, evidence, value, field, position):
    report = deepcopy(evidence)
    query = _query(report)
    _permissions(query)[field][position] = value
    query["stop_permissions_after"] = deepcopy(query["stop_permissions_before"])
    _reject(oracle, report)


@pytest.mark.parametrize("fault", ["after-drift", "source-bound-value", "missing-pattern", "duplicate-pattern",
    "missing-position", "added-position", "wrong-route", "wrong-stop-id", "wrong-stop-index", "bool-pattern", "extra-field"])
def test_complete_permission_vectors_are_bound_to_source_catalog_and_restoration(oracle, evidence, fault):
    report = deepcopy(evidence)
    query = _query(report)
    row = _permissions(query)
    if fault == "after-drift":
        query["stop_permissions_after"][0]["pickups"][0] = "NONE"
    elif fault == "source-bound-value":
        row["pickups"][0] = "NONE"
    elif fault == "missing-pattern":
        query["stop_permissions_before"].pop()
    elif fault == "duplicate-pattern":
        query["stop_permissions_before"][1] = deepcopy(query["stop_permissions_before"][0])
    elif fault == "missing-position":
        row["dropoffs"].pop()
    elif fault == "added-position":
        row["pickups"].append("SCHEDULED")
    elif fault == "wrong-route":
        row["route_id"] = "INTERSTOP_ROUTE_POSITION_ONWARD"
    elif fault == "wrong-stop-id":
        row["stop_ids"][0] = "INTERSTOP_A"
    elif fault == "wrong-stop-index":
        row["stop_indices"][2] = 2
    elif fault == "bool-pattern":
        row["pattern_index"] = False
    else:
        row["verified"] = True
    if fault != "after-drift":
        query["stop_permissions_after"] = deepcopy(query["stop_permissions_before"])
    _reject(oracle, report)


@pytest.mark.parametrize("state,field,value", [(0, "time", 90017), (1, "board_time", 90210),
    (1, "alight_stop_position", 3), (1, "trip", 1), (1, "round", True), (2, "time", 91266),
    (2, "stop", 1), (3, "board_time", 91320), (3, "board_stop_position", 0),
    (3, "stop", 3), (4, "time", 92052), (4, "egress_mode", None)])
def test_forbidden_raw_native_chains_still_require_all_five_valid_states(oracle, evidence, state, field, value):
    report = deepcopy(evidence)
    query = _query(report, "no_first_pickup")
    chain = next(chain for chain in query["native_control"]["samples"][0]["chains"]
                 if chain[3]["alight_stop_position"] == 2)
    chain[state][field] = value
    _reject(oracle, report)


@pytest.mark.parametrize("fault", ["hide-forbidden-native", "duplicate-native", "substitute-later-feeder", "missing-empty-sample"])
def test_native_inventory_cannot_be_sanitized_to_hide_eligibility_limit(oracle, evidence, fault):
    report = deepcopy(evidence)
    query = _query(report, "no_first_pickup")
    samples = query["native_control"]["samples"]
    if fault == "hide-forbidden-native":
        for sample in samples:
            sample["chains"].clear()
        query["native_permission_findings"].clear()
        for item in query["excluded_candidates"]:
            item.update(origin="timetable", native_path_index=None)
    elif fault == "duplicate-native":
        samples[0]["chains"][1] = deepcopy(samples[0]["chains"][0])
    elif fault == "substitute-later-feeder":
        later = next(sample for sample in samples if sample["departure_seconds"] == 90168)
        samples[0]["chains"] = deepcopy(later["chains"])
        for chain in samples[0]["chains"]:
            chain[0]["time"] = 90016
    else:
        samples.pop()
    _reject(oracle, report)


@pytest.mark.parametrize("collection", ["excluded_candidates", "native_permission_findings"])
@pytest.mark.parametrize("field,value", [("departure_seconds", 90005), ("scoped_trip_ids", []),
    ("boarding_seconds", [90210, 91387]), ("alighting_seconds", [90629, 91628]),
    ("board_stop_positions", [0, 1]), ("alight_stop_positions", [2, 4]),
    ("origin", "timetable"), ("native_path_index", None), ("violations", [])])
def test_every_exclusion_and_native_finding_field_is_independently_reconstructed(oracle, evidence, collection, field, value):
    report = deepcopy(evidence)
    _query(report, "no_first_pickup")[collection][0][field] = value
    _reject(oracle, report)


@pytest.mark.parametrize("field,value", [("ride_index", 1), ("action", "dropoff"), ("pattern_index", -1),
    ("trip_index", 1), ("scoped_trip_id", "foreign:trip"), ("stop_position", 0),
    ("stop_index", 1), ("stop_id", "INTERSTOP_B_IN"), ("permission", "SCHEDULED")])
def test_violation_binds_actual_action_and_native_trip_position(oracle, evidence, field, value):
    report = deepcopy(evidence)
    query = _query(report, "no_first_pickup")
    # Coordinated edits in both lists still must not redefine the source rule.
    for collection in ("excluded_candidates", "native_permission_findings"):
        query[collection][0]["violations"][0][field] = value
    _reject(oracle, report)


@pytest.mark.parametrize("fault", ["missing-exclusion", "missing-finding", "duplicate-exclusion", "wrong-order",
    "arrival-in-native-finding", "missing-arrival", "wrong-arrival", "second-unrelated-violation"])
def test_exclusion_and_finding_inventory_shape_and_order_are_exact(oracle, evidence, fault):
    report = deepcopy(evidence)
    query = _query(report, "no_first_pickup")
    exclusions, findings = query["excluded_candidates"], query["native_permission_findings"]
    if fault == "missing-exclusion":
        exclusions.pop()
    elif fault == "missing-finding":
        findings.pop()
    elif fault == "duplicate-exclusion":
        exclusions.append(deepcopy(exclusions[-1]))
    elif fault == "wrong-order":
        findings[:2] = reversed(findings[:2])
    elif fault == "arrival-in-native-finding":
        findings[0]["arrival_with_pad"] = exclusions[0]["arrival_with_pad"]
    elif fault == "missing-arrival":
        exclusions[0].pop("arrival_with_pad")
    elif fault == "wrong-arrival":
        exclusions[0]["arrival_with_pad"] -= 60
    else:
        exclusions[0]["violations"].append(dict(exclusions[0]["violations"][0], action="dropoff"))
    _reject(oracle, report)


@pytest.mark.parametrize("fault", ["resurrect-forbidden-choice", "orphan-leg", "noncompact-option", "noncompact-row",
    "native-index", "boarding-arrival", "wrong-winner", "manufactured-empty", "omit-empty"])
def test_admitted_candidates_decisions_and_compact_rows_cannot_include_rejected_options(oracle, evidence, fault):
    report = deepcopy(evidence)
    query = _query(report, "no_D_alight")
    if fault == "resurrect-forbidden-choice":
        other = _query(report, "open")["candidates"][0]
        query["candidates"].append(deepcopy(other))
    elif fault == "orphan-leg":
        query["rows"].append(deepcopy(query["rows"][-1]))
    elif fault == "noncompact-option":
        query["candidates"][0]["option"] = 1
    elif fault == "noncompact-row":
        query["candidates"][0]["row_start"] = 5
    elif fault == "native-index":
        query["candidates"][0]["native_path_index"] = 1 - query["candidates"][0]["native_path_index"]
    elif fault == "boarding-arrival":
        query["candidates"][0]["boarding_seconds"][1] = 91320
    elif fault == "wrong-winner":
        query["decisions"][0] = deepcopy(query["candidates"][1])
    elif fault == "manufactured-empty":
        query["decisions"][0] = dict(query["decisions"][-1], departure_seconds=90004)
    else:
        query["decisions"].pop()
    _reject(oracle, report)


@pytest.mark.parametrize("fault", ["omit-through-vertex", "omit-through-dwell", "native-transfer-rounding",
    "native-transfer-wait", "no-pad", "double-pad", "wait-as-int", "bus-distance", "forbidden-leg-stop"])
def test_legal_through_journeys_retain_frozen_physical_clocks_and_geometry(oracle, evidence, fault):
    report = deepcopy(evidence)
    rows = _query(report, "no_D_alight")["rows"]
    if fault == "omit-through-vertex":
        rows[3]["geometry"]["coordinates"].pop(1)
    elif fault == "omit-through-dwell":
        rows[3]["travel_time_seconds"] -= 30.0
    elif fault == "native-transfer-rounding":
        rows[2]["travel_time_seconds"] = 666.0
    elif fault == "native-transfer-wait":
        rows[3]["wait_time_seconds"] = 122.0
    elif fault == "no-pad":
        rows[4]["departure_time"] = "2026-10-14T01:28:08"
    elif fault == "double-pad":
        rows[4]["departure_time"] = "2026-10-14T01:30:08"
    elif fault == "wait-as-int":
        rows[3]["wait_time_seconds"] = 121
    elif fault == "bus-distance":
        rows[3]["distance_m"] += .001
    else:
        rows[3]["end_stop_id"] = "INTERSTOP_D"
    _reject(oracle, report)


def test_reversed_catalog_permissions_and_raw_chains_preserve_semantics(oracle, evidence):
    report = deepcopy(evidence)
    for query in report["queries"]:
        for phase in ("before", "after"):
            query["native_catalog_" + phase]["schedules"].reverse()
            query["stop_permissions_" + phase].reverse()
        for sample in query["native_control"]["samples"]:
            sample["chains"].reverse()
        for collection in ("candidates", "decisions", "excluded_candidates", "native_permission_findings"):
            for item in query[collection]:
                if item["native_path_index"] is not None:
                    item["native_path_index"] = 1 - item["native_path_index"]
        query["native_permission_findings"].sort(key=lambda row: (row["departure_seconds"], row["native_path_index"]))
    assert oracle.validate_stop_permissions(report) == []
    assert {field: report[field] for field in COUNTS} == COUNTS
    assert report["native_stop_permissions_respected"] is False


@pytest.mark.parametrize("fault", ["source-archive", "projected-archive", "source-table", "projected-table",
    "inactive-instance", "active-instance", "calendar", "coverage", "original-clock", "instance-count"])
def test_source_projection_calendars_and_every_dated_instance_remain_independently_bound(oracle, evidence, fault):
    report = deepcopy(evidence)
    ledger = report["projections"]["mixed_open"]
    if fault in ("source-archive", "projected-archive"):
        ledger[fault.split("-")[0] + "_sha256"] = "0" * 64
    elif fault in ("source-table", "projected-table"):
        ledger[fault.split("-")[0] + "_table_sha256"]["stop_times.txt"] = "0" * 64
    elif fault == "inactive-instance":
        next(ride for ride in ledger["instances"] if not ride["active"])["active"] = True
    elif fault == "active-instance":
        next(ride for ride in ledger["instances"] if ride["active"])["projected_trip_id"] += "_FOREIGN"
    elif fault == "calendar":
        ledger["calendar_decisions"][0]["active"] = not ledger["calendar_decisions"][0]["active"]
    elif fault == "coverage":
        ledger["coverage"]["queries"][0]["covered"] = False
    elif fault == "original-clock":
        ledger["instances"][0]["original_departures"][1] -= 30
    else:
        ledger["instances"].pop()
    _reject(oracle, report)


@pytest.mark.parametrize("path,value", [
    (("walking_correction", "origin", "restored"), False),
    (("walking_correction", "origin", "helper_loader_closed"), False),
    (("walking_correction", "origin", "routers_created"), 127),
    (("walking_correction", "origin", "states_registered"), 143),
    (("walking_correction", "origin", "reverse_states_rebuilt"), 31),
    (("walking_correction", "geometry", "restored"), False),
    (("walking_correction", "geometry", "segments_constructed"), 143),
    (("walking_correction", "geometry", "native_costs_preserved"), False),
    (("itinerary_adapter", "restored"), False), (("itinerary_adapter", "legs_snapshotted"), 3901),
    (("native_queries_attempted",), 15), (("networks_attempted",), 15), (("walking_queries_attempted",), 79),
    (("scenario_copies_attempted",), 1), (("fallback_queries_attempted",), 1),
    (("native_transit_router_modified",), True), (("explicit_egress_pad_seconds",), 0),
    (("permission_policy",), "ignore_restrictions"),
    (("engine", "jvm_started"), False), (("engine", "java_version"), "17.0.0"),
    (("engine", "max_heap_bytes"), 2 ** 31), (("engine", "sha256"), "0" * 64),
])
def test_restoration_scope_counters_and_pinned_runtime_are_required(oracle, evidence, path, value):
    report = deepcopy(evidence)
    target = report
    for field in path[:-1]:
        target = target[field]
    target[path[-1]] = value
    _reject(oracle, report)


def _passed(report, oracle):
    """Bind a bootstrap observation to current files for parent-check tests."""
    report = deepcopy(report)
    accepted_sources = json.loads(ACCEPTED.read_bytes())["execution_source_sha256"]
    report["execution_source_sha256"] = dict(accepted_sources)
    for name in oracle.NEW_SOURCES:
        report["execution_source_sha256"][name] = hashlib.sha256((ROOT / name).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    report.update(stage="synthetic_stop_permissions", status="passed", input_fingerprints_verified=True,
                  source_fingerprints_verified=True)
    inputs = {"r5-v7.5.1-r5py-all.jar": "d50be106cadd7b636cfc0e209052767d7df570629f79fdf98ecd5cf5d2d89be7",
        "streets.osm.pbf": "5d8eee5ad473e362142887d9ea41f135d804b6d1fba42576e9a66fc56cf12879",
        "stop-permissions-projections.json": "963b08a69688952b599cb7af4d4a72ab8e8a7f09719eb4a2322529e6e357587c"}
    for key, ledger in report["projections"].items():
        for role in ("source", "projected"):
            inputs[f"stop-permissions-{role}-{key}.gtfs.zip"] = ledger[role + "_sha256"]
    report["fixture_sha256"] = inputs
    return report


def test_parent_binding_checks_all_thirty_five_inputs_and_103_current_sources(oracle, bootstrap_report):
    report = _passed(bootstrap_report, oracle)
    assert oracle.validate_stop_permissions(report) == []
    assert len(report["fixture_sha256"]) == 35
    assert len(report["execution_source_sha256"]) == 103


@pytest.mark.parametrize("fault", ["input-missing", "input-extra", "input-wrong", "sidecar-pin", "source-missing",
    "source-extra", "source-wrong", "frozen-source-wrong", "parent-false", "scope-ready", "temporary-leak"])
def test_parent_bindings_cannot_be_substituted_by_success_claims(oracle, bootstrap_report, fault):
    report = _passed(bootstrap_report, oracle)
    if fault == "input-missing":
        report["fixture_sha256"].pop("stop-permissions-source-mixed_open.gtfs.zip")
    elif fault == "input-extra":
        report["fixture_sha256"]["unreviewed.zip"] = "0" * 64
    elif fault == "input-wrong":
        report["fixture_sha256"]["stop-permissions-projected-same_day_unrelated_rules.gtfs.zip"] = "0" * 64
    elif fault == "sidecar-pin":
        report["fixture_sha256"]["stop-permissions-projections.json"] = "0" * 64
    elif fault == "source-missing":
        report["execution_source_sha256"].pop("scripts/routing_stop_permissions_adapter.py")
    elif fault == "source-extra":
        report["execution_source_sha256"]["unreviewed.py"] = "0" * 64
    elif fault == "source-wrong":
        report["execution_source_sha256"]["scripts/routing_stop_permissions_adapter.py"] = "0" * 64
    elif fault == "frozen-source-wrong":
        report["execution_source_sha256"]["scripts/routing_transfer_positions_oracle.py"] = "0" * 64
    elif fault == "parent-false":
        report["input_fingerprints_verified"] = False
    elif fault == "scope-ready":
        report["routing_ready"] = True
    else:
        report["temporary_workspace_removed"] = False
    _reject(oracle, report)


@pytest.mark.parametrize("report", [None, [], "passed", 1, {}, {"status": "completed"}])
def test_malformed_report_returns_problems_instead_of_success(oracle, report):
    assert oracle.validate_stop_permissions(report)
