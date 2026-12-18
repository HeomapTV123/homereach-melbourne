"""Adversarial checks of complete position-specific, dated bus journey evidence."""
from copy import deepcopy
import importlib
from itertools import product
import json
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/evidence/routing_intermediate_stops_linux_2026-12-18.json"
EGRESS = {"INTERSTOP_D": 363, "INTERSTOP_C": 304}


@pytest.fixture(scope="module")
def evidence():
    return json.loads(EVIDENCE.read_bytes())


@pytest.fixture
def oracle(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    return importlib.import_module("routing_intermediate_stops_oracle")


def _active(oracle, family="mixed"):
    return [ride for ride in oracle.expected_instances(family) if ride["active"]]


def _reject(oracle, report):
    assert oracle.validate_intermediate_stops(report)
    assert report["intermediate_stops_verified"] is False


@pytest.mark.parametrize("family", ["mixed", "same_day"])
def test_original_dates_and_all_inactive_five_stop_instances_are_preserved(oracle, family):
    instances = oracle.expected_instances(family)
    active = [ride for ride in instances if ride["active"]]
    assert len(instances) == 8 and len(active) == 2
    assert [ride["original_trip_id"] for ride in active] == ["INTERSTOP_MULTI_EARLY", "INTERSTOP_MULTI_LATE"]
    assert [ride["projected_arrivals"] for ride in active] == [
        [90180, 90240, 90600, 91628, 91688], [90240, 90300, 90660, 91688, 91748]]
    assert [ride["projected_departures"] for ride in active] == [
        [90180, 90330, 90660, 91658, 91688], [90240, 90390, 90720, 91718, 91748]]
    first_date = "2026-10-13" if family == "mixed" else "2026-10-14"
    assert [ride["original_service_date"] for ride in active] == [first_date, "2026-10-14"]
    assert all(ride["original_stop_ids"] == ["INTERSTOP_A", "INTERSTOP_B_IN", "INTERSTOP_B_OUT",
        "INTERSTOP_D", "INTERSTOP_C"] for ride in instances)
    assert max(value for ride in instances for value in ride["original_departures"]) == (91688 if family == "mixed" else 5348)
    for ride in instances:
        assert [departure - arrival for arrival, departure in zip(
            ride["original_arrivals"], ride["original_departures"], strict=True)] == [0, 90, 60, 30, 0]
        if not ride["active"]:
            assert ride["projected_trip_id"] is ride["projected_service_id"] is None
            assert ride["projected_arrivals"] is ride["projected_departures"] is None


@pytest.mark.parametrize("start,count", [(90004, 4), (90257, 4), (90258, 2), (90317, 2), (90318, 0)])
def test_strict_boarding_boundary_uses_b_in_departure_after_physical_access(oracle, start, count):
    journeys = oracle.feasible_journeys(start, _active(oracle), EGRESS)
    assert len(journeys) == count
    assert all(board == 1 and alight in (3, 4) for _, board, alight in journeys)


def test_passenger_can_board_after_vehicle_left_a_and_during_b_in_dwell(oracle):
    active = _active(oracle)
    # The first stop departed at 90180, but B_IN remains boardable until 90330.
    choices = oracle.feasible_journeys(90247, active, EGRESS)
    assert len(choices) == 4
    early = [choice for choice in choices if choice[0]["original_trip_id"].endswith("_EARLY")]
    assert [choice[2] for choice in early] == [3, 4]
    assert 90247 + 12 > active[0]["projected_arrivals"][1]
    assert active[0]["projected_departures"][1] - (90247 + 12) == 71


@pytest.mark.parametrize("limit,count", [(2046, 0), (2047, 1), (2048, 2), (2107, 3), (2108, 4)])
def test_journey_limit_includes_exactly_one_final_pad(oracle, limit, count):
    assert len(oracle.feasible_journeys(90004, _active(oracle), EGRESS, maximum=limit)) == count


@pytest.mark.parametrize("limit,count", [(315, 0), (316, 2), (374, 2), (375, 4)])
def test_walking_limit_contains_access_and_selected_egress_only(oracle, limit, count):
    assert len(oracle.feasible_journeys(90004, _active(oracle), EGRESS, maximum_walk=limit)) == count


def test_same_trip_alights_have_distinct_identities_and_explicit_tie_key(oracle):
    active = _active(oracle)
    egress = {"INTERSTOP_D": 364, "INTERSTOP_C": 304}
    choices = oracle.feasible_journeys(90004, active, egress)
    assert len(choices) == 4
    first, second = choices[:2]
    assert first[0] == second[0] and first[1] == second[1] == 1
    assert [first[2], second[2]] == [3, 4]
    assert oracle._score(first, egress)[:5] == oracle._score(second, egress)[:5]
    assert oracle._score(first, egress)[5] == (3,)
    assert min(reversed(choices), key=lambda choice: oracle._score(choice, egress)) == first


def test_hop_geometry_excludes_a_and_contains_only_boarded_hops(oracle):
    references = oracle._references(.027270)
    assert references["access_B_IN"]["path"] == [[.0121, .018], [.012, .018]]
    assert references["bus_3"]["path"] == [[.012, .018], [.018, .018], [.024, .018]]
    assert references["bus_4"]["path"] == [[.012, .018], [.018, .018], [.024, .018], [.030, .018]]
    assert references["direct"]["distance_m"] > 1200
    assert references["bus_3"]["distance_m"] > 1300
    assert references["bus_4"]["distance_m"] > 2000


def _transfer_query(b_in=0, b_out=1, d=2):
    names = ["INTERSTOP_A", "INTERSTOP_B_IN", "INTERSTOP_B_OUT", "INTERSTOP_C", "INTERSTOP_D"]
    targets = [1, b_in, b_out, 4, d]
    rows = [dict(stop_index=source, stop_id=names[source], transfers=[
        dict(to_stop_index=target, to_stop_id=names[target], distance_mm=666799)])
        for source, target in enumerate(targets)]
    return dict(street_transfers_before=rows, street_transfers_after=deepcopy(rows))


@pytest.mark.parametrize("b_in,b_out,d", list(product((0, 2), (1, 4), (2, 3))))
def test_every_native_equal_distance_neighbor_tie_is_allowed(oracle, b_in, b_out, d):
    oracle._transfers(_transfer_query(b_in, b_out, d))


@pytest.mark.parametrize("fault", ["both-neighbors", "no-target", "duplicate-origin", "wrong-distance",
    "beyond-bound", "wrong-global-id", "before-after-drift"])
def test_single_pattern_pruning_still_requires_complete_correct_inventory(oracle, fault):
    query = _transfer_query()
    rows = query["street_transfers_before"]
    if fault == "both-neighbors":
        rows[1]["transfers"].append(dict(to_stop_index=2, to_stop_id="INTERSTOP_B_OUT", distance_mm=666799))
    elif fault == "no-target":
        rows[4]["transfers"].clear()
    elif fault == "duplicate-origin":
        rows[4] = deepcopy(rows[0])
    elif fault == "wrong-distance":
        rows[1]["transfers"][0]["distance_mm"] = 666800
    elif fault == "beyond-bound":
        rows[4]["transfers"] = [dict(to_stop_index=0, to_stop_id="INTERSTOP_A", distance_mm=2000397)]
    elif fault == "wrong-global-id":
        rows[4]["transfers"][0]["to_stop_id"] = "INTERSTOP_D"
    if fault != "before-after-drift":
        query["street_transfers_after"] = deepcopy(rows)
    else:
        query["street_transfers_after"][4]["transfers"].clear()
    with pytest.raises(ValueError):
        oracle._transfers(query)


def test_full_replay_reconstructs_all_17_fields_without_changing_observations(oracle, evidence):
    report = deepcopy(evidence)
    observations = deepcopy((report["queries"], report["projections"]))
    derived = ("intermediate_stops_verified", "cases_passed", "case_diagnostics", *oracle.TOTALS)
    assert len(derived) == 17
    for field in derived:
        report.pop(field)
    assert oracle.validate_intermediate_stops(report) == []
    assert report == evidence
    assert (report["queries"], report["projections"]) == observations
    assert {key: report[key] for key in oracle.TOTALS} == {
        "native_samples": 360, "native_options": 648, "candidate_options": 1176, "candidate_legs": 3528,
        "added_options": 528, "final_options": 324, "no_path_samples": 36, "intermediate_boardings": 324,
        "intermediate_alightings": 216, "terminal_alightings": 108, "destination_ties": 108,
        "later_trip_only_samples": 60, "stop_only_mistakes": 108, "saved_1_second": 108}


@pytest.mark.parametrize("label,stop,finish", [("d_faster", "INTERSTOP_D", 92051),
    ("tied", "INTERSTOP_D", 92052), ("c_faster", "INTERSTOP_C", 92051)])
def test_final_walk_and_same_trip_position_tie_determine_winner(oracle, evidence, label, stop, finish):
    for family in ("mixed", "same_day"):
        query = next(item for item in evidence["queries"] if item["id"] == family + "_" + label)
        selected = query["decisions"][0]
        assert selected["end_stop_id"] == stop and selected["arrival_with_pad"] == finish
        assert selected["board_stop_positions"] == [1]
        assert selected["alight_stop_positions"] == ([3] if stop.endswith("_D") else [4])
        assert len(query["candidates"]) == 196 and len(query["rows"]) == 588
        assert sum(len(sample["chains"]) for sample in query["native_control"]["samples"]) == 108


def test_dwell_and_selected_hops_are_materialized_per_alight(oracle, evidence):
    assert oracle.validate_intermediate_stops(deepcopy(evidence)) == []
    query = evidence["queries"][0]
    d_bus, c_bus = query["rows"][1], query["rows"][4]
    assert d_bus["departure_time"] == c_bus["departure_time"] == "2026-10-14T01:05:30"
    assert d_bus["travel_time_seconds"] == 1298.0 and c_bus["travel_time_seconds"] == 1358.0
    # B_IN's ninety-second dwell is outside both ride durations; B_OUT's sixty
    # seconds are inside both. Continuing from D adds its thirty-second dwell
    # and the thirty-second final hop, while alighting at D adds neither.
    assert c_bus["travel_time_seconds"] - d_bus["travel_time_seconds"] == 60
    assert d_bus["wait_time_seconds"] == c_bus["wait_time_seconds"] == 314.0
    assert d_bus["geometry"]["coordinates"] == [[.012, .018], [.018, .018], [.024, .018]]
    assert c_bus["geometry"]["coordinates"] == [[.012, .018], [.018, .018], [.024, .018], [.030, .018]]
    assert [(row["row_start"], row["alight_stop_positions"], row["origin"]) for row in query["candidates"][:4]] == [
        (0, [3], "native"), (3, [4], "native"), (6, [3], "timetable"), (9, [4], "timetable")]


def test_late_only_samples_and_empty_samples_keep_real_departure_grid(oracle, evidence):
    for query in evidence["queries"]:
        late_only = [row for row in query["decisions"] if 90258 <= row["departure_seconds"] < 90318]
        assert len(late_only) == 10
        assert all(row["scoped_trip_ids"][0].endswith("MULTI_LATE") for row in late_only)
        empty = [row for row in query["decisions"] if row["option"] is None]
        assert [row["departure_seconds"] for row in empty] == [90320, 90327, 90334, 90342, 90349, 90357]
        assert all(row == oracle._empty(row["departure_seconds"]) for row in empty)


MUTATIONS = [
    pytest.param(("selection_policy",), ["destination_arrival", "ride_count"], id="position-tie-policy-omitted"),
    pytest.param(("fallback_queries_attempted",), 1, id="hidden-extra-search"),
    pytest.param(("physical_transfer_model",), "interstop_B_IN_to_B_OUT_native_street_walk", id="spurious-transfer-model"),
    pytest.param(("itinerary_adapter", "legs_snapshotted"), 3527, id="snapshot-leg-accounting"),
    pytest.param(("projections", "mixed", "source_sha256"), "0" * 64, id="source-feed-pin"),
    pytest.param(("projections", "same_day", "projected_table_sha256", "stop_times.txt"), "0" * 64, id="projected-dwell-pin"),
    pytest.param(("projections", "mixed", "instances", 0, "original_departures", 1), 90331, id="inactive-board-clock"),
    pytest.param(("projections", "mixed", "instances", 2, "original_service_date"), "2026-10-14", id="original-service-date"),
    pytest.param(("queries", 0, "origin_lon"), .0061, id="old-a-origin"),
    pytest.param(("queries", 0, "max_public_transport_rides"), 2, id="two-rides-enabled"),
    pytest.param(("queries", 0, "walking_index", "source_sha256"), "0" * 64, id="street-index-source"),
    pytest.param(("queries", 0, "walking_limits", "after", "access_limit_seconds"), 600, id="passenger-limit-drift"),
    pytest.param(("queries", 0, "candidates", 0, "board_stop_positions"), [0], id="boards-first-position"),
    pytest.param(("queries", 0, "candidates", 0, "alight_stop_positions"), [4], id="alight-index-confused-with-position"),
    pytest.param(("queries", 0, "candidates", 0, "alighting_seconds"), [91658], id="alights-after-dwell"),
    pytest.param(("queries", 0, "candidates", 0, "boarding_seconds"), [90240], id="boards-at-arrival-clock"),
    pytest.param(("queries", 0, "candidates", 0, "start_stop_id"), "INTERSTOP_A", id="old-first-stop-id"),
    pytest.param(("queries", 0, "candidates", 1, "native_path_index"), 7, id="nonexistent-native-position-identity"),
    pytest.param(("queries", 0, "candidates", 1, "row_start"), 0, id="shared-row-span-for-same-trip"),
    pytest.param(("queries", 0, "rows", 1, "departure_time"), "2026-10-14T01:04:00", id="bus-includes-board-dwell"),
    pytest.param(("queries", 0, "rows", 1, "travel_time_seconds"), 1238.0, id="bus-omits-interior-dwell"),
    pytest.param(("queries", 0, "rows", 1, "travel_time_seconds"), 1328.0, id="d-alight-includes-d-dwell"),
    pytest.param(("queries", 0, "rows", 4, "travel_time_seconds"), 1328.0, id="c-alight-omits-d-dwell"),
    pytest.param(("queries", 0, "rows", 1, "distance_m"), 1337.13, id="selected-hop-distance-forgery"),
    pytest.param(("queries", 0, "rows", 1, "wait_time_seconds"), 224.0, id="wait-to-arrival-not-departure"),
    pytest.param(("queries", 0, "rows", 2, "departure_time"), "2026-10-14T01:27:08", id="final-pad-omitted"),
    pytest.param(("queries", 0, "rows", 2, "departure_time"), "2026-10-14T01:29:08", id="final-pad-doubled"),
    pytest.param(("queries", 0, "rows", 2, "travel_time_seconds"), 304.0, id="d-uses-c-egress"),
    pytest.param(("queries", 0, "decisions", 0, "row_start"), 3, id="winner-points-at-other-alight"),
]


@pytest.mark.parametrize("path,value", MUTATIONS)
def test_changed_observations_fail_even_when_success_is_claimed(oracle, evidence, path, value):
    report, target = deepcopy(evidence), None
    target = report
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    report["intermediate_stops_verified"] = True
    _reject(oracle, report)


@pytest.mark.parametrize("fault", ["prefix-a", "d-suffix-c", "c-omits-d-hop", "reverse-bus", "reuse-d-geometry-for-c"])
def test_complete_bus_geometry_must_match_the_exact_selected_hops(oracle, evidence, fault):
    report = deepcopy(evidence)
    rows = report["queries"][0]["rows"]
    if fault == "prefix-a":
        rows[1]["geometry"]["coordinates"].insert(0, [.006, .018])
    elif fault == "d-suffix-c":
        rows[1]["geometry"]["coordinates"].append([.030, .018])
    elif fault == "c-omits-d-hop":
        rows[4]["geometry"]["coordinates"].pop(2)
    elif fault == "reverse-bus":
        rows[1]["geometry"]["coordinates"].reverse()
    else:
        rows[4]["geometry"] = deepcopy(rows[1]["geometry"])
        rows[4]["distance_m"] = rows[1]["distance_m"]
    _reject(oracle, report)


@pytest.mark.parametrize("fault", ["global-position-swap", "board-a", "bad-round", "native-pad",
    "missing-native", "duplicate-native", "missing-candidate", "missing-late-only-sample", "extra-row",
    "missing-query", "native-trip-clock-forgery", "second-pattern"])
def test_native_position_binding_and_complete_inventory_are_checked(oracle, evidence, fault):
    report = deepcopy(evidence)
    query = report["queries"][0]
    chains = query["native_control"]["samples"][0]["chains"]
    chain = next(chain for chain in chains if chain[1]["alight_stop_position"] == 3)
    if fault == "global-position-swap":
        chain[1]["stop"], chain[1]["alight_stop_position"] = 3, 4
    elif fault == "board-a":
        chain[0]["stop"] = chain[1]["board_stop_position"] = 0
    elif fault == "bad-round":
        chain[1]["round"] += 1
    elif fault == "native-pad":
        chain[-1]["time"] += 60
    elif fault == "missing-native":
        chains.pop()
    elif fault == "duplicate-native":
        chains.append(deepcopy(chain))
    elif fault == "missing-candidate":
        query["candidates"].pop(1)
        del query["rows"][3:6]
    elif fault == "missing-late-only-sample":
        query["native_control"]["samples"].pop(45)
        query["decisions"].pop(45)
    elif fault == "extra-row":
        query["rows"].append(deepcopy(query["rows"][-1]))
    elif fault == "missing-query":
        report["queries"].pop()
    else:
        for phase in ("before", "after"):
            ride = query["native_catalog_" + phase]["schedules"][1]
            if fault == "native-trip-clock-forgery":
                ride["departures"][1] += 1
            else:
                ride["pattern_index"] += 1
    _reject(oracle, report)


@pytest.mark.parametrize("query_index,wrong_option", [(1, 1), (2, 0), (0, 2), (1, 3)])
def test_full_six_key_ranking_rejects_wrong_alight_or_later_trip(oracle, evidence, query_index, wrong_option):
    report = deepcopy(evidence)
    query = report["queries"][query_index]
    query["decisions"][0] = deepcopy(query["candidates"][wrong_option])
    _reject(oracle, report)


def test_native_reordering_changes_only_real_provenance_indices(oracle, evidence):
    report = deepcopy(evidence)
    for query in report["queries"]:
        lengths = {}
        for sample in query["native_control"]["samples"]:
            sample["chains"].reverse()
            lengths[sample["departure_seconds"]] = len(sample["chains"])
        for candidate in query["candidates"] + query["decisions"]:
            if candidate["native_path_index"] is not None:
                candidate["native_path_index"] = lengths[candidate["departure_seconds"]] - 1 - candidate["native_path_index"]
    assert oracle.validate_intermediate_stops(report) == []


def test_oracle_imports_no_new_generator_adapter_worker_runner_or_engine(oracle, monkeypatch):
    import builtins

    original = builtins.__import__
    denied = {"routing_intermediate_stops_fixture", "routing_intermediate_stops_adapter",
        "_routing_intermediate_stops_worker", "run_routing_intermediate_stops_test", "r5py"}

    def guarded(name, *args, **kwargs):
        assert name.split(".", 1)[0] not in denied
        return original(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", guarded)
    importlib.reload(oracle)
