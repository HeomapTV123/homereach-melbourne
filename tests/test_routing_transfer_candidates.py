"""Check timetable completion against recorded searches and independent winning trips."""
from copy import deepcopy
from datetime import datetime, timedelta
import importlib
import json
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/evidence"
MIDNIGHT = datetime(2026, 10, 13)


@pytest.fixture(scope="module")
def controls():
    return {platform: json.loads((EVIDENCE / (
        f"routing_valid_alternatives_{platform}_2026-12-12.json")).read_bytes())
        for platform in ("linux", "windows")}


@pytest.fixture(scope="module")
def evidence():
    return json.loads((EVIDENCE / "routing_transfer_candidates_linux_2026-12-15.json").read_bytes())


@pytest.fixture
def adapter(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    return importlib.import_module("routing_transfer_candidates_adapter")


def _ids(choice):
    return [choice[role]["scoped_trip_id"] for role in ("first", "second")]


def _sample(query, start):
    query["native_control"]["samples"] = [dict(
        departure_seconds=start, derived_civil_departure=(MIDNIGHT + timedelta(seconds=start)).isoformat(),
        chains=[])]
    return query


@pytest.mark.parametrize("case", range(8))
def test_plan_keeps_every_feasible_pair_and_records_native_origin(adapter, controls, case):
    query = deepcopy(controls["linux"]["queries"][case])
    before = deepcopy(query)
    planned = adapter.plan(query)
    assert query == before
    assert len(planned) == 60
    assert [len(sample["choices"]) for sample in planned] == [4] * 27 + [2] * 11 + [0] * 22
    assert sum(len(sample["choices"]) for sample in planned) == 130
    assert sum(c["origin"] == "native" for sample in planned for c in sample["choices"]) == 38
    schedules = {(s["pattern_index"], s["trip_index"]): s
                 for s in query["native_catalog_before"]["schedules"]}
    family_date = "20261013" if query["id"].startswith("mixed_") else "20261014"
    for plan, native in zip(planned, query["native_control"]["samples"], strict=True):
        assert plan["departure_seconds"] == native["departure_seconds"]
        pairs = [tuple(_ids(c)) for c in plan["choices"]]
        assert len(set(pairs)) == len(pairs)
        observed = [[schedules[state["pattern"], state["trip"]]["scoped_trip_id"]
                     for state in chain[1::2]] for chain in native["chains"]]
        for choice in plan["choices"]:
            first, second = choice["first"], choice["second"]
            ids = _ids(choice)
            assert f"HRP_{family_date}_INTERSTOP_AB_" in ids[0]
            assert "HRP_20261014_INTERSTOP_BC_" in ids[1]
            assert choice["arrival_with_pad"] == second["arrivals"][-1] + 60 + 12
            assert (choice["origin"] == "native") is (ids in observed)
            assert choice["native_path_index"] == (0 if ids in observed else None)
            assert first["departures"][0] > native["departure_seconds"] + 12 + 60
            assert second["departures"][0] > first["arrivals"][-1] + 667 + 60


@pytest.mark.parametrize("case", range(8))
def test_reordering_schedules_cannot_change_options_or_service_dates(adapter, controls, case):
    query = deepcopy(controls["linux"]["queries"][case])
    expected = adapter.plan(query)
    query["native_catalog_before"]["schedules"].reverse()
    query["active_service_bits"].reverse()
    assert adapter.plan(query) == expected


def test_empty_native_search_still_retains_the_timetable_options(adapter, controls):
    query = deepcopy(controls["linux"]["queries"][0])
    expected = adapter.plan(query)
    for sample in query["native_control"]["samples"]:
        sample["chains"] = []
    for sample in expected:
        for choice in sample["choices"]:
            choice.update(origin="timetable", native_path_index=None)
    assert adapter.plan(query) == expected


@pytest.mark.parametrize("start,early_pairs", [(90167, 2), (90168, 0)])
def test_first_boarding_requires_more_than_sixty_seconds(adapter, controls, start, early_pairs):
    query = _sample(deepcopy(controls["linux"]["queries"][0]), start)
    choices = adapter.plan(query)[0]["choices"]
    assert sum(c["first"]["trip_id"].endswith("_EARLY") for c in choices) == early_pairs
    assert sum(c["first"]["trip_id"].endswith("_LATE") for c in choices) == 2


@pytest.mark.parametrize("board,early_pairs", [(91328, 2), (91327, 1), (91326, 0)])
def test_transfer_uses_physical_walk_and_strict_sixty_second_boundary(adapter, controls, board, early_pairs):
    query = _sample(deepcopy(controls["linux"]["queries"][0]), 90004)
    onward = query["native_catalog_before"]["schedules"][2]
    onward["arrivals"][0] = onward["departures"][0] = board
    choices = adapter.plan(query)[0]["choices"]
    # At 91327 the late feeder would appear catchable with R5's 666 s estimate.
    # Its physical 667 s walk leaves exactly 60 s and must remove that pair.
    early = [c for c in choices if c["second"]["trip_id"].endswith("_61")]
    assert len(early) == early_pairs
    assert sum(c["second"]["trip_id"].endswith("_120") for c in choices) == 2
    if board == 91327:
        assert early[0]["first"]["trip_id"].endswith("_EARLY")


@pytest.mark.parametrize("extra,expected", [(0, 4), (1, 0)])
def test_full_destination_arrival_respects_the_request_horizon(adapter, controls, extra, expected):
    query = _sample(deepcopy(controls["linux"]["queries"][0]), 90004)
    for trip in query["native_catalog_before"]["schedules"][2:]:
        trip["arrivals"][-1] = trip["departures"][-1] = 90004 + 1800 - 60 - 12 + extra
    assert len(adapter.plan(query)[0]["choices"]) == expected


def test_inactive_onward_service_cannot_create_a_timetable_option(adapter, controls):
    query = _sample(deepcopy(controls["linux"]["queries"][0]), 90004)
    query["native_catalog_before"]["schedules"][-1]["service_code"] = 2
    choices = adapter.plan(query)[0]["choices"]
    assert len(choices) == 2
    assert all(c["second"]["trip_id"].endswith("_61") for c in choices)


@pytest.mark.parametrize("fault", ["duplicate-trip", "frequency", "fractional-clock", "wrong-stop", "duplicate-native"])
def test_reject_unsupported_or_ambiguous_observations(adapter, controls, fault):
    query = deepcopy(controls["linux"]["queries"][0])
    rides = query["native_catalog_before"]["schedules"]
    if fault == "duplicate-trip":
        rides[-1]["scoped_trip_id"] = rides[-2]["scoped_trip_id"]
    elif fault == "frequency":
        rides[-1]["frequency_based"] = True
    elif fault == "fractional-clock":
        rides[-1]["arrivals"][-1] += 0.5
    elif fault == "wrong-stop":
        rides[-1]["stop_ids"][0] = "INTERSTOP_A"
    else:
        query["native_control"]["samples"][0]["chains"] *= 2
    with pytest.raises(ValueError):
        adapter.plan(query)


def _arrival(rows):
    last = rows[-1]
    return (datetime.fromisoformat(last["departure_time"]) + timedelta(
        seconds=last["travel_time_seconds"]) - MIDNIGHT).total_seconds()


@pytest.mark.parametrize("platform", ["linux", "windows"])
def test_every_selected_trip_matches_previous_complete_control(evidence, controls, platform):
    """The expected clocks, waits and geometry come from the earlier real engine runs."""
    count = empty = 0
    for query, previous in zip(evidence["queries"], controls[platform]["merged"], strict=True):
        assert query["id"] == previous["id"]
        completion = query
        rows, candidates = completion["rows"], completion["candidates"]
        assert len(candidates) == 130 and len(rows) == 650
        assert [c["option"] for c in candidates] == list(range(130))
        assert sum(c["origin"] == "native" for c in candidates) == 38
        for decision, expected in zip(completion["decisions"], previous["samples"], strict=True):
            assert decision["departure_seconds"] == expected["departure_seconds"]
            if expected["final_option"] is None:
                assert decision == dict(departure_seconds=expected["departure_seconds"], option=None,
                                        scoped_trip_ids=[], arrival_with_pad=None, origin=None,
                                        native_path_index=None)
                empty += 1
                continue
            candidate = candidates[decision["option"]]
            assert decision == candidate
            assert candidate["scoped_trip_ids"] == expected["scoped_trip_ids"]
            actual = rows[5 * decision["option"]:5 * decision["option"] + 5]
            observed = previous["rows"][5 * expected["final_option"]:5 * expected["final_option"] + 5]
            reference = [dict(leg, option=decision["option"]) for leg in observed]
            if platform == "windows":
                for i in (1, 3):
                    reference[i]["distance_m"] = pytest.approx(observed[i]["distance_m"], rel=0, abs=2e-10)
            assert actual == reference
            assert candidate["arrival_with_pad"] == _arrival(observed)
            count += 1
    assert (count, empty) == (304, 176)


@pytest.fixture
def oracle(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    return importlib.import_module("routing_transfer_candidates_oracle")


def test_rebuild_all_counts_without_trusting_saved_summaries(evidence, oracle):
    data = deepcopy(evidence)
    expected = dict(native_samples=480, native_options=304, candidate_options=1040,
                    candidate_legs=5200, added_options=736, final_options=304,
                    no_path_samples=176, improved_options=152, retained_options=152,
                    saved_60_seconds=76, saved_1_second=76)
    assert set(oracle.TOTALS) == expected.keys()
    for key in (*expected, "cases_passed", "case_diagnostics", "transfer_candidates_verified"):
        del data[key]
    assert oracle.validate_transfer_candidates(data) == []
    assert data == evidence and data["cases_passed"] == 8
    assert {key: data[key] for key in expected} == expected


def _drop_unselected_pair(query):
    """Remove one complete losing option and adjust all remaining references."""
    removed = 2
    assert all(d["option"] != removed for d in query["decisions"])
    query["candidates"].pop(removed)
    del query["rows"][5 * removed:5 * removed + 5]
    for sequence in (query["candidates"], query["rows"], query["decisions"]):
        for item in sequence:
            if item["option"] is not None and item["option"] > removed:
                item["option"] -= 1


def _shorten_transfer(query):
    # Keep the timeline balanced so the walk measurement must expose the fault.
    query["rows"][2]["travel_time_seconds"] -= 1
    query["rows"][3]["wait_time_seconds"] += 1


def _double_pad(query):
    last = query["rows"][4]
    last["departure_time"] = (datetime.fromisoformat(last["departure_time"]) + timedelta(seconds=60)).isoformat()
    query["candidates"][0]["arrival_with_pad"] += 60


@pytest.mark.parametrize("alter", [
    pytest.param(lambda data, q: data.update(native_queries_attempted=9), id="extra-native-search"),
    pytest.param(lambda data, q: data.update(controls_read=1), id="read-the-answers"),
    pytest.param(lambda data, q: data.update(routing_ready=True), id="production-claim"),
    pytest.param(lambda data, q: _drop_unselected_pair(q), id="complete-nonwinning-pair-removed"),
    pytest.param(lambda data, q: q["candidates"][1].update(origin="native", native_path_index=0),
                 id="invented-native-provenance"),
    pytest.param(lambda data, q: q["candidates"][0].update(option=False), id="boolean-option"),
    pytest.param(lambda data, q: q["candidates"][0]["scoped_trip_ids"].__setitem__(
        0, q["candidates"][0]["scoped_trip_ids"][0].replace("20261013", "20261014")), id="wrong-service-day"),
    pytest.param(lambda data, q: _shorten_transfer(q), id="native-cost-used-as-physical-walk"),
    pytest.param(lambda data, q: _double_pad(q), id="double-final-allowance"),
    pytest.param(lambda data, q: q["decisions"].__setitem__(0, dict(q["candidates"][0])),
                 id="complete-but-slower-choice"),
    pytest.param(lambda data, q: data["queries"][2]["decisions"].__setitem__(
        0, dict(data["queries"][2]["candidates"][2])), id="later-feeder-wins-tie"),
    pytest.param(lambda data, q: q["decisions"][-1].update(option=0), id="phantom-unreachable-trip"),
    pytest.param(lambda data, q: q["native_control"]["samples"][0]["chains"].clear(),
                 id="lost-original-native-observation"),
])
def test_independent_oracle_rejects_changed_journeys_or_provenance(evidence, oracle, alter):
    data = deepcopy(evidence)
    alter(data, data["queries"][0])
    assert oracle.validate_transfer_candidates(data)
    assert data["transfer_candidates_verified"] is False


def test_materialize_keeps_two_native_paths_when_their_reference_indices_swap(adapter, evidence, monkeypatch):
    from types import SimpleNamespace
    from shapely.geometry import shape
    from test_routing_all_paths_adapter import Leg, MODES, Trip, _walks

    class TransferLeg(Leg):
        pass

    query = deepcopy(evidence["queries"][2])
    sample = query["native_control"]["samples"][0]
    query["native_control"]["samples"] = [sample]
    second_chain = deepcopy(sample["chains"][0])
    second_chain[1].update(trip=1, board_time=90300, time=90600)
    second_chain[2]["time"] = 90600 + 666
    sample["chains"].append(second_chain)
    walks = query["clock_alignment"]["requests"][0]["endpoint_walks_before"]["paths"]
    transfer_row = query["walking_controls"][2]["rows"][0]
    transfer = TransferLeg(transport_mode=MODES.WALK, distance=transfer_row["distance_m"],
                           geometry=shape(transfer_row["geometry"]),
                           travel_time=timedelta(seconds=transfer_row["travel_time_seconds"]))

    def transfer_path(start, end):
        assert (start, end) == (1, 2)
        return transfer

    planner = SimpleNamespace(request=SimpleNamespace(departure=MIDNIGHT),
                              _transit_access_paths=_walks(walks["access"]),
                              _transit_egress_paths=_walks(walks["egress"]),
                              _transit_transfer_path=transfer_path)
    buses = {row["route_id"]: row for row in query["rows"] if row["mode"] == "BUS"}

    def bus_details(source, _state, schedule):
        assert source is planner
        row = buses[schedule["route_id"]]
        return dict(feed=schedule["scoped_trip_id"].split(":", 1)[0], distance=row["distance_m"],
                    geometry=shape(row["geometry"]), agency_id=row["agency_id"], route_id=row["route_id"],
                    start_stop_id=row["start_stop_id"], end_stop_id=row["end_stop_id"])

    monkeypatch.setattr(adapter, "_bus_details", bus_details)
    classes = dict(Trip=Trip, TransitLeg=Leg, TransferLeg=TransferLeg)
    before = deepcopy(query)
    first = adapter.materialize(planner, classes, MODES, query)
    assert query == before
    sample["chains"].reverse()
    query["native_catalog_before"]["schedules"].reverse()
    reversed_before = deepcopy(query)
    second = adapter.materialize(planner, classes, MODES, query)
    assert query == reversed_before
    assert first["rows"] == second["rows"] == evidence["queries"][2]["rows"][:20]
    assert [c["native_path_index"] for c in first["candidates"]] == [0, None, 1, None]
    assert [c["native_path_index"] for c in second["candidates"]] == [1, None, 0, None]
    for original, reversed_result in zip(first["candidates"], second["candidates"], strict=True):
        assert {k: v for k, v in original.items() if k != "native_path_index"} == {
            k: v for k, v in reversed_result.items() if k != "native_path_index"}
    assert first["decisions"] == [first["candidates"][0]]
    assert second["decisions"] == [second["candidates"][0]]
    assert first["order_invariant"] is second["order_invariant"] is True
    for leg in (transfer, *planner._transit_access_paths[MODES.WALK].values(),
                *planner._transit_egress_paths[MODES.WALK].values()):
        assert set(vars(leg)) == {"distance", "geometry", "transport_mode", "travel_time"}
