"""Passenger chronology on three rides and two distinct physical walking paths."""
from copy import deepcopy
from datetime import datetime, timedelta
import importlib
from types import SimpleNamespace

import pytest
from shapely.geometry import LineString, shape

from test_routing_all_paths_adapter import Leg, MODES, ROOT, Trip, _walks


NAMES = ["INTERSTOP_" + name for name in ("A", "B_IN", "B_OUT", "C", "D", "E")]
LONGITUDES = [.006, .012, .018, .030, .024, .036]
PAIRS = [(0, 1), (2, 4), (3, 5)]
PREFIX = "two-transfers-projected-same_day_valid.gtfs:"
TRIPS = [PREFIX + "HRP_20261014_TWOTRANSFER_" + role for role in ("FIRST", "MIDDLE", "LAST")]


def walking_row(first, second, seconds, distance):
    return dict(mode="WALK", travel_time_seconds=float(seconds), distance_m=distance,
                geometry_nonempty=True, geometry=dict(type="LineString", coordinates=[list(first), list(second)]))


def passenger_query(start=90004):
    """Build the literal reviewed three-role timetable, without new runtime helpers."""
    schedules, hops, permissions = [], [], []
    for index, (role, pair, clocks) in enumerate(zip(("FIRST", "MIDDLE", "LAST"), PAIRS,
                                                  ((90300, 90600), (91328, 91628), (92356, 92656)))):
        a, b = pair
        ride = dict(pattern_index=index, trip_index=0, route_id="TWOTRANSFER_ROUTE_" + role,
            scoped_trip_id=TRIPS[index], trip_id=TRIPS[index].split(":", 1)[1], service_code=index,
            stop_indices=list(pair), stop_ids=[NAMES[a], NAMES[b]], arrivals=list(clocks),
            departures=list(clocks), frequency_based=False)
        schedules.append(ride)
        permissions.append({key: deepcopy(ride[key]) for key in
                            ("pattern_index", "route_id", "stop_indices", "stop_ids")}
                           | dict(pickups=["SCHEDULED"] * 2, dropoffs=["SCHEDULED"] * 2))
        hops.append(dict(pattern_index=index, route_id=ride["route_id"], stop_indices=list(pair),
            hops=[dict(type="LineString", coordinates=[[LONGITUDES[a], .018], [LONGITUDES[b], .018]])]))
    costs, paths = {}, {}
    for role, index, endpoints in (("access", 0, ((.0061, .018), (.006, .018))),
                                   ("egress", 5, ((.036, .018), (.0359, .018)))):
        costs[role] = [dict(mode="WALK", stop_id=NAMES[index], stop_index=index, seconds=12)]
        paths[role] = [dict(mode="WALK", stop_id=NAMES[index], stop_index=index,
            travel_time_seconds=12.0, distance_m=11.1,
            geometry=dict(type="LineString", coordinates=[list(value) for value in endpoints]))]
    controls = []
    for identifier, a, b in (("transfer_first", 1, 2), ("transfer_second", 4, 3)):
        first, second = (LONGITUDES[a], .018), (LONGITUDES[b], .018)
        controls.append(dict(id=identifier, origin=list(first), destination=list(second),
                             rows=[walking_row(first, second, 667, 667.059)]))
    return dict(native_catalog_before=dict(stops=[dict(stop_index=index, stop_id=name,
        scoped_stop_id=PREFIX + name) for index, name in enumerate(NAMES)], schedules=schedules),
        active_service_bits=[0, 1, 2], stop_permissions_before=permissions, native_hops_before=hops,
        street_transfers_before=[dict(stop_index=a, stop_id=NAMES[a], transfers=[dict(to_stop_index=b,
            to_stop_id=NAMES[b], distance_mm=666799)]) for a, b in ((1, 2), (4, 3))],
        native_control=dict(costs_before=deepcopy(costs), costs_after=deepcopy(costs),
            request=dict(from_time=90000, to_time=90360), samples=[dict(departure_seconds=start, chains=[])]),
        walks_before=dict(costs=deepcopy(costs), paths=paths), walking_controls=controls,
        max_time_seconds=3600, max_time_walking_seconds=1800, max_public_transport_rides=3)


def native_chain(start=90004):
    foot = dict(board_time=-1, pattern=-1, trip=-1, board_stop_position=-1,
                alight_stop_position=-1, access_mode="WALK", egress_mode=None)
    return [dict(foot, time=start + 12, round=0, stop=0),
        dict(time=90600, board_time=90300, pattern=0, trip=0, round=1, stop=1,
             board_stop_position=0, alight_stop_position=1, access_mode="WALK", egress_mode=None),
        dict(foot, time=91266, round=1, stop=2),
        dict(time=91628, board_time=91328, pattern=1, trip=0, round=2, stop=4,
             board_stop_position=0, alight_stop_position=1, access_mode="WALK", egress_mode=None),
        dict(foot, time=92294, round=2, stop=3),
        dict(time=92656, board_time=92356, pattern=2, trip=0, round=3, stop=5,
             board_stop_position=0, alight_stop_position=1, access_mode="WALK", egress_mode=None),
        dict(foot, time=92668, round=0, stop=-1, board_time=0, board_stop_position=0,
             alight_stop_position=0, egress_mode="WALK")]


def remove_role(query, role):
    for collection in (query["native_catalog_before"]["schedules"], query["stop_permissions_before"],
                       query["native_hops_before"]):
        collection.pop(role)
        for index, record in enumerate(collection):
            record["pattern_index"] = index


def serialize(adapter, query, *, transfer_fault=None, hop_fault=None):
    schedules = sorted(query["native_catalog_before"]["schedules"], key=lambda ride: ride["pattern_index"])
    patterns, routes, calls, caches = [], [], [], []
    for ride in schedules:
        index = ride["pattern_index"]
        captured = next(item for item in query["native_hops_before"] if item["pattern_index"] == index)
        points = captured["hops"][0]["coordinates"]
        if hop_fault is not None and index == 1:
            points = points[::-1] if hop_fault == "reverse" else [[.018, .018], [.024, .024]]
        hop = LineString(points)
        patterns.append(SimpleNamespace(routeIndex=index, stops=list(ride["stop_indices"]),
            getHopGeometries=lambda _layer, geom=hop: [SimpleNamespace(toText=lambda: geom.wkt)]))
        routes.append(SimpleNamespace(route_id=ride["route_id"], route_type=3, agency_id="TWOTRANSFER"))
    for control in query["walking_controls"]:
        row = control["rows"][0]
        caches.append(Leg(transport_mode=MODES.WALK, travel_time=timedelta(seconds=row["travel_time_seconds"]),
                          distance=row["distance_m"], geometry=shape(row["geometry"])))
    if transfer_fault == "same_path":
        caches[1] = caches[0]
    elif transfer_fault == "duration":
        caches[1].travel_time = timedelta(seconds=666)
    elif transfer_fault == "distance":
        caches[1].distance += 1
    elif transfer_fault == "reverse":
        caches[1].geometry = LineString(list(caches[1].geometry.coords)[::-1])

    def transfer_path(first, second):
        calls.append((first, second))
        return caches[((1, 2), (4, 3)).index((first, second))]

    planner = SimpleNamespace(request=SimpleNamespace(departure=datetime(2026, 10, 13)),
        transport_network=SimpleNamespace(transit_layer=SimpleNamespace(trip_patterns=patterns, routes=routes)),
        _crs_transformer_function=lambda x, y: (x * 111000, y * 111000),
        _transit_access_paths=_walks(query["walks_before"]["paths"]["access"]),
        _transit_egress_paths=_walks(query["walks_before"]["paths"]["egress"]), _transit_transfer_path=transfer_path)
    unchanged = deepcopy(query)
    result = adapter.materialize(planner, {"Trip": Trip, "TransitLeg": Leg, "TransferLeg": Leg}, MODES, query)
    assert query == unchanged
    for leg in [*caches, *planner._transit_access_paths[MODES.WALK].values(), *planner._transit_egress_paths[MODES.WALK].values()]:
        assert set(vars(leg)) == {"transport_mode", "travel_time", "distance", "geometry"}
    return result, calls


@pytest.fixture
def adapter(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    return importlib.import_module("routing_two_transfers_adapter")


def test_frozen_two_ride_scope_explicitly_rejects_the_six_stop_gap(adapter):
    with pytest.raises(ValueError, match="five"):
        adapter.frozen.plan(passenger_query())
    assert len(adapter.plan(passenger_query())["plans"][0]["choices"]) == 1


@pytest.mark.parametrize("native", [False, True])
def test_complete_seven_leg_chronology_uses_each_walk_and_one_final_pad(adapter, native):
    query = passenger_query()
    if native:
        query["native_control"]["samples"][0]["chains"] = [native_chain()]
    result, calls = serialize(adapter, query)
    assert calls == [(1, 2), (4, 3)]
    expected = dict(option=0, row_start=0, leg_count=7, ride_count=3, journey_kind="two_transfers",
        departure_seconds=90004, scoped_trip_ids=TRIPS, boarding_seconds=[90300, 91328, 92356],
        alighting_seconds=[90600, 91628, 92656], board_stop_positions=[0, 0, 0], alight_stop_positions=[1, 1, 1],
        arrival_with_pad=92728, origin="native" if native else "timetable", native_path_indices=[0] if native else [],
        start_stop_id="INTERSTOP_A", end_stop_id="INTERSTOP_E", egress_seconds=12, transfer_seconds=[667, 667])
    assert result["candidates"] == result["decisions"] == [expected]
    assert result["rejected_native_paths"] == [] and result["order_invariant"] is True
    rows = result["rows"]
    assert [row["mode"] for row in rows] == ["WALK", "BUS", "WALK", "BUS", "WALK", "BUS", "WALK"]
    assert [row["travel_time_seconds"] for row in rows] == [12., 300., 667., 300., 667., 300., 12.]
    assert [row["wait_time_seconds"] for row in rows] == [0., 284., 0., 61., 0., 61., 0.]
    assert [row["departure_time"] for row in rows] == ["2026-10-14T" + clock for clock in
        ("01:00:04", "01:05:00", "01:10:00", "01:22:08", "01:27:08", "01:39:16", "01:45:16")]
    assert [row["start_stop_id"] for row in rows[1::2]] == ["INTERSTOP_A", "INTERSTOP_B_OUT", "INTERSTOP_C"]
    assert [row["end_stop_id"] for row in rows[1::2]] == ["INTERSTOP_B_IN", "INTERSTOP_D", "INTERSTOP_E"]
    assert rows[2]["geometry"] == dict(type="LineString", coordinates=[[.012, .018], [.018, .018]])
    assert rows[4]["geometry"] == dict(type="LineString", coordinates=[[.024, .018], [.030, .018]])


@pytest.mark.parametrize("connection", [0, 1])
def test_each_exact_sixty_second_connection_rejects_but_retains_native_observation(adapter, connection):
    query, chain = passenger_query(), native_chain()
    ride = query["native_catalog_before"]["schedules"][connection + 1]
    for field in ("arrivals", "departures"):
        ride[field] = [value - 1 for value in ride[field]]
    chain[3 + 2 * connection]["board_time"] -= 1
    chain[3 + 2 * connection]["time"] -= 1
    chain[4 + 2 * connection]["time"] -= 1
    query["native_control"]["samples"][0]["chains"] = [chain]
    result, _ = serialize(adapter, query)
    assert result["rows"] == result["candidates"] == []
    assert result["decisions"] == [adapter.frozen._empty(90004)]
    assert result["rejected_native_paths"] == [dict(departure_seconds=90004, native_path_index=0,
        scoped_trip_ids=TRIPS, violations=[dict(transfer_index=connection,
            ready_seconds=(91267, 92295)[connection], departure_seconds=(91327, 92355)[connection], margin_seconds=60)])]


def test_duplicate_native_paths_keep_all_raw_provenance_without_duplicate_passenger_choices(adapter):
    query = passenger_query()
    query["native_control"]["samples"][0]["chains"] = [native_chain(), native_chain()]
    result, _ = serialize(adapter, query)
    assert len(result["candidates"]) == 1 and len(result["rows"]) == 7
    assert result["candidates"][0]["native_path_indices"] == [0, 1]


@pytest.mark.parametrize("start,feasible", [(90227, True), (90228, False), (90358, False)])
def test_access_boarding_is_strict_and_keeps_empty_sample_decisions(adapter, start, feasible):
    result, _ = serialize(adapter, passenger_query(start))
    assert bool(result["candidates"]) is feasible
    assert len(result["decisions"]) == 1 and result["decisions"][0]["departure_seconds"] == start


def test_sample_decisions_keep_original_offsets_and_references(adapter):
    query = passenger_query()
    query["native_control"]["samples"].extend([dict(departure_seconds=90227, chains=[]),
                                                dict(departure_seconds=90228, chains=[])])
    result, _ = serialize(adapter, query)
    assert [row["option"] for row in result["decisions"]] == [0, 1, None]
    assert [row["row_start"] for row in result["decisions"]] == [0, 7, None]
    assert len(result["rows"]) == 14


@pytest.mark.parametrize("missing_role", [0, 1, 2])
def test_removed_scheduled_role_and_renumbered_remaining_patterns_yield_empty(adapter, missing_role):
    query = passenger_query()
    remove_role(query, missing_role)
    result, _ = serialize(adapter, query)
    assert result["rows"] == result["candidates"] == result["rejected_native_paths"] == []
    assert result["decisions"] == [adapter.frozen._empty(90004)]


@pytest.mark.parametrize("role,edges,expected_native", [
    (1, ((0, 1), (1, 0), (2, 1), (3, 5), (4, 3), (5, 3)), [None, 666]),
    (2, ((0, 1), (1, 2), (1, 0), (2, 4), (2, 1), (3, 4), (4, 2)), [666, None]),
])
def test_observed_service_removal_prunes_only_the_unused_receiving_transfer(adapter, role, edges, expected_native):
    # Complete directed inventories captured in the native probe's removal cases.
    # An absent target edge has no native duration; it is never replaced by 667/666.
    query = passenger_query()
    remove_role(query, role)
    query["street_transfers_before"] = [dict(stop_index=index, stop_id=NAMES[index], transfers=[
        dict(to_stop_index=target, to_stop_id=NAMES[target], distance_mm=666799)
        for source, target in edges if source == index]) for index in range(6)]
    _, _, stops = adapter._schedules(query)
    access, measured, native, egress = adapter._walks(query, stops)
    assert (access, egress) == (12, 12)
    assert [walk["seconds"] for walk in measured] == [667, 667]
    assert native == expected_native
    result, calls = serialize(adapter, query)
    assert calls == [(1, 2), (4, 3)]
    assert result["rows"] == result["candidates"] == result["rejected_native_paths"] == []
    assert result["decisions"] == [adapter.frozen._empty(90004)]


@pytest.mark.parametrize("connection,inactive", [(index, inactive) for index in (0, 1) for inactive in (False, True)])
def test_missing_native_edge_is_not_allowed_when_receiving_role_still_exists(adapter, connection, inactive):
    query = passenger_query()
    query["street_transfers_before"][connection]["transfers"] = []
    if inactive:
        query["active_service_bits"].remove(connection + 1)
    with pytest.raises(ValueError, match="receiving role"):
        adapter.plan(query)


@pytest.mark.parametrize("fault", ["source-id", "target-id", "source-bool", "target-float"])
def test_native_transfer_identity_does_not_alias_a_different_physical_stop(adapter, fault):
    query = passenger_query()
    row = query["street_transfers_before"][0]
    if fault == "source-id": row["stop_id"] = "INTERSTOP_D"
    elif fault == "target-id": row["transfers"][0]["to_stop_id"] = "INTERSTOP_C"
    elif fault == "source-bool": row["stop_index"] = True
    else:
        # Alias the receiving stop's index to demonstrate strict type checking.
        row["transfers"][0]["to_stop_index"] = 2.0
    with pytest.raises(ValueError, match="physical stop"):
        adapter.plan(query)


def test_pattern_indices_can_change_role_order_without_changing_choices(adapter):
    query = passenger_query()
    before, _ = serialize(adapter, query)
    for collection in (query["native_catalog_before"]["schedules"], query["stop_permissions_before"], query["native_hops_before"]):
        for item in collection:
            item["pattern_index"] = 2 - item["pattern_index"]
        collection.reverse()
    after, _ = serialize(adapter, query)
    assert before == after


@pytest.mark.parametrize("limit,value,feasible", [("max_time_seconds", 2724, True), ("max_time_seconds", 2723, False),
    ("max_time_walking_seconds", 1358, True), ("max_time_walking_seconds", 1357, False),
    ("max_public_transport_rides", 2, False), ("max_public_transport_rides", 3, True)])
def test_complete_journey_bounds_include_both_transfers_and_final_pad(adapter, limit, value, feasible):
    query = passenger_query()
    query[limit] = value
    assert bool(adapter.plan(query)["plans"][0]["choices"]) is feasible


@pytest.mark.parametrize("role", [0, 1, 2])
def test_inactive_service_never_completes_the_three_role_itinerary(adapter, role):
    query = passenger_query()
    query["active_service_bits"].remove(role)
    assert adapter.plan(query)["plans"][0]["choices"] == []
    query["native_control"]["samples"][0]["chains"] = [native_chain()]
    with pytest.raises(ValueError, match="inactive"):
        adapter.plan(query)


def test_three_ride_raw_chain_under_two_ride_request_is_rejected(adapter):
    query = passenger_query()
    query["max_public_transport_rides"] = 2
    query["native_control"]["samples"][0]["chains"] = [native_chain()]
    with pytest.raises(ValueError, match="ride limit"):
        adapter.plan(query)


@pytest.mark.parametrize("fault", ["same_path", "duration", "distance", "reverse"])
def test_equal_transfer_durations_cannot_substitute_the_wrong_live_path(adapter, fault):
    with pytest.raises(ValueError, match="own independent"):
        serialize(adapter, passenger_query(), transfer_fault=fault)


@pytest.mark.parametrize("fault", ["reverse", "different"])
def test_live_bus_hop_cannot_disagree_with_complete_captured_geometry(adapter, fault):
    with pytest.raises(ValueError, match="directed capture"):
        serialize(adapter, passenger_query(), hop_fault=fault)


@pytest.mark.parametrize("role,action,value", [(role, action, value) for role in range(3)
    for action in ("pickups", "dropoffs") for value in ("NONE", "CALL_AGENCY", True)])
def test_all_declared_stop_actions_are_explicit_scheduled_service(adapter, role, action, value):
    query = passenger_query()
    query["stop_permissions_before"][role][action][0] = value
    with pytest.raises(ValueError, match="scheduled|SCHEDULED"):
        adapter.plan(query)


@pytest.mark.parametrize("position,field,value", [
    (0, "time", 90015), (0, "stop", 1), (1, "board_time", 90299), (1, "pattern", True),
    (1, "board_stop_position", 1), (2, "time", 91267), (2, "stop", 4),
    (3, "round", 1), (3, "stop", 3), (4, "time", 92295), (4, "stop", 2),
    (5, "round", 2), (5, "alight_stop_position", False), (5, "trip", 1),
    (6, "time", 92728), (6, "egress_mode", None), (6, "board_time", -1)])
def test_every_native_state_binds_exact_roles_clocks_positions_and_types(adapter, position, field, value):
    query, chain = passenger_query(), native_chain()
    chain[position][field] = value
    query["native_control"]["samples"][0]["chains"] = [chain]
    with pytest.raises(ValueError, match="Native|native"):
        adapter.plan(query)


@pytest.mark.parametrize("length", [0, 3, 5, 6, 8])
def test_only_complete_seven_state_native_chains_are_accepted(adapter, length):
    query, chain = passenger_query(), native_chain()
    query["native_control"]["samples"][0]["chains"] = [(chain + [chain[-1]])[:length]]
    with pytest.raises(ValueError, match="seven"):
        adapter.plan(query)


@pytest.mark.parametrize("fault", ["duplicate-stop", "bool-stop", "unknown-role", "wrong-route", "wrong-stop",
    "duplicate-trip", "duplicate-pattern", "trip-index", "bool-pattern", "frequency", "unordered-clock",
    "float-clock", "bool-service", "duplicate-active", "bool-active", "missing-permissions"])
def test_malformed_complete_inventory_is_rejected_before_materialization(adapter, fault):
    query = passenger_query()
    catalog, schedules = query["native_catalog_before"], query["native_catalog_before"]["schedules"]
    if fault == "duplicate-stop": catalog["stops"].append(deepcopy(catalog["stops"][0]))
    elif fault == "bool-stop": catalog["stops"][1]["stop_index"] = True
    elif fault == "unknown-role": schedules[1]["stop_ids"] = ["INTERSTOP_A", "INTERSTOP_E"]
    elif fault == "wrong-route": schedules[1]["route_id"] = "TWOTRANSFER_ROUTE_LAST"
    elif fault == "wrong-stop": schedules[1]["stop_indices"] = [2, 3]
    elif fault == "duplicate-trip": schedules[1]["scoped_trip_id"] = schedules[0]["scoped_trip_id"]
    elif fault == "duplicate-pattern": schedules[1]["pattern_index"] = 0
    elif fault == "trip-index": schedules[1]["trip_index"] = 1
    elif fault == "bool-pattern": schedules[1]["pattern_index"] = True
    elif fault == "frequency": schedules[1]["frequency_based"] = True
    elif fault == "unordered-clock": schedules[1]["arrivals"][1] = 91328
    elif fault == "float-clock": schedules[1]["departures"][0] = 91328.0
    elif fault == "bool-service": schedules[1]["service_code"] = True
    elif fault == "duplicate-active": query["active_service_bits"].append(1)
    elif fault == "bool-active": query["active_service_bits"][1] = True
    else: query["stop_permissions_before"].pop()
    with pytest.raises(ValueError):
        adapter.plan(query)


@pytest.mark.parametrize("fault", ["missing-first", "missing-second", "duplicate-second", "swapped-controls",
    "swapped-geometries", "reversed-second", "nan-coordinate", "bool-distance", "float-seconds", "native-missing",
    "native-duplicate", "cached-changed", "cached-duration", "cached-stop", "cached-direction"])
def test_independent_walking_paths_are_complete_and_bound_to_physical_pairs(adapter, fault):
    query = passenger_query()
    controls, paths = query["walking_controls"], query["walks_before"]["paths"]
    if fault == "missing-first": controls.pop(0)
    elif fault == "missing-second": controls.pop(1)
    elif fault == "duplicate-second": controls.append(deepcopy(controls[1]))
    elif fault == "swapped-controls": controls[0]["id"], controls[1]["id"] = controls[1]["id"], controls[0]["id"]
    elif fault == "swapped-geometries": controls[1]["rows"][0]["geometry"] = deepcopy(controls[0]["rows"][0]["geometry"])
    elif fault == "reversed-second": controls[1]["rows"][0]["geometry"]["coordinates"].reverse()
    elif fault == "nan-coordinate": controls[1]["rows"][0]["geometry"]["coordinates"][0][0] = float("nan")
    elif fault == "bool-distance": controls[1]["rows"][0]["distance_m"] = True
    elif fault == "float-seconds": controls[1]["rows"][0]["travel_time_seconds"] = 666.5
    elif fault == "native-missing": query["street_transfers_before"].pop()
    elif fault == "native-duplicate": query["street_transfers_before"].append(deepcopy(query["street_transfers_before"][1]))
    elif fault == "cached-changed": query["native_control"]["costs_after"]["egress"][0]["seconds"] = 11
    elif fault == "cached-duration": paths["egress"][0]["travel_time_seconds"] = 11.
    elif fault == "cached-stop": paths["egress"][0]["stop_index"] = 4
    else: paths["egress"][0]["geometry"]["coordinates"].reverse()
    with pytest.raises(ValueError):
        adapter.plan(query)


@pytest.mark.parametrize("fault", ["bool-start", "duplicate", "outside-window", "too-many", "too-many-paths",
                                      "bad-journey", "bad-walking", "bad-rides"])
def test_sample_and_request_limits_are_bounded(adapter, fault):
    query = passenger_query()
    sample = query["native_control"]["samples"][0]
    if fault == "bool-start": sample["departure_seconds"] = True
    elif fault == "duplicate": query["native_control"]["samples"].append(deepcopy(sample))
    elif fault == "outside-window": sample["departure_seconds"] = 90360
    elif fault == "too-many": query["native_control"]["samples"] = [deepcopy(sample)] * 61
    elif fault == "too-many-paths": sample["chains"] = [native_chain()] * 11
    elif fault == "bad-journey": query["max_time_seconds"] = True
    elif fault == "bad-walking": query["max_time_walking_seconds"] = -1
    else: query["max_public_transport_rides"] = 4
    with pytest.raises(ValueError):
        adapter.plan(query)
