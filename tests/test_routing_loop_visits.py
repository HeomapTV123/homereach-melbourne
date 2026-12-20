"""Passenger-level loop expectations independent of new fixture and oracle code."""
from copy import deepcopy
from datetime import timedelta
import importlib
from types import SimpleNamespace

import pytest
from shapely import MultiLineString, line_merge
from shapely.geometry import LineString, Point, shape

from test_routing_all_paths_adapter import Leg, MODES, Trip, _walks
from test_routing_transfer_positions import MIDNIGHT, ROOT, passenger_query


ONWARD_NAMES = ['B_IN', 'B_OUT', 'D', 'B_OUT', 'D', 'C']
POINTS = [[.024, .006, .012, .030], [.012, .018, .024, .018, .024, .030]]
INDICES = [[4, 0, 1, 3], [1, 2, 4, 2, 4, 3]]
RULES = {
    'open': ('000000', '000000'),
    'late_pickup': ('010000', '000000'),
    'late_dropoff': ('000000', '001000'),
    'stay_aboard': ('000100', '001001'),
    'no_pickup': ('010100', '000000'),
}


def loop_query(variant='open', start=90004):
    query = passenger_query(start, longitude=.027270, walks=(364, 304))
    onward = query['native_catalog_before']['schedules'][2]
    onward.update(stop_ids=['INTERSTOP_' + name for name in ONWARD_NAMES], stop_indices=list(INDICES[1]),
                  arrivals=[89700, 91320, 91628, 91728, 91848, 91938],
                  departures=[89700, 91387, 91658, 91788, 91878, 91938])
    query['stop_permissions_before'], query['native_hops_before'] = [], []
    for role, ride in enumerate(query['native_catalog_before']['schedules'][::2]):
        inventory = {key: deepcopy(ride[key]) for key in ('pattern_index', 'route_id', 'stop_indices', 'stop_ids')}
        for action, bits in zip(('pickups', 'dropoffs'), ('0000', '0000') if role == 0 else RULES[variant]):
            inventory[action] = ['SCHEDULED' if bit == '0' else 'NONE' for bit in bits]
        query['stop_permissions_before'].append(inventory)
        hops = [dict(type='LineString', coordinates=[[a, .018], [b, .018]])
                for a, b in zip(POINTS[role], POINTS[role][1:])]
        query['native_hops_before'].append(dict(pattern_index=role, route_id=ride['route_id'],
                                                stop_indices=list(INDICES[role]), hops=hops))
    return query


def native_chain(query, *, feeder=0, board=1, alight=2):
    start = query['native_control']['samples'][0]['departure_seconds']
    arrival = {2: 91628, 4: 91848, 5: 91938}[alight]
    boarding = {1: 91387, 3: 91788}[board]
    end, egress = (3, 304) if alight == 5 else (4, 364)
    foot = dict(board_time=-1, pattern=-1, trip=-1, board_stop_position=-1,
                alight_stop_position=-1, access_mode='WALK', egress_mode=None)
    return [dict(foot, time=start + 12, round=0, stop=0),
            dict(time=90599 + 60 * feeder, board_time=90240 + 60 * feeder, pattern=0, trip=feeder,
                 round=1, stop=1, board_stop_position=1, alight_stop_position=2, access_mode='WALK', egress_mode=None),
            dict(foot, time=91265 + 60 * feeder, round=1, stop=2),
            dict(time=arrival, board_time=boarding, pattern=1, trip=0, round=2, stop=end,
                 board_stop_position=board, alight_stop_position=alight, access_mode='WALK', egress_mode=None),
            dict(foot, time=arrival + egress, round=0, stop=-1, board_time=0,
                 board_stop_position=0, alight_stop_position=0, egress_mode='WALK')]


def serialize(adapter, query, *, transfer_seconds=667, live_points=None):
    captured_points = POINTS if live_points is None else live_points
    hop_reads, transfer_reads = [], []

    def hops(role):
        def read(layer):
            hop_reads.append(role)
            return [SimpleNamespace(toText=lambda a=a, b=b: LineString([(a, .018), (b, .018)]).wkt)
                    for a, b in zip(captured_points[role], captured_points[role][1:])]
        return read

    layer = SimpleNamespace(
        trip_patterns=[SimpleNamespace(routeIndex=role, stops=list(INDICES[role]), getHopGeometries=hops(role)) for role in range(2)],
        routes=[SimpleNamespace(route_id='INTERSTOP_ROUTE_POSITION_' + role, route_type=3, agency_id='Fictional')
                for role in ('FEEDER', 'ONWARD')])
    measured = query['walking_controls'][0]['rows'][0]
    transfer = Leg(transport_mode=MODES.WALK, distance=measured['distance_m'],
                   geometry=shape(measured['geometry']), travel_time=timedelta(seconds=transfer_seconds))

    def transfer_path(source, target):
        transfer_reads.append((source, target))
        return transfer

    paths = query['walks_before']['paths']
    planner = SimpleNamespace(request=SimpleNamespace(departure=MIDNIGHT),
        transport_network=SimpleNamespace(transit_layer=layer),
        _crs_transformer_function=lambda x, y: (x * 111000, y * 111000),
        _transit_access_paths=_walks(paths['access']), _transit_egress_paths=_walks(paths['egress']),
        _transit_transfer_path=transfer_path)
    original = deepcopy(query)
    result = adapter.materialize(planner, {'Trip': Trip, 'TransitLeg': Leg, 'TransferLeg': Leg}, MODES, query)
    assert query == original
    for cache in (planner._transit_access_paths, planner._transit_egress_paths):
        assert all(set(vars(leg)) == {'travel_time', 'transport_mode', 'distance', 'geometry'} for leg in cache[MODES.WALK].values())
    assert set(vars(transfer)) == {'travel_time', 'transport_mode', 'distance', 'geometry'}
    return result, hop_reads, transfer_reads


@pytest.fixture
def adapter(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / 'scripts'))
    return importlib.import_module('routing_loop_visits_adapter')


def test_original_four_stop_contract_exposes_the_gap(adapter):
    with pytest.raises(ValueError, match='four-stop'):
        adapter.frozen._schedules(loop_query())
    assert len(adapter.plan(loop_query())['plans'][0]['choices']) == 10


def test_native_pattern_indices_cannot_point_outside_the_two_pattern_layer(adapter):
    query = loop_query()
    for record in query['native_catalog_before']['schedules'] + query['stop_permissions_before'] + query['native_hops_before']:
        record['pattern_index'] += 2
    with pytest.raises(ValueError, match='pattern indices'):
        adapter.plan(query)


@pytest.mark.parametrize('variant,intervals', [
    ('open', [(1, 2), (1, 4), (1, 5), (3, 4), (3, 5)]),
    ('late_pickup', [(3, 4), (3, 5)]),
    ('late_dropoff', [(1, 4), (1, 5), (3, 4), (3, 5)]),
    ('stay_aboard', [(1, 4)]), ('no_pickup', []),
])
def test_permissions_apply_to_occurrences_not_global_stop_ids(adapter, variant, intervals):
    query = loop_query(variant)
    original = deepcopy(query)
    result = adapter.plan(query)
    assert query == original
    actual = [(item['first']['trip_index'], item['board'], item['alight']) for item in result['plans'][0]['choices']]
    assert actual == [(feeder, board, alight) for feeder in (0, 1) for board, alight in intervals]
    assert len(result['excluded_candidates']) == 10 - len(actual)
    assert all(item['native_path_indices'] == [] for item in result['plans'][0]['choices'])


def test_raw_duplicate_indices_are_all_preserved_in_logical_provenance(adapter):
    query = loop_query()
    query['native_control']['samples'][0]['chains'] = [native_chain(query), native_chain(query, board=3, alight=5),
        native_chain(query, board=3, alight=5), native_chain(query, board=3, alight=4), native_chain(query, board=3, alight=4)]
    result = adapter.plan(query)
    assert [item['native_path_indices'] for item in result['native_identity_groups']] == [[0], [1, 2], [3, 4]]
    refs = {(c['first']['trip_index'], c['board'], c['alight']): c['native_path_indices'] for c in result['plans'][0]['choices']}
    assert refs[0, 1, 2] == [0] and refs[0, 3, 5] == [1, 2] and refs[0, 3, 4] == [3, 4]
    assert refs[0, 1, 4] == refs[1, 3, 4] == []
    assert len(query['native_control']['samples'][0]['chains']) == 5


def test_stay_aboard_completion_can_win_despite_all_raw_paths_being_forbidden(adapter):
    query = loop_query('stay_aboard')
    query['native_control']['samples'][0]['chains'] = [native_chain(query), native_chain(query, board=3, alight=5),
        native_chain(query, board=3, alight=5), native_chain(query, board=3, alight=4), native_chain(query, board=3, alight=4)]
    result, _, transfers = serialize(adapter, query)
    assert len(result['native_permission_findings']) == 5
    assert [len(row['violations']) for row in result['native_permission_findings']] == [1, 2, 2, 1, 1]
    winner = result['decisions'][0]
    assert (winner['board_stop_positions'], winner['alight_stop_positions']) == ([1, 1], [2, 4])
    assert winner['origin'] == 'timetable' and winner['native_path_indices'] == []
    assert winner['arrival_with_pad'] == 92272
    assert transfers == [(1, 2)]


@pytest.mark.parametrize('variant,board,alight,finish,count', [
    ('open', 1, 2, 92052, 10), ('late_pickup', 3, 4, 92272, 4),
    ('late_dropoff', 1, 4, 92272, 8), ('stay_aboard', 1, 4, 92272, 2),
])
def test_complete_serialized_choices_and_six_key_winners(adapter, variant, board, alight, finish, count):
    result, hops, _ = serialize(adapter, loop_query(variant))
    assert len(result['candidates']) == count and len(result['rows']) == count * 5
    assert hops == [0, 1]
    winner = result['decisions'][0]
    assert winner['board_stop_positions'] == [1, board] and winner['alight_stop_positions'] == [2, alight]
    assert winner['arrival_with_pad'] == finish and winner['scoped_trip_ids'][0].endswith('_EARLY')
    assert [c['option'] for c in result['candidates']] == list(range(count))
    for candidate in result['candidates']:
        rows = result['rows'][candidate['row_start']:candidate['row_start'] + 5]
        assert all(row['option'] == candidate['option'] for row in rows)
        assert sum(row['travel_time_seconds'] + row['wait_time_seconds'] for row in rows) + 60 == candidate['arrival_with_pad'] - 90004
    assert result['order_invariant'] is True


def test_same_endpoint_visits_retain_distinct_geometry_and_clock_cache_entries(adapter):
    result, _, _ = serialize(adapter, loop_query())
    expected = {
        (1, 2): ([.018, .024], 241, 121, 666),
        (1, 4): ([.018, .024, .018, .024], 461, 121, 1998),
        (1, 5): ([.018, .024, .018, .024, .030], 551, 121, 2664),
        (3, 4): ([.018, .024], 60, 522, 666),
        (3, 5): ([.018, .024, .030], 150, 522, 1332),
    }
    for choice in result['candidates'][:5]:
        key = choice['board_stop_positions'][1], choice['alight_stop_positions'][1]
        points, duration, wait, distance = expected[key]
        bus = result['rows'][choice['row_start'] + 3]
        assert bus['geometry'] == {'type': 'LineString', 'coordinates': [[x, .018] for x in points]}
        assert (bus['travel_time_seconds'], bus['wait_time_seconds']) == (duration, wait)
        assert bus['distance_m'] == pytest.approx(distance)


def test_topology_merge_counterexample_and_ordered_loop_solution(adapter):
    points = POINTS[1]
    hops = [LineString([(a, .018), (b, .018)]) for a, b in zip(points, points[1:])]
    assert line_merge(MultiLineString(hops[1:5])).geom_type == 'MultiLineString'
    assert list(adapter.ordered_geometry(hops, 1, 5).coords) == [(x, .018) for x in points[1:]]


@pytest.mark.parametrize('board,alight', [(3, 2), (-1, 2), (0, 6), (True, 2), (1, 1)])
def test_geometry_rejects_invalid_visit_intervals(adapter, board, alight):
    hops = [LineString([(x, .018), (y, .018)]) for x, y in zip(POINTS[1], POINTS[1][1:])]
    with pytest.raises(ValueError):
        adapter.ordered_geometry(hops, board, alight)


@pytest.mark.parametrize('hops', [
    [LineString([(0, 0), (1, 0)]), LineString([(2, 0), (1, 0)])],
    [Point(0, 0)], [LineString()],
])
def test_geometry_rejects_disconnected_reversed_or_non_line_hops(adapter, hops):
    with pytest.raises(ValueError):
        adapter.ordered_geometry(hops, 0, len(hops))


@pytest.mark.parametrize('field,value', [('board_stop_position', 1), ('alight_stop_position', 2),
    ('board_time', 91387), ('time', 91628), ('stop', 3), ('round', 1), ('trip', True), ('pattern', True)])
def test_wrong_visit_or_type_cannot_hide_behind_forbidden_pickup(adapter, field, value):
    query = loop_query('no_pickup')
    chain = native_chain(query, board=3, alight=4)
    chain[3][field] = value
    query['native_control']['samples'][0]['chains'] = [chain]
    with pytest.raises(ValueError):
        adapter.plan(query)


@pytest.mark.parametrize('value', ['MUST_PHONE', 'COORDINATE_WITH_DRIVER', '0', '', None, 0, True])
def test_unsupported_rules_at_unused_positions_fail_closed(adapter, value):
    query = loop_query()
    query['stop_permissions_before'][1]['pickups'][0] = value
    with pytest.raises(ValueError):
        adapter.plan(query)


def test_backwards_same_stop_visit_is_not_a_valid_native_path(adapter):
    query = loop_query()
    query['native_control']['samples'][0]['chains'] = [native_chain(query, board=3, alight=2)]
    with pytest.raises(ValueError, match='forward pair'):
        adapter.plan(query)


def test_restrictions_on_unused_actions_do_not_prohibit_riding_through(adapter):
    query = loop_query()
    expected = adapter.plan(query)
    for inventory, field, positions in [(0, 'pickups', [0, 2, 3]), (0, 'dropoffs', [0, 1, 3]),
                                        (1, 'pickups', [0, 2, 4, 5]), (1, 'dropoffs', [0, 1, 3])]:
        for position in positions:
            query['stop_permissions_before'][inventory][field][position] = 'NONE'
    assert adapter.plan(query) == expected


@pytest.mark.parametrize('start,count', [(90167, 10), (90168, 5), (90227, 5), (90228, 0)])
def test_first_boarding_preserves_the_strict_sixty_second_boundary(adapter, start, count):
    assert len(adapter.plan(loop_query(start=start))['plans'][0]['choices']) == count


@pytest.mark.parametrize('seconds,count', [(1068, 2), (1069, 0)])
def test_later_boarding_also_requires_more_than_sixty_seconds(adapter, seconds, count):
    query = loop_query('late_pickup', start=90168)
    query['max_time_walking_seconds'] = 2000
    query['walking_controls'][0]['rows'][0]['travel_time_seconds'] = float(seconds)
    assert len(adapter.plan(query)['plans'][0]['choices']) == count


@pytest.mark.parametrize('budget,count', [(982, 0), (983, 4), (1042, 4), (1043, 10)])
def test_full_walking_budget_is_counted_for_every_visit(adapter, budget, count):
    query = loop_query()
    query['max_time_walking_seconds'] = budget
    assert len(adapter.plan(query)['plans'][0]['choices']) == count


@pytest.mark.parametrize('budget,count', [(2047, 0), (2048, 2), (2267, 2), (2268, 6), (2298, 10)])
def test_destination_limit_includes_the_single_final_pad(adapter, budget, count):
    query = loop_query()
    query['max_time_seconds'] = budget
    assert len(adapter.plan(query)['plans'][0]['choices']) == count


def test_empty_decision_is_explicit_and_still_validates_the_transfer(adapter):
    result, _, transfers = serialize(adapter, loop_query('no_pickup'))
    assert result['rows'] == result['candidates'] == []
    assert len(result['excluded_candidates']) == 10 and transfers == [(1, 2)]
    decision, = result['decisions']
    assert decision['departure_seconds'] == 90004 and decision['native_path_indices'] == []
    assert decision['option'] is decision['origin'] is decision['arrival_with_pad'] is None


def test_ordering_invariance_keeps_duplicate_provenance_counts(adapter):
    query = loop_query('late_dropoff')
    query['native_control']['samples'][0]['chains'] = [native_chain(query, board=3, alight=5)] * 2 + [native_chain(query)]
    original, _, _ = serialize(adapter, query)
    query['native_catalog_before']['schedules'].reverse()
    query['stop_permissions_before'].reverse()
    query['native_control']['samples'][0]['chains'].reverse()
    reordered, _, _ = serialize(adapter, query)
    assert original['rows'] == reordered['rows']
    for key in ('candidates', 'decisions'):
        for before, after in zip(original[key], reordered[key], strict=True):
            assert len(before.pop('native_path_indices')) == len(after.pop('native_path_indices'))
            assert before == after


def test_changed_live_or_captured_hops_are_rejected_even_for_empty_permissions(adapter):
    query = loop_query('no_pickup')
    query['native_hops_before'][1]['hops'][2]['coordinates'].reverse()
    with pytest.raises(ValueError, match='captured geometry'):
        serialize(adapter, query)
    query = loop_query()
    changed = deepcopy(POINTS)
    changed[1][3] = .020
    with pytest.raises(ValueError, match='captured geometry'):
        serialize(adapter, query, live_points=changed)


def test_wrong_live_transfer_is_rejected(adapter):
    with pytest.raises(ValueError, match='physical transfer'):
        serialize(adapter, loop_query(), transfer_seconds=666)
