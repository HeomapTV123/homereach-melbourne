"""Join two complete scheduled patterns at their actual passenger stop positions."""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta

from routing_all_paths_adapter import PAD_SECONDS, _bus_details, _walk
from routing_direct_transfer_adapter import _native_transfer
from routing_intermediate_stops_adapter import SELECTION_POLICY, _empty
from routing_interstop_chronology_adapter import _snapshot
from routing_transfer_candidates_adapter import _seconds
from routing_transfer_final_walk_adapter import _walks as _measured_walks


PATTERNS = (
    ['INTERSTOP_D', 'INTERSTOP_A', 'INTERSTOP_B_IN', 'INTERSTOP_C'],
    ['INTERSTOP_B_IN', 'INTERSTOP_B_OUT', 'INTERSTOP_D', 'INTERSTOP_C'],
)


def _schedules(query):
    catalog = query['native_catalog_before']
    stops = {s['stop_id']: s['stop_index'] for s in catalog['stops']}
    names = set(PATTERNS[0] + PATTERNS[1])
    if (len(catalog['stops']) != 5 or set(stops) != names
            or any(type(i) is not int or i < 0 for i in stops.values()) or len(set(stops.values())) != 5):
        raise ValueError('Expected five unique native stop identities.')
    groups, indexed, identities = ([], []), {}, set()
    for ride in catalog['schedules']:
        key, name = (ride['pattern_index'], ride['trip_index']), ride['scoped_trip_id']
        arrivals, departures = ride['arrivals'], ride['departures']
        if (key in indexed or name in identities or ride['stop_ids'] not in PATTERNS
                or any(type(i) is not int or i < 0 for i in key)
                or ride['stop_indices'] != [stops[s] for s in ride['stop_ids']]
                or ride['frequency_based'] is not False or len(arrivals) != 4 or len(departures) != 4
                or any(type(clock) is not int or clock < 0 for clock in arrivals + departures)
                or any(a > d for a, d in zip(arrivals, departures))
                or any(departures[i] >= arrivals[i + 1] for i in range(3))):
            raise ValueError('Expected unique four-stop schedules with consistent positions and dwell clocks.')
        groups[PATTERNS.index(ride['stop_ids'])].append(ride)
        indexed[key] = ride
        identities.add(name)
    pattern_sets = [{r['pattern_index'] for r in group} for group in groups]
    if ([len(group) for group in groups] != [2, 1] or any(len(s) != 1 for s in pattern_sets)
            or pattern_sets[0] == pattern_sets[1]):
        raise ValueError('Expected two feeders on one pattern and one onward trip on another.')
    return groups, indexed, stops


def _walks(query, stops):
    if query['native_control']['costs_before'] != query['native_control']['costs_after']:
        raise ValueError('The native search changed endpoint walking costs.')
    for costs in query['native_control']['costs_before'].values():
        if any(cost['stop_id'] not in stops or cost['stop_index'] != stops[cost['stop_id']] for cost in costs):
            raise ValueError('A walking cost names a different native stop index.')
    return _measured_walks(query)


def _identity(first, second, alight):
    return ((first['scoped_trip_id'], second['scoped_trip_id']), (1, 1), (2, alight))


def _chain(start, first, second, alight, access, native_transfer, egress):
    foot = dict(board_time=-1, pattern=-1, trip=-1, board_stop_position=-1,
                alight_stop_position=-1, access_mode='WALK', egress_mode=None)

    def ride(schedule, end, number):
        return dict(time=schedule['arrivals'][end], board_time=schedule['departures'][1],
            pattern=schedule['pattern_index'], trip=schedule['trip_index'], round=number,
            stop=schedule['stop_indices'][end], board_stop_position=1, alight_stop_position=end,
            access_mode='WALK', egress_mode=None)

    return [dict(foot, time=start + access, round=0, stop=first['stop_indices'][1]),
        ride(first, 2, 1),
        dict(foot, time=first['arrivals'][2] + native_transfer, round=1, stop=second['stop_indices'][1]),
        ride(second, alight, 2),
        dict(foot, time=second['arrivals'][alight] + egress, round=0, stop=-1, board_time=0,
             board_stop_position=0, alight_stop_position=0, egress_mode='WALK')]


def _native_references(sample, query, indexed, access, native_transfer, egress):
    references = {}
    if type(sample['chains']) is not list or len(sample['chains']) > 4:
        raise ValueError('Native paths exceed the two-feeder, two-alight inventory.')
    for index, chain in enumerate(sample['chains']):
        if type(chain) is not list or len(chain) != 5:
            raise ValueError('A native transfer path requires five complete states.')
        first_key = chain[1]['pattern'], chain[1]['trip']
        second_key = chain[3]['pattern'], chain[3]['trip']
        alight = chain[3]['alight_stop_position']
        if first_key not in indexed or second_key not in indexed or type(alight) is not int or alight not in (2, 3):
            raise ValueError('A native trip or alighting position is outside the complete patterns.')
        first, second = indexed[first_key], indexed[second_key]
        identity = _identity(first, second, alight)
        ready = first['arrivals'][2] + native_transfer
        if (first['stop_ids'] != PATTERNS[0] or second['stop_ids'] != PATTERNS[1]
                or any(r['service_code'] not in query['active_service_bits'] for r in (first, second))
                or first['departures'][1] <= sample['departure_seconds'] + access + 60
                or second['departures'][1] <= ready + 60 or identity in references
                or chain != _chain(sample['departure_seconds'], first, second, alight, access,
                                   native_transfer, egress[second['stop_ids'][alight]])):
            raise ValueError('Native states disagree with complete ride positions, clocks or active services.')
        references[identity] = index
    return references


def _choice_order(choice):
    first, second = choice['first'], choice['second']
    identity, boards, alights = _identity(first, second, choice['alight'])
    return (first['departures'][1], second['departures'][1]), identity, boards, alights


def plan(query):
    """Check physical transfer feasibility separately from native path provenance."""
    (feeders, onwards), indexed, stops = _schedules(query)
    access, transfer, egress, _ = _walks(query, stops)
    native_transfer = _native_transfer(query, stops['INTERSTOP_B_IN'], stops['INTERSTOP_B_OUT'])
    maximum = _seconds(query['max_time_seconds'], 'journey limit')
    walking_limit = _seconds(query['max_time_walking_seconds'], 'walking limit')
    control = query['native_control']
    if query['max_public_transport_rides'] != 2 or type(control['samples']) is not list or len(control['samples']) > 60:
        raise ValueError('Expected the bounded two-ride departure inventory.')
    result, previous = [], -1
    for sample in control['samples']:
        start = sample['departure_seconds']
        if (type(start) is not int or start <= previous
                or not control['request']['from_time'] <= start < control['request']['to_time']):
            raise ValueError('Departures must be unique, ordered and within the request window.')
        previous = start
        references = _native_references(sample, query, indexed, access, native_transfer, egress)
        choices = []
        for first in feeders:
            if first['service_code'] not in query['active_service_bits'] or first['departures'][1] <= start + access + 60:
                continue
            for second in onwards:
                if (second['service_code'] not in query['active_service_bits']
                        or second['departures'][1] <= first['arrivals'][2] + transfer + 60):
                    continue
                for alight in (2, 3):
                    end = second['stop_ids'][alight]
                    finish = second['arrivals'][alight] + PAD_SECONDS + egress[end]
                    if finish - start > maximum or access + transfer + egress[end] > walking_limit:
                        continue
                    native_index = references.get(_identity(first, second, alight))
                    choices.append(dict(first=first, second=second, alight=alight,
                        arrival_with_pad=finish, origin='native' if native_index is not None else 'timetable',
                        native_path_index=native_index, end_stop_id=end, egress_seconds=egress[end]))
        result.append(dict(departure_seconds=start, choices=sorted(choices, key=_choice_order)))
    return result


def _trips(planner, classes, modes, query, plans):
    from shapely.geometry import mapping

    _, _, stops = _schedules(query)
    access, duration, _, observed = _walks(query, stops)
    transfer = planner._transit_transfer_path(stops['INTERSTOP_B_IN'], stops['INTERSTOP_B_OUT'])
    if (type(transfer) is not classes['TransferLeg'] or transfer.travel_time.total_seconds() != duration
            or transfer.distance != observed['distance_m']
            or tuple(map(tuple, mapping(transfer.geometry)['coordinates']))
            != tuple(map(tuple, observed['geometry']['coordinates']))):
        raise ValueError('The live physical transfer differs from its independent walking control.')
    midnight = planner.request.departure.replace(hour=0, minute=0, second=0, microsecond=0)
    details, trips = {}, []

    def clock(seconds):
        return midnight + timedelta(seconds=seconds)

    def bus(ride, alight, ready):
        key = ride['pattern_index'], ride['trip_index'], 1, alight
        if key not in details:
            details[key] = _bus_details(planner,
                dict(pattern=key[0], board_stop_position=1, alight_stop_position=alight), ride)
        return classes['TransitLeg'](transport_mode=modes.BUS, **details[key],
            departure_time=clock(ride['departures'][1]),
            travel_time=timedelta(seconds=ride['arrivals'][alight] - ride['departures'][1]),
            wait_time=timedelta(seconds=ride['departures'][1] - ready))

    for sample in plans:
        start = sample['departure_seconds']
        for choice in sample['choices']:
            first, second, alight = choice['first'], choice['second'], choice['alight']
            arrival = first['arrivals'][2]
            final_start = second['arrivals'][alight] + PAD_SECONDS
            legs = (_walk(planner._transit_access_paths[modes.WALK][first['stop_indices'][1]],
                          clock(start), clock(start + access)),
                    bus(first, 2, start + access),
                    _walk(transfer, clock(arrival), clock(arrival + duration)),
                    bus(second, alight, arrival + duration),
                    _walk(planner._transit_egress_paths[modes.WALK][second['stop_indices'][alight]],
                          clock(final_start), clock(choice['arrival_with_pad'])))
            trip = classes['Trip']([])
            for leg in reversed(legs):
                trip = leg + trip
            trips.append(trip)
    return trips, midnight


def _rank(plans, rows, midnight):
    candidates, decisions, offset = [], [], 0
    for sample in plans:
        current = []
        for choice in sample['choices']:
            group, option = rows[offset:offset + 5], len(candidates)
            if (len(group) != 5 or [row['mode'] for row in group] != ['WALK', 'BUS', 'WALK', 'BUS', 'WALK']
                    or any(row['option'] != option or row['segment'] != i for i, row in enumerate(group))):
                raise ValueError('Every transfer option must own five ordered serialized legs.')
            finish = datetime.fromisoformat(group[-1]['departure_time']) + timedelta(seconds=group[-1]['travel_time_seconds'])
            if (finish - midnight).total_seconds() != choice['arrival_with_pad']:
                raise ValueError('Serialized destination arrival differs from the position-aware candidate.')
            first, second, alight = choice['first'], choice['second'], choice['alight']
            ids, boards, alights = _identity(first, second, alight)
            candidate = dict(option=option, row_start=offset, leg_count=5, ride_count=2, journey_kind='transfer',
                departure_seconds=sample['departure_seconds'], scoped_trip_ids=list(ids),
                boarding_seconds=[first['departures'][1], second['departures'][1]],
                board_stop_positions=list(boards), alight_stop_positions=list(alights),
                alighting_seconds=[first['arrivals'][2], second['arrivals'][alight]],
                arrival_with_pad=choice['arrival_with_pad'], origin=choice['origin'],
                native_path_index=choice['native_path_index'], start_stop_id=first['stop_ids'][1],
                end_stop_id=choice['end_stop_id'], egress_seconds=choice['egress_seconds'])
            candidates.append(candidate)
            current.append(candidate)
            offset += 5
        winner = min(current, key=lambda c: (c['arrival_with_pad'], c['ride_count'],
            tuple(c['boarding_seconds']), tuple(c['scoped_trip_ids']),
            tuple(c['board_stop_positions']), tuple(c['alight_stop_positions'])), default=None)
        decisions.append(deepcopy(winner) if winner else _empty(sample['departure_seconds']))
    if offset != len(rows):
        raise ValueError('Serialized rows remain outside the transfer candidate inventory.')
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
        raise ValueError('Candidate positions or content depend on input ordering.')
    trips, midnight = _trips(planner, classes, modes, query, plans)
    rows, _ = _snapshot(trips)
    candidates, decisions = _rank(plans, rows, midnight)
    return dict(rows=rows, candidates=candidates, decisions=decisions, order_invariant=True)
