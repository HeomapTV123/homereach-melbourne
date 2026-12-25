"""Keep repeated physical stops distinct by their complete trip positions.

Native observations are retained in full, including duplicate path identities.
Only used passenger actions determine permission eligibility; staying aboard
preserves every intervening hop and dwell even at a restricted stop visit.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta
from itertools import product
import json
from math import isfinite

import routing_stop_permissions_adapter as permissions
import routing_transfer_positions_adapter as frozen


SELECTION_POLICY = list(frozen.SELECTION_POLICY)
PATTERNS = (
    ('INTERSTOP_D', 'INTERSTOP_A', 'INTERSTOP_B_IN', 'INTERSTOP_C'),
    ('INTERSTOP_B_IN', 'INTERSTOP_B_OUT', 'INTERSTOP_D', 'INTERSTOP_B_OUT', 'INTERSTOP_D', 'INTERSTOP_C'),
)
INTERVALS = ((1, 2), (1, 4), (1, 5), (3, 4), (3, 5))
ROUTES = ('INTERSTOP_ROUTE_POSITION_FEEDER', 'INTERSTOP_ROUTE_POSITION_ONWARD')
STOP_COORDINATES = {f'INTERSTOP_{name}': (longitude, .018) for name, longitude in
                    (('A', .006), ('B_IN', .012), ('B_OUT', .018), ('D', .024), ('C', .030))}


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _same(actual, expected):
    """Compare native scalar types as well as values (bool is not an index)."""
    if type(actual) is not type(expected):
        return False
    if isinstance(expected, dict):
        return actual.keys() == expected.keys() and all(_same(actual[k], v) for k, v in expected.items())
    if isinstance(expected, list):
        return len(actual) == len(expected) and all(_same(a, b) for a, b in zip(actual, expected))
    return actual == expected


def _schedule_role(ride, stops):
    names = ride['stop_ids']
    _require(type(names) is list and tuple(names) in PATTERNS, 'Unexpected complete loop-visit pattern.')
    role = PATTERNS.index(tuple(names))
    _require(ride['route_id'] == ROUTES[role], 'A native pattern has a different route identity.')
    _require(_same(ride['stop_indices'], [stops[name] for name in names]),
             'Schedule stop indices do not bind to every repeated visit.')
    _require(ride['frequency_based'] is False, 'Only scheduled loop visits are supported.')
    times = [ride[field] for field in ('arrivals', 'departures')]
    _require(all(type(values) is list and len(values) == len(names) for values in times),
             'Every complete visit needs arrival and departure clocks.')
    _require(all(type(value) is int and value >= 0 for values in times for value in values),
             'Schedule clocks must be nonnegative integer seconds.')
    arrivals, departures = times
    _require(all(a <= d for a, d in zip(arrivals, departures))
             and all(departures[i] < arrivals[i + 1] for i in range(len(names) - 1)),
             'Loop visit travel and dwell clocks must be ordered.')
    _require(type(ride['service_code']) is int and ride['service_code'] >= 0,
             'A scheduled visit requires a native service code.')
    return role


def _schedules(query):
    catalog = query['native_catalog_before']
    stops = {item['stop_id']: item['stop_index'] for item in catalog['stops']}
    _require(len(catalog['stops']) == len(stops) == 5 and set(stops) == set(STOP_COORDINATES),
             'Expected five distinct physical stops, separate from repeated visits.')
    _require(all(type(value) is int for value in stops.values()) and set(stops.values()) == set(range(5)),
             'Physical stop indices must cover the native five-stop graph.')
    groups, indexed, identities = ([], []), {}, set()
    for ride in catalog['schedules']:
        key = ride['pattern_index'], ride['trip_index']
        identity = ride['scoped_trip_id']
        _require(all(type(value) is int and value >= 0 for value in key) and key not in indexed,
                 'Duplicate or malformed native schedule indices.')
        _require(type(identity) is str and ':' in identity and identity not in identities
                 and identity.split(':', 1)[1] == ride['trip_id'], 'Duplicate or unbound scoped trip identity.')
        groups[_schedule_role(ride, stops)].append(ride)
        indexed[key] = ride
        identities.add(identity)
    _require([len(group) for group in groups] == [2, 1], 'Expected two feeders and one six-visit onward trip.')
    patterns = [{ride['pattern_index'] for ride in group} for group in groups]
    _require(all(len(group) == 1 for group in patterns) and patterns[0] != patterns[1],
             'The two route roles must have separate complete native patterns.')
    _require(set.union(*patterns) == {0, 1}, 'Native pattern indices must cover both complete patterns.')
    _require(all({ride['trip_index'] for ride in group} == set(range(len(group))) for group in groups),
             'Native trip indices must cover each complete pattern.')
    active = query['active_service_bits']
    _require(type(active) is list and all(type(value) is int and value >= 0 for value in active)
             and len(active) == len(set(active)), 'Malformed active native service inventory.')
    return groups, indexed, stops


def _identity(first, onward, board, alight):
    return ((first['scoped_trip_id'], onward['scoped_trip_id']), (1, board), (2, alight))


def _description(start, first, onward, board, alight):
    rides = first, onward
    identities, boards, alights = _identity(first, onward, board, alight)
    return dict(departure_seconds=start, scoped_trip_ids=list(identities),
                boarding_seconds=[ride['departures'][position] for ride, position in zip(rides, boards)],
                alighting_seconds=[ride['arrivals'][position] for ride, position in zip(rides, alights)],
                board_stop_positions=list(boards), alight_stop_positions=list(alights))


def _violations(first, onward, board, alight, inventories):
    result = []
    for number, (ride, entry, exit_) in enumerate(((first, 1, 2), (onward, board, alight))):
        pattern = inventories[ride['pattern_index']]
        for action, field, position in (('pickup', 'pickups', entry), ('dropoff', 'dropoffs', exit_)):
            if pattern[field][position] == 'NONE':
                result.append(dict(ride_index=number, action=action, pattern_index=ride['pattern_index'],
                    trip_index=ride['trip_index'], scoped_trip_id=ride['scoped_trip_id'], stop_position=position,
                    stop_index=ride['stop_indices'][position], stop_id=ride['stop_ids'][position], permission='NONE'))
    return result


def _native_identity(chain, start, query, schedules, costs):
    _require(type(chain) is list and len(chain) == 5 and all(type(state) is dict for state in chain),
             'A loop transfer path requires five complete native states.')
    keys = [(chain[i]['pattern'], chain[i]['trip']) for i in (1, 3)]
    _require(all(all(type(value) is int for value in key) and key in schedules for key in keys),
             'Native paths must bind to known scheduled trips.')
    first, onward = (schedules[key] for key in keys)
    board, alight = chain[3]['board_stop_position'], chain[3]['alight_stop_position']
    _require(type(board) is int and type(alight) is int and (board, alight) in INTERVALS,
             'Native boarding and alighting must identify a forward pair of visits.')
    _require(tuple(first['stop_ids']) == PATTERNS[0] and tuple(onward['stop_ids']) == PATTERNS[1],
             'A native transfer path uses the wrong route roles.')
    access, transfer, egress = costs
    _require(all(ride['service_code'] in query['active_service_bits'] for ride in (first, onward)),
             'A native path uses an inactive service.')
    _require(first['departures'][1] > start + access + 60
             and onward['departures'][board] > first['arrivals'][2] + transfer + 60,
             'A native boarding violates its strict margin.')
    expected = frozen._chain(start, first, onward, alight, access, transfer, egress[onward['stop_ids'][alight]])
    expected[3].update(board_stop_position=board, board_time=onward['departures'][board])
    _require(_same(chain, expected), 'Native states disagree with exact loop visit positions, clocks or types.')
    _require(expected[-1]['time'] - start <= query['max_time_seconds']
             and access + transfer + egress[onward['stop_ids'][alight]] <= query['max_time_walking_seconds'],
             'A native path exceeds the requested duration or walking bound.')
    return first, onward, board, alight


def _native_references(sample, query, schedules, costs, inventories):
    _require(type(sample['chains']) is list and len(sample['chains']) <= 10,
             'Native loop paths exceed the bounded capture inventory.')
    references, findings = {}, []
    start = sample['departure_seconds']
    for index, chain in enumerate(sample['chains']):
        first, onward, board, alight = _native_identity(chain, start, query, schedules, costs)
        identity = _identity(first, onward, board, alight)
        references.setdefault(identity, []).append(index)
        violations = _violations(first, onward, board, alight, inventories)
        if violations:
            findings.append(dict(_description(start, first, onward, board, alight), origin='native',
                                 native_path_index=index, violations=violations))
    groups = [dict(departure_seconds=start, scoped_trip_ids=list(identity[0]),
                   board_stop_positions=list(identity[1]), alight_stop_positions=list(identity[2]),
                   native_path_indices=list(indices)) for identity, indices in references.items()]
    return references, findings, groups


def _choice_order(choice):
    first, onward, board, alight = (choice[key] for key in ('first', 'second', 'board', 'alight'))
    return ((first['departures'][1], onward['departures'][board]), *_identity(first, onward, board, alight))


def _feasible_choices(start, groups, active, costs, bounds, references):
    access, transfer, egress = costs
    maximum, walking_limit = bounds
    choices = []
    firsts = [ride for ride in groups[0]
              if ride['service_code'] in active and ride['departures'][1] > start + access + 60]
    onwards = [ride for ride in groups[1] if ride['service_code'] in active]
    for first, onward, (board, alight) in product(firsts, onwards, INTERVALS):
        end = onward['stop_ids'][alight]
        finish = onward['arrivals'][alight] + frozen.PAD_SECONDS + egress[end]
        ready = first['arrivals'][2] + transfer + 60
        if onward['departures'][board] <= ready or finish - start > maximum:
            continue
        if access + transfer + egress[end] > walking_limit:
            continue
        indices = references.get(_identity(first, onward, board, alight), [])
        choices.append(dict(first=first, second=onward, board=board, alight=alight,
            arrival_with_pad=finish, origin='native' if indices else 'timetable',
            native_path_indices=list(indices), end_stop_id=end, egress_seconds=egress[end]))
    return sorted(choices, key=_choice_order)


def plan(query):
    """Enumerate logical visit pairs while preserving every raw native path."""
    groups, schedules, stops = _schedules(query)
    inventories = permissions._permissions(query, schedules)
    access, transfer, egress, _ = frozen._walks(query, stops)
    native_transfer = frozen._native_transfer(query, stops['INTERSTOP_B_IN'], stops['INTERSTOP_B_OUT'])
    bounds = tuple(frozen._seconds(query[field], label) for field, label in
                   (('max_time_seconds', 'journey limit'), ('max_time_walking_seconds', 'walking limit')))
    control = query['native_control']
    _require(type(query['max_public_transport_rides']) is int and query['max_public_transport_rides'] == 2,
             'The loop-visits experiment requires a two-ride request.')
    _require(type(control['samples']) is list and len(control['samples']) <= 60,
             'Expected at most sixty native departure samples.')
    result = dict(plans=[], excluded_candidates=[], native_permission_findings=[], native_identity_groups=[])
    previous = -1
    for sample in control['samples']:
        start = sample['departure_seconds']
        _require(type(start) is int and previous < start and control['request']['from_time'] <= start < control['request']['to_time'],
                 'Departure samples must be unique and ordered within the request window.')
        previous = start
        references, findings, identities = _native_references(sample, query, schedules,
            (access, native_transfer, egress), inventories)
        result['native_permission_findings'].extend(findings)
        result['native_identity_groups'].extend(identities)
        admitted = []
        for choice in _feasible_choices(start, groups, query['active_service_bits'], (access, transfer, egress), bounds, references):
            first, onward, board, alight = (choice[key] for key in ('first', 'second', 'board', 'alight'))
            violations = _violations(first, onward, board, alight, inventories)
            if violations:
                result['excluded_candidates'].append(dict(_description(start, first, onward, board, alight),
                    origin=choice['origin'], native_path_indices=choice['native_path_indices'],
                    arrival_with_pad=choice['arrival_with_pad'], violations=violations))
            else:
                admitted.append(choice)
        result['plans'].append(dict(departure_seconds=start, choices=admitted))
    return result


def ordered_geometry(hops, board, alight):
    """Join directed native hops without merging away repeated traversals."""
    from shapely.geometry import LineString

    _require(type(board) is int and type(alight) is int and 0 <= board < alight <= len(hops),
             'Geometry requires a forward interval of complete native hop positions.')
    coordinates = []
    for hop in hops[board:alight]:
        _require(hop.geom_type == 'LineString' and not hop.is_empty, 'Every selected native hop must be a LineString.')
        points = list(hop.coords)
        _require(len(points) >= 2 and all(len(point) == 2 and all(isfinite(value) for value in point) for point in points),
                 'Native hop coordinates must be finite two-dimensional points.')
        _require(not coordinates or coordinates[-1] == points[0], 'Native hop direction or continuity changed.')
        coordinates.extend(points if not coordinates else points[1:])
    geometry = LineString(coordinates)
    _require(not geometry.is_empty and geometry.length > 0, 'A passenger ride must retain its travelled geometry.')
    return geometry


def _pattern_geometries(planner, query, schedules):
    import shapely
    from shapely.geometry import shape

    layer = planner.transport_network.transit_layer
    records = query['native_hops_before']
    recorded = {item['pattern_index']: item for item in records}
    representatives = {ride['pattern_index']: ride for ride in schedules.values()}
    _require(len(records) == len(recorded) == len(layer.trip_patterns) == 2 and set(recorded) == set(representatives),
             'Every complete loop pattern requires its unique native hop snapshot.')
    details = {}
    for index, ride in representatives.items():
        pattern = layer.trip_patterns[index]
        route = layer.routes[pattern.routeIndex]
        record = recorded[index]
        _require(str(route.route_id) == ride['route_id'] == record['route_id'] and int(route.route_type) == 3,
                 'Live and captured BUS route identities disagree.')
        _require([int(stop) for stop in pattern.stops] == ride['stop_indices'] == record['stop_indices'],
                 'Live and captured repeated stop positions disagree.')
        hops = [shapely.from_wkt(str(hop.toText())) for hop in pattern.getHopGeometries(layer)]
        _require(len(hops) == len(record['hops']) == len(ride['stop_ids']) - 1, 'Incomplete native hop inventory.')
        for position, (hop, observed) in enumerate(zip(hops, record['hops'])):
            _require(hop.geom_type == 'LineString' and observed['type'] == 'LineString'
                     and list(hop.coords) == list(shape(observed).coords), 'Live native hop differs from its captured geometry.')
            _require(tuple(hop.coords[0]) == STOP_COORDINATES[ride['stop_ids'][position]]
                     and tuple(hop.coords[-1]) == STOP_COORDINATES[ride['stop_ids'][position + 1]],
                     'Native hop endpoints do not bind to their ordered physical visits.')
        ordered_geometry(hops, 0, len(hops))
        details[index] = route, hops
    return details


def _trips(planner, classes, modes, query, plans):
    import shapely
    from shapely.geometry import mapping

    _, schedules, stops = _schedules(query)
    access, transfer_seconds, _, measured = frozen._walks(query, stops)
    patterns = _pattern_geometries(planner, query, schedules)
    transfer = planner._transit_transfer_path(stops['INTERSTOP_B_IN'], stops['INTERSTOP_B_OUT'])
    _require(type(transfer) is classes['TransferLeg'] and transfer.travel_time.total_seconds() == transfer_seconds
             and transfer.distance == measured['distance_m']
             and tuple(map(tuple, mapping(transfer.geometry)['coordinates'])) == tuple(map(tuple, measured['geometry']['coordinates'])),
             'The live physical transfer differs from its independent walking observation.')
    midnight = planner.request.departure.replace(hour=0, minute=0, second=0, microsecond=0)
    cache, trips = {}, []

    def clock(seconds):
        return midnight + timedelta(seconds=seconds)

    def bus(ride, board, alight, ready):
        key = ride['pattern_index'], ride['trip_index'], board, alight
        if key not in cache:
            route, hops = patterns[key[0]]
            geometry = ordered_geometry(hops, board, alight)
            projected = shapely.transform(geometry, planner._crs_transformer_function, interleaved=False)
            cache[key] = dict(feed=ride['scoped_trip_id'].split(':', 1)[0], agency_id=str(route.agency_id),
                route_id=str(route.route_id), start_stop_id=ride['stop_ids'][board], end_stop_id=ride['stop_ids'][alight],
                geometry=geometry, distance=projected.length)
        departure, arrival = ride['departures'][board], ride['arrivals'][alight]
        return classes['TransitLeg'](transport_mode=modes.BUS, **cache[key], departure_time=clock(departure),
            travel_time=timedelta(seconds=arrival - departure), wait_time=timedelta(seconds=departure - ready))

    for sample in plans:
        start = sample['departure_seconds']
        for choice in sample['choices']:
            first, onward = choice['first'], choice['second']
            board, alight, first_arrival = choice['board'], choice['alight'], first['arrivals'][2]
            final_start = onward['arrivals'][alight] + frozen.PAD_SECONDS
            legs = (
                frozen._walk(planner._transit_access_paths[modes.WALK][first['stop_indices'][1]], clock(start), clock(start + access)),
                bus(first, 1, 2, start + access),
                frozen._walk(transfer, clock(first_arrival), clock(first_arrival + transfer_seconds)),
                bus(onward, board, alight, first_arrival + transfer_seconds),
                frozen._walk(planner._transit_egress_paths[modes.WALK][onward['stop_indices'][alight]], clock(final_start), clock(choice['arrival_with_pad'])),
            )
            trip = classes['Trip']([])
            for leg in reversed(legs):
                trip = leg + trip
            trips.append(trip)
    return trips, midnight


def _empty(start):
    record = frozen._empty(start)
    del record['native_path_index']
    record['native_path_indices'] = []
    return record


def _score(candidate):
    return (candidate['arrival_with_pad'], candidate['ride_count'], tuple(candidate['boarding_seconds']),
            tuple(candidate['scoped_trip_ids']), tuple(candidate['board_stop_positions']), tuple(candidate['alight_stop_positions']))


def _rank(plans, rows, midnight):
    candidates, decisions, offset = [], [], 0
    for sample in plans:
        current = []
        start = sample['departure_seconds']
        for choice in sample['choices']:
            group, option = rows[offset:offset + 5], len(candidates)
            _require(len(group) == 5 and [row['mode'] for row in group] == ['WALK', 'BUS', 'WALK', 'BUS', 'WALK']
                     and all(row['option'] == option and row['segment'] == number for number, row in enumerate(group)),
                     'A logical loop candidate must own five ordered serialized legs.')
            finish = datetime.fromisoformat(group[-1]['departure_time']) + timedelta(seconds=group[-1]['travel_time_seconds'])
            _require((finish - midnight).total_seconds() == choice['arrival_with_pad'], 'Serialized loop arrival differs from its timetable choice.')
            first, onward, board, alight = (choice[key] for key in ('first', 'second', 'board', 'alight'))
            candidate = dict(_description(start, first, onward, board, alight), option=option, row_start=offset,
                leg_count=5, ride_count=2, journey_kind='transfer', arrival_with_pad=choice['arrival_with_pad'],
                origin=choice['origin'], native_path_indices=list(choice['native_path_indices']),
                start_stop_id=first['stop_ids'][1], end_stop_id=choice['end_stop_id'], egress_seconds=choice['egress_seconds'])
            candidates.append(candidate)
            current.append(candidate)
            offset += 5
        decisions.append(deepcopy(min(current, key=_score)) if current else _empty(start))
    _require(offset == len(rows), 'Serialized rows remain outside the loop candidate inventory.')
    return candidates, decisions


def _semantic(result):
    value = deepcopy(result)
    records = [choice for sample in value['plans'] for choice in sample['choices']]
    records.extend(value['excluded_candidates'])
    records.extend(value['native_identity_groups'])
    for record in records:
        record['native_path_count'] = len(record.pop('native_path_indices'))
    for record in value['native_permission_findings']:
        record.pop('native_path_index')
    for key in ('native_permission_findings', 'native_identity_groups'):
        value[key].sort(key=lambda record: json.dumps(record, sort_keys=True))
    return value


def materialize(planner, classes, modes, query):
    result = plan(query)
    reordered = deepcopy(query)
    reordered['native_catalog_before']['schedules'].reverse()
    reordered['stop_permissions_before'].reverse()
    for sample in reordered['native_control']['samples']:
        sample['chains'].reverse()
    _require(_semantic(result) == _semantic(plan(reordered)), 'Logical loop journeys depend on native observation order.')
    trips, midnight = _trips(planner, classes, modes, query, result['plans'])
    rows, _ = frozen._snapshot(trips)
    candidates, decisions = _rank(result['plans'], rows, midnight)
    return dict(rows=rows, candidates=candidates, decisions=decisions, order_invariant=True,
                **{key: result[key] for key in ('excluded_candidates', 'native_permission_findings', 'native_identity_groups')})
