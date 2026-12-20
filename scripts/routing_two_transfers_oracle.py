"""Independently check three scheduled rides and two physical walking transfers.

The source calendars, clocks, roles and passenger outcomes are declared here.
No new fixture, adapter, worker or runner supplies an expected result. Native
floor-rounded walking states remain observations, including rejected paths.
"""
from __future__ import annotations

from datetime import datetime, timedelta
import hashlib
import json
import math
import xml.etree.ElementTree as ET

import routing_loop_visits_oracle as accepted


previous, fixed = accepted.previous, accepted.fixed
baseline, chronology = accepted.baseline, accepted.chronology
_equal, _require, _expect, _fields = accepted._equal, accepted._require, accepted._expect, accepted._fields
ROOT, ANCHOR, CIVIL = previous.ROOT, previous.ANCHOR, previous.CIVIL
FAMILIES = ('mixed', 'same_day')
VARIANTS = ('valid', 'first_boundary', 'second_boundary', 'remove_middle', 'remove_last')
SOURCE_DATES = ('2026-10-12', '2026-10-13', '2026-10-14', '2026-10-15')
CASE_IDS = tuple(f'{family}_{variant}' for family in FAMILIES for variant in VARIANTS)
QUERY_IDS = (*CASE_IDS, 'mixed_two_rides', 'same_day_two_rides')
ROLES = ('FIRST', 'MIDDLE', 'LAST')
STOPS = {'INTERSTOP_' + name: (longitude, .018) for name, longitude in
         (('A', .006), ('B_IN', .012), ('B_OUT', .018), ('D', .024), ('C', .030), ('E', .036))}
# Native GTFS loading orders identities lexically; physical corridor order is
# deliberately separate (D precedes C on the eastbound street).
NATIVE_STOPS = tuple(sorted(STOPS))
PAIRS = (('INTERSTOP_A', 'INTERSTOP_B_IN'), ('INTERSTOP_B_OUT', 'INTERSTOP_D'),
         ('INTERSTOP_C', 'INTERSTOP_E'))
CONTROL_ENDPOINTS = {
    'access': ((.0061, .018), STOPS['INTERSTOP_A']),
    'egress': (STOPS['INTERSTOP_E'], (.0359, .018)),
    'transfer_first': (STOPS['INTERSTOP_B_IN'], STOPS['INTERSTOP_B_OUT']),
    'transfer_second': (STOPS['INTERSTOP_D'], STOPS['INTERSTOP_C']),
    'direct': ((.0061, .018), (.0359, .018)),
}
SELECTION_POLICY = list(fixed.SELECTION_POLICY)
TOTALS = ('native_samples', 'native_options', 'native_states', 'rejected_native_options',
          'candidate_options', 'candidate_legs', 'added_options', 'final_options',
          'no_path_samples', 'selected_timetable_options')
DERIVED_FIELDS = (*TOTALS, 'two_transfers_verified', 'native_physical_transfers_respected',
                  'cases_passed', 'case_diagnostics')
QUERY_FIELDS = (*fixed.QUERY_FIELDS, 'family', 'variant', 'stop_permissions_before',
                'stop_permissions_after', 'rejected_native_paths')
NEW_SOURCES = tuple('scripts/' + name for name in (
    'routing_two_transfers_fixture.py', 'routing_two_transfers_scopes.py',
    'routing_two_transfers_adapter.py', 'routing_two_transfers_oracle.py',
    '_routing_two_transfers_worker.py', 'run_routing_two_transfers_test.py'))
FROZEN_INVENTORY = '8cb566d635b3f1a917e47ecc6310274bbe320fb22535bc47f92434104d53a788'
SIDECAR_NAME = 'two-transfers-projections.json'
# Filled only after independent inspection of every complete archive and ledger.
FINGERPRINTS = {'mixed_valid': {'source_sha256': '0eac8aa5051875cbca7988986a7ee0c9683a3fb6ed65b5aaa46beef13b4dfacc',
                 'source_table_sha256': 'a7ba070a41f34351c3c9c37d08e0f3533482fb0503b022272ea9cc828c766463',
                 'projected_sha256': '598d730bb7c50916640f3f827400a7582fb246cd86a01bf355b63307cee8861d',
                 'projected_table_sha256': '9530acface9d34309c8e250a351d3afcd2e7a6daff1cd44a5e886298d244ea32'},
 'mixed_first_boundary': {'source_sha256': '28422165f724c9187a8327421089cdba5a2e1c65626d9233e8d3f40d041ccc84',
                          'source_table_sha256': '84c053930e040df24c6d8ede0e31a642c483e960f7f7e6b4ce761b273ef60b46',
                          'projected_sha256': '2f3eba1c25504d44e4d744bb674bbfcd4a5b3ff04e9045ec0b04935bd8469a7e',
                          'projected_table_sha256': 'fced75252cfa61ed750e81bd28e87f7b60f8078abb17329d35c2725701575d8e'},
 'mixed_second_boundary': {'source_sha256': '73c6b9fd348c9f922d132c02475eb34d5da3c0778481e555437dff1984c1d0c4',
                           'source_table_sha256': '5d7795e0208603c6ac9d32892a5cfec28e9d19842abeeb058e95036b6498f3c1',
                           'projected_sha256': '75fdfec68b74df9264d67c08f3f37307cd1f6a1c25fc7e8d9a3dc702a34a7fb2',
                           'projected_table_sha256': '698a9ca6d70ed7312a0abe6df2f53ccb20702f4ddba1d77ff94ded9c24884165'},
 'mixed_remove_middle': {'source_sha256': '700fd4a82ade457cc304735e68713d5d97d5b74faa9b68caedf0c574790f3d77',
                         'source_table_sha256': 'd10c0dc0767d30cb2bd598b8811b70e6c71c9b19af59223e3b8442d8c373581d',
                         'projected_sha256': '72278676fc618b628d90e0f7b5a3ac6c22fbfac106ad55e4660a8846b9d72026',
                         'projected_table_sha256': '4bdbbf57e202c7c30eedd5adda691387a604a29a526641a41691708244f0a293'},
 'mixed_remove_last': {'source_sha256': '0c1b49fec310b8ccf0599d96ee382f31690a3e54f0de1f4abd2b52818b0f7694',
                       'source_table_sha256': '4b0a01d433cbd1bc26a87565c57eb70feacd19da995bfbde846367b3f19dab47',
                       'projected_sha256': '952c70974d79c3c18e652dca510cc4e80e64859be729ebaef2381bc89ef7f485',
                       'projected_table_sha256': '5ae063eada5f342f5873060d30642b434d49d8b26f5df8cc7c7f20d321190f77'},
 'same_day_valid': {'source_sha256': '998f586c8641a6dbd2dd3271cb4bbc0837aa1f6834203742a3a4e549ef3e7b39',
                    'source_table_sha256': '669f8c86b40030659b6ea8214b4c04129f9c86f5f2d56c93985755b730512325',
                    'projected_sha256': '83aa760ddac2c873a23718c60e76a95b84adc5c693006a6122e6e3b33ab8ed77',
                    'projected_table_sha256': 'b8b218744b04dafecca70d0a45c23ef6c4814b958c6e04d2b76e22806ff89ca5'},
 'same_day_first_boundary': {'source_sha256': 'cde8ec12fac0beec7c1f436db2429f2091aab3971a5234e50156d4f094400e94',
                             'source_table_sha256': '2acea11d181174f6bb06c6fda69cdb08f7b847e9fafe715f8662fbf3c3e3537e',
                             'projected_sha256': '9051903fe2d19b06629061cb6ff85e43e4eb52925c82d2f4f0654b4ef8744682',
                             'projected_table_sha256': 'd4329a7229eea18925582b38a2e4ceabf622840f027bc3de0bf1b48485b378ee'},
 'same_day_second_boundary': {'source_sha256': 'a871000945034041c196919989c0433cad4ecad5bcf107da486da64394a33cc5',
                              'source_table_sha256': '7677625568f0970cdc5ed52cfdcba1e5c965f9fbace623daf5996198cceec2d1',
                              'projected_sha256': 'ff883a6fc1222ebe14ea1496bc79439741dcd930c4f80d0832b1bbffe4e176b4',
                              'projected_table_sha256': '38a1acfe9df6fe4df3b908376adc7ae00127c788304e939d0862e3815920ea1c'},
 'same_day_remove_middle': {'source_sha256': '975640d9fbf7c6465a250886e323d9ed4118b454537239d6160da2772cac5daa',
                            'source_table_sha256': '31ea5ec1be0725a35ff7a8fdf2fd105192ca4a9cf5f967d213bc408772329486',
                            'projected_sha256': 'f8a4587c936824292f233816dc49ab0cf7b2145a8fd866b4e678400caccc0c18',
                            'projected_table_sha256': '2d7e8074e86fb0ab48071d0c11e5a3a4a7e452c9653c5ceb75471934676d9a74'},
 'same_day_remove_last': {'source_sha256': '5a4713f6e70f167f81de0361fb8d590aadaa52877ce8ff64f09cbc3d7c6825a5',
                          'source_table_sha256': '0bee6790a063098ceff5e496a917924e1640c6e446d0697a97cb812745101721',
                          'projected_sha256': 'b5044eea2efd85438ba1ae7eed0ae977e222ced204fceef13696a3bfdee69bfd',
                          'projected_table_sha256': '5a544dac0841342b15c6e1adcc5a60103e8336985080bd0e6d57f195e1dd18b4'}}
SIDECAR_SHA256 = '3e03d23a0441473bcca56d6572bdb4ebade079ecc32beecc03deb0cd1ebff013'
GRAPH_SHA256 = 'ef9b510768251a2ee6f3b9b293e495db6109c677c3cc712e4402e3dd799d722e'
# Independently projected EPSG:4326 -> EPSG:32631 line lengths (metres).
BUS_DISTANCE = (668.5666471481375, 668.5592962420229, 668.5519750222259)
CONTROL_VALUES = {'access': (11.23, 11.0), 'egress': (11.384, 11.0),
                  'transfer_first': (667.059, 667.0), 'transfer_second': (667.059, 667.0),
                  'direct': (3311.633, 3312.0)}


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def _case(key):
    _require(type(key) is str and key in QUERY_IDS, 'Unknown two-transfer query identity.')
    family = next(value for value in FAMILIES if key.startswith(value + '_'))
    variant = key[len(family) + 1:]
    source = family + '_' + ('valid' if variant == 'two_rides' else variant)
    return family, variant, source


def _clocks(variant):
    middle = 4927 if variant == 'first_boundary' else 4928
    last = 5955 if variant == 'second_boundary' else 5956
    return ((3900, 4200), (middle, middle + 300), (last, last + 300))


def _calendar(family, variant):
    result = []
    for day in SOURCE_DATES:
        for role in ROLES:
            name = 'TWOTRANSFER_' + role + '_SERVICE'
            nominal_day = '2026-10-13' if family == 'mixed' and role == 'FIRST' else '2026-10-14'
            weekday = day == nominal_day
            removed = variant == 'remove_' + role.lower() and day == '2026-10-14'
            active = weekday and not removed
            result.append(dict(original_service_id=name, original_service_date=day,
                calendar_in_range=True, calendar_weekday_active=weekday,
                calendar_exception_type=2 if removed else None, active=active,
                projected_service_id=previous._projected(name, day) if active else None))
    return result


def expected_instances(family, variant):
    """Reconstruct all twelve dated source instances, including inactive ones."""
    _require(family in FAMILIES and variant in VARIANTS, 'Unknown literal timetable case.')
    calendar = {(row['original_service_id'], row['original_service_date']): row
                for row in _calendar(family, variant)}
    result = []
    for day in SOURCE_DATES:
        for role, pair, times in zip(ROLES, PAIRS, _clocks(variant), strict=True):
            name, service = 'TWOTRANSFER_' + role, 'TWOTRANSFER_' + role + '_SERVICE'
            raw = [value + (86400 if family == 'mixed' and role == 'FIRST' else 0) for value in times]
            active = calendar[service, day]['active']
            civil = [datetime.fromisoformat(day) + timedelta(seconds=value) for value in raw]
            projected = [int((value - ANCHOR).total_seconds()) for value in civil] if active else None
            result.append(dict(original_trip_id=name, original_route_id='TWOTRANSFER_ROUTE_' + role,
                original_service_id=service, original_service_date=day, active=active,
                projected_trip_id=previous._projected(name, day) if active else None,
                projected_service_id=previous._projected(service, day) if active else None,
                original_stop_ids=list(pair), original_arrivals=raw.copy(), original_departures=raw.copy(),
                projected_arrivals=projected, projected_departures=None if projected is None else projected.copy(),
                civil_arrivals=[value.isoformat() for value in civil], civil_departures=[value.isoformat() for value in civil]))
    return result


def _projection(key, ledger):
    family, variant, source = _case(key)
    _equal(key, source, 'Source ledger identity')
    query_ids = [key] + ([family + '_two_rides'] if variant == 'valid' else [])
    coverage = dict(max_source_seconds_cap=90600, lookback_days=1, query_window_seconds=360,
        max_trip_duration_minutes=60, scope='fixed_dates_without_dst_transition', all_required_dates_covered=True,
        queries=[dict(id=query_id, civil_departure=CIVIL, latest_arrival='2026-10-14T02:06:00',
            earliest_service_date='2026-10-13', latest_service_date='2026-10-14',
            required_service_dates=['2026-10-13', '2026-10-14'], covered=True) for query_id in query_ids])
    instances = expected_instances(family, variant)
    identity = dict(schema_version=1, projection_id='homereach_two_transfers_projection_v1',
        fixture_kind='two_transfers', case_id=key, anchor_date='2026-10-13', timezone='Australia/Melbourne',
        source_dates=list(SOURCE_DATES), max_source_seconds=max(value for ride in instances for value in ride['original_arrivals']),
        original_source_unchanged=True, production_ready=False, calendar_decisions=_calendar(family, variant),
        instances=instances, coverage=coverage)
    _require(set(FINGERPRINTS) == set(CASE_IDS), 'Two-transfer input pins await independent archive review.')
    pins = FINGERPRINTS[key]
    _fields(ledger, (*identity, *pins), 'Complete original and projected two-transfer ledger')
    _expect(ledger, **identity)
    for field, expected in pins.items():
        actual = ledger[field]
        if field.endswith('table_sha256'):
            members = list(baseline.strict.MEMBERS)
            if field == 'source_table_sha256' and variant.startswith('remove_'):
                members.append('calendar_dates.txt')
            _require(baseline.strict._hashes(actual, members), 'Incomplete original/projected CSV inventory.')
            actual = _digest(actual)
        _equal(actual, expected, 'Independently reviewed two-transfer ' + field)
    return [ride for ride in instances if ride['active']]


def _prefix(key):
    return 'two-transfers-projected-' + key + '.gtfs:'


def _catalog(query, active):
    catalog, prefix = query['native_catalog_before'], _prefix(query['projection_key'])
    _fields(catalog, ('stops', 'services', 'schedules'), 'Complete three-role native catalog')
    _equal(query['native_catalog_after'], catalog, 'Unchanged complete three-role native catalog')
    _equal(sorted(catalog['stops'], key=lambda row: row['stop_index']),
        [dict(stop_index=index, stop_id=stop, scoped_stop_id=prefix + stop) for index, stop in enumerate(NATIVE_STOPS)],
        'All six declared native stops in lexical identity order')
    services = sorted(ride['projected_service_id'] for ride in active)
    _equal(sorted(catalog['services'], key=lambda row: row['service_code']),
        [dict(service_code=index, service_id=service) for index, service in enumerate(services)],
        'Complete native original-date service identities')
    _equal(query['active_service_bits'], list(range(len(services))), 'Exactly the projected active service bits')
    declared = {ride['projected_trip_id']: ride for ride in active}
    schedules, seen = {}, set()
    for row in catalog['schedules']:
        trip = row['trip_id']
        _require(trip in declared and trip not in seen, 'Unknown, repeated or cancelled native trip.')
        ride = declared[trip]
        pattern, index = row['pattern_index'], row['trip_index']
        _require(type(pattern) is int and 0 <= pattern < len(active) and type(index) is int and index == 0,
                 'One scheduled trip is required in each native role pattern.')
        _require((pattern, index) not in schedules, 'Repeated native schedule indices.')
        _equal(row, dict(pattern_index=pattern, trip_index=0, trip_id=trip, scoped_trip_id=prefix + trip,
            route_id=ride['original_route_id'], service_code=services.index(ride['projected_service_id']),
            stop_ids=ride['original_stop_ids'], stop_indices=[NATIVE_STOPS.index(stop) for stop in ride['original_stop_ids']],
            arrivals=ride['projected_arrivals'], departures=ride['projected_departures'], frequency_based=False),
            'Complete two-stop native schedule bound to its original dated instance')
        schedules[pattern, index], seen = row, seen | {trip}
    _equal(seen, set(declared), 'Every active source trip and no inactive trip')
    _equal({index[0] for index in schedules}, set(range(len(active))), 'Complete native pattern indices')
    hops, permissions = [], []
    for (index, _), ride in sorted(schedules.items()):
        identity = dict(pattern_index=index, route_id=ride['route_id'], stop_indices=ride['stop_indices'])
        hops.append(dict(identity, hops=[dict(type='LineString', coordinates=[list(STOPS[stop]) for stop in ride['stop_ids']])]))
        permissions.append(dict(identity, stop_ids=ride['stop_ids'], pickups=['SCHEDULED', 'SCHEDULED'],
                                dropoffs=['SCHEDULED', 'SCHEDULED']))
    for field, expected in (('native_hops', hops), ('stop_permissions', permissions)):
        for phase in ('before', 'after'):
            _equal(query[field + '_' + phase], expected, 'Complete unchanged ' + field + ' inventory')
    return schedules


def _references():
    """Prove each distinct directed WALK on the frozen original street XML."""
    raw = baseline.REFERENCE_XML.read_bytes().replace(b'\r\n', b'\n')
    _equal(hashlib.sha256(raw).hexdigest(), baseline.REFERENCE_XML_SHA256, 'Independent original street XML')
    root = ET.fromstring(raw)
    nodes = {int(node.attrib['id']): baseline.geometry._point((float(node.attrib['lon']), float(node.attrib['lat'])))
             for node in root.findall('node')}
    references = {}
    for role, (start, end) in CONTROL_ENDPOINTS.items():
        path = baseline.geometry._reference_path(root, nodes, start, end)
        distance = baseline.geometry._length(path)
        references[role] = dict(start=list(start), end=list(end), path=[list(point) for point in path],
            distance_m=distance, length_tolerance_m=max(2.0, .002 * distance))
    for stop, point in STOPS.items():
        access = baseline.geometry._length(baseline.geometry._reference_path(root, nodes, (.0061, .018), point))
        egress = baseline.geometry._length(baseline.geometry._reference_path(root, nodes, point, (.0359, .018)))
        _require((access < 300) == (stop == 'INTERSTOP_A'), 'Access search no longer isolates the first ride.')
        _require((egress < 420) == (stop == 'INTERSTOP_E'), 'Egress search no longer requires the last ride.')
    shortcut = baseline.geometry._length(baseline.geometry._reference_path(root, nodes, STOPS['INTERSTOP_B_IN'], STOPS['INTERSTOP_C']))
    _require(shortcut > 1800 and references['direct']['distance_m'] > 1800,
             'The walking budget must exclude skipping the middle ride and direct walking.')
    return references


def _walks(query, references):
    actual = query['walks_before']
    _fields(actual, ('costs', 'paths'), 'Cached endpoint walking evidence')
    _equal(query['walks_after'], actual, 'Unchanged cached endpoint paths')
    result = dict(costs={}, paths={})
    for role, stop in (('access', 'INTERSTOP_A'), ('egress', 'INTERSTOP_E')):
        identity = dict(mode='WALK', stop_index=NATIVE_STOPS.index(stop), stop_id=stop)
        result['costs'][role] = [dict(identity, seconds=12)]
        result['paths'][role] = [dict(identity, travel_time_seconds=12.0, distance_m=11.1 if role == 'access' else 11.254,
            geometry=dict(type='LineString', coordinates=references[role]['path']))]
    _equal(actual, result, 'Both real endpoint costs and complete directed walking geometries')
    return result


def _controls(query, references):
    records = query['walking_controls']
    _equal([record['id'] for record in records], list(CONTROL_ENDPOINTS), 'Five separate physical walking controls')
    _require(set(CONTROL_VALUES) == set(CONTROL_ENDPOINTS), 'Independent walking-cost review is incomplete.')
    result = {}
    for record in records:
        _fields(record, ('id', 'origin', 'destination', 'departure', 'departure_time_window_seconds',
            'max_time_seconds', 'max_time_walking_seconds', 'transport_modes', 'geometry_crs', 'rows'),
            'Complete independent walking control')
        role, reference = record['id'], references[record['id']]
        _expect(record, origin=reference['start'], destination=reference['end'], departure=CIVIL,
            departure_time_window_seconds=360, max_time_seconds=5400, max_time_walking_seconds=5400,
            transport_modes=['WALK'], geometry_crs='EPSG:4326')
        row, = record['rows']
        _fields(row, chronology.ROW_FIELDS, 'Complete physical walking row')
        _expect(row, from_id='synthetic_origin', to_id='synthetic_destination', option=0, segment=0,
            mode='WALK', departure_time='NaT', wait_time_seconds=0.0, geometry_nonempty=True,
            agency_id=None, route_id=None, start_stop_id=None, end_stop_id=None,
            geometry=dict(type='LineString', coordinates=reference['path']))
        baseline.reviewed._walk(row, reference, 'Independent ' + role)
        metres, seconds = CONTROL_VALUES[role]
        _expect(row, distance_m=metres, travel_time_seconds=seconds)
        result[role] = row
    return result


def _index(query):
    _require(baseline.reviewed._hash(GRAPH_SHA256), 'The six-stop graph awaits independent inventory review.')
    source = ROOT / 'scripts/routing_two_transfers_scopes.py'
    _equal(query['walking_index'], dict(name='homereach_six_stop_two_transfers_spatial_index', version=1,
        source_sha256=hashlib.sha256(source.read_bytes().replace(b'\r\n', b'\n')).hexdigest(),
        engine_sha256=baseline.ENGINE_SHA256, fixture_xml_sha256=baseline.REFERENCE_XML_SHA256,
        vertex_count=55, directed_edge_count=180, street_pairs=84, connector_pairs=6,
        linked_stop_vertices=dict(zip(NATIVE_STOPS, range(49, 55), strict=True)),
        graph_sha256_before=GRAPH_SHA256, graph_sha256_after=GRAPH_SHA256,
        coverage_before=dict(edge_points_checked=420, missing_edge_candidates=322),
        coverage_after=dict(edge_points_checked=420, missing_edge_candidates=0),
        applied=True, restored=True, network_unchanged=True), 'Complete six-stop graph and spatial-index lifecycle')


def _transfers(query, schedules):
    """Each generated transfer goes to a served adjacent stop within 1000 m."""
    before = query['street_transfers_before']
    _equal(query['street_transfers_after'], before, 'Unchanged full native transfer inventory')
    served = {index for ride in schedules.values() for index in ride['stop_indices']}
    expected = []
    corridor = list(STOPS)
    for index, name in enumerate(NATIVE_STOPS):
        position = corridor.index(name)
        adjacent = sorted(NATIVE_STOPS.index(corridor[other]) for other in (position - 1, position + 1)
                          if 0 <= other < 6 and NATIVE_STOPS.index(corridor[other]) in served)
        expected.append(dict(stop_index=index, stop_id=name, transfers=[
            dict(to_stop_index=other, to_stop_id=NATIVE_STOPS[other], distance_mm=666799) for other in adjacent]))
    normalized = [dict(row, transfers=sorted(row['transfers'], key=lambda edge: edge['to_stop_index'])) for row in before]
    _equal(sorted(normalized, key=lambda row: row['stop_index']), expected, 'All directed native transfers and millimetre lengths')


def _clock(query, walks):
    request = dict(native_date='2026-10-13', from_time=90000, to_time=90360,
        from_lon=.0061, from_lat=.018, to_lon=.0359, to_lat=.018, monte_carlo_draws=60,
        max_trip_duration_minutes=60, max_rides=query['max_public_transport_rides'],
        suboptimal_minutes=5, walk_speed_mps=1.0, reverse_search=False,
        transit_modes=['BUS'], access_modes=['WALK'], egress_modes=['WALK'])
    original = dict(request, native_date='2026-10-14', from_time=3600, to_time=3960)
    _equal(query['clock_alignment'], dict(civil_departure=CIVIL, python_departure_before=CIVIL,
        python_departure_after=ANCHOR.isoformat(), request_before=original, request_after=request,
        nonclock_settings_unchanged=True, request_after_routing=request,
        python_departure_after_routing=ANCHOR.isoformat(), request_unchanged_after_routing=True),
        'Original civil clock and unchanged rebased native request')
    limits = dict(access_limit_seconds=300, egress_limit_seconds=420,
        native_walking=dict(max_walk_minutes=30, street_time_minutes=60))
    _equal(query['walking_limits'], dict(scope='planner_instance', before=limits, after=limits),
           'Both endpoint search bounds and the complete native walking limit')
    control = query['native_control']
    _fields(control, ('request', 'request_after', 'costs_before', 'costs_after', 'active_services', 'samples'),
            'Complete single-search native observations')
    _expect(control, request=request, request_after=request, active_services=query['active_service_bits'],
            costs_before=walks['costs'], costs_after=walks['costs'])


def _native_chain(chain, start, rides):
    foot = dict(pattern=-1, trip=-1, board_time=-1, board_stop_position=-1,
                alight_stop_position=-1, access_mode='WALK', egress_mode=None)
    expected = [dict(foot, time=start + 12, round=0, stop=0)]
    for number, ride in enumerate(rides, 1):
        expected.append(dict(time=ride['arrivals'][1], board_time=ride['departures'][0],
            pattern=ride['pattern_index'], trip=ride['trip_index'], round=number,
            stop=ride['stop_indices'][1], board_stop_position=0, alight_stop_position=1,
            access_mode='WALK', egress_mode=None))
        if number < 3:
            expected.append(dict(foot, time=ride['arrivals'][1] + 666, round=number, stop=rides[number]['stop_indices'][0]))
    expected.append(dict(foot, time=rides[-1]['arrivals'][1] + 12, stop=-1, round=0,
        board_time=0, board_stop_position=0, alight_stop_position=0, egress_mode='WALK'))
    _equal(chain, expected, 'Every native state, round, ride identity and unpadded terminal clock')


def _rejections(start, rides, count):
    violations = []
    for index in (0, 1):
        ready, depart = rides[index]['arrivals'][1] + 667, rides[index + 1]['departures'][0]
        if depart - ready <= 60:
            violations.append(dict(transfer_index=index, ready_seconds=ready,
                departure_seconds=depart, margin_seconds=depart - ready))
    return [dict(departure_seconds=start, native_path_index=index,
        scoped_trip_ids=[ride['scoped_trip_id'] for ride in rides], violations=violations)
        for index in range(count)] if violations else []


def _candidate(option, start, rides, indices):
    return dict(option=option, row_start=option * 7, leg_count=7, ride_count=3, journey_kind='two_transfers',
        departure_seconds=start, scoped_trip_ids=[ride['scoped_trip_id'] for ride in rides],
        boarding_seconds=[ride['departures'][0] for ride in rides], alighting_seconds=[ride['arrivals'][1] for ride in rides],
        board_stop_positions=[0, 0, 0], alight_stop_positions=[1, 1, 1],
        arrival_with_pad=rides[-1]['arrivals'][1] + 72, origin='native' if indices else 'timetable',
        native_path_indices=indices, start_stop_id='INTERSTOP_A', end_stop_id='INTERSTOP_E',
        egress_seconds=12, transfer_seconds=[667, 667])


def _legs(rows, option, start, rides, walks, controls):
    _require(type(rows) is list and len(rows) == 7, 'A three-ride candidate needs all seven serialized legs.')
    clocks = [(start, 12, 0)]
    ready = start + 12
    for number, ride in enumerate(rides):
        departure, arrival = ride['departures'][0], ride['arrivals'][1]
        clocks.append((departure, arrival - departure, departure - ready))
        if number < 2:
            clocks.append((arrival, 667, 0))
            ready = arrival + 667
    clocks.append((rides[-1]['arrivals'][1] + 60, 12, 0))
    paths = {0: walks['paths']['access'][0], 2: controls['transfer_first'],
             4: controls['transfer_second'], 6: walks['paths']['egress'][0]}
    for segment, (row, (departure, duration, wait)) in enumerate(zip(rows, clocks, strict=True)):
        _fields(row, chronology.ROW_FIELDS, 'Complete two-transfer passenger leg')
        expected = dict(from_id='synthetic_origin', to_id='synthetic_destination', option=option, segment=segment,
            departure_time=previous._stamp(departure), travel_time_seconds=float(duration),
            wait_time_seconds=float(wait), geometry_nonempty=True)
        if segment % 2:
            index = segment // 2
            ride = rides[index]
            _require(type(row['distance_m']) is float and math.isfinite(row['distance_m'])
                     and abs(row['distance_m'] - BUS_DISTANCE[index]) < 1e-6,
                     'BUS length differs from its independently projected full hop.')
            expected.update(mode='BUS', agency_id='TWOTRANSFER', route_id=ride['route_id'],
                start_stop_id=ride['stop_ids'][0], end_stop_id=ride['stop_ids'][1], distance_m=row['distance_m'],
                geometry=dict(type='LineString', coordinates=[list(STOPS[stop]) for stop in ride['stop_ids']]))
        else:
            expected.update(mode='WALK', agency_id=None, route_id=None, start_stop_id=None, end_stop_id=None,
                            distance_m=paths[segment]['distance_m'], geometry=paths[segment]['geometry'])
        _equal(row, expected, 'Seven ordered legs with both independent physical transfer clocks')
    _require(all(clocks[index][2] > 60 for index in (1, 3, 5)), 'Every physical boarding needs a strict minute margin.')
    _equal(sum(row['travel_time_seconds'] + row['wait_time_seconds'] for row in rows) + 60,
           float(rides[-1]['arrivals'][1] + 72 - start), 'All three waits, both walks and one final pad')
    _equal(sum(rows[index]['travel_time_seconds'] for index in (0, 2, 4, 6)), 1358.0,
           'Walking budget includes access, both distinct transfers and egress')


def _query(query, active):
    _fields(query, QUERY_FIELDS, 'Complete two-transfer passenger query')
    family, variant, source = _case(query['id'])
    _expect(query, projection_key=source, family=family, variant=variant, departure=CIVIL,
        origin_lon=.0061, destination_lon=.0359, departure_time_window_seconds=360,
        max_time_seconds=3600, max_time_walking_seconds=1800,
        max_public_transport_rides=2 if variant == 'two_rides' else 3,
        transport_modes=['BUS'], network_timezone='Australia/Melbourne', geometry_crs='EPSG:4326', order_invariant=True)
    schedules = _catalog(query, active)
    by_role = {ride['route_id'].removeprefix('TWOTRANSFER_ROUTE_'): ride for ride in schedules.values()}
    references = _references()
    walks, controls = _walks(query, references), _controls(query, references)
    _index(query)
    _transfers(query, schedules)
    _clock(query, walks)
    samples = query['native_control']['samples']
    _equal([sample['departure_seconds'] for sample in samples], [90000 + offset for offset in previous.OFFSETS],
           'All sixty sampled departure offsets including empty outcomes')
    _require(type(query['rows']) is list, 'Expected ordered serialized passenger rows.')
    totals = dict.fromkeys(TOTALS, 0)
    candidates, decisions, rejected = [], [], []
    for sample in samples:
        _fields(sample, ('departure_seconds', 'derived_civil_departure', 'chains'), 'Complete native departure sample')
        start = sample['departure_seconds']
        _equal(sample['derived_civil_departure'], previous._stamp(start), 'Original civil sample instant')
        native_feasible = len(by_role) == 3 and variant != 'two_rides' and start + 72 < 90300
        expected_count = int(native_feasible)
        _require(type(sample['chains']) is list, 'Native chains must retain their ordered list representation.')
        _equal(len(sample['chains']), expected_count, 'Unique three-role native path or explicit empty result')
        rides = [by_role[role] for role in ROLES] if native_feasible else []
        for chain in sample['chains']:
            _native_chain(chain, start, rides)
        findings = _rejections(start, rides, expected_count) if native_feasible else []
        rejected.extend(findings)
        totals['native_options'] += expected_count
        totals['native_states'] += 7 * expected_count
        if native_feasible and not findings:
            candidate = _candidate(len(candidates), start, rides, list(range(expected_count)))
            _legs(query['rows'][candidate['row_start']:candidate['row_start'] + 7], candidate['option'], start, rides, walks, controls)
            candidates.append(candidate)
            decisions.append(candidate)
        else:
            decisions.append(accepted._empty(start))
            totals['no_path_samples'] += 1
    _equal(query['candidates'], candidates, 'Complete admitted three-ride candidate inventory')
    _equal(query['decisions'], decisions, 'One complete candidate or explicit empty decision per sample')
    _equal(query['rejected_native_paths'], rejected, 'Every native physical-boundary rejection with exact transfer index')
    _equal(len(query['rows']), 7 * len(candidates), 'No orphaned, omitted or rejected passenger leg rows')
    totals.update(native_samples=len(samples), rejected_native_options=len(rejected),
        candidate_options=len(candidates), candidate_legs=7 * len(candidates), final_options=len(candidates))
    return dict(id=query['id'], family=family, variant=variant, **totals)


def _parent_bindings(report):
    expected = {'r5-v7.5.1-r5py-all.jar': baseline.ENGINE_SHA256,
        'streets.osm.pbf': accepted.permission_audit.STREET_SHA256, SIDECAR_NAME: SIDECAR_SHA256}
    for key, pins in FINGERPRINTS.items():
        for role in ('source', 'projected'):
            expected[f'two-transfers-{role}-{key}.gtfs.zip'] = pins[role + '_sha256']
    _equal(report['fixture_sha256'], expected, 'All 23 reviewed staged engine, street, timetable and ledger inputs')
    sidecar = (json.dumps(report['projections'], indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False) + '\n').encode()
    _equal(hashlib.sha256(sidecar).hexdigest(), SIDECAR_SHA256, 'Entire original-date projection sidecar')
    sources = report['execution_source_sha256']
    _require(type(sources) is dict and len(sources) == 114 and set(NEW_SOURCES).issubset(sources),
             'Expected 108 accepted execution sources and six new bounded modules.')
    _equal(_digest({name: value for name, value in sources.items() if name not in NEW_SOURCES}),
           FROZEN_INVENTORY, 'All accepted execution sources remain frozen')
    for name, digest in sources.items():
        path = ROOT / name
        _require(path.is_file() and not path.is_symlink(), 'Missing or irregular execution source ' + name)
        _equal(hashlib.sha256(path.read_bytes().replace(b'\r\n', b'\n')).hexdigest(), digest,
               'Current source bound to the two-transfer execution: ' + name)


def _scope(report):
    _require(report['status'] in ('completed', 'passed') and 'error' not in report, 'Incomplete two-transfer execution.')
    _equal(report.get('problems', []), [], 'Two-transfer execution problems')
    _equal(set(report['projections']), set(CASE_IDS), 'All ten complete original-date projection ledgers')
    _equal([query['id'] for query in report['queries']], list(QUERY_IDS), 'All twelve passenger queries in declared order')
    expected = dict(native_queries_attempted=12, networks_attempted=10, walking_queries_attempted=60,
        selection_policy=SELECTION_POLICY, scenario_copies_attempted=0, controls_read=0, fallback_queries_attempted=0,
        permission_policy='scheduled_pickup_and_dropoff_at_used_positions', native_transit_router_modified=False,
        fixed_artificial_access_egress_costs=False, explicit_egress_pad_seconds=60,
        interstop_transfer_model='unchanged_native_street_transfers',
        physical_transfer_model='two_distinct_native_street_walks',
        request_source_sha256=baseline.reviewed.REQUEST_SOURCE_SHA256,
        transfer_source_sha256=baseline.TRANSFER_SOURCE_SHA256, serializer_source_sha256=chronology.UPSTREAM_SOURCE_SHA256,
        warnings=['The currently loaded GTFS data sets do not define any services on 2026-10-14.'])
    if report['status'] == 'passed' or 'stage' in report:
        expected.update(stage='synthetic_two_transfers', status='passed', schema_version=1, synthetic_fixture_only=True,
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
             'Invalid pinned Java, heap or rasterio runtime evidence.')
    baseline.reviewed._global_corrections(report, engine)
    # Per query: five independent controls, two endpoint searches and two
    # physical transfer searches. Each produces one registered WALK segment;
    # the reverse endpoint search rebuilds its two split-origin states.
    _expect(report['walking_correction']['origin'], routers_created=108, origins_initialized=108,
            states_registered=108, reverse_states_rebuilt=24)
    _expect(report['walking_correction']['geometry'], segments_constructed=108)


def validate_two_transfers(report):
    """Rebuild derived diagnostics without modifying any raw native observation."""
    if type(report) is not dict:
        return ['Expected a two-transfer report object.']
    diagnostics, problems = [], []
    try:
        _scope(report)
        active = {key: _projection(key, report['projections'][key]) for key in CASE_IDS}
        for query in report['queries']:
            diagnostics.append(_query(query, active[query['projection_key']]))
        _expect(report['itinerary_adapter'], legs_snapshotted=sum(item['candidate_legs'] for item in diagnostics))
    except previous.ERRORS as error:
        problems.append('Two-transfer validation failed. ' + str(error))
    totals = {field: sum(item[field] for item in diagnostics) for field in TOTALS}
    report.update(totals, two_transfers_verified=not problems, cases_passed=len(diagnostics), case_diagnostics=diagnostics,
        native_physical_transfers_respected=not problems and totals['rejected_native_options'] == 0)
    return problems
