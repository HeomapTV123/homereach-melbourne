"""Enumerate scheduled ride segments by their boarding and alighting positions."""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta

import routing_all_paths_adapter as frozen
from routing_interstop_chronology_adapter import _snapshot
from routing_transfer_candidates_adapter import _seconds


SELECTION_POLICY = ['destination_arrival', 'ride_count', 'boarding_times', 'scoped_trip_ids',
                    'board_stop_positions', 'alight_stop_positions']
STOP_SEQUENCE = ['INTERSTOP_A', 'INTERSTOP_B_IN', 'INTERSTOP_B_OUT', 'INTERSTOP_D', 'INTERSTOP_C']


def _schedules(query):
    catalog = query['native_catalog_before']
    stops = {stop['stop_id']: stop['stop_index'] for stop in catalog['stops']}
    if len(stops) != 5 or set(stops) != set(STOP_SEQUENCE) or len(set(stops.values())) != 5:
        raise ValueError('Expected five distinct native stop identities.')
    result, identities = {}, set()
    for ride in catalog['schedules']:
        key = ride['pattern_index'], ride['trip_index']
        identity = ride['scoped_trip_id']
        arrivals, departures = ride['arrivals'], ride['departures']
        if (key in result or identity in identities or any(type(index) is not int or index < 0 for index in key)
                or ride['stop_ids'] != STOP_SEQUENCE or ride['stop_indices'] != [stops[name] for name in STOP_SEQUENCE]
                or ride['frequency_based'] is not False or len(arrivals) != 5 or len(departures) != 5
                or any(type(clock) is not int or clock < 0 for clock in arrivals + departures)
                or any(arrival > departure for arrival, departure in zip(arrivals, departures))
                or any(departures[i] >= arrivals[i + 1] for i in range(4))):
            raise ValueError('Expected unique five-stop schedules with valid travel and dwell clocks.')
        result[key] = ride
        identities.add(identity)
    if len(result) > 2 or len({key[0] for key in result}) > 1:
        raise ValueError('This experiment permits two scheduled trips on one complete pattern.')
    return result


def _walks(query):
    control = query['native_control']
    costs = control['costs_before']
    if costs != control['costs_after'] or costs != query['walks_before']['costs']:
        raise ValueError('Native endpoint costs changed or differ from cached walks.')
    stops = {stop['stop_id']: stop['stop_index'] for stop in query['native_catalog_before']['stops']}
    result = {}
    for role, names in [('access', {'INTERSTOP_B_IN'}), ('egress', {'INTERSTOP_C', 'INTERSTOP_D'})]:
        mapping = {}
        paths = query['walks_before']['paths'][role]
        for cost in costs[role]:
            name, index = cost['stop_id'], cost['stop_index']
            if (cost['mode'] != 'WALK' or name not in names or index != stops[name]
                    or index in mapping):
                raise ValueError('Unexpected or repeated endpoint walking identity.')
            mapping[index] = _seconds(cost['seconds'], role + ' walking time')
        expected = {(cost['mode'], cost['stop_index'], cost['stop_id'], cost['seconds']) for cost in costs[role]}
        observed = {(path['mode'], path['stop_index'], path['stop_id'], path['travel_time_seconds']) for path in paths}
        if len(mapping) != len(names) or len(paths) != len(expected) or observed != expected:
            raise ValueError('Every endpoint cost requires its unique measured walking path.')
        result[role] = mapping
    return result['access'], result['egress']


def _chain(start, ride, board, alight, access, egress):
    foot = dict(board_time=-1, pattern=-1, trip=-1, board_stop_position=-1,
                alight_stop_position=-1, access_mode='WALK', egress_mode=None)
    return [dict(foot, time=start + access, round=0, stop=ride['stop_indices'][board]),
        dict(time=ride['arrivals'][alight], board_time=ride['departures'][board],
             pattern=ride['pattern_index'], trip=ride['trip_index'], round=1, stop=ride['stop_indices'][alight],
             board_stop_position=board, alight_stop_position=alight, access_mode='WALK', egress_mode=None),
        dict(foot, time=ride['arrivals'][alight] + egress, round=0, stop=-1, board_time=0,
             board_stop_position=0, alight_stop_position=0, egress_mode='WALK')]


def _native_references(sample, schedules, active, access, egress):
    references = {}
    if type(sample['chains']) is not list or len(sample['chains']) > 4:
        raise ValueError('Native paths exceed the bounded two-trip, two-alight inventory.')
    for index, chain in enumerate(sample['chains']):
        if type(chain) is not list or len(chain) != 3:
            raise ValueError('A one-ride native path must contain three complete states.')
        state = chain[1]
        key = state['pattern'], state['trip']
        board, alight = state['board_stop_position'], state['alight_stop_position']
        if key not in schedules or type(board) is not int or type(alight) is not int or not 0 <= board < alight < 5:
            raise ValueError('Native trip or stop positions are outside the scheduled pattern.')
        ride = schedules[key]
        first, last = ride['stop_indices'][board], ride['stop_indices'][alight]
        if first not in access or last not in egress or ride['service_code'] not in active:
            raise ValueError('Native boarding or alighting is unreachable or inactive.')
        identity = ride['scoped_trip_id'], board, alight
        if (identity in references or ride['departures'][board] <= sample['departure_seconds'] + access[first] + 60
                or chain != _chain(sample['departure_seconds'], ride, board, alight, access[first], egress[last])):
            raise ValueError('Native states disagree with the full scheduled position identity or clocks.')
        references[identity] = index
    return references


def _choice_order(choice):
    state, ride = choice['chain'][1], choice['ride']
    return (state['board_time'], ride['scoped_trip_id'], state['board_stop_position'], state['alight_stop_position'])


def plan(query):
    """Use the boarded departure and alighted arrival, retaining distinct segments."""
    schedules = _schedules(query)
    access, egress = _walks(query)
    maximum = _seconds(query['max_time_seconds'], 'journey limit')
    walking_limit = _seconds(query['max_time_walking_seconds'], 'walking limit')
    control = query['native_control']
    if query['max_public_transport_rides'] != 1 or type(control['samples']) is not list or len(control['samples']) > 60:
        raise ValueError('Expected the bounded one-ride departure inventory.')
    result, previous = [], -1
    for sample in control['samples']:
        start = sample['departure_seconds']
        if (type(start) is not int or start <= previous
                or not control['request']['from_time'] <= start < control['request']['to_time']):
            raise ValueError('Departure samples must be unique, ordered and within the request window.')
        previous = start
        native = _native_references(sample, schedules, query['active_service_bits'], access, egress)
        choices = []
        for ride in schedules.values():
            if ride['service_code'] not in query['active_service_bits']:
                continue
            for board, stop in enumerate(ride['stop_indices']):
                if stop not in access or ride['departures'][board] <= start + access[stop] + 60:
                    continue
                for alight in range(board + 1, len(ride['stop_indices'])):
                    end = ride['stop_indices'][alight]
                    if end not in egress:
                        continue
                    finish = ride['arrivals'][alight] + frozen.PAD_SECONDS + egress[end]
                    if finish - start > maximum or access[stop] + egress[end] > walking_limit:
                        continue
                    index = native.get((ride['scoped_trip_id'], board, alight))
                    choices.append(dict(ride=ride, chain=_chain(start, ride, board, alight, access[stop], egress[end]),
                        arrival_with_pad=finish, origin='native' if index is not None else 'timetable',
                        native_path_index=index, egress_seconds=egress[end]))
        result.append(dict(departure_seconds=start, choices=sorted(choices, key=_choice_order)))
    return result


def _empty(start):
    return dict(option=None, row_start=None, leg_count=0, ride_count=0, journey_kind=None,
        departure_seconds=start, scoped_trip_ids=[], boarding_seconds=[], board_stop_positions=[],
        alight_stop_positions=[], alighting_seconds=[], arrival_with_pad=None, origin=None,
        native_path_index=None, start_stop_id=None, end_stop_id=None, egress_seconds=None)


def _rank(plans, rows, midnight):
    candidates, decisions, offset = [], [], 0
    for sample in plans:
        current = []
        for choice in sample['choices']:
            option = len(candidates)
            group = rows[offset:offset + 3]
            if (len(group) != 3 or [row['mode'] for row in group] != ['WALK', 'BUS', 'WALK']
                    or any(row['option'] != option or row['segment'] != i for i, row in enumerate(group))):
                raise ValueError('A complete one-ride option must own three ordered serialized legs.')
            arrival = datetime.fromisoformat(group[-1]['departure_time']) + timedelta(seconds=group[-1]['travel_time_seconds'])
            if (arrival - midnight).total_seconds() != choice['arrival_with_pad']:
                raise ValueError('The final serialized walk differs from the scheduled destination arrival.')
            state, ride = choice['chain'][1], choice['ride']
            board, alight = state['board_stop_position'], state['alight_stop_position']
            candidate = dict(option=option, row_start=offset, leg_count=3, ride_count=1, journey_kind='direct',
                departure_seconds=sample['departure_seconds'], scoped_trip_ids=[ride['scoped_trip_id']],
                boarding_seconds=[state['board_time']], board_stop_positions=[board],
                alight_stop_positions=[alight], alighting_seconds=[state['time']],
                arrival_with_pad=choice['arrival_with_pad'], origin=choice['origin'],
                native_path_index=choice['native_path_index'], start_stop_id=ride['stop_ids'][board],
                end_stop_id=ride['stop_ids'][alight], egress_seconds=choice['egress_seconds'])
            candidates.append(candidate)
            current.append(candidate)
            offset += 3
        winner = min(current, key=lambda c: (c['arrival_with_pad'], c['ride_count'],
            tuple(c['boarding_seconds']), tuple(c['scoped_trip_ids']),
            tuple(c['board_stop_positions']), tuple(c['alight_stop_positions'])), default=None)
        decisions.append(deepcopy(winner) if winner else _empty(sample['departure_seconds']))
    if offset != len(rows):
        raise ValueError('Serialized rows remain outside the candidate inventory.')
    return candidates, decisions


def materialize(planner, classes, modes, query):
    plans = plan(query)
    reversed_query = deepcopy(query)
    reversed_query['native_catalog_before']['schedules'].reverse()
    for sample in reversed_query['native_control']['samples']:
        sample['chains'].reverse()

    def semantic(items):
        return [dict(sample, choices=[{k: v for k, v in c.items() if k != 'native_path_index'}
                                      for c in sample['choices']]) for sample in items]

    if semantic(plans) != semantic(plan(reversed_query)):
        raise ValueError('Position-aware candidate content depends on input ordering.')
    midnight = planner.request.departure.replace(hour=0, minute=0, second=0, microsecond=0)
    build = frozen._materializer(planner, classes, modes, midnight, _schedules(query))
    trips = [build(sample['departure_seconds'], choice['chain']) for sample in plans for choice in sample['choices']]
    rows, _ = _snapshot(trips)
    candidates, decisions = _rank(plans, rows, midnight)
    return dict(rows=rows, candidates=candidates, decisions=decisions, order_invariant=True)
