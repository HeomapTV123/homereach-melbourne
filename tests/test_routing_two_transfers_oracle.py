"""Independent timetable assertions and mutations of actual native evidence."""
from copy import deepcopy
import ast
import importlib
import json
import os
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = Path(os.environ.get('HOMEREACH_TWO_TRANSFERS_ORACLE_REPORT',
    ROOT / 'docs/evidence/routing_two_transfers_linux_2026-12-20.json'))
FAMILIES = ('mixed', 'same_day')
VARIANTS = ('valid', 'first_boundary', 'second_boundary', 'remove_middle', 'remove_last')
DERIVED = ('native_samples', 'native_options', 'native_states', 'rejected_native_options',
    'candidate_options', 'candidate_legs', 'added_options', 'final_options', 'no_path_samples',
    'selected_timetable_options', 'two_transfers_verified', 'native_physical_transfers_respected',
    'cases_passed', 'case_diagnostics')


@pytest.fixture(scope='module')
def oracle():
    with pytest.MonkeyPatch.context() as patches:
        patches.syspath_prepend(str(ROOT / 'scripts'))
        yield importlib.import_module('routing_two_transfers_oracle')


@pytest.fixture(scope='module')
def evidence(oracle):
    assert EVIDENCE.is_file(), 'A fresh complete native capture is required: ' + str(EVIDENCE)
    report = json.loads(EVIDENCE.read_bytes())
    assert report['status'] == 'passed' and report['two_transfers_verified'] is True
    replay = deepcopy(report)
    assert oracle.validate_two_transfers(replay) == []
    assert replay == report
    return report


def _query(report, variant='valid', family='mixed'):
    return next(query for query in report['queries'] if query['id'] == family + '_' + variant)


def _reject(oracle, report):
    problems = oracle.validate_two_transfers(report)
    assert problems
    assert report['two_transfers_verified'] is False
    assert report['native_physical_transfers_respected'] is False


def test_oracle_imports_no_new_implementation_modules():
    tree = ast.parse((ROOT / 'scripts/routing_two_transfers_oracle.py').read_text())
    imports = {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    imports.update(alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names)
    assert imports <= {'__future__', 'datetime', 'hashlib', 'json', 'math', 'xml.etree.ElementTree',
                       'routing_loop_visits_oracle'}
    assert 'routing_loop_visits_oracle' in imports
    assert not any(isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                   and node.func.id in ('__import__', 'exec', 'eval') for node in ast.walk(tree))


@pytest.mark.parametrize('family', FAMILIES)
@pytest.mark.parametrize('variant', VARIANTS)
def test_literal_original_instances_preserve_all_dates_and_three_roles(oracle, family, variant):
    instances = oracle.expected_instances(family, variant)
    assert len(instances) == 12
    assert {row['original_service_date'] for row in instances} == {
        '2026-10-12', '2026-10-13', '2026-10-14', '2026-10-15'}
    assert {row['original_trip_id'] for row in instances} == {
        'TWOTRANSFER_FIRST', 'TWOTRANSFER_MIDDLE', 'TWOTRANSFER_LAST'}
    active = [row for row in instances if row['active']]
    assert len(active) == (2 if variant.startswith('remove_') else 3)
    first = next(row for row in active if row['original_trip_id'] == 'TWOTRANSFER_FIRST')
    assert first['original_service_date'] == ('2026-10-13' if family == 'mixed' else '2026-10-14')
    assert first['original_arrivals'] == ([90300, 90600] if family == 'mixed' else [3900, 4200])
    assert first['projected_arrivals'] == [90300, 90600]
    assert first['civil_arrivals'] == ['2026-10-14T01:05:00', '2026-10-14T01:10:00']
    inactive = [row for row in instances if not row['active']]
    assert all(row['projected_trip_id'] is None and row['projected_service_id'] is None
               and row['projected_arrivals'] is None and row['projected_departures'] is None for row in inactive)


@pytest.mark.parametrize('family', FAMILIES)
@pytest.mark.parametrize('variant,role,departure,arrival', [
    ('valid', 'MIDDLE', 91328, 91628), ('valid', 'LAST', 92356, 92656),
    ('first_boundary', 'MIDDLE', 91327, 91627), ('first_boundary', 'LAST', 92356, 92656),
    ('second_boundary', 'MIDDLE', 91328, 91628), ('second_boundary', 'LAST', 92355, 92655),
])
def test_boundary_changes_only_its_declared_schedule(oracle, family, variant, role, departure, arrival):
    ride = next(row for row in oracle.expected_instances(family, variant)
                if row['active'] and row['original_trip_id'] == 'TWOTRANSFER_' + role)
    assert ride['projected_arrivals'] == ride['projected_departures'] == [departure, arrival]
    assert arrival - departure == 300


@pytest.mark.parametrize('family', FAMILIES)
@pytest.mark.parametrize('variant,removed', [('remove_middle', 'MIDDLE'), ('remove_last', 'LAST')])
def test_calendar_exception_removes_only_target_service_date(oracle, family, variant, removed):
    decisions = oracle._calendar(family, variant)
    exception, = [row for row in decisions if row['calendar_exception_type'] is not None]
    assert exception['original_service_date'] == '2026-10-14'
    assert exception['original_service_id'] == 'TWOTRANSFER_' + removed + '_SERVICE'
    assert exception['calendar_exception_type'] == 2 and exception['calendar_weekday_active'] is True
    assert exception['active'] is False and exception['projected_service_id'] is None


@pytest.mark.parametrize('value', [None, False, [], '', 0])
def test_nonobject_report_fails_closed(oracle, value):
    assert oracle.validate_two_transfers(value)


def test_native_report_has_literal_passenger_counts(evidence):
    assert evidence['cases_passed'] == 12
    assert evidence['native_samples'] == 720
    assert evidence['candidate_options'] == evidence['final_options'] == 76
    assert evidence['candidate_legs'] == 532
    assert evidence['no_path_samples'] == 644
    assert evidence['added_options'] == evidence['selected_timetable_options'] == 0
    assert evidence['native_options'] == 228 and evidence['native_states'] == 1596
    assert evidence['rejected_native_options'] == 152
    assert evidence['native_physical_transfers_respected'] is False
    assert evidence['routing_ready'] is False and evidence['production_correction'] is False


def test_derived_diagnostics_reconstruct_without_touching_raw_evidence(oracle, evidence):
    report = deepcopy(evidence)
    for field in DERIVED:
        report.pop(field)
    raw = deepcopy(report)
    assert oracle.validate_two_transfers(report) == []
    assert {key: value for key, value in report.items() if key not in DERIVED} == raw
    assert {key: report[key] for key in DERIVED} == {key: evidence[key] for key in DERIVED}


@pytest.mark.parametrize('family', FAMILIES)
def test_valid_journey_has_two_separate_walks_three_waits_and_one_pad(evidence, family):
    query = _query(evidence, family=family)
    chosen = query['decisions'][0]
    rows = query['rows'][chosen['row_start']:chosen['row_start'] + 7]
    assert [row['mode'] for row in rows] == ['WALK', 'BUS', 'WALK', 'BUS', 'WALK', 'BUS', 'WALK']
    assert chosen['transfer_seconds'] == [667, 667]
    assert rows[2]['geometry']['coordinates'] == [[.012, .018], [.018, .018]]
    assert rows[4]['geometry']['coordinates'] == [[.024, .018], [.030, .018]]
    assert rows[2]['departure_time'] == '2026-10-14T01:10:00'
    assert rows[4]['departure_time'] == '2026-10-14T01:27:08'
    assert rows[3]['wait_time_seconds'] == rows[5]['wait_time_seconds'] == 61.0
    assert rows[6]['departure_time'] == '2026-10-14T01:45:16'
    assert chosen['arrival_with_pad'] == 92728
    assert sum(rows[index]['travel_time_seconds'] for index in (0, 2, 4, 6)) == 1358.0


@pytest.mark.parametrize('family', FAMILIES)
@pytest.mark.parametrize('variant,index,ready,departure', [
    ('first_boundary', 0, 91267, 91327), ('second_boundary', 1, 92295, 92355),
])
def test_native_boundary_is_preserved_but_its_physical_candidate_is_rejected(evidence, family, variant, index, ready, departure):
    query = _query(evidence, variant, family)
    assert sum(len(sample['chains']) for sample in query['native_control']['samples']) == 38
    assert query['rows'] == query['candidates'] == []
    assert len(query['rejected_native_paths']) == 38
    assert query['rejected_native_paths'][0]['violations'] == [dict(
        transfer_index=index, ready_seconds=ready, departure_seconds=departure, margin_seconds=60)]
    assert all(row['option'] is None for row in query['decisions'])


@pytest.mark.parametrize('family', FAMILIES)
@pytest.mark.parametrize('variant', ['remove_middle', 'remove_last', 'two_rides'])
def test_missing_service_and_ride_cap_yield_complete_empty_outcomes(evidence, family, variant):
    query = _query(evidence, variant, family)
    assert len(query['native_control']['samples']) == len(query['decisions']) == 60
    assert all(sample['chains'] == [] for sample in query['native_control']['samples'])
    assert query['rows'] == query['candidates'] == query['rejected_native_paths'] == []


@pytest.mark.parametrize('field,value', [
    ('native_queries_attempted', 13), ('networks_attempted', 12), ('walking_queries_attempted', 59),
    ('fallback_queries_attempted', 1), ('scenario_copies_attempted', 1), ('controls_read', 1),
    ('native_transit_router_modified', True), ('fixed_artificial_access_egress_costs', True),
    ('explicit_egress_pad_seconds', 120), ('routing_ready', True), ('production_correction', True),
    ('temporary_workspace_removed', False), ('protected_inputs_unchanged', False),
    ('source_fingerprints_verified', False), ('input_fingerprints_verified', False),
])
def test_report_scope_and_restoration_are_binding(oracle, evidence, field, value):
    report = deepcopy(evidence)
    report[field] = value
    _reject(oracle, report)


@pytest.mark.parametrize('field,value', [
    ('max_public_transport_rides', 2), ('max_time_seconds', 2700), ('max_time_walking_seconds', 1200),
    ('origin_lon', .0062), ('destination_lon', .0358), ('order_invariant', False),
    ('network_timezone', 'UTC'), ('departure', '2026-10-15T01:00:00'), ('variant', 'first_boundary'),
    ('family', 'same_day'), ('geometry_crs', 'EPSG:3857'),
])
def test_query_contract_cannot_drift(oracle, evidence, field, value):
    report = deepcopy(evidence)
    _query(report)[field] = value
    _reject(oracle, report)


@pytest.mark.parametrize('state', range(7))
@pytest.mark.parametrize('field', ['time', 'round', 'stop', 'board_stop_position'])
def test_each_native_state_is_bound_to_its_exact_chain_position(oracle, evidence, state, field):
    report = deepcopy(evidence)
    _query(report)['native_control']['samples'][0]['chains'][0][state][field] += 1
    _reject(oracle, report)


@pytest.mark.parametrize('fault', ['omit-state', 'extra-state', 'duplicate-path', 'omit-path', 'late-path',
                                 'omit-sample', 'duplicate-sample', 'change-civil', 'bool-clock'])
def test_raw_native_capture_keeps_every_path_and_empty_sample(oracle, evidence, fault):
    report = deepcopy(evidence)
    samples = _query(report)['native_control']['samples']
    if fault == 'omit-state':
        samples[0]['chains'][0].pop(4)
    elif fault == 'extra-state':
        samples[0]['chains'][0].append(deepcopy(samples[0]['chains'][0][-1]))
    elif fault == 'duplicate-path':
        samples[0]['chains'].append(deepcopy(samples[0]['chains'][0]))
    elif fault == 'omit-path':
        samples[0]['chains'] = []
    elif fault == 'late-path':
        samples[-1]['chains'] = deepcopy(samples[0]['chains'])
    elif fault == 'omit-sample':
        samples.pop()
    elif fault == 'duplicate-sample':
        samples[1] = deepcopy(samples[0])
    elif fault == 'change-civil':
        samples[0]['derived_civil_departure'] = '2026-10-13T01:00:04'
    else:
        samples[0]['departure_seconds'] = True
    _reject(oracle, report)


@pytest.mark.parametrize('segment', range(7))
@pytest.mark.parametrize('field', ['travel_time_seconds', 'wait_time_seconds', 'segment'])
def test_every_serialized_leg_has_independent_timing_and_position(oracle, evidence, segment, field):
    report = deepcopy(evidence)
    _query(report)['rows'][segment][field] += 1
    _reject(oracle, report)


@pytest.mark.parametrize('fault', ['swap-transfers', 'repeat-first', 'reverse-second', 'missing-last',
                                 'orphan-row', 'extra-pad-first', 'extra-pad-second'])
def test_both_directed_transfers_and_single_final_pad_are_required(oracle, evidence, fault):
    report = deepcopy(evidence)
    rows = _query(report)['rows']
    if fault == 'swap-transfers':
        rows[2]['geometry'], rows[4]['geometry'] = rows[4]['geometry'], rows[2]['geometry']
    elif fault == 'repeat-first':
        rows[4]['geometry'] = deepcopy(rows[2]['geometry'])
    elif fault == 'reverse-second':
        rows[4]['geometry']['coordinates'].reverse()
    elif fault == 'missing-last':
        rows.pop(5)
    elif fault == 'orphan-row':
        rows.append(deepcopy(rows[-1]))
    else:
        rows[2 if fault == 'extra-pad-first' else 4]['wait_time_seconds'] = 60.0
    _reject(oracle, report)


@pytest.mark.parametrize('role', ['transfer_first', 'transfer_second'])
@pytest.mark.parametrize('fault', ['missing', 'duplicate', 'wrong-endpoint', 'duration', 'distance', 'geometry'])
def test_independent_transfer_controls_cannot_substitute_for_each_other(oracle, evidence, role, fault):
    report = deepcopy(evidence)
    query = _query(report)
    controls = query['walking_controls']
    control = next(record for record in controls if record['id'] == role)
    if fault == 'missing':
        controls.remove(control)
    elif fault == 'duplicate':
        controls.append(deepcopy(control))
    elif fault == 'wrong-endpoint':
        control['origin'][0] += .006
    elif fault == 'duration':
        control['rows'][0]['travel_time_seconds'] = 666.0
    elif fault == 'distance':
        control['rows'][0]['distance_m'] += 1
    else:
        control['rows'][0]['geometry']['coordinates'].reverse()
    _reject(oracle, report)


@pytest.mark.parametrize('role', ['FIRST', 'MIDDLE', 'LAST'])
@pytest.mark.parametrize('field,value', [('pickups', 'NONE'), ('dropoffs', 'CALL_AGENCY'),
                                       ('pickups', False), ('dropoffs', None)])
def test_permissions_are_complete_and_scheduled_for_all_three_roles(oracle, evidence, role, field, value):
    report = deepcopy(evidence)
    query = _query(report)
    for phase in ('before', 'after'):
        record = next(row for row in query['stop_permissions_' + phase] if row['route_id'].endswith('_' + role))
        record[field][0 if field == 'pickups' else 1] = value
    _reject(oracle, report)


@pytest.mark.parametrize('field,value', [
    ('ride_count', 2), ('leg_count', 5), ('arrival_with_pad', 92727), ('egress_seconds', 11),
    ('transfer_seconds', [667]), ('transfer_seconds', [666, 667]), ('row_start', 1),
    ('native_path_indices', []), ('origin', 'timetable'), ('board_stop_positions', [0, 1, 0]),
    ('alight_stop_positions', [1, 1, 0]), ('journey_kind', 'transfer'),
])
def test_candidate_and_selection_metadata_bind_all_three_rides(oracle, evidence, field, value):
    report = deepcopy(evidence)
    query = _query(report)
    query['candidates'][0][field] = value
    query['decisions'][0][field] = deepcopy(value)
    _reject(oracle, report)


@pytest.mark.parametrize('variant', ['first_boundary', 'second_boundary'])
@pytest.mark.parametrize('field,value', [('transfer_index', 8), ('ready_seconds', 0),
                                       ('departure_seconds', 0), ('margin_seconds', 61)])
def test_rejected_native_path_binds_the_specific_physical_connection(oracle, evidence, variant, field, value):
    report = deepcopy(evidence)
    _query(report, variant)['rejected_native_paths'][0]['violations'][0][field] = value
    _reject(oracle, report)


@pytest.mark.parametrize('fault', ['trip', 'date', 'inactive-clock', 'cancelled-active', 'coverage',
                                 'calendar-exception', 'zip-hash', 'csv-hash'])
def test_original_date_ledger_is_checked_beyond_its_summary(oracle, evidence, fault):
    report = deepcopy(evidence)
    ledger = report['projections']['mixed_remove_middle']
    if fault == 'trip':
        ledger['instances'][0]['original_trip_id'] = 'TWOTRANSFER_LAST'
    elif fault == 'date':
        ledger['instances'][0]['original_service_date'] = '2026-10-14'
    elif fault == 'inactive-clock':
        ledger['instances'][0]['original_arrivals'][0] += 1
    elif fault == 'cancelled-active':
        row = next(row for row in ledger['instances'] if row['original_trip_id'] == 'TWOTRANSFER_MIDDLE'
                   and row['original_service_date'] == '2026-10-14')
        row['active'] = True
    elif fault == 'coverage':
        ledger['coverage']['queries'][0]['required_service_dates'].pop(0)
    elif fault == 'calendar-exception':
        next(row for row in ledger['calendar_decisions'] if row['calendar_exception_type'] == 2)['calendar_exception_type'] = 1
    elif fault == 'zip-hash':
        ledger['source_sha256'] = '0' * 64
    else:
        ledger['source_table_sha256']['stop_times.txt'] = '0' * 64
    _reject(oracle, report)


@pytest.mark.parametrize('field,value', [('vertex_count', 54), ('directed_edge_count', 178),
    ('connector_pairs', 5), ('restored', False), ('network_unchanged', False), ('graph_sha256_after', '0' * 64)])
def test_six_stop_graph_and_restoration_are_exact(oracle, evidence, field, value):
    report = deepcopy(evidence)
    _query(report)['walking_index'][field] = value
    _reject(oracle, report)


@pytest.mark.parametrize('origin,destination', [(1, 2), (4, 3)])
def test_both_native_transfer_distances_remain_generated_observations(oracle, evidence, origin, destination):
    report = deepcopy(evidence)
    query = _query(report)
    for phase in ('before', 'after'):
        row = next(row for row in query['street_transfers_' + phase] if row['stop_index'] == origin)
        next(edge for edge in row['transfers'] if edge['to_stop_index'] == destination)['distance_mm'] = 667000
    _reject(oracle, report)


def test_frozen_source_inventory_cannot_be_replaced_by_matching_new_names(oracle, evidence):
    report = deepcopy(evidence)
    report['execution_source_sha256']['scripts/routing_loop_visits_adapter.py'] = '0' * 64
    _reject(oracle, report)


@pytest.mark.parametrize('role,field', [
    ('origin', 'routers_created'), ('origin', 'origins_initialized'),
    ('origin', 'states_registered'), ('origin', 'reverse_states_rebuilt'),
    ('geometry', 'segments_constructed'),
])
def test_search_counters_bind_exactly_the_declared_walk_operations(oracle, role, field):
    # The worker scope is checked before the parent adds stage/source bindings.
    # This seam can also use the preserved pre-fix native observations while a
    # fresh final capture is being prepared for the complete replay tests.
    assert EVIDENCE.is_file()
    worker = json.loads(EVIDENCE.read_bytes())
    worker.pop('stage', None)
    worker['status'] = 'completed'
    oracle._scope(worker)
    worker['walking_correction'][role][field] += 1
    with pytest.raises(ValueError, match=field):
        oracle._scope(worker)
