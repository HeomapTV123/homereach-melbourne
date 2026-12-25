"""Board after a route's first stop and retain both valid alighting positions."""
from copy import deepcopy
from datetime import datetime, timedelta
import importlib
from pathlib import Path
from types import SimpleNamespace

import pytest
from shapely.geometry import LineString

from test_routing_all_paths_adapter import Leg, MODES, Trip, _walks


ROOT = Path(__file__).resolve().parents[1]
MIDNIGHT = datetime(2026, 10, 13)
STOP_NAMES = ['A', 'B_IN', 'B_OUT', 'C', 'D']
LONGITUDES = [.006, .012, .018, .030, .024]


def passenger_query(start=90004, *, longitude=.027266, walks=(363, 304)):
    stops = [dict(stop_index=i, stop_id='INTERSTOP_' + name,
                  scoped_stop_id='test.gtfs:INTERSTOP_' + name) for i, name in enumerate(STOP_NAMES)]
    schedules = []
    for trip, suffix, day in ((0, 'EARLY', '20261013'), (1, 'LATE', '20261014')):
        identity = 'HRP_' + day + '_INTERSTOP_MULTI_' + suffix
        schedules.append(dict(pattern_index=0, trip_index=trip, trip_id=identity,
            scoped_trip_id='test.gtfs:' + identity, route_id='INTERSTOP_ROUTE_MULTI',
            service_code=trip, stop_ids=['INTERSTOP_' + name for name in ['A', 'B_IN', 'B_OUT', 'D', 'C']],
            stop_indices=[0, 1, 2, 4, 3], frequency_based=False,
            arrivals=[value + 60 * trip for value in [90180, 90240, 90600, 91628, 91688]],
            departures=[value + 60 * trip for value in [90180, 90330, 90660, 91658, 91688]]))
    costs, paths = {}, {}
    for role, entries in [('access', [(1, 12)]), ('egress', [(3, walks[1]), (4, walks[0])])]:
        costs[role], paths[role] = [], []
        for index, seconds in entries:
            name = stops[index]['stop_id']
            geometry = [[.0121, .018], [.012, .018]] if role == 'access' else [[LONGITUDES[index], .018], [longitude, .018]]
            costs[role].append(dict(mode='WALK', stop_index=index, stop_id=name, seconds=seconds))
            paths[role].append(dict(mode='WALK', stop_index=index, stop_id=name,
                travel_time_seconds=float(seconds), distance_m=11.1 if role == 'access' else seconds - .2,
                geometry=dict(type='LineString', coordinates=geometry)))
    return dict(id='mixed_d_faster', projection_key='mixed', origin_lon=.0121,
        destination_lon=longitude, max_time_seconds=2400, max_time_walking_seconds=1200,
        max_public_transport_rides=1, active_service_bits=[0, 1],
        native_catalog_before=dict(stops=stops, schedules=schedules),
        walks_before=dict(costs=costs, paths=paths),
        native_control=dict(request=dict(from_time=90000, to_time=90360),
            costs_before=deepcopy(costs), costs_after=deepcopy(costs),
            samples=[dict(departure_seconds=start, chains=[])]))


def observed_chain(query, *, trip=0, alight=3):
    start = query['native_control']['samples'][0]['departure_seconds']
    end = 4 if alight == 3 else 3
    walk = next(row['seconds'] for row in query['walks_before']['costs']['egress'] if row['stop_index'] == end)
    arrival = (91628 if alight == 3 else 91688) + trip * 60
    foot = dict(board_time=-1, pattern=-1, trip=-1, board_stop_position=-1,
                alight_stop_position=-1, access_mode='WALK', egress_mode=None)
    return [dict(foot, time=start + 12, round=0, stop=1),
        dict(time=arrival, board_time=90330 + trip * 60, pattern=0, trip=trip, round=1, stop=end,
             board_stop_position=1, alight_stop_position=alight, access_mode='WALK', egress_mode=None),
        dict(foot, time=arrival + walk, round=0, stop=-1, board_time=0,
             board_stop_position=0, alight_stop_position=0, egress_mode='WALK')]


@pytest.fixture
def adapter(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / 'scripts'))
    return importlib.import_module('routing_intermediate_stops_adapter')


def test_previous_one_ride_identity_rejects_two_alights_on_same_trip(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / 'scripts'))
    previous = importlib.import_module('routing_all_paths_adapter')
    query = passenger_query()
    schedules = {(0, row['trip_index']): row for row in query['native_catalog_before']['schedules']}
    with pytest.raises(ValueError, match='Repeated boarding'):
        previous._ordered([observed_chain(query), observed_chain(query, alight=4)], schedules)


def test_full_position_identity_retains_both_alights_and_both_trips(adapter):
    query = passenger_query()
    query['native_control']['samples'][0]['chains'] = [observed_chain(query, alight=4), observed_chain(query)]
    original = deepcopy(query)
    choices = adapter.plan(query)[0]['choices']
    assert query == original
    assert [(c['chain'][1]['trip'], c['chain'][1]['board_stop_position'], c['chain'][1]['alight_stop_position'])
            for c in choices] == [(0, 1, 3), (0, 1, 4), (1, 1, 3), (1, 1, 4)]
    assert [c['native_path_index'] for c in choices] == [1, 0, None, None]
    assert [c['arrival_with_pad'] for c in choices] == [92051, 92052, 92111, 92112]


@pytest.mark.parametrize('start,positions', [
    (90257, [(0, 3), (0, 4), (1, 3), (1, 4)]),
    (90258, [(1, 3), (1, 4)]), (90317, [(1, 3), (1, 4)]), (90318, []),
])
def test_strict_boarding_uses_departure_at_the_intermediate_stop(adapter, start, positions):
    choices = adapter.plan(passenger_query(start))[0]['choices']
    assert [(c['chain'][1]['trip'], c['chain'][1]['alight_stop_position']) for c in choices] == positions


@pytest.mark.parametrize('limit,positions', [
    (315, []), (316, [(0, 4), (1, 4)]), (374, [(0, 4), (1, 4)]),
    (375, [(0, 3), (0, 4), (1, 3), (1, 4)]),
])
def test_walk_budget_includes_access_and_the_selected_alighting_walk(adapter, limit, positions):
    query = passenger_query()
    query['max_time_walking_seconds'] = limit
    assert [(c['chain'][1]['trip'], c['chain'][1]['alight_stop_position'])
            for c in adapter.plan(query)[0]['choices']] == positions


@pytest.mark.parametrize('limit,count', [(2046, 0), (2047, 1), (2048, 2), (2107, 3), (2108, 4)])
def test_final_destination_budget_includes_one_pad_and_no_dwell_after_alighting(adapter, limit, count):
    query = passenger_query()
    query['max_time_seconds'] = limit
    assert len(adapter.plan(query)[0]['choices']) == count


def serialize(adapter, query):
    """Use the frozen real hop slicing/materializer with an in-memory Java boundary."""
    paths = query['walks_before']['paths']
    hop_calls = []

    def hop_geometries(layer):
        hop_calls.append(layer)
        route = [.006, .012, .018, .024, .030]
        return [SimpleNamespace(toText=lambda a=a, b=b: LineString([(a, .018), (b, .018)]).wkt)
                for a, b in zip(route, route[1:])]

    layer = SimpleNamespace(
        trip_patterns=[SimpleNamespace(routeIndex=0, getHopGeometries=hop_geometries)],
        routes=[SimpleNamespace(route_id='INTERSTOP_ROUTE_MULTI', route_type=3, agency_id='Fictional')])
    planner = SimpleNamespace(request=SimpleNamespace(departure=MIDNIGHT),
        transport_network=SimpleNamespace(transit_layer=layer),
        _crs_transformer_function=lambda x, y: (x * 111000, y * 111000),
        _transit_access_paths=_walks(paths['access']), _transit_egress_paths=_walks(paths['egress']))
    before = deepcopy(query)
    result = adapter.materialize(planner, {'Trip': Trip, 'TransitLeg': Leg}, MODES, query)
    assert query == before
    for cache in (planner._transit_access_paths, planner._transit_egress_paths):
        for leg in cache[MODES.WALK].values():
            assert set(vars(leg)) == {'travel_time', 'transport_mode', 'distance', 'geometry'}
    return result, hop_calls


@pytest.mark.parametrize('longitude,walks,alight,arrival', [
    (.027266, (363, 304), 3, 92051),
    (.027270, (364, 304), 3, 92052),
    (.027275, (364, 303), 4, 92051),
])
def test_final_destination_time_and_position_tie_break_ignore_native_priority(
        adapter, longitude, walks, alight, arrival):
    query = passenger_query(longitude=longitude, walks=walks)
    # Only the terminal choice has native provenance; that must not win a tie.
    query['native_control']['samples'][0]['chains'] = [observed_chain(query, alight=4)]
    result, calls = serialize(adapter, query)
    winner, = result['decisions']
    assert winner['alight_stop_positions'] == [alight]
    assert winner['arrival_with_pad'] == arrival
    assert winner['origin'] == ('native' if alight == 4 else 'timetable')
    assert winner['board_stop_positions'] == [1] and winner['boarding_seconds'] == [90330]
    assert len(result['candidates']) == len(calls) == 4 and len(result['rows']) == 12


def test_each_segment_uses_only_travelled_hops_and_correct_dwell_across_samples(adapter):
    query = passenger_query()
    query['native_control']['samples'].append(dict(departure_seconds=90010, chains=[]))
    result, calls = serialize(adapter, query)
    # Eight rides reuse four (trip, board, alight) geometries within this request.
    assert len(calls) == 4 and len(result['candidates']) == 8
    for candidate in result['candidates']:
        first, bus, last = result['rows'][candidate['row_start']:][:3]
        position = candidate['alight_stop_positions'][0]
        longitudes = [.012, .018, .024] + ([.030] if position == 4 else [])
        assert bus['geometry']['coordinates'] == [[lon, .018] for lon in longitudes]
        assert bus['start_stop_id'] == 'INTERSTOP_B_IN'
        assert bus['end_stop_id'] == ('INTERSTOP_D' if position == 3 else 'INTERSTOP_C')
        assert bus['travel_time_seconds'] == (1298 if position == 3 else 1358)
        assert bus['wait_time_seconds'] == candidate['boarding_seconds'][0] - candidate['departure_seconds'] - 12
        stop_time = datetime.fromisoformat(bus['departure_time']) + timedelta(seconds=bus['travel_time_seconds'])
        assert (datetime.fromisoformat(last['departure_time']) - stop_time).total_seconds() == 60
        assert first['travel_time_seconds'] == 12
        assert bus['distance_m'] == pytest.approx((longitudes[-1] - .012) * 111000)


def test_native_reversal_changes_only_actual_path_indices(adapter):
    query = passenger_query()
    sample = query['native_control']['samples'][0]
    sample['chains'] = [observed_chain(query), observed_chain(query, alight=4)]
    first, _ = serialize(adapter, query)
    sample['chains'].reverse()
    query['native_catalog_before']['schedules'].reverse()
    second, _ = serialize(adapter, query)
    assert first['rows'] == second['rows']
    assert [c['native_path_index'] for c in first['candidates']] == [0, 1, None, None]
    assert [c['native_path_index'] for c in second['candidates']] == [1, 0, None, None]
    assert first['decisions'][0]['option'] == second['decisions'][0]['option'] == 0


def test_late_only_and_empty_samples_keep_complete_offsets_and_empty_position_arrays(adapter):
    query = passenger_query(90258)
    query['native_control']['samples'].append(dict(departure_seconds=90318, chains=[]))
    result, _ = serialize(adapter, query)
    assert len(result['rows']) == 6 and [c['row_start'] for c in result['candidates']] == [0, 3]
    late, empty = result['decisions']
    assert late['boarding_seconds'] == [90390]
    assert empty['departure_seconds'] == 90318 and empty['option'] is empty['row_start'] is None
    assert empty['board_stop_positions'] == empty['alight_stop_positions'] == empty['alighting_seconds'] == []
    assert empty['leg_count'] == empty['ride_count'] == 0


@pytest.mark.parametrize('fault', [
    'duplicate-trip', 'wrong-pattern-order', 'wrong-global-index', 'negative-dwell', 'decreasing-clock',
    'fractional-clock', 'duplicate-native', 'inactive-native', 'native-board-position',
    'native-alight-position', 'native-stop-index', 'native-arrival', 'native-final-time',
    'missing-walk', 'changed-walk', 'wrong-walk-identity',
])
def test_corrupt_position_identity_clocks_or_walks_fail_before_serialization(adapter, fault):
    query = passenger_query()
    rides = query['native_catalog_before']['schedules']
    sample = query['native_control']['samples'][0]
    sample['chains'] = [observed_chain(query)]
    if fault == 'duplicate-trip':
        rides.append(deepcopy(rides[0]))
    elif fault == 'wrong-pattern-order':
        rides[0]['stop_ids'][3:] = reversed(rides[0]['stop_ids'][3:])
    elif fault == 'wrong-global-index':
        rides[0]['stop_indices'][3] = 3
    elif fault == 'negative-dwell':
        rides[0]['departures'][1] = rides[0]['arrivals'][1] - 1
    elif fault == 'decreasing-clock':
        rides[0]['arrivals'][2] = rides[0]['departures'][1]
    elif fault == 'fractional-clock':
        rides[0]['departures'][1] += .5
    elif fault == 'duplicate-native':
        sample['chains'].append(deepcopy(sample['chains'][0]))
    elif fault == 'inactive-native':
        query['active_service_bits'] = [1]
    elif fault == 'native-board-position':
        sample['chains'][0][1]['board_stop_position'] = 0
    elif fault == 'native-alight-position':
        sample['chains'][0][1]['alight_stop_position'] = 4
    elif fault == 'native-stop-index':
        sample['chains'][0][1]['stop'] = 3
    elif fault == 'native-arrival':
        sample['chains'][0][1]['time'] = 91658
    elif fault == 'native-final-time':
        sample['chains'][0][-1]['time'] += 60
    elif fault == 'missing-walk':
        query['walks_before']['paths']['egress'].pop()
    elif fault == 'changed-walk':
        query['native_control']['costs_after']['access'][0]['seconds'] += 1
    else:
        query['walks_before']['paths']['egress'][0]['stop_id'] = 'INTERSTOP_D'
    with pytest.raises(ValueError):
        adapter.plan(query)


@pytest.mark.parametrize('fault', ['missing-leg', 'mixed-options', 'wrong-mode', 'second-pad', 'extra-leg'])
def test_serialized_option_corruption_cannot_change_the_selected_position(adapter, fault):
    query = passenger_query()
    result, _ = serialize(adapter, query)
    rows = result['rows']
    if fault == 'missing-leg':
        rows.pop(2)
    elif fault == 'mixed-options':
        rows[1]['option'] = 1
    elif fault == 'wrong-mode':
        rows[1]['mode'] = 'WALK'
    elif fault == 'second-pad':
        rows[2]['travel_time_seconds'] += 60
    else:
        rows.append(deepcopy(rows[-1]))
    with pytest.raises(ValueError):
        adapter._rank(adapter.plan(query), rows, MIDNIGHT)
