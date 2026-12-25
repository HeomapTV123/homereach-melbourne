"""Compare three-leg direct journeys with five-leg transfer journeys."""
from copy import deepcopy
from contextlib import nullcontext
from datetime import datetime, timedelta
import importlib
from pathlib import Path
from types import SimpleNamespace

import pytest
from shapely.geometry import LineString, shape

from test_routing_all_paths_adapter import Leg, MODES, Trip, _walks
from test_routing_transfer_final_walk import passenger_query as transfer_query, _chain


ROOT = Path(__file__).resolve().parents[1]
MIDNIGHT = datetime(2026, 10, 13)


def mixed_query(*, start=90004, destination=.027266, final_walks=(363, 304)):
    query = transfer_query(start=start, destination=destination, final_walks=final_walks)
    query["id"] = "mixed_direct_faster"
    direct = query["native_catalog_before"]["schedules"][2]
    direct.update(trip_id="HRP_20261014_INTERSTOP_DIRECT_AD",
                  scoped_trip_id="test.gtfs:HRP_20261014_INTERSTOP_DIRECT_AD",
                  route_id="INTERSTOP_ROUTE_AD", stop_indices=[0, 4],
                  stop_ids=["INTERSTOP_A", "INTERSTOP_D"],
                  arrivals=[90330, 91628], departures=[90330, 91628])
    query["street_transfers_before"] = [dict(stop_index=1, transfers=[
        dict(to_stop_index=2, distance_mm=666799)])]
    return query


def native_direct(query):
    """A direct path has access, one boarding and egress, without a transfer state."""
    full = _chain(query, 2, 2)
    return [full[0], full[1], full[-1]]


@pytest.fixture
def adapter(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    return importlib.import_module("routing_direct_transfer_adapter")


def test_previous_transfer_only_planner_rejects_the_direct_corridor(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    previous = importlib.import_module("routing_transfer_final_walk_adapter")
    with pytest.raises(ValueError, match="reviewed five-stop corridors"):
        previous.plan(mixed_query())


def test_combined_catalog_contains_direct_and_both_feeders(adapter):
    query = mixed_query()
    original = deepcopy(query)
    choices = adapter.plan(query)[0]["choices"]
    assert query == original
    assert [c["journey_kind"] for c in choices] == ["direct", "transfer", "transfer"]
    assert [len(c["rides"]) for c in choices] == [1, 2, 2]
    assert [c["arrival_with_pad"] for c in choices] == [92051, 92052, 92052]
    assert [c["rides"][0]["departures"][0] for c in choices] == [90330, 90240, 90300]


@pytest.mark.parametrize("start,kinds", [
    (90167, ["direct", "transfer", "transfer"]),
    (90168, ["direct", "transfer"]),
    (90227, ["direct", "transfer"]),
    (90228, ["direct"]), (90257, ["direct"]), (90258, []),
])
def test_each_first_boarding_obeys_its_own_strict_boundary(adapter, start, kinds):
    choices = adapter.plan(mixed_query(start=start))[0]["choices"]
    assert [c["journey_kind"] for c in choices] == kinds


@pytest.mark.parametrize("limit,kinds", [
    (374, []), (375, ["direct"]), (982, ["direct"]),
    (983, ["direct", "transfer", "transfer"]),
])
def test_direct_walking_budget_does_not_include_a_transfer(adapter, limit, kinds):
    query = mixed_query()
    query["max_time_walking_seconds"] = limit
    assert [c["journey_kind"] for c in adapter.plan(query)[0]["choices"]] == kinds


@pytest.mark.parametrize("limit,kinds", [
    (2046, []), (2047, ["direct"]), (2048, ["direct", "transfer", "transfer"]),
])
def test_journey_budget_uses_final_arrival_with_exactly_one_pad(adapter, limit, kinds):
    query = mixed_query()
    query["max_time_seconds"] = limit
    assert [c["journey_kind"] for c in adapter.plan(query)[0]["choices"]] == kinds


@pytest.mark.parametrize("board,transfer_count", [(91328, 2), (91327, 1), (91326, 0)])
def test_physical_transfer_boundary_cannot_remove_the_direct_bus(adapter, board, transfer_count):
    query = mixed_query()
    onward = query["native_catalog_before"]["schedules"][3]
    onward["arrivals"][0] = onward["departures"][0] = board
    choices = adapter.plan(query)[0]["choices"]
    assert sum(c["journey_kind"] == "transfer" for c in choices) == transfer_count
    assert sum(c["journey_kind"] == "direct" for c in choices) == 1


def serialize(adapter, query, monkeypatch):
    class TransferLeg(Leg):
        pass

    observed = query["walking_controls"][0]["rows"][0]
    transfer = TransferLeg(transport_mode=MODES.WALK, distance=observed["distance_m"],
                           geometry=shape(observed["geometry"]), travel_time=timedelta(seconds=667))
    paths = query["walks_before"]["paths"]
    planner = SimpleNamespace(request=SimpleNamespace(departure=MIDNIGHT),
        _transit_access_paths=_walks(paths["access"]), _transit_egress_paths=_walks(paths["egress"]),
        _transit_transfer_path=lambda source, target: transfer)
    stops = {0: .006, 1: .012, 2: .018, 3: .030, 4: .024}
    loaded = []

    def geometry_details(current, state, ride):
        assert current is planner
        loaded.append((ride["pattern_index"], ride["trip_index"]))
        geometry = LineString([(stops[i], .018) for i in ride["stop_indices"]])
        return dict(distance=geometry.length * 111000, geometry=geometry, agency_id="Fictional",
                    route_id=ride["route_id"], start_stop_id=ride["stop_ids"][0],
                    end_stop_id=ride["stop_ids"][-1])

    monkeypatch.setattr(adapter, "_bus_details", geometry_details)
    before = deepcopy(query)
    result = adapter.materialize(planner, {"Trip": Trip, "TransitLeg": Leg,
                                          "TransferLeg": TransferLeg}, MODES, query)
    assert query == before
    assert len(loaded) == len(set(loaded))
    for leg in [transfer, *planner._transit_access_paths[MODES.WALK].values(),
                *planner._transit_egress_paths[MODES.WALK].values()]:
        assert set(vars(leg)) == {"transport_mode", "distance", "geometry", "travel_time"}
    return result


@pytest.mark.parametrize("destination,walks,kind,arrival", [
    (.027266, (363, 304), "direct", 92051),
    (.027270, (364, 304), "direct", 92052),
    (.027275, (364, 303), "transfer", 92051),
])
def test_destination_time_then_fewer_rides_decides_the_winner(
        adapter, monkeypatch, destination, walks, kind, arrival):
    query = mixed_query(destination=destination, final_walks=walks)
    # Only the later feeder has native provenance; it must not gain ranking priority.
    query["native_control"]["samples"][0]["chains"] = [_chain(query, 1, 3)]
    result = serialize(adapter, query, monkeypatch)
    winner, = result["decisions"]
    assert winner["journey_kind"] == kind and winner["arrival_with_pad"] == arrival
    assert winner["origin"] == "timetable"
    if kind == "transfer":
        assert winner["scoped_trip_ids"][0].endswith("AB_EARLY")
    else:
        assert winner["boarding_seconds"] == [90330]
    assert [c["row_start"] for c in result["candidates"]] == [0, 3, 8]
    assert [c["leg_count"] for c in result["candidates"]] == [3, 5, 5]
    assert len(result["rows"]) == 13
    for candidate in result["candidates"]:
        group = result["rows"][candidate["row_start"]:][:candidate["leg_count"]]
        assert [row["mode"] for row in group] == (["WALK", "BUS"] * candidate["ride_count"] + ["WALK"])
        stop = datetime.fromisoformat(group[-2]["departure_time"]) + timedelta(seconds=group[-2]["travel_time_seconds"])
        final = datetime.fromisoformat(group[-1]["departure_time"])
        assert (final - stop).total_seconds() == 60
        assert (final + timedelta(seconds=group[-1]["travel_time_seconds"]) - MIDNIGHT).total_seconds() == candidate["arrival_with_pad"]


def test_late_direct_only_then_empty_departures_have_correct_offsets(adapter, monkeypatch):
    query = mixed_query(start=90228)
    query["native_control"]["samples"].append(dict(departure_seconds=90258, chains=[]))
    result = serialize(adapter, query, monkeypatch)
    assert len(result["rows"]) == 3 and len(result["candidates"]) == 1
    direct, empty = result["decisions"]
    assert direct["journey_kind"] == "direct" and direct["row_start"] == 0
    assert empty == dict(option=None, row_start=None, leg_count=0, ride_count=0, journey_kind=None,
        departure_seconds=90258, scoped_trip_ids=[], boarding_seconds=[], arrival_with_pad=None,
        origin=None, native_path_index=None, end_stop_id=None, egress_seconds=None)


def test_mixed_native_references_survive_reversal_with_actual_indices(adapter, monkeypatch):
    query = mixed_query()
    sample = query["native_control"]["samples"][0]
    sample["chains"] = [native_direct(query), _chain(query, 0, 3)]
    first = serialize(adapter, query, monkeypatch)
    sample["chains"].reverse()
    query["native_catalog_before"]["schedules"].reverse()
    second = serialize(adapter, query, monkeypatch)
    assert first["rows"] == second["rows"]
    assert [c["native_path_index"] for c in first["candidates"]] == [0, 1, None]
    assert [c["native_path_index"] for c in second["candidates"]] == [1, 0, None]
    assert first["decisions"][0]["option"] == second["decisions"][0]["option"] == 0


@pytest.mark.parametrize("fault", ["duplicate", "native-duplicate", "inactive-native", "native-round",
    "native-stop", "native-final-clock", "wrong-corridor", "missing-walk", "fractional-time"])
def test_invalid_mixed_catalog_or_native_identity_fails(adapter, fault):
    query = mixed_query()
    rides = query["native_catalog_before"]["schedules"]
    sample = query["native_control"]["samples"][0]
    sample["chains"] = [native_direct(query)]
    if fault == "duplicate":
        rides.append(deepcopy(rides[2]))
    elif fault == "native-duplicate":
        sample["chains"].append(deepcopy(sample["chains"][0]))
    elif fault == "inactive-native":
        rides[2]["service_code"] = 9
    elif fault == "native-round":
        sample["chains"][0][1]["round"] = 2
    elif fault == "native-stop":
        sample["chains"][0][1]["stop"] = 3
    elif fault == "native-final-clock":
        sample["chains"][0][-1]["time"] += 1
    elif fault == "wrong-corridor":
        rides[2]["stop_ids"][-1] = "INTERSTOP_B_IN"
    elif fault == "missing-walk":
        query["walks_before"]["paths"]["egress"].pop()
    else:
        rides[2]["departures"][0] += .5
    with pytest.raises((ValueError, KeyError)):
        adapter.plan(query)


def test_failed_walking_control_is_counted_as_an_attempt(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    worker = importlib.import_module("_routing_direct_transfer_worker")
    monkeypatch.setattr(worker.accepted, "_network_evidence", lambda *args: nullcontext())
    attempts = []

    def fail_control(*args):
        attempts.append(args)
        raise ValueError("Injected walking control failure")

    monkeypatch.setattr(worker.base, "_walking_control", fail_control)
    report = dict(queries=[], walking_queries_attempted=0)
    with pytest.raises(ValueError, match="Injected walking"):
        worker._capture_passenger(None, None, worker.fixture.QUERY_CASES[0], report, None, None, {})
    assert len(attempts) == report["walking_queries_attempted"] == 1
    assert report["queries"][0]["walking_controls"] == []
