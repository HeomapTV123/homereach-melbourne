"""Independently reconstruct repeated stop visits, permissions and ordered loops.

All new schedules, positions, permissions and journey identities are literal
declarations here. Only the accepted calendar, street and lifecycle auditors
are reused. The new fixture, adapter, worker and runner never supply an
expected result. Every raw native duplicate keeps its own provenance index.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta
import hashlib
import json
import math

import routing_stop_permissions_oracle as permission_audit
import routing_transfer_positions_oracle as fixed


previous, baseline, chronology = fixed.previous, fixed.baseline, fixed.chronology
_equal, _require, _expect, _fields = fixed._equal, fixed._require, fixed._expect, fixed._fields
ROOT, FAMILIES, CIVIL = previous.ROOT, fixed.FAMILIES, fixed.CIVIL
SELECTION_POLICY = list(fixed.SELECTION_POLICY)
ONWARD_STOPS = ['INTERSTOP_' + stop for stop in ('B_IN', 'B_OUT', 'D', 'B_OUT', 'D', 'C')]
ONWARD_ARRIVALS = (3300, 4920, 5228, 5328, 5448, 5538)
ONWARD_DEPARTURES = (3300, 4987, 5258, 5388, 5478, 5538)
INTERVALS = ((1, 2), (1, 4), (1, 5), (3, 4), (3, 5))
PERMISSIONS = {
    'open': ('000000', '000000'),
    'late_pickup': ('010000', '000000'),
    'late_dropoff': ('000000', '001000'),
    'stay_aboard': ('000100', '001001'),
    'no_pickup': ('010100', '000000'),
}
VARIANTS = tuple(PERMISSIONS)
CASE_IDS = tuple(f'{family}_{variant}' for family in FAMILIES for variant in VARIANTS)
TOTALS = ('native_samples', 'native_options', 'native_unique_options', 'native_duplicate_options',
    'native_permitted_options', 'native_forbidden_options', 'unfiltered_candidate_options', 'excluded_options',
    'candidate_options', 'candidate_legs', 'added_options', 'final_options', 'no_path_samples',
    'selected_timetable_options', 'selected_late_boardings', 'selected_late_alightings', 'selected_loop_journeys')
DERIVED_FIELDS = (*TOTALS, 'loop_visits_verified', 'native_stop_permissions_respected',
                  'native_duplicate_paths_observed', 'cases_passed', 'case_diagnostics')
QUERY_FIELDS = (*fixed.QUERY_FIELDS, 'family', 'permission_variant', 'stop_permissions_before',
    'stop_permissions_after', 'excluded_candidates', 'native_permission_findings', 'native_identity_groups')
SIDECAR_NAME = 'loop-visits-projections.json'
SIDECAR_SHA256 = 'dce3e33afedcf78ffe3f9462b8b0579963f1ea74ad33f16e8724d19467b5b95f'
FROZEN_INVENTORY = 'a2f03b7e9268d2db7e62df6b6812483eb4cda95356be88d46698597dd99bf9d0'
NEW_SOURCES = tuple('scripts/' + name for name in (
    'routing_loop_visits_fixture.py', 'routing_loop_visits_adapter.py', 'routing_loop_visits_oracle.py',
    '_routing_loop_visits_worker.py', 'run_routing_loop_visits_test.py'))
# The immutable five-stop graph and point controls were already observed on
# both platforms. These are point-to-point control observations, distinct from
# the endpoint router's ceil-rounded stop costs (12/364/304 seconds).
CONTROL_VALUES = {'access': (11.23, 11.0), 'egress_D': (363.453, 363.0),
    'egress_C': (303.606, 303.0), 'transfer': (667.059, 667.0), 'direct': (2352.614, 2352.0)}
BUS_DISTANCE = {(1, 2): fixed.BUS_DISTANCE_M['BD'], (1, 4): 3 * fixed.BUS_DISTANCE_M['BD'],
    (1, 5): 2 * fixed.BUS_DISTANCE_M['BD'] + fixed.BUS_DISTANCE_M['BC'],
    (3, 4): fixed.BUS_DISTANCE_M['BD'], (3, 5): fixed.BUS_DISTANCE_M['BC']}
# The complete native probe confirmed the source-reviewed bounded inventory:
# both B_OUT visits append the incoming state, while the later visit overwrites
# its boarding position. D2 retains the first visit; downstream D4/C5 each
# retain two raw chains from board3. The earliest feasible feeder dominates.
NATIVE_VISIT_MULTIPLICITIES = ((1, 2, 1), (3, 4, 2), (3, 5, 2))
FINGERPRINTS = {'mixed_open': {'source_sha256': '6a18f2cb972dd9292bdb062f91a71077f8064929ce6a810048655a5ca50fdc7d',
                'source_table_sha256': 'f53783eb6936455872df1ea1b275c899d8271a969f1ca72f2bf5c11052326462',
                'projected_sha256': '9459fe743899040f1a964c89dfedb313ea68daca69861cd2cf78be711a5c0d6c',
                'projected_table_sha256': '3d4146656c3666cbe900cfc813d7037d38d53c0d95a75c57466b7e6709de2a5e'},
 'mixed_late_pickup': {'source_sha256': '897562cd8d107128bedaf53e997bdbb61181543d29bbefb2a21cd29eaad71ed2',
                       'source_table_sha256': '53beeec50e0719a1bc21f24f3a9f53daa9c3dcc7e386137b7485f96bae7e3085',
                       'projected_sha256': '6fabdb40ea28531c957c5ec89143d731b255445e05489981745744e60ec0b050',
                       'projected_table_sha256': 'e669229e58f6296a529adaa81240dc5c3b825fac56e2d2764f82de3ea19504fb'},
 'mixed_late_dropoff': {'source_sha256': '3a86fada05ef1e4f8bb1717f5012cd38c5c3f013dee29362a6c1b976449b9ce3',
                        'source_table_sha256': 'bff0efd5f41b6dba17b1c692ba3978e8da3a2a16298b37205826b30ac7292d8a',
                        'projected_sha256': 'cb5a81bb0c32b8fe496c4963412298cf8357714d4b63b963a81f00473c853717',
                        'projected_table_sha256': '52fc272183c7df560b45ef25640b0e4d3c202584601c2d0ef7ac481d7471905f'},
 'mixed_stay_aboard': {'source_sha256': 'd39e3157896caf3e89b7c36165233c546ccb6148ecf309b0aea2ed61719eecf1',
                       'source_table_sha256': '24215bab01f8c403b33f51fb07da8b6254bfee54a6930389cf8bd72e9696ee5e',
                       'projected_sha256': '7a64b039089f0bc8beccf380a4b9ead3e3dfe27192723c5635e9b15092046257',
                       'projected_table_sha256': '9544dd0c0416a57850d026b67a81d1148a6396ba4dc737a17dfa13b8f741ef7d'},
 'mixed_no_pickup': {'source_sha256': '20b13c45ad6ed917b7c031533324a7cc76832dc82ee63243dd763851896682a0',
                     'source_table_sha256': '9accefee0b44f4927c84f6f66708209eccf59fb7fd9d238a934e334c319aa21b',
                     'projected_sha256': '9d578dddcb48fb60e9f962af02f5bbc88ecd3fe9d5db5e479d7d32ee1d544766',
                     'projected_table_sha256': '4477a4fa6c332b9b0e26fefda4f0fb92d2183fdf0ceb35643cf0ba24c263871b'},
 'same_day_open': {'source_sha256': '5a5566c10f7b381e7acbe27188333975a3a09c216958291223a1785c70c41e17',
                   'source_table_sha256': '27d269cf03d7951dda0c1819ecffd09cc5acee7dee6493b0cba4e24c2f68aae7',
                   'projected_sha256': '6314609924f760eebe06a93c49845cbc55e883c22d6ab0e13ebabd2fd414b114',
                   'projected_table_sha256': '2ab75aec40cf889fef07179040484ab46796285efb9211b986def96f0db28d54'},
 'same_day_late_pickup': {'source_sha256': '58105b25b198fc4fa07b924d8a3109729572fab663678a80e162812284a3443c',
                          'source_table_sha256': 'ddb9a82d243329a488e466743df36f2de7ca0b2d4e49668f09a1f2a2ce75eb6e',
                          'projected_sha256': '555eb42df61b49f2fa371d8825054f504aa772697f5009fec72a9c1e75b13987',
                          'projected_table_sha256': '75503b4fcb9cb64a827d3cf22fea5dc567cff70911953a338ecb9ae621ce591e'},
 'same_day_late_dropoff': {'source_sha256': '1d571d63b9ad6a6e565d91c1ffcd8b48e5130ca3c228925001e9d3d52c6839e6',
                           'source_table_sha256': '411ca6cf619a22bd0374291cce2f03030bcf2b1c8748d75ee3f06668d8d70ca1',
                           'projected_sha256': '9710a216f89d1d5294c39f9b00d2942e88fcc08150f4dec398a7d5c7af118ccc',
                           'projected_table_sha256': '7d7439266f52dc6d2023766bf80bbebb8a9758bda7746962f1ee7a8af00db8fa'},
 'same_day_stay_aboard': {'source_sha256': 'ad4de79e116cd9bef275d690b4e57343fc49741770d4a6fa82b1b61186282d24',
                          'source_table_sha256': '71ccde44aebe7b7b7bd680eb4522f604410b474ee24179cd3d0cb1abf55de8f7',
                          'projected_sha256': '10d79ea9e44569f591afe4ea277c2db3e66d0b458ac99acd5075c88a196f0e23',
                          'projected_table_sha256': '4d6a7f5788d8ebb6c6cc39aac9d861edaaa5dfc7a17486555b8d3ffc0c159b89'},
 'same_day_no_pickup': {'source_sha256': '3698cdfa1c3e45bbcee7d2ed164a716fc31fe641452a335fba2d8b840adbd23e',
                        'source_table_sha256': '51897a86b44eb9e519a6faffb5ff8d0ebb8d3957f63c533e91631b6f405548eb',
                        'projected_sha256': '322d978475e1787118648b5f5ab845f5df5d29148a6d159349af81b69b3e4c48',
                        'projected_table_sha256': 'c92a44809b5326df9e95ecf4a81fee9e133974ca87dfc6d073815ef0ed57a96f'}}


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def _prefix(key):
    return 'loop-visits-projected-' + key + '.gtfs:'


def expected_instances(family):
    """Retain all original dates, replacing only the declared onward visits."""
    result = fixed.expected_instances(family)
    for instance in result:
        if instance['original_route_id'] != fixed.ONWARD_ROUTE:
            continue
        midnight = datetime.fromisoformat(instance['original_service_date'])
        instance['original_stop_ids'] = ONWARD_STOPS.copy()
        for field, values in (('arrivals', ONWARD_ARRIVALS), ('departures', ONWARD_DEPARTURES)):
            clocks = [midnight + timedelta(seconds=value) for value in values]
            instance['original_' + field] = list(values)
            instance['civil_' + field] = [clock.isoformat() for clock in clocks]
            instance['projected_' + field] = ([int((clock - fixed.ANCHOR).total_seconds()) for clock in clocks]
                                               if instance['active'] else None)
    return result


def _projection(key, family, ledger):
    identity = dict(schema_version=1, projection_id='homereach_loop_visits_projection_v1',
        fixture_kind='loop_visits', case_id=key, anchor_date='2026-10-13', timezone='Australia/Melbourne',
        source_dates=list(previous.SOURCE_DATES), max_source_seconds=93060 if family == 'mixed' else 6660,
        original_source_unchanged=True, production_ready=False, calendar_decisions=previous._calendar(family),
        instances=expected_instances(family))
    coverage = dict(max_source_seconds_cap=93060, lookback_days=1, query_window_seconds=360,
        max_trip_duration_minutes=40, scope='fixed_non_dst_fixture_dates', all_required_dates_covered=True,
        queries=[dict(id=key, civil_departure=CIVIL, latest_arrival='2026-10-14T01:46:00',
            earliest_service_date='2026-10-13', latest_service_date='2026-10-14',
            required_service_dates=['2026-10-13', '2026-10-14'], covered=True)])
    pins = FINGERPRINTS[key]
    _fields(ledger, (*identity, 'coverage', *pins), 'Complete loop-visit date ledger')
    _expect(ledger, **identity, coverage=coverage)
    for field, expected in pins.items():
        observed = ledger[field]
        if field.endswith('table_sha256'):
            _require(baseline.strict._hashes(observed, baseline.strict.MEMBERS), 'Incomplete loop CSV table inventory.')
            observed = _digest(observed)
        _equal(observed, expected, 'Independently reviewed loop input ' + field)
    return [instance for instance in identity['instances'] if instance['active']]


def _catalog(query, active):
    """Audit the new namespace, then reuse the full length-aware catalog check."""
    actual = query['native_catalog_before']
    _equal(query['native_catalog_after'], actual, 'Unchanged complete loop catalog')
    copied = deepcopy(actual)
    key = query['projection_key']
    for collection, scoped, local in (('stops', 'scoped_stop_id', 'stop_id'),
                                      ('schedules', 'scoped_trip_id', 'trip_id')):
        for record in copied[collection]:
            _equal(record[scoped], _prefix(key) + record[local], 'Scoped loop-feed identity')
            record[scoped] = fixed._prefix(key) + record[local]
    fixed._catalog(dict(projection_key=key, native_catalog_before=copied, native_catalog_after=copied,
                        active_service_bits=query['active_service_bits']), active)
    return {(ride['pattern_index'], ride['trip_index']): ride for ride in actual['schedules']}


def _permissions(query, schedules):
    actual = query['stop_permissions_before']
    _equal(query['stop_permissions_after'], actual, 'Complete native permissions after routing')
    _require(type(actual) is list and len(actual) == 2, 'Two complete permission-pattern records are required.')
    for record in actual:
        _fields(record, permission_audit.PERMISSION_FIELDS, 'Native loop permission pattern')
        _require(type(record['pattern_index']) is int, 'Permission pattern index must be an integer.')
    expected = []
    patterns = {ride['pattern_index']: ride for ride in schedules.values()}
    for index, ride in sorted(patterns.items()):
        vectors = ('0000', '0000') if ride['route_id'] == fixed.FEEDER_ROUTE else PERMISSIONS[query['permission_variant']]
        expected.append(dict(pattern_index=index, route_id=ride['route_id'], stop_indices=ride['stop_indices'],
            stop_ids=ride['stop_ids'], pickups=[{'0': 'SCHEDULED', '1': 'NONE'}[v] for v in vectors[0]],
            dropoffs=[{'0': 'SCHEDULED', '1': 'NONE'}[v] for v in vectors[1]]))
    _equal(sorted(actual, key=lambda row: row['pattern_index']), expected,
           'Every used and unused native position has its literal supported permission')
    return {record['pattern_index']: record for record in expected}


def _identity(choice, prefix):
    first, onward, board, alight = choice
    return (prefix + first['projected_trip_id'], prefix + onward['projected_trip_id']), (1, board), (2, alight)


def _order(choice):
    first, onward, board, alight = choice
    return ((first['projected_departures'][1], onward['projected_departures'][board]),
        (first['projected_trip_id'], onward['projected_trip_id']), (1, board), (2, alight))


def _score(choice, egress):
    _, onward, _, alight = choice
    finish = onward['projected_arrivals'][alight] + 60 + egress[ONWARD_STOPS[alight]]
    return finish, 2, *_order(choice)


def feasible_journeys(start, active, egress):
    """Independently enumerate the five forward visit pairs on both feeders."""
    feeders = [ride for ride in active if ride['original_route_id'] == fixed.FEEDER_ROUTE]
    onward, = [ride for ride in active if ride['original_route_id'] == fixed.ONWARD_ROUTE]
    choices = []
    for first in feeders:
        if first['projected_departures'][1] <= start + 12 + 60:
            continue
        ready = first['projected_arrivals'][2] + 667
        for board, alight in INTERVALS:
            choice = first, onward, board, alight
            if (onward['projected_departures'][board] > ready + 60
                    and 12 + 667 + egress[ONWARD_STOPS[alight]] <= 1200
                    and _score(choice, egress)[0] - start <= 2400):
                choices.append(choice)
    return sorted(choices, key=_order)


def _native_chain(chain, start, schedules, egress):
    _require(type(chain) is list and len(chain) == 5, 'Every raw native journey requires five complete states.')
    first = schedules[chain[1]['pattern'], chain[1]['trip']]
    onward = schedules[chain[3]['pattern'], chain[3]['trip']]
    _equal(first['stop_ids'], fixed.FEEDER_STOPS, 'Native feeder full positions')
    _equal(onward['stop_ids'], ONWARD_STOPS, 'Native onward repeated positions')
    board, alight = chain[3]['board_stop_position'], chain[3]['alight_stop_position']
    _require(type(board) is int and type(alight) is int and (board, alight) in INTERVALS,
             'A native ride must name one of the five forward visit intervals.')
    foot = dict(pattern=-1, trip=-1, board_time=-1, board_stop_position=-1,
                alight_stop_position=-1, access_mode='WALK', egress_mode=None)

    def bus(ride, begin, end, round_number):
        return dict(time=ride['arrivals'][end], board_time=ride['departures'][begin],
            pattern=ride['pattern_index'], trip=ride['trip_index'], round=round_number,
            stop=ride['stop_indices'][end], board_stop_position=begin, alight_stop_position=end,
            access_mode='WALK', egress_mode=None)

    end = onward['stop_ids'][alight]
    expected = [dict(foot, time=start + 12, round=0, stop=0), bus(first, 1, 2, 1),
        dict(foot, time=first['arrivals'][2] + 666, round=1, stop=2), bus(onward, board, alight, 2),
        dict(foot, time=onward['arrivals'][alight] + egress[end], stop=-1, round=0, board_time=0,
             board_stop_position=0, alight_stop_position=0, egress_mode='WALK')]
    _equal(chain, expected, 'All native states, visit clocks and unpadded terminal')
    _require(first['departures'][1] > start + 72
             and onward['departures'][board] > first['arrivals'][2] + 666 + 60,
             'A raw native boarding violates the strict minute boundary.')
    _require(12 + 666 + egress[end] <= 1200 and 0 < expected[-1]['time'] - start <= 2400,
             'A raw native journey exceeds its fixed limits.')
    return (first['scoped_trip_id'], onward['scoped_trip_id']), (1, board), (2, alight)


def _action_record(start, rides, identity, indices, violations, *, raw=False):
    primary = indices[0] if indices else None
    record = permission_audit._action_record(start, rides, identity[1], identity[2], primary, violations)
    if not raw:
        record.pop('native_path_index')
        record['native_path_indices'] = indices.copy()
    return record


def _native(sample, schedules, permissions, egress, choices, prefix):
    start, chains = sample['departure_seconds'], sample['chains']
    _require(type(chains) is list and len(chains) <= 10, 'Raw native paths exceed the bounded untruncated inventory.')
    references, findings = {}, []
    for index, chain in enumerate(chains):
        identity = _native_chain(chain, start, schedules, egress)
        references.setdefault(identity, []).append(index)
        rides = [schedules[state['pattern'], state['trip']] for state in (chain[1], chain[3])]
        violations = permission_audit._violations(rides, identity[1], identity[2], permissions)
        if violations:
            findings.append(_action_record(start, rides, identity, [index], violations, raw=True))
    _require(bool(NATIVE_VISIT_MULTIPLICITIES), 'Native loop visit multiplicities have not yet been independently reviewed.')
    expected = {}
    if choices:
        first = choices[0][:2]
        for board, alight, count in NATIVE_VISIT_MULTIPLICITIES:
            expected[_identity((*first, board, alight), prefix)] = count
    _equal({identity: len(indices) for identity, indices in references.items()}, expected,
           'Complete source-reviewed native visit identities and duplicate multiplicities')
    groups = [dict(departure_seconds=start, scoped_trip_ids=list(identity[0]),
                   board_stop_positions=list(identity[1]), alight_stop_positions=list(identity[2]),
                   native_path_indices=indices.copy()) for identity, indices in references.items()]
    return references, findings, groups


def _candidate(option, start, choice, egress, native, prefix):
    first, onward, board, alight = choice
    identity = _identity(choice, prefix)
    indices = native.get(identity, [])
    end = ONWARD_STOPS[alight]
    return dict(option=option, row_start=5 * option, leg_count=5, ride_count=2, journey_kind='transfer',
        departure_seconds=start, scoped_trip_ids=list(identity[0]),
        boarding_seconds=[first['projected_departures'][1], onward['projected_departures'][board]],
        board_stop_positions=list(identity[1]), alight_stop_positions=list(identity[2]),
        alighting_seconds=[first['projected_arrivals'][2], onward['projected_arrivals'][alight]],
        arrival_with_pad=_score(choice, egress)[0], origin='native' if indices else 'timetable',
        native_path_indices=indices.copy(), start_stop_id='INTERSTOP_A', end_stop_id=end, egress_seconds=egress[end])


def _empty(start):
    result = fixed._empty(start)
    result.pop('native_path_index')
    return dict(result, native_path_indices=[])


def _legs(rows, option, start, choice, walks, controls):
    first, onward, board, alight = choice
    first_board, first_end = first['projected_departures'][1], first['projected_arrivals'][2]
    last_board, last_end = onward['projected_departures'][board], onward['projected_arrivals'][alight]
    end = ONWARD_STOPS[alight]
    access, = walks['paths']['access']
    egress = next(path for path in walks['paths']['egress'] if path['stop_id'] == end)
    clocks = ((start, 12, 0), (first_board, first_end - first_board, first_board - start - 12),
        (first_end, 667, 0), (last_board, last_end - last_board, last_board - first_end - 667),
        (last_end + 60, egress['travel_time_seconds'], 0))
    _require(len(rows) == 5, 'Every permitted loop candidate requires five complete serialized legs.')
    for segment, (row, (clock, duration, wait)) in enumerate(zip(rows, clocks, strict=True)):
        _fields(row, chronology.ROW_FIELDS, 'Complete loop journey leg')
        expected = dict(from_id='synthetic_origin', to_id='synthetic_destination', option=option, segment=segment,
            departure_time=fixed._stamp(clock), travel_time_seconds=float(duration), wait_time_seconds=float(wait),
            geometry_nonempty=True)
        if segment in (1, 3):
            ride, begin, finish = (first, 1, 2) if segment == 1 else (onward, board, alight)
            vertices = [list(fixed.STOPS[stop]) for stop in ride['original_stop_ids'][begin:finish + 1]]
            metres = fixed.BUS_DISTANCE_M['AB'] if segment == 1 else BUS_DISTANCE[board, alight]
            _require(type(row['distance_m']) is float and math.isfinite(row['distance_m'])
                     and abs(row['distance_m'] - metres) < 1e-6, 'BUS length must retain every ordered hop traversal.')
            expected.update(mode='BUS', agency_id='INTERSTOP', route_id=ride['original_route_id'],
                start_stop_id=ride['original_stop_ids'][begin], end_stop_id=ride['original_stop_ids'][finish],
                distance_m=row['distance_m'], geometry=dict(type='LineString', coordinates=vertices))
        else:
            path = {0: access, 2: controls['transfer'], 4: egress}[segment]
            expected.update(mode='WALK', agency_id=None, route_id=None, start_stop_id=None, end_stop_id=None,
                            distance_m=path['distance_m'], geometry=path['geometry'])
        _equal(row, expected, 'Ordered repeated-visit leg, full clocks, permission position and geometry')
    _require(clocks[1][2] > 60 and clocks[3][2] > 60, 'Physical boardings require more than sixty seconds.')
    _equal(sum(row['travel_time_seconds'] + row['wait_time_seconds'] for row in rows) + 60,
        last_end + 60 + egress['travel_time_seconds'] - start, 'All waits, loop dwell, walking and one final pad')


def _query(query, active):
    _fields(query, QUERY_FIELDS, 'Complete repeated-stop query')
    family, variant = query['family'], query['permission_variant']
    _require(family in FAMILIES and variant in VARIANTS, 'Unknown loop-visit family or variant.')
    key = family + '_' + variant
    _expect(query, id=key, projection_key=key, departure=CIVIL, origin_lon=.0061, destination_lon=.027270,
        departure_time_window_seconds=360, max_time_seconds=2400, max_time_walking_seconds=1200,
        max_public_transport_rides=2, transport_modes=['BUS'], network_timezone='Australia/Melbourne',
        geometry_crs='EPSG:4326', order_invariant=True)
    schedules = _catalog(query, active)
    permissions = _permissions(query, schedules)
    by_id = {ride['trip_id']: ride for ride in schedules.values()}
    fixed._hops(query, schedules)
    references = fixed._references(.027270)
    walks = previous._walks(query, 'tied', references)
    controls = previous._controls(query, references)
    for role, (distance, seconds) in CONTROL_VALUES.items():
        _expect(controls[role], distance_m=distance, travel_time_seconds=seconds)
    previous._index(query)
    fixed._transfers(query)
    previous._clock(query, walks)
    for phase in ('before', 'after'):
        _fields(query['native_control']['costs_' + phase], ('access', 'egress'), 'Native walking roles')
    samples = query['native_control']['samples']
    _require(type(samples) is list and type(query['rows']) is list, 'Ordered samples and complete leg rows are required.')
    _equal([sample['departure_seconds'] for sample in samples], [90000 + offset for offset in previous.OFFSETS],
           'All sixty departure samples, including explicit empty outcomes')
    egress = {cost['stop_id']: cost['seconds'] for cost in walks['costs']['egress']}
    totals = dict.fromkeys(TOTALS, 0)
    candidates, decisions, exclusions, findings, groups = [], [], [], [], []
    prefix = _prefix(key)
    for sample in samples:
        _fields(sample, ('departure_seconds', 'derived_civil_departure', 'chains'), 'Unmodified native loop sample')
        start = sample['departure_seconds']
        _equal(sample['derived_civil_departure'], fixed._stamp(start), 'Native sample civil instant')
        choices = feasible_journeys(start, active, egress)
        native, forbidden, grouped = _native(sample, schedules, permissions, egress, choices, prefix)
        findings.extend(forbidden)
        groups.extend(grouped)
        totals['native_options'] += len(sample['chains'])
        totals['native_unique_options'] += len(native)
        totals['unfiltered_candidate_options'] += len(choices)
        current, permitted = [], []
        for choice in choices:
            identity = _identity(choice, prefix)
            rides = [by_id[ride['projected_trip_id']] for ride in choice[:2]]
            violations = permission_audit._violations(rides, identity[1], identity[2], permissions)
            if violations:
                record = _action_record(start, rides, identity, native.get(identity, []), violations)
                exclusions.append(dict(record, arrival_with_pad=_score(choice, egress)[0]))
                continue
            candidate = _candidate(len(candidates), start, choice, egress, native, prefix)
            offset = candidate['row_start']
            _legs(query['rows'][offset:offset + 5], candidate['option'], start, choice, walks, controls)
            candidates.append(candidate)
            current.append(candidate)
            permitted.append(choice)
        if not current:
            decisions.append(_empty(start))
            totals['no_path_samples'] += 1
            continue
        winner = min(range(len(current)), key=lambda index: _score(permitted[index], egress))
        chosen, choice = current[winner], permitted[winner]
        decisions.append(chosen)
        totals['selected_timetable_options'] += int(chosen['origin'] == 'timetable')
        totals['selected_late_boardings'] += int(choice[2] == 3)
        totals['selected_late_alightings'] += int(choice[3] == 4)
        totals['selected_loop_journeys'] += int(choice[2] == 1 and choice[3] in (4, 5))
    for field, expected in [('candidates', candidates), ('decisions', decisions),
                            ('excluded_candidates', exclusions), ('native_permission_findings', findings),
                            ('native_identity_groups', groups)]:
        _equal(query[field], expected, 'Complete loop ' + field)
    _equal(len(query['rows']), 5 * len(candidates), 'No unowned, excluded or trailing leg rows')
    totals.update(native_samples=len(samples), native_duplicate_options=totals['native_options'] - totals['native_unique_options'],
        native_forbidden_options=len(findings), native_permitted_options=totals['native_options'] - len(findings),
        excluded_options=len(exclusions), candidate_options=len(candidates), candidate_legs=5 * len(candidates),
        added_options=sum(candidate['origin'] == 'timetable' for candidate in candidates),
        final_options=len(samples) - totals['no_path_samples'])
    return dict(id=key, family=family, permission_variant=variant, **totals)


def _parent_bindings(report):
    expected = {'r5-v7.5.1-r5py-all.jar': baseline.ENGINE_SHA256,
        'streets.osm.pbf': permission_audit.STREET_SHA256, SIDECAR_NAME: SIDECAR_SHA256}
    for key, pins in FINGERPRINTS.items():
        for kind in ('source', 'projected'):
            expected[f'loop-visits-{kind}-{key}.gtfs.zip'] = pins[kind + '_sha256']
    _equal(report['fixture_sha256'], expected, 'All twenty-three independently reviewed staged input pins')
    sidecar = (json.dumps(report['projections'], indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False) + '\n').encode()
    _equal(hashlib.sha256(sidecar).hexdigest(), SIDECAR_SHA256, 'Entire source/date/permission sidecar')
    sources = report['execution_source_sha256']
    _require(type(sources) is dict and len(sources) == 108 and set(NEW_SOURCES).issubset(sources),
             'Expected 103 frozen and five new execution sources.')
    _equal(_digest({path: sha for path, sha in sources.items() if path not in NEW_SOURCES}),
           FROZEN_INVENTORY, 'The accepted 103-source inventory remains unchanged')
    for name, digest in sources.items():
        path = ROOT / name
        _require(path.is_file() and not path.is_symlink(), 'Missing or irregular execution source ' + name)
        _equal(hashlib.sha256(path.read_bytes().replace(b'\r\n', b'\n')).hexdigest(), digest,
               'Current loop execution source ' + name)


def _scope(report):
    _require(report['status'] in ('completed', 'passed') and 'error' not in report, 'Incomplete loop-visit execution.')
    _equal(report.get('problems', []), [], 'Loop-visit execution problems')
    _equal(set(report['projections']), set(CASE_IDS), 'All ten original service-date ledgers')
    _equal([query['id'] for query in report['queries']], list(CASE_IDS), 'All ten passenger queries in declared order')
    expected = dict(native_queries_attempted=10, networks_attempted=10, walking_queries_attempted=50,
        selection_policy=SELECTION_POLICY, scenario_copies_attempted=0, controls_read=0, fallback_queries_attempted=0,
        permission_policy='scheduled_pickup_and_dropoff_at_used_positions', native_transit_router_modified=False,
        fixed_artificial_access_egress_costs=False, explicit_egress_pad_seconds=60,
        interstop_transfer_model='unchanged_native_street_transfers',
        physical_transfer_model='interstop_B_IN_to_B_OUT_native_street_walk',
        request_source_sha256=baseline.reviewed.REQUEST_SOURCE_SHA256,
        transfer_source_sha256=baseline.TRANSFER_SOURCE_SHA256, serializer_source_sha256=chronology.UPSTREAM_SOURCE_SHA256,
        warnings=['The currently loaded GTFS data sets do not define any services on 2026-10-14.'])
    if report['status'] == 'passed' or 'stage' in report:
        expected.update(stage='synthetic_loop_visits', status='passed', schema_version=1, synthetic_fixture_only=True,
            real_project_datasets_read=0, melbourne_journeys_computed=0, routing_ready=False, production_correction=False,
            date_service_projection_used=True, fixed_fixture_walking_correction=True, protected_inputs_unchanged=True,
            temporary_workspace_created=True, temporary_workspace_removed=True,
            input_fingerprints_verified=True, source_fingerprints_verified=True)
        _parent_bindings(report)
    _expect(report, **expected)
    engine = report['engine']
    _expect(engine, r5py='1.1.7', sha256=baseline.ENGINE_SHA256, jvm_started=True, classpath_verified=True,
        temporary_directory_verified=True, python_routing_jobs=1, default_configuration_files=[],
        python_guard_scope='Python file mutations and socket operations; not a Java/native sandbox')
    _require(type(engine['java_version']) is str and engine['java_version'].startswith('21.')
             and type(engine['max_heap_bytes']) is int and 0 < engine['max_heap_bytes'] <= 1024 ** 3
             and type(engine['rasterio_imported']) is str and bool(engine['rasterio_imported']),
             'Invalid pinned engine, heap, Java or rasterio evidence.')
    baseline.reviewed._global_corrections(report, engine)
    _expect(report['walking_correction']['origin'], routers_created=80, origins_initialized=80,
            states_registered=90, reverse_states_rebuilt=20)
    _expect(report['walking_correction']['geometry'], segments_constructed=90)


def validate_loop_visits(report):
    """Rebuild all 22 derived fields without changing any raw observation."""
    if type(report) is not dict:
        return ['Expected a loop-visit report object.']
    diagnostics, problems = [], []
    try:
        _scope(report)
        for query in report['queries']:
            active = _projection(query['projection_key'], query['family'], report['projections'][query['projection_key']])
            diagnostics.append(_query(query, active))
        _expect(report['itinerary_adapter'], legs_snapshotted=sum(case['candidate_legs'] for case in diagnostics))
    except previous.ERRORS as error:
        problems.append('Loop-visit validation failed. ' + str(error))
    totals = {field: sum(case[field] for case in diagnostics) for field in TOTALS}
    report.update(totals, loop_visits_verified=not problems, cases_passed=len(diagnostics), case_diagnostics=diagnostics,
        native_stop_permissions_respected=not problems and totals['native_forbidden_options'] == 0,
        native_duplicate_paths_observed=bool(totals['native_duplicate_options']))
    return problems
