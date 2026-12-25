"""Permissions apply at passenger actions before any candidate is serialized."""
from copy import deepcopy
import importlib

import pytest

from test_routing_transfer_positions import ROOT, observed_chain, passenger_query, serialize


# Independent action expectations; these do not import the fixture or oracle.
RULES = {
    'open': ('0000', '0000', '0000', '0000'),
    'no_first_pickup': ('0100', '0000', '0000', '0000'),
    'no_first_dropoff': ('0000', '0010', '0000', '0000'),
    'no_onward_pickup': ('0000', '0000', '0100', '0000'),
    'no_D_alight': ('0000', '0000', '0010', '0010'),
    'no_C_alight': ('0000', '0000', '0000', '0001'),
    'no_final_alight': ('0000', '0000', '0000', '0011'),
    'unrelated_rules': ('1011', '1101', '1011', '1100'),
}


def permission_query(variant='open', *, start=90004):
    longitude, walks = {
        'no_D_alight': (.027266, (363, 304)),
        'no_C_alight': (.027275, (364, 303)),
    }.get(variant, (.027270, (364, 304)))
    query = passenger_query(start, longitude=longitude, walks=walks)
    query['stop_permissions_before'] = []
    for number, ride in enumerate(query['native_catalog_before']['schedules'][::2]):
        inventory = {key: deepcopy(ride[key]) for key in
                     ('pattern_index', 'route_id', 'stop_indices', 'stop_ids')}
        for action, bits in zip(('pickups', 'dropoffs'), RULES[variant][number * 2:number * 2 + 2]):
            inventory[action] = ['SCHEDULED' if bit == '0' else 'NONE' for bit in bits]
        query['stop_permissions_before'].append(inventory)
    if start < 90228:
        feeder = int(start >= 90168)
        query['native_control']['samples'][0]['chains'] = [
            observed_chain(query, feeder=feeder, alight=3), observed_chain(query, feeder=feeder)]
    return query


@pytest.fixture
def adapter(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / 'scripts'))
    return importlib.import_module('routing_stop_permissions_adapter')


@pytest.mark.parametrize('variant,allowed,excluded,native_forbidden', [
    ('open', 4, 0, 0), ('no_first_pickup', 0, 4, 2),
    ('no_first_dropoff', 0, 4, 2), ('no_onward_pickup', 0, 4, 2),
    ('no_D_alight', 2, 2, 1), ('no_C_alight', 2, 2, 1),
    ('no_final_alight', 0, 4, 2), ('unrelated_rules', 4, 0, 0),
])
def test_each_actual_action_filters_native_and_timetable_choices(adapter, variant, allowed, excluded, native_forbidden):
    query = permission_query(variant)
    original = deepcopy(query)
    result = adapter.plan(query)
    assert query == original
    assert len(result['plans'][0]['choices']) == allowed
    assert len(result['excluded_candidates']) == excluded
    assert len(result['native_permission_findings']) == native_forbidden
    if excluded:
        assert {item['origin'] for item in result['excluded_candidates']} == {'native', 'timetable'}
        assert all(item['violations'] for item in result['excluded_candidates'])


def test_frozen_adapter_reproduces_forbidden_boarding_gap(adapter):
    query = permission_query('no_first_pickup')
    assert len(adapter.accepted.plan(query)[0]['choices']) == 4
    assert adapter.plan(query)['plans'][0]['choices'] == []


@pytest.mark.parametrize('variant,action,ride,position,stop', [
    ('no_first_pickup', 'pickup', 0, 1, 'INTERSTOP_A'),
    ('no_first_dropoff', 'dropoff', 0, 2, 'INTERSTOP_B_IN'),
    ('no_onward_pickup', 'pickup', 1, 1, 'INTERSTOP_B_OUT'),
    ('no_D_alight', 'dropoff', 1, 2, 'INTERSTOP_D'),
    ('no_C_alight', 'dropoff', 1, 3, 'INTERSTOP_C'),
])
def test_reasons_bind_to_used_pattern_positions(adapter, variant, action, ride, position, stop):
    result = adapter.plan(permission_query(variant))
    for item in result['excluded_candidates'] + result['native_permission_findings']:
        reason, = item['violations']
        assert (reason['action'], reason['ride_index'], reason['stop_position'], reason['stop_id']) == (
            action, ride, position, stop)
        assert reason['scoped_trip_id'] == item['scoped_trip_ids'][ride]
        assert reason['permission'] == 'NONE'
        assert len(reason) == 9


@pytest.mark.parametrize('variant,alight', [('no_D_alight', 3), ('no_C_alight', 2)])
def test_legal_alternative_is_serialized_and_ranked_after_filtering(adapter, variant, alight):
    query = permission_query(variant)
    result, hops, transfers = serialize(adapter, query)
    assert len(result['rows']) == 10
    assert [item['option'] for item in result['candidates']] == [0, 1]
    assert [item['row_start'] for item in result['candidates']] == [0, 5]
    assert {item['alight_stop_positions'][-1] for item in result['candidates']} == {alight}
    assert result['decisions'][0]['arrival_with_pad'] == 92052
    assert result['decisions'][0]['scoped_trip_ids'][0].endswith('_EARLY')
    assert result['order_invariant'] is True
    assert hops == [0, 1, 0] and transfers == [(1, 2)]
    if variant == 'no_D_alight':
        bus = result['rows'][3]
        assert bus['geometry']['coordinates'] == [[.018, .018], [.024, .018], [.030, .018]]
        assert bus['travel_time_seconds'] == 301  # Includes the restricted through-stop's dwell.


@pytest.mark.parametrize('start', [90004, 90168, 90228])
def test_all_restricted_samples_have_no_serialized_legs(adapter, start):
    result, hops, transfers = serialize(adapter, permission_query('no_final_alight', start=start))
    assert result['rows'] == result['candidates'] == []
    assert result['decisions'][0]['option'] is None
    assert result['decisions'][0]['departure_seconds'] == start
    assert len(result['decisions'][0]) == 17
    assert hops == [] and transfers == [(1, 2)]


def test_action_specific_rules_and_unused_positions_do_not_block_passengers(adapter):
    result, _, _ = serialize(adapter, permission_query('unrelated_rules'))
    assert len(result['candidates']) == 4 and len(result['rows']) == 20
    assert result['excluded_candidates'] == result['native_permission_findings'] == []


@pytest.mark.parametrize('value', ['CALL_AGENCY', 'COORDINATE_WITH_DRIVER', 'REGULAR', '', None, 0, True])
def test_unsupported_permission_is_rejected_even_at_unused_prefix(adapter, value):
    query = permission_query()
    query['stop_permissions_before'][0]['pickups'][0] = value
    with pytest.raises(ValueError, match='unsupported'):
        adapter.plan(query)


@pytest.mark.parametrize('mutation', ['missing', 'duplicate', 'short', 'index', 'bool_index', 'route', 'stop_order', 'extra'])
def test_complete_permission_inventory_must_bind_to_catalog(adapter, mutation):
    query = permission_query()
    inventory = query['stop_permissions_before']
    if mutation == 'missing':
        inventory.pop()
    elif mutation == 'duplicate':
        inventory[1] = deepcopy(inventory[0])
    elif mutation == 'short':
        inventory[0]['dropoffs'].pop()
    elif mutation == 'index':
        inventory[0]['pattern_index'] = True
    elif mutation == 'bool_index':
        inventory[0]['stop_indices'][2] = True
    elif mutation == 'route':
        inventory[0]['route_id'] = inventory[1]['route_id']
    elif mutation == 'stop_order':
        inventory[0]['stop_ids'].reverse()
    else:
        inventory[0]['ignored'] = 'NONE'
    with pytest.raises(ValueError):
        adapter.plan(query)


def test_forbidden_native_path_still_requires_valid_clocks(adapter):
    query = permission_query('no_first_pickup')
    query['native_control']['samples'][0]['chains'][0][1]['time'] += 1
    with pytest.raises(ValueError, match='Native'):
        adapter.plan(query)


def test_all_reasons_have_stable_action_order(adapter):
    query = permission_query()
    for inventory in query['stop_permissions_before']:
        inventory['pickups'] = inventory['dropoffs'] = ['NONE'] * 4
    result = adapter.plan(query)
    for record in result['excluded_candidates'] + result['native_permission_findings']:
        assert [(item['ride_index'], item['action']) for item in record['violations']] == [
            (0, 'pickup'), (0, 'dropoff'), (1, 'pickup'), (1, 'dropoff')]


def test_reversing_catalog_permissions_and_native_paths_preserves_semantics(adapter):
    query = permission_query('no_D_alight')
    result = adapter._semantic(adapter.plan(query))
    query['native_catalog_before']['schedules'].reverse()
    query['stop_permissions_before'].reverse()
    query['native_control']['samples'][0]['chains'].reverse()
    assert adapter._semantic(adapter.plan(query)) == result
