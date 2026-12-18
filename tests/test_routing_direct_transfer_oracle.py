"""Independently challenge mixed direct and transfer journey evidence."""
from copy import deepcopy
import importlib
import json
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/evidence/routing_direct_transfer_linux_2026-12-18.json"


@pytest.fixture(scope="module")
def evidence():
    return json.loads(EVIDENCE.read_bytes())


@pytest.fixture
def oracle(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    return importlib.import_module("routing_direct_transfer_oracle")


def _active(oracle, family="mixed"):
    return [ride for ride in oracle.expected_instances(family) if ride["active"]]


def _reject(oracle, report):
    assert oracle.validate_direct_transfer(report)
    assert report["direct_transfer_verified"] is False


def test_full_replay_reconstructs_all_fields_and_preserves_observations(oracle, evidence):
    report = deepcopy(evidence)
    observations = deepcopy((report["queries"], report["projections"]))
    derived = ("direct_transfer_verified", "cases_passed", "case_diagnostics", *oracle.TOTALS)
    for field in derived:
        report.pop(field)
    assert oracle.validate_direct_transfer(report) == []
    assert report == evidence
    assert (report["queries"], report["projections"]) == observations
    assert {key: report[key] for key in ("cases_passed", "candidate_options", "candidate_legs", "final_options",
        "no_path_samples", "direct_options", "transfer_options", "direct_winners", "transfer_winners",
        "destination_ties", "direct_only_samples", "stop_only_mistakes", "saved_1_second")} == {
        "cases_passed": 6, "candidate_options": 654, "candidate_legs": 2742, "final_options": 264,
        "no_path_samples": 96, "direct_options": 264, "transfer_options": 390, "direct_winners": 188,
        "transfer_winners": 76, "destination_ties": 76, "direct_only_samples": 36,
        "stop_only_mistakes": 76, "saved_1_second": 76}


@pytest.mark.parametrize("family", ["mixed", "same_day"])
def test_direct_keeps_its_own_service_date_and_all_inactive_instances(oracle, family):
    instances = oracle.expected_instances(family)
    active = [ride for ride in instances if ride["active"]]
    assert len(instances) == 16 and len(active) == 4
    assert [ride["projected_arrivals"] for ride in active] == [
        [90240, 90599], [90300, 90600], [90330, 91628], [91387, 91688]]
    assert active[2]["original_trip_id"] == "INTERSTOP_DIRECT_AD"
    assert active[2]["original_stop_ids"] == ["INTERSTOP_A", "INTERSTOP_D"]
    first_date = "2026-10-13" if family == "mixed" else "2026-10-14"
    assert [ride["original_service_date"] for ride in active] == [first_date, first_date, "2026-10-14", "2026-10-14"]
    assert active[2]["civil_departures"] == ["2026-10-14T01:05:30", "2026-10-14T01:27:08"]
    assert all(ride["projected_trip_id"] is None for ride in instances if not ride["active"])


@pytest.mark.parametrize("start,count", [(90004, 3), (90167, 3), (90168, 2), (90227, 2),
                                        (90228, 1), (90257, 1), (90258, 0), (90357, 0)])
def test_direct_and_feeder_boarding_have_independent_strict_boundaries(oracle, start, count):
    journeys = oracle.feasible_journeys(start, _active(oracle), {"INTERSTOP_D": 363, "INTERSTOP_C": 304})
    assert len(journeys) == count
    if count == 1:
        assert len(journeys[0]) == 1


@pytest.mark.parametrize("extra,count", [(0, 3), (1, 2)])
def test_direct_finish_includes_one_padding_interval_at_the_journey_limit(oracle, extra, count):
    active = _active(oracle)
    active[2]["projected_arrivals"][-1] = 90004 + 2400 - 60 - 363 + extra
    assert len(oracle.feasible_journeys(90004, active, {"INTERSTOP_D": 363, "INTERSTOP_C": 304})) == count


@pytest.mark.parametrize("limit,count", [(375, 1), (374, 0), (983, 3), (982, 1)])
def test_direct_does_not_inherit_the_transfer_walking_cost(oracle, limit, count):
    assert len(oracle.feasible_journeys(90004, _active(oracle),
        {"INTERSTOP_D": 363, "INTERSTOP_C": 304}, maximum_walk=limit)) == count


def test_physical_transfer_slack_does_not_affect_the_direct_bus(oracle):
    active = _active(oracle)
    active[3]["projected_departures"][0] = 91327  # Exactly sixty seconds after late feeder's 667-second walk.
    journeys = oracle.feasible_journeys(90004, active, {"INTERSTOP_D": 363, "INTERSTOP_C": 304})
    assert [[ride["original_trip_id"] for ride in rides] for rides in journeys] == [
        ["INTERSTOP_DIRECT_AD"], ["INTERSTOP_AB_EARLY", "INTERSTOP_BC_120"]]


def _transfer_query(d_target):
    names = ["INTERSTOP_A", "INTERSTOP_B_IN", "INTERSTOP_B_OUT", "INTERSTOP_C", "INTERSTOP_D"]
    adjacency = [[1], [0, 2], [1, 4], [4], [d_target]]
    rows = [dict(stop_index=source, stop_id=names[source], transfers=[
        dict(to_stop_index=target, to_stop_id=names[target], distance_mm=666799) for target in targets])
        for source, targets in enumerate(adjacency)]
    return dict(street_transfers_before=rows, street_transfers_after=deepcopy(rows))


@pytest.mark.parametrize("target", [2, 3])
def test_same_pattern_equal_distance_target_tie_accepts_either_native_order(oracle, target):
    oracle._transfers(_transfer_query(target))


@pytest.mark.parametrize("fault", ["duplicate-target", "both-tied-targets", "lost-required-pattern",
    "longer-distance", "outside-search-bound", "before-after-drift"])
def test_pattern_pruning_still_requires_complete_correct_transfer_inventory(oracle, fault):
    query = _transfer_query(3)
    rows = query["street_transfers_before"]
    if fault == "duplicate-target":
        rows[4]["transfers"].append(deepcopy(rows[4]["transfers"][0]))
    elif fault == "both-tied-targets":
        rows[4]["transfers"].append(dict(to_stop_index=2, to_stop_id="INTERSTOP_B_OUT", distance_mm=666799))
    elif fault == "lost-required-pattern":
        rows[1]["transfers"].pop()
    elif fault == "longer-distance":
        rows[4]["transfers"][0]["distance_mm"] = 666800
    elif fault == "outside-search-bound":
        rows[4]["transfers"] = [dict(to_stop_index=0, to_stop_id="INTERSTOP_A", distance_mm=2000397)]
    if fault != "before-after-drift":
        query["street_transfers_after"] = deepcopy(rows)
    else:
        query["street_transfers_after"][4]["transfers"].clear()
    with pytest.raises(ValueError):
        oracle._transfers(query)


@pytest.mark.parametrize("label,winner,finish", [("direct_faster", "direct", 92051),
    ("tied", "direct", 92052), ("transfer_faster", "transfer", 92051)])
def test_best_journey_uses_destination_arrival_then_ride_count(oracle, evidence, label, winner, finish):
    for family in ("mixed", "same_day"):
        query = next(item for item in evidence["queries"] if item["id"] == family + "_" + label)
        assert query["candidates"][0]["journey_kind"] == "direct"
        assert query["decisions"][0]["journey_kind"] == winner
        assert query["decisions"][0]["arrival_with_pad"] == finish
        assert query["decisions"][0]["ride_count"] == (1 if winner == "direct" else 2)
        direct_only = [item for item in query["decisions"] if 90228 <= item["departure_seconds"] < 90258]
        assert len(direct_only) == 6 and all(item["journey_kind"] == "direct" for item in direct_only)


def test_complete_mixed_row_spans_and_final_empty_samples(oracle, evidence):
    assert oracle.validate_direct_transfer(deepcopy(evidence)) == []
    for query in evidence["queries"]:
        assert [(c["row_start"], c["leg_count"], c["ride_count"]) for c in query["candidates"][:3]] == [
            (0, 3, 1), (3, 5, 2), (8, 5, 2)]
        assert sum(c["leg_count"] for c in query["candidates"]) == len(query["rows"]) == 457
        assert len([d for d in query["decisions"] if d["option"] is None]) == 16
        assert query["decisions"][-1]["departure_seconds"] == 90357


MUTATIONS = [
    pytest.param(("selection_policy",), ["ride_count", "destination_arrival"], id="rides-before-arrival"),
    pytest.param(("fallback_queries_attempted",), 1, id="hidden-extra-search"),
    pytest.param(("itinerary_adapter", "legs_snapshotted"), 3270, id="fixed-five-leg-accounting"),
    pytest.param(("projections", "mixed", "source_sha256"), "0" * 64, id="source-feed-pin"),
    pytest.param(("projections", "same_day", "projected_table_sha256", "trips.txt"), "0" * 64, id="projected-trip-pin"),
    pytest.param(("projections", "mixed", "instances", 2, "original_departures", 0), 3931, id="inactive-direct-clock"),
    pytest.param(("queries", 0, "walking_index", "source_sha256"), "0" * 64, id="five-stop-index-source"),
    pytest.param(("queries", 0, "walking_limits", "after", "access_limit_seconds"), 600, id="passenger-limit-drift"),
    pytest.param(("queries", 0, "candidates", 0, "ride_count"), 2, id="direct-relabelled-transfer"),
    pytest.param(("queries", 0, "candidates", 1, "row_start"), 5, id="fixed-five-row-offset"),
    pytest.param(("queries", 0, "candidates", 0, "leg_count"), 5, id="direct-span-steals-transfer-legs"),
    pytest.param(("queries", 0, "candidates", 0, "boarding_seconds"), [90240], id="wrong-direct-boarding"),
    pytest.param(("queries", 0, "candidates", 0, "journey_kind"), "transfer", id="wrong-kind"),
    pytest.param(("queries", 0, "candidates", 0, "end_stop_id"), "INTERSTOP_C", id="wrong-direct-terminal"),
    pytest.param(("queries", 0, "rows", 2, "departure_time"), "2026-10-14T01:27:08", id="direct-pad-omitted"),
    pytest.param(("queries", 0, "rows", 2, "departure_time"), "2026-10-14T01:29:08", id="direct-pad-doubled"),
    pytest.param(("queries", 0, "rows", 2, "travel_time_seconds"), 304.0, id="direct-uses-other-terminal-walk"),
    pytest.param(("queries", 0, "rows", 1, "distance_m"), 2005.70, id="direct-distance-forgery"),
    pytest.param(("queries", 0, "rows", 1, "wait_time_seconds"), 254.0, id="direct-wait-from-feeder-clock"),
    pytest.param(("queries", 0, "rows", 5, "travel_time_seconds"), 666.0, id="physical-transfer-rounded-down"),
    pytest.param(("queries", 0, "decisions", 0, "row_start"), 3, id="winner-reference-points-at-other-option"),
]


@pytest.mark.parametrize("path,value", MUTATIONS)
def test_rejects_changed_observations_despite_success_flag(oracle, evidence, path, value):
    report = deepcopy(evidence)
    target = report
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    report["direct_transfer_verified"] = True
    _reject(oracle, report)


@pytest.mark.parametrize("kind", ["direct", "transfer"])
def test_all_native_rounds_and_unpadded_terminal_states_are_checked(oracle, evidence, kind):
    report = deepcopy(evidence)
    chains = report["queries"][0]["native_control"]["samples"][0]["chains"]
    chain = next(chain for chain in chains if len(chain) == (3 if kind == "direct" else 5))
    chain[1]["round"] += 1
    _reject(oracle, report)
    report = deepcopy(evidence)
    chains = report["queries"][0]["native_control"]["samples"][0]["chains"]
    chain = next(chain for chain in chains if len(chain) == (3 if kind == "direct" else 5))
    chain[-1]["time"] += 60
    _reject(oracle, report)


@pytest.mark.parametrize("fault", ["missing-native", "duplicate-native", "missing-candidate", "extra-row",
    "missing-query", "missing-direct-only-sample", "catalog-self-consistent-direct-clock"])
def test_completeness_and_independent_identity_bindings(oracle, evidence, fault):
    report = deepcopy(evidence)
    query = report["queries"][0]
    if fault == "missing-native":
        query["native_control"]["samples"][0]["chains"].pop()
    elif fault == "duplicate-native":
        query["native_control"]["samples"][0]["chains"].append(deepcopy(query["native_control"]["samples"][0]["chains"][0]))
    elif fault == "missing-candidate":
        query["candidates"].pop(0)
        del query["rows"][:3]
    elif fault == "extra-row":
        query["rows"].append(deepcopy(query["rows"][-1]))
    elif fault == "missing-query":
        report["queries"].pop()
    elif fault == "missing-direct-only-sample":
        query["native_control"]["samples"].pop(38)
        query["decisions"].pop(38)
    else:
        for phase in ("before", "after"):
            ride = next(row for row in query["native_catalog_" + phase]["schedules"] if row["trip_id"].endswith("DIRECT_AD"))
            ride["departures"][0] += 1
    _reject(oracle, report)


def test_catalog_binds_feeders_and_direct_service_to_their_own_route_patterns(oracle, evidence):
    query = deepcopy(evidence["queries"][0])
    for phase in ("before", "after"):
        schedules = query["native_catalog_" + phase]["schedules"]
        early = next(row for row in schedules if row["trip_id"].endswith("AB_EARLY"))
        late = next(row for row in schedules if row["trip_id"].endswith("AB_LATE"))
        direct = next(row for row in schedules if row["trip_id"].endswith("DIRECT_AD"))
        next_pattern = max(row["pattern_index"] for row in schedules) + 1
        direct.update(pattern_index=early["pattern_index"],
                      trip_index=max(row["trip_index"] for row in schedules) + 1)
        late["pattern_index"] = next_pattern
    # Three total patterns alone does not prove the actual route membership.
    with pytest.raises(ValueError, match="One native pattern"):
        oracle._catalog(query, _active(oracle))


@pytest.mark.parametrize("query_index,wrong_option", [(1, 1), (2, 0), (2, 2)])
def test_fewer_rides_tie_and_faster_transfer_and_feeder_tie_are_enforced(oracle, evidence, query_index, wrong_option):
    report = deepcopy(evidence)
    query = report["queries"][query_index]
    query["decisions"][0] = deepcopy(query["candidates"][wrong_option])
    _reject(oracle, report)


def test_native_reordering_updates_only_actual_provenance_indices(oracle, evidence):
    report = deepcopy(evidence)
    for query in report["queries"]:
        lengths = {}
        for sample in query["native_control"]["samples"]:
            sample["chains"].reverse()
            lengths[sample["departure_seconds"]] = len(sample["chains"])
        for candidate in query["candidates"] + query["decisions"]:
            if candidate["native_path_index"] is not None:
                candidate["native_path_index"] = lengths[candidate["departure_seconds"]] - 1 - candidate["native_path_index"]
    assert oracle.validate_direct_transfer(report) == []


def test_oracle_imports_no_new_generator_adapter_worker_or_engine(oracle, monkeypatch):
    import builtins

    original = builtins.__import__
    denied = {"routing_direct_transfer_fixture", "routing_direct_transfer_adapter", "_routing_direct_transfer_worker", "r5py"}

    def guarded(name, *args, **kwargs):
        assert name.split(".", 1)[0] not in denied
        return original(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", guarded)
    importlib.reload(oracle)
