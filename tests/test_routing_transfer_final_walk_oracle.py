"""Challenge the independent oracle with complete observed journeys and faults."""
from copy import deepcopy
import importlib
import json
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/evidence/routing_transfer_final_walk_linux_2026-12-17.json"


@pytest.fixture(scope="module")
def evidence():
    return json.loads(EVIDENCE.read_bytes())


@pytest.fixture
def oracle(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    return importlib.import_module("routing_transfer_final_walk_oracle")


def _validate(oracle, evidence):
    report = deepcopy(evidence)
    assert oracle.validate_transfer_final_walk(report) == []
    assert report["transfer_final_walk_verified"] is True
    return report


def _reject(oracle, report):
    assert oracle.validate_transfer_final_walk(report)
    assert report["transfer_final_walk_verified"] is False


def test_complete_observation_rebuilds_every_count_and_does_not_rewrite_paths(oracle, evidence):
    report = deepcopy(evidence)
    observations = deepcopy((report["queries"], report["projections"]))
    report.update(transfer_final_walk_verified=False, cases_passed=-1, case_diagnostics=[{"untrusted": True}])
    for field in oracle.TOTALS:
        report[field] = -100
    assert oracle.validate_transfer_final_walk(report) == []
    assert report["transfer_final_walk_verified"] is True
    assert report["cases_passed"] == 6
    assert {field: report[field] for field in oracle.TOTALS} == {
        "native_samples": 360, "native_options": 456, "candidate_options": 780,
        "candidate_legs": 3900, "added_options": 324, "final_options": 228,
        "no_path_samples": 132, "stop_only_mistakes": 76, "destination_ties": 76, "saved_1_second": 76,
    }
    assert (report["queries"], report["projections"]) == observations


@pytest.mark.parametrize("family", ["mixed", "same_day"])
def test_original_service_dates_are_preserved_even_when_civil_clocks_agree(oracle, family):
    instances = oracle.expected_instances(family)
    active = [row for row in instances if row["active"]]
    assert len(instances) == 16 and len(active) == 4
    assert [row["projected_arrivals"] for row in active] == [
        [90240, 90599], [90300, 90600], [91328, 91628], [91387, 91688],
    ]
    first_day = "2026-10-13" if family == "mixed" else "2026-10-14"
    assert [row["original_service_date"] for row in active] == [first_day, first_day, "2026-10-14", "2026-10-14"]
    assert active[0]["civil_departures"] == ["2026-10-14T01:04:00", "2026-10-14T01:09:59"]
    assert active[-1]["civil_arrivals"] == ["2026-10-14T01:23:07", "2026-10-14T01:28:08"]
    inactive = [row for row in instances if not row["active"]]
    assert all(row["projected_trip_id"] is None and row["projected_arrivals"] is None for row in inactive)
    inactive_dates = {"2026-10-12", "2026-10-13", "2026-10-15"}
    if family == "mixed":
        inactive_dates.add("2026-10-14")
    assert {row["original_service_date"] for row in inactive} == inactive_dates


@pytest.mark.parametrize("label,walks,ends,winner", [
    ("slower", (363, 304), (92051, 92052), "INTERSTOP_D"),
    ("tied", (364, 304), (92052, 92052), "INTERSTOP_D"),
    ("faster", (364, 303), (92052, 92051), "INTERSTOP_C"),
])
def test_three_destination_positions_straddle_the_finish_tie(oracle, evidence, label, walks, ends, winner):
    report = _validate(oracle, evidence)
    for family in ("mixed", "same_day"):
        case = next(item for item in report["case_diagnostics"] if item["id"] == family + "_" + label)
        assert (case["d_walk_seconds"], case["c_walk_seconds"]) == walks
        assert (case["d_arrival_with_pad"], case["c_arrival_with_pad"]) == ends
        query = next(item for item in report["queries"] if item["id"] == case["id"])
        choices = [choice for choice in query["decisions"] if choice["option"] is not None]
        assert len(choices) == 38 and {choice["end_stop_id"] for choice in choices} == {winner}


@pytest.mark.parametrize("start,count", [(90004, 4), (90167, 4), (90168, 2), (90227, 2), (90228, 0), (90357, 0)])
def test_first_boarding_strict_minute_boundary(oracle, start, count):
    active = [row for row in oracle.expected_instances("mixed") if row["active"]]
    assert len(oracle.feasible_pairs(start, active, {"INTERSTOP_D": 363, "INTERSTOP_C": 304})) == count


def test_physical_transfer_rejects_exactly_sixty_seconds_despite_native_rounding(oracle):
    active = [row for row in oracle.expected_instances("mixed") if row["active"]]
    active[2]["projected_arrivals"][0] = active[2]["projected_departures"][0] = 91327
    pairs = oracle.feasible_pairs(90004, active, {"INTERSTOP_D": 363, "INTERSTOP_C": 304})
    assert [(a["original_trip_id"], b["original_trip_id"]) for a, b in pairs] == [
        ("INTERSTOP_AB_EARLY", "INTERSTOP_BC_61"),
        ("INTERSTOP_AB_EARLY", "INTERSTOP_BC_120"),
        ("INTERSTOP_AB_LATE", "INTERSTOP_BC_120"),
    ]


@pytest.mark.parametrize("extra,count", [(0, 4), (1, 2)])
def test_full_finish_including_pad_respects_forty_minute_limit(oracle, extra, count):
    active = [row for row in oracle.expected_instances("mixed") if row["active"]]
    active[-1]["projected_arrivals"][-1] = 90004 + 2400 - 60 - 304 + extra
    assert len(oracle.feasible_pairs(90004, active, {"INTERSTOP_D": 363, "INTERSTOP_C": 304})) == count


def test_native_chain_order_is_observed_and_provenance_follows_actual_indices(oracle, evidence):
    report = deepcopy(evidence)
    for query in report["queries"]:
        for sample in query["native_control"]["samples"]:
            sample["chains"].reverse()
        for record in query["candidates"] + query["decisions"]:
            if record["native_path_index"] is not None:
                record["native_path_index"] = 1 - record["native_path_index"]
    assert oracle.validate_transfer_final_walk(report) == []
    assert report["native_options"] == 456


def test_catalog_and_endpoint_inventory_order_do_not_select_the_route(oracle, evidence):
    report = deepcopy(evidence)
    for query in report["queries"]:
        for phase in ("before", "after"):
            for rows in query["native_catalog_" + phase].values():
                rows.reverse()
            query["walks_" + phase]["costs"]["egress"].reverse()
            query["walks_" + phase]["paths"]["egress"].reverse()
            query["native_control"]["costs_" + phase]["egress"].reverse()
        query["active_service_bits"].reverse()
    assert oracle.validate_transfer_final_walk(report) == []


MUTATIONS = [
    pytest.param(("native_queries_attempted",), 7, id="extra-native-query"),
    pytest.param(("networks_attempted",), 6, id="network-reuse-lost"),
    pytest.param(("walking_queries_attempted",), 24, id="missing-walking-control"),
    pytest.param(("fallback_queries_attempted",), 1, id="hidden-fallback"),
    pytest.param(("native_transit_router_modified",), True, id="native-router-modified"),
    pytest.param(("engine", "max_heap_bytes"), 2 * 1024 ** 3, id="heap-limit"),
    pytest.param(("engine", "sha256"), "0" * 64, id="wrong-engine"),
    pytest.param(("itinerary_adapter", "restored"), False, id="serializer-not-restored"),
    pytest.param(("walking_correction", "origin", "states_registered"), 48, id="missing-egress-states"),
    pytest.param(("projections", "mixed", "source_sha256"), "0" * 64, id="original-archive-pin"),
    pytest.param(("projections", "same_day", "projected_sha256"), "0" * 64, id="projected-archive-pin"),
    pytest.param(("projections", "mixed", "source_table_sha256", "stops.txt"), "0" * 64, id="original-table-pin"),
    pytest.param(("projections", "mixed", "projected_table_sha256", "trips.txt"), "0" * 64, id="projected-table-pin"),
    pytest.param(("projections", "mixed", "coverage", "max_trip_duration_minutes"), 30, id="stale-thirty-minute-coverage"),
    pytest.param(("projections", "same_day", "coverage", "queries", 1, "covered"), False, id="uncovered-passenger"),
    pytest.param(("projections", "mixed", "instances", 4, "original_service_date"), "2026-10-14", id="lost-original-date"),
    pytest.param(("projections", "mixed", "instances", 0, "original_arrivals", 1), 90600, id="inactive-clock-drift"),
    pytest.param(("projections", "same_day", "calendar_decisions", 0, "active"), True, id="inactive-calendar-enabled"),
    pytest.param(("queries", 0, "projection_key"), "same_day", id="query-binds-wrong-feed"),
    pytest.param(("queries", 0, "max_time_seconds"), 1800, id="wrong-journey-horizon"),
    pytest.param(("queries", 0, "walking_limits", "before", "access_limit_seconds"), 1200, id="widened-access"),
    pytest.param(("queries", 0, "walking_limits", "before", "egress_limit_seconds"), 300, id="lost-final-stops"),
    pytest.param(("queries", 0, "walking_limits", "after", "egress_limit_seconds"), 300, id="egress-bound-mutated"),
    pytest.param(("queries", 0, "walking_limits", "after", "native_walking", "max_walk_minutes"), 15, id="native-walk-bound-mutated"),
    pytest.param(("queries", 0, "clock_alignment", "request_before", "native_date"), "2026-10-13", id="lost-civil-query"),
    pytest.param(("queries", 0, "clock_alignment", "request_after_routing", "from_time"), 3600, id="routing-clock-wrapped"),
    pytest.param(("queries", 0, "native_control", "request_after", "to_time"), 90600, id="native-window-mutated"),
    pytest.param(("queries", 0, "native_catalog_after", "schedules", 0, "frequency_based"), True, id="native-catalog-mutated"),
    pytest.param(("queries", 0, "walking_index", "graph_sha256_before"), "0" * 64, id="graph-pin"),
    pytest.param(("queries", 0, "walking_index", "vertex_count"), 53, id="missing-fifth-connector"),
    pytest.param(("queries", 0, "walking_index", "directed_edge_count"), 176, id="old-four-stop-edge-count"),
    pytest.param(("queries", 0, "walking_index", "linked_stop_vertices", "INTERSTOP_D"), 52, id="stop-connector-alias"),
    pytest.param(("queries", 0, "walking_index", "coverage_after", "missing_edge_candidates"), 1, id="incomplete-index-coverage"),
    pytest.param(("queries", 0, "walking_index", "source_sha256"), "0" * 64, id="index-source-pin"),
    pytest.param(("queries", 0, "walking_index", "restored"), False, id="index-not-restored"),
    pytest.param(("queries", 0, "walking_index", "network_unchanged"), False, id="street-network-mutated"),
    pytest.param(("queries", 0, "walks_after", "paths", "egress", 0, "distance_m"), 304.0, id="cached-egress-mutated"),
    pytest.param(("queries", 0, "walking_controls", 3, "rows", 0, "travel_time_seconds"), 666.0, id="physical-transfer-rounded-down"),
    pytest.param(("queries", 0, "native_control", "samples", 0, "chains", 0, 2, "time"), 91266, id="native-transfer-changed-to-physical"),
    pytest.param(("queries", 0, "native_control", "samples", 0, "chains", 0, 1, "board_time"), 90241, id="native-timetable-drift"),
    pytest.param(("queries", 0, "native_control", "samples", 0, "chains", 0, 3, "alight_stop_position"), 0, id="native-alighting-position"),
    pytest.param(("queries", 0, "native_control", "samples", 0, "chains", 0, 4, "time"), 92051, id="pad-inserted-into-native-state"),
    pytest.param(("queries", 0, "native_control", "samples", 0, "derived_civil_departure"), "2026-10-13T01:00:04", id="native-sample-date-lost"),
    pytest.param(("queries", 0, "candidates", 0, "native_path_index"), 1, id="wrong-native-provenance"),
    pytest.param(("queries", 0, "candidates", 2, "origin"), "native", id="invented-native-feeder"),
    pytest.param(("queries", 0, "candidates", 0, "end_stop_id"), "INTERSTOP_C", id="wrong-final-stop"),
    pytest.param(("queries", 0, "rows", 2, "departure_time"), "2026-10-14T01:10:59", id="late-transfer-serialization"),
    pytest.param(("queries", 0, "rows", 2, "wait_time_seconds"), 59.0, id="invented-transfer-wait"),
    pytest.param(("queries", 0, "rows", 3, "wait_time_seconds"), 63.0, id="second-bus-wait-overcount"),
    pytest.param(("queries", 0, "rows", 4, "departure_time"), "2026-10-14T01:27:08", id="egress-pad-omitted"),
    pytest.param(("queries", 0, "rows", 4, "departure_time"), "2026-10-14T01:29:08", id="egress-pad-doubled"),
    pytest.param(("queries", 0, "rows", 4, "travel_time_seconds"), 304.0, id="other-terminal-final-walk"),
    pytest.param(("queries", 0, "rows", 3, "distance_m"), 1000.0, id="bus-distance-disagrees"),
    pytest.param(("queries", 0, "rows", 0, "distance_m"), float("nan"), id="nonfinite-leg-distance"),
    pytest.param(("queries", 0, "decisions", 0, "arrival_with_pad"), 92050, id="unsupported-finish-claim"),
]


@pytest.mark.parametrize("path,value", MUTATIONS)
def test_rejects_changed_evidence_despite_success_claims(oracle, evidence, path, value):
    report = deepcopy(evidence)
    target = report
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    report["transfer_final_walk_verified"] = True
    _reject(oracle, report)


@pytest.mark.parametrize("fault", ["missing-native", "duplicated-native", "native-order-stale-index",
                                   "missing-candidate", "extra-candidate", "missing-query", "duplicate-query"])
def test_completeness_and_native_provenance_are_required(oracle, evidence, fault):
    report = deepcopy(evidence)
    query = report["queries"][0]
    chains = query["native_control"]["samples"][0]["chains"]
    if fault == "missing-native":
        chains.pop()
    elif fault == "duplicated-native":
        chains[1] = deepcopy(chains[0])
    elif fault == "native-order-stale-index":
        chains.reverse()
    elif fault == "missing-candidate":
        query["candidates"].pop()
        del query["rows"][-5:]
    elif fault == "extra-candidate":
        query["candidates"].append(deepcopy(query["candidates"][-1]))
    elif fault == "missing-query":
        report["queries"].pop()
    else:
        report["queries"][1] = deepcopy(query)
    _reject(oracle, report)


@pytest.mark.parametrize("query_index,candidate_index", [(1, 1), (2, 0), (0, 2)])
def test_stop_only_ranking_and_both_tie_break_failures_are_rejected(oracle, evidence, query_index, candidate_index):
    report = deepcopy(evidence)
    query = report["queries"][query_index]
    query["decisions"][0] = deepcopy(query["candidates"][candidate_index])
    _reject(oracle, report)


@pytest.mark.parametrize("fault", ["source-both", "graph-both", "native-transfer-both", "wrong-route-both",
                                   "wrong-service-both", "egress-cost-all-copies"])
def test_self_consistent_observation_drift_cannot_replace_the_contract(oracle, evidence, fault):
    report = deepcopy(evidence)
    query = report["queries"][0]
    if fault == "source-both":
        for key in ("source_table_sha256", "projected_table_sha256"):
            report["projections"]["mixed"][key]["stops.txt"] = "0" * 64
    elif fault == "graph-both":
        for phase in ("before", "after"):
            query["walking_index"]["graph_sha256_" + phase] = "0" * 64
    elif fault == "native-transfer-both":
        for phase in ("before", "after"):
            for transfer in query["street_transfers_" + phase][1]["transfers"]:
                if transfer["to_stop_id"] == "INTERSTOP_B_OUT":
                    transfer["distance_mm"] = 667000
    elif fault in ("wrong-route-both", "wrong-service-both"):
        for phase in ("before", "after"):
            for ride in query["native_catalog_" + phase]["schedules"]:
                if ride["trip_id"].endswith("BC_61"):
                    ride["route_id" if fault == "wrong-route-both" else "service_code"] = (
                        "INTERSTOP_ROUTE_BC" if fault == "wrong-route-both" else 0)
    else:
        for phase in ("before", "after"):
            query["walks_" + phase]["costs"]["egress"][0]["seconds"] = 303
            query["walks_" + phase]["paths"]["egress"][0]["travel_time_seconds"] = 303.0
            query["native_control"]["costs_" + phase]["egress"][0]["seconds"] = 303
    _reject(oracle, report)


@pytest.mark.parametrize("segment", [1, 3, 8])
def test_small_bus_distance_forgery_fails_the_independent_projected_length(oracle, evidence, segment):
    report = deepcopy(evidence)
    report["queries"][0]["rows"][segment]["distance_m"] += 0.01
    _reject(oracle, report)


@pytest.mark.parametrize("value", [None, [], "passed", 1])
def test_non_report_values_are_rejected(oracle, value):
    assert oracle.validate_transfer_final_walk(value)


def test_oracle_does_not_import_new_fixture_adapter_worker_or_r5py(oracle, monkeypatch):
    import builtins

    original = builtins.__import__
    blocked = {"routing_transfer_final_walk_fixture", "routing_transfer_final_walk_adapter",
               "_routing_transfer_final_walk_worker", "r5py"}

    def guarded(name, *args, **kwargs):
        assert name.split(".", 1)[0] not in blocked
        return original(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", guarded)
    importlib.reload(oracle)
