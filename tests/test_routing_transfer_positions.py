"""Independent passenger clocks for intermediate rides joined by a street walk."""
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
NAMES = ['A', 'B_IN', 'B_OUT', 'C', 'D']
LONS = [.006, .012, .018, .030, .024]


def passenger_query(start=90004, *, longitude=.027266, walks=(363, 304)):
    stops = [dict(stop_index=i, stop_id='INTERSTOP_' + name,
                  scoped_stop_id='test.gtfs:INTERSTOP_' + name) for i, name in enumerate(NAMES)]
    schedules = []
    for trip, suffix in enumerate(['EARLY', 'LATE']):
        identity = 'HRP_20261013_INTERSTOP_POSITION_FEEDER_' + suffix
        schedules.append(dict(pattern_index=0, trip_index=trip, trip_id=identity,
            scoped_trip_id='test.gtfs:' + identity, route_id='INTERSTOP_ROUTE_POSITION_FEEDER',
            service_code=0, stop_ids=['INTERSTOP_' + name for name in ['D', 'A', 'B_IN', 'C']],
            stop_indices=[4, 0, 1, 3], frequency_based=False,
            arrivals=[86400 + value + trip * 60 for value in [3300, 3810, 4199, 6600]],
            departures=[86400 + value + trip * 60 for value in [3300, 3840, 4229, 6600]]))
    identity = 'HRP_20261014_INTERSTOP_POSITION_ONWARD'
    schedules.append(dict(pattern_index=1, trip_index=0, trip_id=identity,
        scoped_trip_id='test.gtfs:' + identity, route_id='INTERSTOP_ROUTE_POSITION_ONWARD',
        service_code=1, stop_ids=['INTERSTOP_' + name for name in ['B_IN', 'B_OUT', 'D', 'C']],
        stop_indices=[1, 2, 4, 3], frequency_based=False,
        arrivals=[89700, 91320, 91628, 91688], departures=[89700, 91387, 91658, 91688]))
    costs, paths = {}, {}
    for role, entries in [('access', [(0, 12)]), ('egress', [(3, walks[1]), (4, walks[0])])]:
        costs[role], paths[role] = [], []
        for index, seconds in entries:
            name = stops[index]['stop_id']
            coords = [[.0061, .018], [.006, .018]] if role == 'access' else [[LONS[index], .018], [longitude, .018]]
            costs[role].append(dict(mode='WALK', stop_index=index, stop_id=name, seconds=seconds))
            paths[role].append(dict(mode='WALK', stop_index=index, stop_id=name,
                travel_time_seconds=float(seconds), distance_m=11.1 if role == 'access' else seconds - .2,
                geometry=dict(type='LineString', coordinates=coords)))
    transfer = dict(mode='WALK', travel_time_seconds=667.0, distance_m=666.799,
        geometry_nonempty=True, geometry=dict(type='LineString', coordinates=[[.012, .018], [.018, .018]]))
    return dict(id='mixed_d_faster', projection_key='mixed', origin_lon=.0061,
        destination_lon=longitude, max_time_seconds=2400, max_time_walking_seconds=1200,
        max_public_transport_rides=2, active_service_bits=[0, 1],
        native_catalog_before=dict(stops=stops, schedules=schedules),
        walks_before=dict(costs=costs, paths=paths), walking_controls=[dict(id='transfer', rows=[transfer])],
        street_transfers_before=[dict(stop_index=1, transfers=[dict(to_stop_index=2, distance_mm=666799)])],
        native_control=dict(request=dict(from_time=90000, to_time=90360),
            costs_before=deepcopy(costs), costs_after=deepcopy(costs),
            samples=[dict(departure_seconds=start, chains=[])]))


def observed_chain(query, *, feeder=0, alight=2):
    start = query['native_control']['samples'][0]['departure_seconds']
    end = 4 if alight == 2 else 3
    walk = next(row['seconds'] for row in query['walks_before']['costs']['egress'] if row['stop_index'] == end)
    arrival = 91628 if alight == 2 else 91688
    foot = dict(board_time=-1, pattern=-1, trip=-1, board_stop_position=-1,
                alight_stop_position=-1, access_mode='WALK', egress_mode=None)
    return [dict(foot, time=start + 12, round=0, stop=0),
        dict(time=90599 + 60 * feeder, board_time=90240 + 60 * feeder, pattern=0, trip=feeder,
             round=1, stop=1, board_stop_position=1, alight_stop_position=2, access_mode='WALK', egress_mode=None),
        dict(foot, time=91265 + 60 * feeder, round=1, stop=2),
        dict(time=arrival, board_time=91387, pattern=1, trip=0, round=2, stop=end,
             board_stop_position=1, alight_stop_position=alight, access_mode='WALK', egress_mode=None),
        dict(foot, time=arrival + walk, round=0, stop=-1, board_time=0,
             board_stop_position=0, alight_stop_position=0, egress_mode='WALK')]


@pytest.fixture
def adapter(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / 'scripts'))
    return importlib.import_module('routing_transfer_positions_adapter')


def test_previous_transfer_corridor_rejects_full_intermediate_patterns(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / 'scripts'))
    previous = importlib.import_module('routing_transfer_final_walk_adapter')
    with pytest.raises(ValueError, match='corridors'):
        previous.plan(passenger_query())


def test_previous_trip_pair_identity_cannot_retain_two_onward_alights(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / 'scripts'))
    previous = importlib.import_module('routing_transfer_candidates_adapter')
    query = passenger_query()
    sample = query['native_control']['samples'][0]
    sample['chains'] = [observed_chain(query), observed_chain(query, alight=3)]
    with pytest.raises(ValueError):
        previous._native_references(sample, query['native_catalog_before']['schedules'])


def test_two_feeders_and_two_alights_keep_their_complete_identity(adapter):
    query = passenger_query()
    query['native_control']['samples'][0]['chains'] = [observed_chain(query, alight=3), observed_chain(query)]
    original = deepcopy(query)
    choices = adapter.plan(query)[0]['choices']
    assert query == original
    assert [(c['first']['trip_index'], c['alight']) for c in choices] == [(0, 2), (0, 3), (1, 2), (1, 3)]
    assert [c['native_path_index'] for c in choices] == [1, 0, None, None]
    assert [c['arrival_with_pad'] for c in choices] == [92051, 92052, 92051, 92052]


@pytest.mark.parametrize('start,positions', [
    (90167, [(0, 2), (0, 3), (1, 2), (1, 3)]),
    (90168, [(1, 2), (1, 3)]), (90227, [(1, 2), (1, 3)]), (90228, []),
])
def test_first_boarding_uses_strict_margin_at_position_one(adapter, start, positions):
    assert [(c['first']['trip_index'], c['alight'])
            for c in adapter.plan(passenger_query(start))[0]['choices']] == positions


@pytest.mark.parametrize('limit,positions', [
    (982, []), (983, [(0, 3), (1, 3)]), (1041, [(0, 3), (1, 3)]),
    (1042, [(0, 2), (0, 3), (1, 2), (1, 3)]),
])
def test_walking_budget_includes_access_transfer_and_selected_egress(adapter, limit, positions):
    query = passenger_query()
    query['max_time_walking_seconds'] = limit
    assert [(c['first']['trip_index'], c['alight']) for c in adapter.plan(query)[0]['choices']] == positions


@pytest.mark.parametrize('limit,count', [(2046, 0), (2047, 2), (2048, 4)])
def test_destination_budget_counts_one_final_pad(adapter, limit, count):
    query = passenger_query()
    query['max_time_seconds'] = limit
    assert len(adapter.plan(query)[0]['choices']) == count


def test_one_second_physical_transfer_boundary_is_distinct_from_native_floor(adapter):
    query = passenger_query(90168)
    query['native_catalog_before']['schedules'][2]['departures'][1] -= 1
    chain = observed_chain(query, feeder=1)
    chain[3]['board_time'] -= 1
    query['native_control']['samples'][0]['chains'] = [chain]
    # Native's 666 s transfer leaves 61 s. The measured 667 s walk leaves 60 s.
    assert adapter.plan(query)[0]['choices'] == []
    query['native_catalog_before']['schedules'][2]['departures'][1] += 1
    chain[3]['board_time'] += 1
    assert len(adapter.plan(query)[0]['choices']) == 2


@pytest.mark.parametrize('active,count', [([], 0), ([0], 0), ([1], 0), ([0, 1], 4)])
def test_both_projected_service_instances_must_be_active(adapter, active, count):
    query = passenger_query()
    query['active_service_bits'] = active
    assert len(adapter.plan(query)[0]['choices']) == count


@pytest.mark.parametrize('state,field,value', [
    (0, 'stop', 1), (0, 'round', 1), (0, 'time', 90017),
    (1, 'board_stop_position', 0), (1, 'alight_stop_position', 3),
    (1, 'board_time', 90210), (1, 'time', 90629), (1, 'round', 2),
    (2, 'time', 91266), (2, 'stop', 1), (2, 'pattern', 0),
    (3, 'board_stop_position', 0), (3, 'alight_stop_position', 3),
    (3, 'board_time', 91320), (3, 'time', 91658), (3, 'round', 1),
    (4, 'time', 92051), (4, 'board_stop_position', -1), (4, 'egress_mode', None),
])
def test_every_native_state_is_checked_against_actual_positions_and_clocks(adapter, state, field, value):
    query = passenger_query()
    chain = observed_chain(query)
    chain[state][field] = value
    query['native_control']['samples'][0]['chains'] = [chain]
    with pytest.raises(ValueError, match='Native'):
        adapter.plan(query)


@pytest.mark.parametrize('mutation', ['duplicate_trip', 'same_pattern', 'indices', 'dwell', 'frequency', 'prefix', 'bool_clock'])
def test_complete_pattern_validation_covers_unused_prefix_and_suffix(adapter, mutation):
    query = passenger_query()
    rides = query['native_catalog_before']['schedules']
    if mutation == 'duplicate_trip':
        rides[1]['scoped_trip_id'] = rides[0]['scoped_trip_id']
    elif mutation == 'same_pattern':
        rides[2]['pattern_index'], rides[2]['trip_index'] = 0, 2
    elif mutation == 'indices':
        rides[0]['stop_indices'][0] = 0
    elif mutation == 'dwell':
        rides[0]['arrivals'][2] = rides[0]['departures'][2] + 1
    elif mutation == 'frequency':
        rides[0]['frequency_based'] = True
    elif mutation == 'prefix':
        rides[0]['departures'][0] = rides[0]['arrivals'][1]
    else:
        rides[0]['arrivals'][0] = True
    with pytest.raises(ValueError):
        adapter.plan(query)


def serialize(adapter, query, *, transfer_seconds=667):
    paths = query['walks_before']['paths']
    hop_calls, transfer_calls = [], []
    patterns = [[.024, .006, .012, .030], [.012, .018, .024, .030]]

    def hops(number):
        def captured(layer):
            hop_calls.append(number)
            return [SimpleNamespace(toText=lambda a=a, b=b: LineString([(a, .018), (b, .018)]).wkt)
                    for a, b in zip(patterns[number], patterns[number][1:])]
        return captured

    layer = SimpleNamespace(
        trip_patterns=[SimpleNamespace(routeIndex=i, getHopGeometries=hops(i)) for i in range(2)],
        routes=[SimpleNamespace(route_id='INTERSTOP_ROUTE_POSITION_' + role, route_type=3, agency_id='Fictional')
                for role in ['FEEDER', 'ONWARD']])
    measured = query['walking_controls'][0]['rows'][0]
    transfer = Leg(transport_mode=MODES.WALK, distance=measured['distance_m'],
                   geometry=shape(measured['geometry']), travel_time=timedelta(seconds=transfer_seconds))

    def transfer_path(source, target):
        transfer_calls.append((source, target))
        return transfer

    planner = SimpleNamespace(request=SimpleNamespace(departure=MIDNIGHT),
        transport_network=SimpleNamespace(transit_layer=layer),
        _crs_transformer_function=lambda x, y: (x * 111000, y * 111000),
        _transit_access_paths=_walks(paths['access']), _transit_egress_paths=_walks(paths['egress']),
        _transit_transfer_path=transfer_path)
    original = deepcopy(query)
    result = adapter.materialize(planner, {'Trip': Trip, 'TransitLeg': Leg, 'TransferLeg': Leg}, MODES, query)
    assert query == original
    for cache in (planner._transit_access_paths, planner._transit_egress_paths):
        for leg in cache[MODES.WALK].values():
            assert set(vars(leg)) == {'travel_time', 'transport_mode', 'distance', 'geometry'}
    assert set(vars(transfer)) == {'travel_time', 'transport_mode', 'distance', 'geometry'}
    return result, hop_calls, transfer_calls


@pytest.mark.parametrize('longitude,walks,alight,arrival', [
    (.027266, (363, 304), 2, 92051),
    (.027270, (364, 304), 2, 92052),
    (.027275, (364, 303), 3, 92051),
])
def test_final_walk_and_full_positions_determine_winner(adapter, longitude, walks, alight, arrival):
    query = passenger_query(longitude=longitude, walks=walks)
    # Later feeder has native provenance; earlier timetable candidate still wins a tie.
    query['native_control']['samples'][0]['chains'] = [observed_chain(query, feeder=1, alight=3),
                                                       observed_chain(query, feeder=1)]
    result, hops, transfers = serialize(adapter, query)
    assert result['order_invariant'] is True
    assert len(result['rows']) == 20
    assert hops == [0, 1, 1, 0]
    assert transfers == [(1, 2)]
    winner, = result['decisions']
    assert winner['alight_stop_positions'] == [2, alight]
    assert winner['board_stop_positions'] == [1, 1]
    assert winner['arrival_with_pad'] == arrival
    assert winner['origin'] == 'timetable'
    assert winner['scoped_trip_ids'][0].endswith('_EARLY')
    assert [r['travel_time_seconds'] for r in result['rows'][:5]] == [12, 359, 667, 241, walks[0]]
    assert [r['wait_time_seconds'] for r in result['rows'][:5]] == [0, 224, 0, 121, 0]
    assert result['rows'][13]['wait_time_seconds'] == 61
    assert result['rows'][1]['geometry']['coordinates'] == [[.006, .018], [.012, .018]]
    assert result['rows'][3]['geometry']['coordinates'] == [[.018, .018], [.024, .018]]
    assert result['rows'][8]['geometry']['coordinates'] == [[.018, .018], [.024, .018], [.030, .018]]
    assert result['rows'][4]['departure_time'] == '2026-10-14T01:28:08'
    assert result['rows'][9]['departure_time'] == '2026-10-14T01:29:08'
    assert [c['row_start'] for c in result['candidates']] == [0, 5, 10, 15]


def test_all_empty_samples_retain_complete_null_decision_schema(adapter):
    result, hops, transfers = serialize(adapter, passenger_query(90228))
    assert result['rows'] == result['candidates'] == []
    empty, = result['decisions']
    assert empty['option'] is None and empty['departure_seconds'] == 90228
    assert empty['board_stop_positions'] == empty['alight_stop_positions'] == empty['scoped_trip_ids'] == []
    assert empty['leg_count'] == empty['ride_count'] == 0
    assert len(empty) == 17
    assert hops == [] and transfers == [(1, 2)]


def test_cached_live_transfer_must_equal_independent_control(adapter):
    with pytest.raises(ValueError, match='independent walking control'):
        serialize(adapter, passenger_query(), transfer_seconds=666)


def test_transfer_geometry_cache_is_scoped_by_both_stop_positions(adapter):
    query = passenger_query()
    query['native_control']['samples'].append(dict(departure_seconds=90005, chains=[]))
    result, hops, transfers = serialize(adapter, query)
    assert len(result['rows']) == 40 and hops == [0, 1, 1, 0] and transfers == [(1, 2)]
    assert result['rows'][0]['departure_time'] != result['rows'][20]['departure_time']


@pytest.mark.parametrize('change', ['cost_after', 'cost_index', 'native_link_missing', 'native_link_duplicate', 'duplicate_chain'])
def test_inconsistent_walk_or_native_identity_is_rejected(adapter, change):
    query = passenger_query()
    if change == 'cost_after':
        query['native_control']['costs_after']['access'][0]['seconds'] += 1
    elif change == 'cost_index':
        for costs in (query['native_control']['costs_after'], query['native_control']['costs_before']):
            costs['access'][0]['stop_index'] = 1
    elif change.startswith('native_link'):
        entries = query['street_transfers_before'][0]['transfers']
        if change.endswith('missing'):
            entries.clear()
        else:
            entries.append(deepcopy(entries[0]))
    else:
        query['native_control']['samples'][0]['chains'] = [observed_chain(query), observed_chain(query)]
    with pytest.raises(ValueError):
        adapter.plan(query)
