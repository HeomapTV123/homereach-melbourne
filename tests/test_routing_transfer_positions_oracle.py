"""Adversarial checks of both interior rides, native hops and physical transfers."""
from copy import deepcopy
import importlib
from itertools import product
import json
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/evidence/routing_transfer_positions_linux_2026-12-18.json"
EGRESS = {"INTERSTOP_D": 363, "INTERSTOP_C": 304}


@pytest.fixture(scope="module")
def evidence():
    return json.loads(EVIDENCE.read_bytes())


@pytest.fixture
def oracle(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    return importlib.import_module("routing_transfer_positions_oracle")


def _active(oracle, family="mixed"):
    return [ride for ride in oracle.expected_instances(family) if ride["active"]]


def _reject(oracle, report):
    assert oracle.validate_transfer_positions(report)
    assert report["transfer_positions_verified"] is False


@pytest.mark.parametrize("family", ["mixed", "same_day"])
def test_original_dates_all_four_positions_and_inactive_instances_are_preserved(oracle, family):
    instances = oracle.expected_instances(family)
    active = [ride for ride in instances if ride["active"]]
    assert len(instances) == 12 and len(active) == 3
    assert [ride["original_trip_id"] for ride in active] == ["INTERSTOP_POSITION_FEEDER_EARLY",
        "INTERSTOP_POSITION_FEEDER_LATE", "INTERSTOP_POSITION_ONWARD"]
    assert [ride["projected_arrivals"] for ride in active] == [
        [89700, 90210, 90599, 93000], [89760, 90270, 90659, 93060], [89700, 91320, 91628, 91688]]
    assert [ride["projected_departures"] for ride in active] == [
        [89700, 90240, 90629, 93000], [89760, 90300, 90689, 93060], [89700, 91387, 91658, 91688]]
    first_day = "2026-10-13" if family == "mixed" else "2026-10-14"
    assert [ride["original_service_date"] for ride in active] == [first_day, first_day, "2026-10-14"]
    assert [ride["original_service_id"] for ride in active] == ["INTERSTOP_FIRST", "INTERSTOP_FIRST", "INTERSTOP_SECOND"]
    assert [ride["original_stop_ids"] for ride in active] == [
        ["INTERSTOP_D", "INTERSTOP_A", "INTERSTOP_B_IN", "INTERSTOP_C"],
        ["INTERSTOP_D", "INTERSTOP_A", "INTERSTOP_B_IN", "INTERSTOP_C"],
        ["INTERSTOP_B_IN", "INTERSTOP_B_OUT", "INTERSTOP_D", "INTERSTOP_C"]]
    assert max(value for ride in instances for value in ride["original_departures"]) == (93060 if family == "mixed" else 6660)
    assert [departure - arrival for arrival, departure in zip(
        active[0]["projected_arrivals"], active[0]["projected_departures"], strict=True)] == [0, 30, 30, 0]
    assert [departure - arrival for arrival, departure in zip(
        active[2]["projected_arrivals"], active[2]["projected_departures"], strict=True)] == [0, 67, 30, 0]
    assert all(ride["projected_departures"][0] < 90000 for ride in active)
    assert all(ride["projected_arrivals"][-1] > 90360 + 2400 for ride in active[:2])
    for ride in instances:
        if not ride["active"]:
            assert ride["projected_trip_id"] is ride["projected_service_id"] is None
            assert ride["projected_arrivals"] is ride["projected_departures"] is None


@pytest.mark.parametrize("start,count", [(90004, 4), (90167, 4), (90168, 2), (90227, 2), (90228, 0), (90357, 0)])
def test_first_strict_boarding_uses_interior_a_departure_after_physical_access(oracle, start, count):
    journeys = oracle.feasible_journeys(start, _active(oracle), EGRESS)
    assert len(journeys) == count
    assert all(alight in (2, 3) for _, _, alight in journeys)


def test_boarding_after_prefix_departure_and_arrival_clock_do_not_collapse(oracle):
    active = _active(oracle)
    choices = oracle.feasible_journeys(90167, active, EGRESS)
    assert len(choices) == 4
    first = choices[0][0]
    assert first["projected_departures"][0] == 89700 < 90167
    assert first["projected_arrivals"][1] - (90167 + 12) == 31
    assert first["projected_departures"][1] - (90167 + 12) == 61
    # Replacing the interior departure by its arrival wrongly loses both early
    # choices, even though the bus's first-stop departure is already in the past.
    active[0]["projected_departures"][1] = active[0]["projected_arrivals"][1]
    assert len(oracle.feasible_journeys(90167, active, EGRESS)) == 2


def test_late_transfer_requires_arrival_departure_and_full_physical_walk(oracle):
    active = _active(oracle)
    first, _, onward = active
    late = active[1]
    assert onward["projected_departures"][1] - first["projected_arrivals"][2] - 667 == 121
    assert onward["projected_departures"][1] - late["projected_arrivals"][2] - 667 == 61
    assert onward["projected_arrivals"][1] < late["projected_arrivals"][2] + 667
    assert onward["projected_departures"][1] - late["projected_departures"][2] - 667 == 31
    assert len(oracle.feasible_journeys(90168, active, EGRESS)) == 2
    onward["projected_departures"][1] -= 1
    # Native floor(666799 mm / 1000) leaves 61 seconds. The real 667-second
    # walking leg leaves exactly 60 seconds and must reject the late connection.
    assert onward["projected_departures"][1] - late["projected_arrivals"][2] - 666 == 61
    assert oracle.feasible_journeys(90168, active, EGRESS) == []
    assert len(oracle.feasible_journeys(90004, active, EGRESS)) == 2


@pytest.mark.parametrize("limit,count", [(2046, 0), (2047, 2), (2048, 4)])
def test_journey_limit_contains_exactly_one_final_pad(oracle, limit, count):
    assert len(oracle.feasible_journeys(90004, _active(oracle), EGRESS, maximum=limit)) == count


@pytest.mark.parametrize("limit,count", [(982, 0), (983, 2), (1041, 2), (1042, 4)])
def test_total_walking_bound_contains_access_transfer_and_selected_egress(oracle, limit, count):
    assert len(oracle.feasible_journeys(90004, _active(oracle), EGRESS, maximum_walk=limit)) == count


def test_both_trip_ids_still_need_position_identity_and_sixth_tie_key(oracle):
    egress = {"INTERSTOP_D": 364, "INTERSTOP_C": 304}
    choices = oracle.feasible_journeys(90004, _active(oracle), egress)
    early_d, early_c, late_d, late_c = choices
    assert early_d[:2] == early_c[:2] and late_d[:2] == late_c[:2]
    assert oracle._identity(early_d, "feed:") != oracle._identity(early_c, "feed:")
    assert oracle._score(early_d, egress)[:5] == oracle._score(early_c, egress)[:5]
    assert oracle._score(early_d, egress)[5] == (2, 2)
    assert oracle._score(early_c, egress)[5] == (2, 3)
    assert min(reversed(choices), key=lambda choice: oracle._score(choice, egress)) == early_d


def test_selected_hops_exclude_both_prefixes_and_feeder_suffix(oracle):
    references = oracle._references(.027270)
    assert references["access"]["path"] == [[.0061, .018], [.006, .018]]
    assert references["bus_AB"]["path"] == [[.006, .018], [.012, .018]]
    assert references["transfer"]["path"] == [[.012, .018], [.018, .018]]
    assert references["bus_BD"]["path"] == [[.018, .018], [.024, .018]]
    assert references["bus_BC"]["path"] == [[.018, .018], [.024, .018], [.030, .018]]
    assert references["direct"]["distance_m"] > 1200


def _transfer_query(b_out=1, d=(3,)):
    names = ["INTERSTOP_A", "INTERSTOP_B_IN", "INTERSTOP_B_OUT", "INTERSTOP_C", "INTERSTOP_D"]
    targets = [(1,), (0, 2), (b_out,), (4,), d]
    rows = [dict(stop_index=source, stop_id=names[source], transfers=[
        dict(to_stop_index=target, to_stop_id=names[target], distance_mm=666799) for target in choices])
        for source, choices in enumerate(targets)]
    return dict(street_transfers_before=rows, street_transfers_after=deepcopy(rows))


@pytest.mark.parametrize("b_out,d", list(product((1, 4), ((3,), (2, 3)))))
def test_all_four_correlated_native_transfer_inventories_are_allowed(oracle, b_out, d):
    oracle._transfers(_transfer_query(b_out, d))


@pytest.mark.parametrize("fault", ["b-out-both-neighbors", "missing-required-b-out", "missing-required-a",
    "self-prefix", "no-target", "duplicate-target", "duplicate-origin", "wrong-distance", "beyond-bound",
    "wrong-global-id", "before-after-drift"])
def test_nearest_pattern_pruning_rejects_impossible_or_incomplete_inventory(oracle, fault):
    query = _transfer_query()
    rows = query["street_transfers_before"]
    if fault == "b-out-both-neighbors":
        rows[2]["transfers"].append(dict(to_stop_index=4, to_stop_id="INTERSTOP_D", distance_mm=666799))
    elif fault == "missing-required-b-out":
        rows[1]["transfers"].pop()
    elif fault == "missing-required-a":
        rows[1]["transfers"].pop(0)
    elif fault == "self-prefix":
        rows[1]["transfers"].append(dict(to_stop_index=1, to_stop_id="INTERSTOP_B_IN", distance_mm=0))
    elif fault == "no-target":
        rows[4]["transfers"].clear()
    elif fault == "duplicate-target":
        rows[1]["transfers"].append(deepcopy(rows[1]["transfers"][0]))
    elif fault == "duplicate-origin":
        rows[4] = deepcopy(rows[0])
    elif fault == "wrong-distance":
        rows[1]["transfers"][1]["distance_mm"] = 666800
    elif fault == "beyond-bound":
        rows[0]["transfers"] = [dict(to_stop_index=2, to_stop_id="INTERSTOP_B_OUT", distance_mm=1333598)]
    elif fault == "wrong-global-id":
        rows[2]["transfers"][0]["to_stop_id"] = "INTERSTOP_D"
    if fault != "before-after-drift":
        query["street_transfers_after"] = deepcopy(rows)
    else:
        query["street_transfers_after"][4]["transfers"].clear()
    with pytest.raises(ValueError):
        oracle._transfers(query)


def test_full_replay_rebuilds_all_twenty_fields_without_changing_observations(oracle, evidence):
    report = deepcopy(evidence)
    observations = deepcopy((report["queries"], report["projections"]))
    derived = ("transfer_positions_verified", "cases_passed", "case_diagnostics", *oracle.TOTALS)
    assert len(derived) == 20
    for field in derived:
        report.pop(field)
    assert oracle.validate_transfer_positions(report) == []
    assert report == evidence
    assert (report["queries"], report["projections"]) == observations
    assert {key: report[key] for key in oracle.TOTALS} == {
        "native_samples": 360, "native_options": 456, "candidate_options": 780, "candidate_legs": 3900,
        "added_options": 324, "final_options": 228, "no_path_samples": 132,
        "first_intermediate_boardings": 228, "first_intermediate_alightings": 228,
        "onward_intermediate_boardings": 228, "onward_intermediate_alightings": 152, "terminal_alightings": 76,
        "destination_ties": 76, "feeder_tie_samples": 162, "later_feeder_only_samples": 66,
        "stop_only_mistakes": 76, "saved_1_second": 76}


@pytest.mark.parametrize("label,stop,finish", [("d_faster", "INTERSTOP_D", 92051),
    ("tied", "INTERSTOP_D", 92052), ("c_faster", "INTERSTOP_C", 92051)])
def test_destination_walk_then_feeder_then_alight_position_determine_winner(oracle, evidence, label, stop, finish):
    for family in ("mixed", "same_day"):
        query = next(item for item in evidence["queries"] if item["id"] == family + "_" + label)
        selected = query["decisions"][0]
        assert selected["end_stop_id"] == stop and selected["arrival_with_pad"] == finish
        assert selected["scoped_trip_ids"][0].endswith("FEEDER_EARLY")
        assert selected["board_stop_positions"] == [1, 1]
        assert selected["alight_stop_positions"] == ([2, 2] if stop.endswith("_D") else [2, 3])
        assert selected["leg_count"] == 5 and selected["ride_count"] == 2
        assert len(query["candidates"]) == 130 and len(query["rows"]) == 650
        assert sum(len(sample["chains"]) for sample in query["native_control"]["samples"]) == 76


def test_both_dwell_boundaries_physical_transfer_and_one_final_pad_are_materialized(oracle, evidence):
    assert oracle.validate_transfer_positions(deepcopy(evidence)) == []
    query = evidence["queries"][0]
    rows = query["rows"]
    assert [row["mode"] for row in rows[:5]] == ["WALK", "BUS", "WALK", "BUS", "WALK"]
    assert rows[1]["departure_time"] == "2026-10-14T01:04:00"
    assert rows[1]["travel_time_seconds"] == rows[11]["travel_time_seconds"] == 359.0
    assert rows[2]["departure_time"] == "2026-10-14T01:09:59"
    assert rows[12]["departure_time"] == "2026-10-14T01:10:59"
    assert rows[2]["travel_time_seconds"] == rows[12]["travel_time_seconds"] == 667.0
    assert rows[3]["wait_time_seconds"] == 121.0 and rows[13]["wait_time_seconds"] == 61.0
    assert rows[3]["departure_time"] == rows[8]["departure_time"] == "2026-10-14T01:23:07"
    assert rows[3]["travel_time_seconds"] == 241.0 and rows[8]["travel_time_seconds"] == 301.0
    assert rows[4]["departure_time"] == "2026-10-14T01:28:08"
    assert rows[9]["departure_time"] == "2026-10-14T01:29:08"
    assert [(item["row_start"], item["alight_stop_positions"], item["origin"]) for item in query["candidates"][:4]] == [
        (0, [2, 2], "native"), (5, [2, 3], "native"), (10, [2, 2], "timetable"), (15, [2, 3], "timetable")]


def test_full_native_hops_and_native_floor_transfer_are_preserved(oracle, evidence):
    for query in evidence["queries"]:
        hops = {item["route_id"]: item for item in query["native_hops_before"]}
        feeder = hops["INTERSTOP_ROUTE_POSITION_FEEDER"]
        onward = hops["INTERSTOP_ROUTE_POSITION_ONWARD"]
        assert feeder["stop_indices"] == [4, 0, 1, 3]
        assert onward["stop_indices"] == [1, 2, 4, 3]
        assert [hop["coordinates"] for hop in feeder["hops"]] == [
            [[.024, .018], [.006, .018]], [[.006, .018], [.012, .018]], [[.012, .018], [.030, .018]]]
        assert [hop["coordinates"] for hop in onward["hops"]] == [
            [[.012, .018], [.018, .018]], [[.018, .018], [.024, .018]], [[.024, .018], [.030, .018]]]
        sample = next(sample for sample in query["native_control"]["samples"] if sample["departure_seconds"] == 90168)
        for chain in sample["chains"]:
            assert len(chain) == 5 and chain[1]["alight_stop_position"] == 2
            assert chain[1]["time"] == 90659 and chain[2]["time"] == 91325
            assert chain[2]["time"] - chain[1]["time"] == 666
            assert chain[3]["board_time"] - chain[2]["time"] == 62
        assert query["native_hops_after"] == query["native_hops_before"]


def test_tie_counters_separate_feeder_identity_from_final_alight_position(oracle, evidence):
    report = deepcopy(evidence)
    report.update(destination_ties=184, feeder_tie_samples=-1, transfer_positions_verified=False)
    assert oracle.validate_transfer_positions(report) == []
    assert report["destination_ties"] == 76 and report["feeder_tie_samples"] == 162
    for case in report["case_diagnostics"]:
        assert case["destination_ties"] == (38 if case["id"].endswith("_tied") else 0)
        assert case["feeder_tie_samples"] == 27 and case["later_feeder_only_samples"] == 11


def test_late_only_and_empty_samples_preserve_the_actual_departure_grid(oracle, evidence):
    for query in evidence["queries"]:
        late = [item for item in query["decisions"] if 90168 <= item["departure_seconds"] < 90228]
        assert [item["departure_seconds"] for item in late] == [
            90168, 90171, 90178, 90184, 90189, 90192, 90197, 90201, 90205, 90213, 90221]
        assert all(item["scoped_trip_ids"][0].endswith("FEEDER_LATE") for item in late)
        empty = [item for item in query["decisions"] if item["option"] is None]
        assert [item["departure_seconds"] for item in empty] == [
            90229, 90233, 90241, 90247, 90254, 90257, 90263, 90267, 90270, 90276, 90282,
            90288, 90296, 90301, 90305, 90312, 90320, 90327, 90334, 90342, 90349, 90357]
        assert all(item == oracle._empty(item["departure_seconds"]) for item in empty)


MUTATIONS = [
    pytest.param(("selection_policy",), ["destination_arrival", "ride_count"], id="both-position-tie-keys-omitted"),
    pytest.param(("fallback_queries_attempted",), 1, id="hidden-extra-search"),
    pytest.param(("physical_transfer_model",), "none_one_ride_only", id="physical-transfer-disabled"),
    pytest.param(("walking_queries_attempted",), 18, id="missing-transfer-controls"),
    pytest.param(("itinerary_adapter", "legs_snapshotted"), 3899, id="snapshot-leg-accounting"),
    pytest.param(("walking_correction", "origin", "routers_created"), 49, id="hidden-extra-walk"),
    pytest.param(("walking_correction", "origin", "states_registered"), 53, id="lost-walking-state"),
    pytest.param(("walking_correction", "geometry", "segments_constructed"), 53, id="lost-walking-geometry"),
    pytest.param(("projections", "mixed", "source_sha256"), "0" * 64, id="source-feed-pin"),
    pytest.param(("projections", "same_day", "projected_table_sha256", "shapes.txt"), "0" * 64, id="shape-distance-pin"),
    pytest.param(("projections", "mixed", "instances", 0, "original_arrivals", 3), 92760, id="unused-suffix-clock"),
    pytest.param(("projections", "mixed", "instances", 1, "original_service_id"), "INTERSTOP_SECOND", id="late-feeder-wrong-service"),
    pytest.param(("projections", "mixed", "coverage", "max_source_seconds_cap"), 91688, id="old-source-cap"),
    pytest.param(("queries", 0, "origin_lon"), .0121, id="wrong-passenger-origin"),
    pytest.param(("queries", 0, "max_public_transport_rides"), 1, id="second-ride-disabled"),
    pytest.param(("queries", 0, "walking_index", "source_sha256"), "0" * 64, id="street-index-source"),
    pytest.param(("queries", 0, "walking_limits", "after", "access_limit_seconds"), 600, id="walking-limit-drift"),
    pytest.param(("queries", 0, "candidates", 0, "board_stop_positions"), [0, 1], id="first-board-global-index"),
    pytest.param(("queries", 0, "candidates", 0, "board_stop_positions"), [1, 2], id="second-board-global-index"),
    pytest.param(("queries", 0, "candidates", 0, "alight_stop_positions"), [1, 2], id="first-alight-global-index"),
    pytest.param(("queries", 0, "candidates", 0, "alight_stop_positions"), [2, 4], id="second-alight-global-index"),
    pytest.param(("queries", 0, "candidates", 0, "alighting_seconds"), [90629, 91658], id="both-alight-departure-clocks"),
    pytest.param(("queries", 0, "candidates", 0, "boarding_seconds"), [90210, 91320], id="both-board-arrival-clocks"),
    pytest.param(("queries", 0, "candidates", 0, "start_stop_id"), "INTERSTOP_D", id="unridden-feeder-prefix"),
    pytest.param(("queries", 0, "candidates", 1, "native_path_index"), 7, id="nonexistent-native-position-identity"),
    pytest.param(("queries", 0, "candidates", 1, "row_start"), 0, id="shared-span-for-other-alight"),
    pytest.param(("queries", 0, "rows", 1, "departure_time"), "2026-10-14T01:03:30", id="feeder-includes-board-dwell"),
    pytest.param(("queries", 0, "rows", 1, "travel_time_seconds"), 389.0, id="feeder-includes-alight-dwell"),
    pytest.param(("queries", 0, "rows", 2, "departure_time"), "2026-10-14T01:10:29", id="transfer-starts-after-dwell"),
    pytest.param(("queries", 0, "rows", 2, "travel_time_seconds"), 666.0, id="physical-transfer-uses-native-floor"),
    pytest.param(("queries", 0, "rows", 3, "departure_time"), "2026-10-14T01:22:00", id="onward-boards-at-arrival"),
    pytest.param(("queries", 0, "rows", 3, "travel_time_seconds"), 271.0, id="d-alight-includes-d-dwell"),
    pytest.param(("queries", 0, "rows", 8, "travel_time_seconds"), 271.0, id="c-alight-omits-d-dwell"),
    pytest.param(("queries", 0, "rows", 13, "wait_time_seconds"), 31.0, id="late-transfer-uses-feeder-departure"),
    pytest.param(("queries", 0, "rows", 13, "wait_time_seconds"), 62.0, id="physical-wait-uses-native-floor"),
    pytest.param(("queries", 0, "rows", 4, "departure_time"), "2026-10-14T01:27:08", id="final-pad-omitted"),
    pytest.param(("queries", 0, "rows", 4, "departure_time"), "2026-10-14T01:29:08", id="final-pad-doubled"),
    pytest.param(("queries", 0, "rows", 4, "travel_time_seconds"), 304.0, id="d-uses-c-egress"),
    pytest.param(("queries", 0, "decisions", 0, "row_start"), 5, id="winner-points-at-other-alight"),
]


@pytest.mark.parametrize("path,value", MUTATIONS)
def test_changed_observations_fail_even_when_success_is_claimed(oracle, evidence, path, value):
    report = deepcopy(evidence)
    target = report
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    report["transfer_positions_verified"] = True
    _reject(oracle, report)


@pytest.mark.parametrize("fault", ["feeder-prefix", "feeder-suffix", "onward-prefix", "d-suffix-c",
    "c-omits-d", "reverse-feeder", "reverse-transfer", "reuse-d-for-c"])
def test_five_leg_geometry_is_exactly_the_travelled_hops_and_physical_walk(oracle, evidence, fault):
    report = deepcopy(evidence)
    rows = report["queries"][0]["rows"]
    if fault == "feeder-prefix":
        rows[1]["geometry"]["coordinates"].insert(0, [.024, .018])
    elif fault == "feeder-suffix":
        rows[1]["geometry"]["coordinates"].append([.030, .018])
    elif fault == "onward-prefix":
        rows[3]["geometry"]["coordinates"].insert(0, [.012, .018])
    elif fault == "d-suffix-c":
        rows[3]["geometry"]["coordinates"].append([.030, .018])
    elif fault == "c-omits-d":
        rows[8]["geometry"]["coordinates"].pop(1)
    elif fault == "reverse-feeder":
        rows[1]["geometry"]["coordinates"].reverse()
    elif fault == "reverse-transfer":
        rows[2]["geometry"]["coordinates"].reverse()
    else:
        rows[8]["geometry"] = deepcopy(rows[3]["geometry"])
        rows[8]["distance_m"] = rows[3]["distance_m"]
    _reject(oracle, report)


@pytest.mark.parametrize("segment", [1, 3, 8, 11, 18])
def test_projected_bus_distance_is_independent_of_shape_distance_and_geographic_length(oracle, evidence, segment):
    report = deepcopy(evidence)
    report["queries"][0]["rows"][segment]["distance_m"] += .01
    _reject(oracle, report)


@pytest.mark.parametrize("fault", ["unused-prefix", "unused-suffix", "wrong-route", "global-position-confusion",
    "missing-pattern", "duplicate-pattern", "extra-hop-vertex", "before-after-drift"])
def test_complete_native_hops_bind_unused_pattern_parts_and_actual_global_indices(oracle, evidence, fault):
    report = deepcopy(evidence)
    query = report["queries"][0]
    hops = query["native_hops_before"]
    feeder = next(item for item in hops if item["route_id"] == "INTERSTOP_ROUTE_POSITION_FEEDER")
    if fault == "unused-prefix":
        feeder["hops"][0]["coordinates"][0] = [.012, .018]
    elif fault == "unused-suffix":
        feeder["hops"][-1]["coordinates"][-1] = [.024, .018]
    elif fault == "wrong-route":
        feeder["route_id"] = "INTERSTOP_ROUTE_POSITION_ONWARD"
    elif fault == "global-position-confusion":
        feeder["stop_indices"] = [0, 1, 2, 3]
    elif fault == "missing-pattern":
        hops.pop()
    elif fault == "duplicate-pattern":
        hops[1] = deepcopy(hops[0])
    elif fault == "extra-hop-vertex":
        feeder["hops"][0]["coordinates"].insert(1, [.018, .018])
    if fault != "before-after-drift":
        query["native_hops_after"] = deepcopy(hops)
    else:
        query["native_hops_after"][0]["hops"].pop()
    _reject(oracle, report)


@pytest.mark.parametrize("fault", ["first-board-global", "first-alight-global", "second-board-global",
    "second-alight-global", "first-alight-dwell", "second-board-arrival", "transfer-ceiling", "bad-round",
    "native-final-pad", "missing-native", "duplicate-native", "wrong-native-position-index", "missing-candidate",
    "missing-sample", "extra-row", "missing-query", "unused-prefix-clock", "unused-suffix-clock", "split-feeder-pattern"])
def test_native_chain_position_binding_and_complete_inventory_are_checked(oracle, evidence, fault):
    report = deepcopy(evidence)
    query = report["queries"][0]
    chains = query["native_control"]["samples"][0]["chains"]
    chain = next(chain for chain in chains if chain[3]["alight_stop_position"] == 2)
    if fault == "first-board-global":
        chain[1]["board_stop_position"] = 0
    elif fault == "first-alight-global":
        chain[1]["alight_stop_position"] = 1
    elif fault == "second-board-global":
        chain[3]["board_stop_position"] = 2
    elif fault == "second-alight-global":
        chain[3]["alight_stop_position"] = 4
    elif fault == "first-alight-dwell":
        chain[1]["time"] += 30
    elif fault == "second-board-arrival":
        chain[3]["board_time"] -= 67
    elif fault == "transfer-ceiling":
        chain[2]["time"] += 1
    elif fault == "bad-round":
        chain[2]["round"] = 2
    elif fault == "native-final-pad":
        chain[-1]["time"] += 60
    elif fault == "missing-native":
        chains.pop()
    elif fault == "duplicate-native":
        chains.append(deepcopy(chain))
    elif fault == "wrong-native-position-index":
        first, second = query["candidates"][:2]
        first["native_path_index"], second["native_path_index"] = second["native_path_index"], first["native_path_index"]
    elif fault == "missing-candidate":
        query["candidates"].pop(1)
        del query["rows"][5:10]
    elif fault == "missing-sample":
        query["native_control"]["samples"].pop(27)
        query["decisions"].pop(27)
    elif fault == "extra-row":
        query["rows"].append(deepcopy(query["rows"][-1]))
    elif fault == "missing-query":
        report["queries"].pop()
    else:
        for phase in ("before", "after"):
            ride = next(item for item in query["native_catalog_" + phase]["schedules"]
                        if item["trip_id"].endswith("FEEDER_LATE"))
            if fault == "unused-prefix-clock":
                ride["departures"][0] += 1
            elif fault == "unused-suffix-clock":
                ride["arrivals"][3] -= 1
            else:
                ride["pattern_index"] = 2
    _reject(oracle, report)


@pytest.mark.parametrize("query_index,wrong_option", [(1, 1), (2, 0), (0, 2), (1, 3)])
def test_six_key_ranking_rejects_wrong_alight_or_later_feeder(oracle, evidence, query_index, wrong_option):
    report = deepcopy(evidence)
    query = report["queries"][query_index]
    query["decisions"][0] = deepcopy(query["candidates"][wrong_option])
    _reject(oracle, report)


def test_native_reordering_changes_only_real_full_identity_provenance_indices(oracle, evidence):
    report = deepcopy(evidence)
    for query in report["queries"]:
        lengths = {}
        for sample in query["native_control"]["samples"]:
            sample["chains"].reverse()
            lengths[sample["departure_seconds"]] = len(sample["chains"])
        for candidate in query["candidates"] + query["decisions"]:
            if candidate["native_path_index"] is not None:
                candidate["native_path_index"] = lengths[candidate["departure_seconds"]] - 1 - candidate["native_path_index"]
    assert oracle.validate_transfer_positions(report) == []


@pytest.mark.parametrize("value", [None, [], "passed", 1])
def test_non_report_values_are_rejected(oracle, value):
    assert oracle.validate_transfer_positions(value)


def test_oracle_imports_no_new_generator_adapter_worker_runner_or_engine(oracle, monkeypatch):
    import builtins

    original = builtins.__import__
    denied = {"routing_transfer_positions_fixture", "routing_transfer_positions_adapter",
        "_routing_transfer_positions_worker", "run_routing_transfer_positions_test", "r5py"}

    def guarded(name, *args, **kwargs):
        assert name.split(".", 1)[0] not in denied
        return original(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", guarded)
    importlib.reload(oracle)
