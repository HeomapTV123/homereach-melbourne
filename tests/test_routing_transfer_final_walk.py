"""Exercise the five-stop completion boundary with independent passenger clocks."""
from copy import deepcopy
from datetime import datetime, timedelta
import importlib
from pathlib import Path
from types import SimpleNamespace

import pytest
from shapely.geometry import LineString, shape

from test_routing_all_paths_adapter import Leg, MODES, Trip, _walks


ROOT = Path(__file__).resolve().parents[1]
MIDNIGHT = datetime(2026, 10, 13)
STOPS = ["INTERSTOP_" + name for name in ("A", "B_IN", "B_OUT", "C", "D")]
COORDINATES = (.006, .012, .018, .030, .024)
PREFIX = "projected-mixed.gtfs:"


def _clock(seconds):
    return (MIDNIGHT + timedelta(seconds=seconds)).isoformat()


def _line(start, end):
    return {"type": "LineString", "coordinates": [[start, .018], [end, .018]]}


def _schedule(pattern, trip, label, service, indices, clocks):
    identifier = "HRP_2026101" + ("3" if service == 0 else "4") + "_INTERSTOP_" + label
    return dict(pattern_index=pattern, trip_index=trip, trip_id=identifier,
                scoped_trip_id=PREFIX + identifier, route_id="INTERSTOP_ROUTE_" + label[:2],
                service_code=service, stop_indices=indices, stop_ids=[STOPS[i] for i in indices],
                arrivals=list(clocks), departures=list(clocks), frequency_based=False)


def passenger_query(*, destination=.027266, final_walks=(363, 304), start=90004):
    """Construct the accepted corridor without reading any implementation or report."""
    rides = [
        _schedule(0, 0, "AB_EARLY", 0, [0, 1], (90240, 90599)),
        _schedule(0, 1, "AB_LATE", 0, [0, 1], (90300, 90600)),
        _schedule(1, 0, "BC_61", 1, [2, 4], (91328, 91628)),
        _schedule(2, 0, "BC_120", 1, [2, 3], (91387, 91688)),
    ]
    paths, costs = {"access": [], "egress": []}, {"access": [], "egress": []}
    for role, index, seconds, distance, geometry in (
        ("access", 0, 12, 11.1, _line(.0061, .006)),
        ("egress", 3, final_walks[1], final_walks[1] - .2, _line(.03, destination)),
        ("egress", 4, final_walks[0], final_walks[0] - .2, _line(.024, destination)),
    ):
        identity = dict(mode="WALK", stop_index=index, stop_id=STOPS[index])
        costs[role].append(dict(identity, seconds=seconds))
        paths[role].append(dict(identity, travel_time_seconds=float(seconds), distance_m=distance,
                                geometry=geometry))
    walks = dict(costs=costs, paths=paths)
    transfer = dict(mode="WALK", geometry_nonempty=True, travel_time_seconds=667.0,
                    distance_m=666.799, geometry=_line(.012, .018), wait_time_seconds=0.0)
    request = dict(from_time=90000, to_time=90360)
    return dict(id="mixed_slower", departure="2026-10-14T01:00:00", destination_lon=destination,
                max_time_seconds=2400, max_time_walking_seconds=1200, max_public_transport_rides=2,
                active_service_bits=[0, 1], walks_before=walks, walks_after=deepcopy(walks),
                walking_controls=[dict(id="transfer", rows=[transfer])],
                native_catalog_before=dict(schedules=rides, stops=[
                    dict(stop_index=i, stop_id=stop, scoped_stop_id=PREFIX + stop)
                    for i, stop in enumerate(STOPS)]),
                native_control=dict(request=request, costs_before=deepcopy(costs),
                                    samples=[dict(departure_seconds=start,
                                                  derived_civil_departure=_clock(start), chains=[])]))


def _chain(query, first_index, second_index):
    first, second = [query["native_catalog_before"]["schedules"][i]
                     for i in (first_index, second_index)]
    start = query["native_control"]["samples"][0]["departure_seconds"]
    end = second["stop_indices"][-1]
    walk = next(row["seconds"] for row in query["walks_before"]["costs"]["egress"]
                if row["stop_index"] == end)
    foot = dict(pattern=-1, trip=-1, access_mode="WALK", egress_mode=None,
                board_time=-1, board_stop_position=-1, alight_stop_position=-1)

    def bus(ride, round_number):
        return dict(time=ride["arrivals"][-1], board_time=ride["departures"][0],
                    pattern=ride["pattern_index"], trip=ride["trip_index"], round=round_number,
                    stop=ride["stop_indices"][-1], board_stop_position=0, alight_stop_position=1,
                    access_mode="WALK", egress_mode=None)

    return [dict(foot, time=start + 12, stop=0, round=0), bus(first, 1),
            dict(foot, time=first["arrivals"][-1] + 666, stop=2, round=1), bus(second, 2),
            dict(foot, time=second["arrivals"][-1] + walk, stop=-1, round=0,
                 board_time=0, board_stop_position=0, alight_stop_position=0, egress_mode="WALK")]


@pytest.fixture
def adapter(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    return importlib.import_module("routing_transfer_final_walk_adapter")


def test_frozen_four_stop_completion_cannot_accept_two_final_stops(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    previous = importlib.import_module("routing_transfer_candidates_adapter")
    with pytest.raises(ValueError, match="reviewed two corridors"):
        previous.plan(passenger_query())


def test_plan_retains_four_complete_pairs_and_their_own_walks(adapter):
    query = passenger_query()
    original = deepcopy(query)
    choices = adapter.plan(query)[0]["choices"]
    assert query == original
    assert [(c["first"]["trip_id"].rsplit("_", 1)[-1], c["end_stop_id"])
            for c in choices] == [("EARLY", STOPS[4]), ("EARLY", STOPS[3]),
                                  ("LATE", STOPS[4]), ("LATE", STOPS[3])]
    assert [c["egress_seconds"] for c in choices] == [363, 304, 363, 304]
    assert [c["arrival_with_pad"] for c in choices] == [92051, 92052, 92051, 92052]
    assert all(c["origin"] == "timetable" and c["native_path_index"] is None for c in choices)


@pytest.mark.parametrize("start,count", [(90167, 4), (90168, 2), (90227, 2), (90228, 0)])
def test_boarding_has_a_strict_sixty_second_allowance(adapter, start, count):
    assert len(adapter.plan(passenger_query(start=start))[0]["choices"]) == count


@pytest.mark.parametrize("board,feeders", [(91328, ["EARLY", "LATE"]),
                                          (91327, ["EARLY"]), (91326, [])])
def test_transfer_feasibility_uses_the_measured_walk(adapter, board, feeders):
    query = passenger_query()
    ride = query["native_catalog_before"]["schedules"][2]
    ride["arrivals"][0] = ride["departures"][0] = board
    choices = adapter.plan(query)[0]["choices"]
    assert [c["first"]["trip_id"].rsplit("_", 1)[-1] for c in choices
            if c["end_stop_id"] == STOPS[4]] == feeders
    assert sum(c["end_stop_id"] == STOPS[3] for c in choices) == 2


@pytest.mark.parametrize("limit,terminals", [(982, []), (983, [3, 3]),
                                           (1041, [3, 3]), (1042, [4, 3, 4, 3])])
def test_total_walking_limit_is_checked_per_terminal(adapter, limit, terminals):
    query = passenger_query()
    query["max_time_walking_seconds"] = limit
    assert [c["end_stop_id"] for c in adapter.plan(query)[0]["choices"]] == [STOPS[i] for i in terminals]


@pytest.mark.parametrize("limit,terminals", [(2046, []), (2047, [4, 4]), (2048, [4, 3, 4, 3])])
def test_journey_limit_counts_final_walk_and_one_pad(adapter, limit, terminals):
    query = passenger_query()
    query["max_time_seconds"] = limit
    assert [c["end_stop_id"] for c in adapter.plan(query)[0]["choices"]] == [STOPS[i] for i in terminals]


def test_inactive_onward_trip_cannot_win_with_its_shorter_walk(adapter):
    query = passenger_query(destination=.027275, final_walks=(364, 303))
    query["native_catalog_before"]["schedules"][-1]["service_code"] = 2
    choices = adapter.plan(query)[0]["choices"]
    assert len(choices) == 2 and all(c["end_stop_id"] == STOPS[4] for c in choices)


@pytest.mark.parametrize("fault", ["duplicate-trip", "duplicate-native", "wrong-terminal",
                                   "missing-egress", "different-walk-cost", "fractional-clock"])
def test_ambiguous_or_inconsistent_input_is_rejected(adapter, fault):
    query = passenger_query()
    rides = query["native_catalog_before"]["schedules"]
    if fault == "duplicate-trip":
        rides[3]["scoped_trip_id"] = rides[2]["scoped_trip_id"]
    elif fault == "duplicate-native":
        query["native_control"]["samples"][0]["chains"] = [_chain(query, 0, 2)] * 2
    elif fault == "wrong-terminal":
        rides[3]["stop_ids"][-1] = STOPS[1]
    elif fault == "missing-egress":
        query["walks_before"]["paths"]["egress"].pop()
    elif fault == "different-walk-cost":
        query["walks_before"]["costs"]["egress"][0]["seconds"] += 1
    else:
        rides[3]["arrivals"][-1] += .5
    with pytest.raises((ValueError, KeyError)):
        adapter.plan(query)


def _serialize(adapter, query, monkeypatch):
    class TransferLeg(Leg):
        pass

    paths = query["walks_before"]["paths"]
    row = query["walking_controls"][0]["rows"][0]
    transfer = TransferLeg(transport_mode=MODES.WALK, distance=row["distance_m"],
                           geometry=shape(row["geometry"]), travel_time=timedelta(seconds=667))

    def transfer_path(start, end):
        assert (start, end) == (1, 2)
        return transfer

    planner = SimpleNamespace(request=SimpleNamespace(departure=MIDNIGHT),
                              _transit_access_paths=_walks(paths["access"]),
                              _transit_egress_paths=_walks(paths["egress"]),
                              _transit_transfer_path=transfer_path)
    loaded = []

    def geometry(source, state, ride):
        assert source is planner
        loaded.append((ride["pattern_index"], ride["trip_index"]))
        start, end = (COORDINATES[i] for i in ride["stop_indices"])
        return dict(feed=PREFIX[:-1], distance=abs(end - start) * 100_000,
                    geometry=LineString([(start, .018), (end, .018)]), agency_id="INTERSTOP",
                    route_id=ride["route_id"], start_stop_id=ride["stop_ids"][0],
                    end_stop_id=ride["stop_ids"][-1])

    monkeypatch.setattr(adapter, "_bus_details", geometry)
    original = deepcopy(query)
    result = adapter.materialize(planner, dict(Trip=Trip, TransitLeg=Leg, TransferLeg=TransferLeg), MODES, query)
    assert query == original
    assert len(loaded) == len(set(loaded)) == (4 if result["candidates"] else 0)
    for leg in [transfer, *planner._transit_access_paths[MODES.WALK].values(),
                *planner._transit_egress_paths[MODES.WALK].values()]:
        assert set(vars(leg)) == {"transport_mode", "distance", "geometry", "travel_time"}
    return result


@pytest.mark.parametrize("destination,walks,winner,arrival", [
    (.027266, (363, 304), 4, 92051),
    (.027270, (364, 304), 4, 92052),
    (.027275, (364, 303), 3, 92051),
])
def test_destination_selection_uses_real_walk_and_stable_tie_breaks(
        adapter, monkeypatch, destination, walks, winner, arrival):
    query = passenger_query(destination=destination, final_walks=walks)
    # Native provenance must not outrank the earlier feeder on an equal finish.
    query["native_control"]["samples"][0]["chains"] = [_chain(query, 1, 3)]
    result = _serialize(adapter, query, monkeypatch)
    decision, = result["decisions"]
    assert len(result["rows"]) == 20 and len(result["candidates"]) == 4
    assert decision["end_stop_id"] == STOPS[winner]
    assert decision["arrival_with_pad"] == arrival
    assert decision["scoped_trip_ids"][0].endswith("AB_EARLY")
    assert decision["origin"] == "timetable"
    for candidate in result["candidates"]:
        rows = result["rows"][candidate["option"] * 5:][:5]
        assert [r["mode"] for r in rows] == ["WALK", "BUS", "WALK", "BUS", "WALK"]
        assert rows[2]["travel_time_seconds"] == 667 and rows[2]["wait_time_seconds"] == 0
        end = datetime.fromisoformat(rows[4]["departure_time"]) + timedelta(seconds=rows[4]["travel_time_seconds"])
        assert (end - MIDNIGHT).total_seconds() == candidate["arrival_with_pad"]
        stop_arrival = datetime.fromisoformat(rows[3]["departure_time"]) + timedelta(seconds=rows[3]["travel_time_seconds"])
        assert (datetime.fromisoformat(rows[4]["departure_time"]) - stop_arrival).total_seconds() == 60
        assert rows[4]["travel_time_seconds"] == candidate["egress_seconds"]
    assert result["order_invariant"] is True


def test_multiple_native_paths_keep_identity_when_all_observations_reverse(adapter, monkeypatch):
    query = passenger_query()
    sample = query["native_control"]["samples"][0]
    sample["chains"] = [_chain(query, 0, 2), _chain(query, 0, 3)]
    first = _serialize(adapter, query, monkeypatch)
    sample["chains"].reverse()
    query["native_catalog_before"]["schedules"].reverse()
    query["active_service_bits"].reverse()
    query["walks_before"]["paths"]["egress"].reverse()
    second = _serialize(adapter, query, monkeypatch)
    assert first["rows"] == second["rows"]
    assert [c["native_path_index"] for c in first["candidates"]] == [0, 1, None, None]
    assert [c["native_path_index"] for c in second["candidates"]] == [1, 0, None, None]
    assert first["decisions"][0]["option"] == second["decisions"][0]["option"] == 0
    assert first["decisions"][0]["native_path_index"] == 0
    assert second["decisions"][0]["native_path_index"] == 1


def test_unreachable_start_retains_an_explicit_empty_decision(adapter, monkeypatch):
    query = passenger_query(start=90228)
    assert adapter.plan(query) == [dict(departure_seconds=90228, choices=[])]
    result = _serialize(adapter, query, monkeypatch)
    assert result["rows"] == result["candidates"] == []
    assert result["decisions"] == [dict(option=None, departure_seconds=90228, scoped_trip_ids=[],
                                        arrival_with_pad=None, origin=None, native_path_index=None,
                                        end_stop_id=None, egress_seconds=None)]


@pytest.mark.parametrize("raise_inside", [False, True])
def test_five_stop_index_is_restored_after_success_or_routing_error(monkeypatch, raise_inside):
    from routing_adapter_test_helpers import grid_network

    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    scope = importlib.import_module("routing_transfer_final_walk_scopes")
    graph_api = SimpleNamespace(STOP_COORDINATES=scope.STOPS, street_fixture=scope.prior.street_fixture,
                                index_base=scope.prior.index_base)
    network = grid_network(graph_api, monkeypatch)
    layer = network.street_layer._street_layer
    original = layer.spatialIndex
    try:
        with scope.corrected_index(network) as audit:
            assert layer.spatialIndex is not original
            assert audit["vertex_count"] == 54 and audit["directed_edge_count"] == 178
            assert audit["connector_pairs"] == 5 and audit["coverage_after"]["missing_edge_candidates"] == 0
            with pytest.raises(ValueError, match="overlap"):
                with scope.corrected_index(network):
                    pytest.fail("Nested index unexpectedly accepted")
            if raise_inside:
                raise RuntimeError("deliberate routing failure")
    except RuntimeError as error:
        assert raise_inside and str(error) == "deliberate routing failure"
    assert layer.spatialIndex is original
    assert audit["restored"] and audit["network_unchanged"]
    assert audit["graph_sha256_before"] == audit["graph_sha256_after"]


def test_fifth_stop_must_stay_on_its_declared_connector(monkeypatch):
    from routing_adapter_test_helpers import grid_network

    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    scope = importlib.import_module("routing_transfer_final_walk_scopes")
    graph_api = SimpleNamespace(STOP_COORDINATES=scope.STOPS, street_fixture=scope.prior.street_fixture,
                                index_base=scope.prior.index_base)
    network = grid_network(graph_api, monkeypatch)
    layer = network.street_layer._street_layer
    original = layer.spatialIndex
    layer.vertexStore.coordinates[-1] = (240_001, 180_000)
    with pytest.raises(ValueError, match="connector moved"):
        with scope.corrected_index(network):
            pytest.fail("Moved connector unexpectedly accepted")
    assert layer.spatialIndex is original
