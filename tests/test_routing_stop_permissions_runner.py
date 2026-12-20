"""The parent independently binds and replays the permission-filter experiment."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path

import pytest

from routing_retry_runner_helpers import (
    assert_recorded_sources, child_observations, cli_output, digest, load_runner,
    replay_cli_process, simulated_engine,
)


ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / 'docs/evidence/routing_stop_permissions_linux_2026-12-20.json'
COUNTS = dict(native_samples=960, native_options=1216, native_permitted_options=456,
    native_forbidden_options=760, unfiltered_candidate_options=2080, excluded_options=1300,
    candidate_options=780, candidate_legs=3900, added_options=324, final_options=304,
    no_path_samples=656, restriction_changes_winner_samples=152,
    restriction_removes_all_options_samples=304, restricted_through_stop_journeys=76)


@pytest.fixture
def cli(monkeypatch):
    return load_runner(monkeypatch, ROOT, 'run_routing_stop_permissions_test')


@pytest.fixture
def report():
    return json.loads(REPORT.read_bytes())


@pytest.fixture
def bindings(cli, tmp_path):
    files = cli.fixture.write_fixtures(tmp_path)
    hashes = {name: digest((tmp_path / name).read_bytes()) for name in files}
    hashes.update({cli.runner.smoke.ENGINE_NAME: cli.runner.smoke.ENGINE_SHA256,
                   'streets.osm.pbf': cli.runner.smoke.STREET_SHA256})
    sources = cli._source_hashes()
    queries = []
    for case in cli.fixture.QUERY_CASES:
        query = {key: case[key] for key in ('id', 'projection_key', 'family', 'permission_variant', 'destination_lon')}
        query.update(origin_lon=.0061, native_control=dict(request=dict(from_lon=.0061, from_lat=.018)),
            walking_index=dict(source_sha256=sources['scripts/routing_transfer_final_walk_scopes.py']))
        queries.append(query)
    return dict(projections=cli.fixture.verify_inputs(tmp_path), fixture_sha256=hashes,
        execution_source_sha256=sources, selection_policy=list(cli.SELECTION_POLICY), queries=queries)


def test_preflight_block_stops_before_staging_or_engine_launch(cli, tmp_path, monkeypatch):
    jar = simulated_engine(cli, tmp_path, monkeypatch, 'blocked')
    result = cli.inspect_stop_permissions(jar, tmp_path)
    assert result['status'] == 'blocked' and result['problems'] == ['Missing']
    assert result['stage'] == 'synthetic_stop_permissions' and result['stop_permissions_verified'] is False
    assert result['temporary_workspace_created'] is False and result['temporary_workspace_removed']
    assert result['routing_ready'] is result['production_correction'] is False
    assert list(tmp_path.iterdir()) == [jar]


def test_frozen_ninety_eight_sources_cannot_be_redefined(cli, monkeypatch):
    previous = cli.frozen._source_hashes()
    assert len(previous) == 98
    fingerprint = hashlib.sha256(json.dumps(previous, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    assert fingerprint == '9a4f24f45e80f6de1f35c393ac4f4d6c0f7e08a8e27b111f795a213e9bad23a7'
    previous['scripts/routing_transfer_positions_adapter.py'] = 'f' * 64
    monkeypatch.setattr(cli.frozen, '_source_hashes', lambda: previous)
    with pytest.raises(OSError, match='Frozen'):
        cli._source_hashes()


def test_parent_reconstructs_thirty_five_inputs_and_all_query_bindings(cli, bindings):
    assert cli._input_hashes(bindings['projections']) == bindings['fixture_sha256']
    assert cli._check_parent_bindings(bindings) == []
    assert len(bindings['fixture_sha256']) == 35 and len(bindings['queries']) == 16
    assert len(bindings['execution_source_sha256']) == 103
    assert bindings['input_fingerprints_verified'] and bindings['source_fingerprints_verified']


@pytest.mark.parametrize('path,value,flag', [
    (('fixture_sha256', 'stop-permissions-projected-mixed_open.gtfs.zip'), 'f' * 64, 'input'),
    (('projections', 'mixed_open', 'source_sha256'), 'f' * 64, 'input'),
    (('execution_source_sha256', 'scripts/routing_stop_permissions_adapter.py'), 'f' * 64, 'source'),
    (('queries', 0, 'family'), 'same_day', 'source'),
    (('queries', 0, 'permission_variant'), 'no_first_pickup', 'source'),
    (('queries', 0, 'projection_key'), 'mixed_no_first_pickup', 'source'),
    (('queries', 0, 'destination_lon'), .027275, 'source'),
    (('queries', 0, 'native_control', 'request', 'from_lon'), .0121, 'source'),
    (('queries', 0, 'walking_index', 'source_sha256'), 'f' * 64, 'source'),
    (('selection_policy',), ['destination_arrival'], 'source'),
])
def test_parent_rejects_rebound_inputs_sources_and_permission_case(cli, bindings, path, value, flag):
    bindings.update(input_fingerprints_verified=True, source_fingerprints_verified=True)
    item = bindings
    for key in path[:-1]:
        item = item[key]
    item[path[-1]] = value
    assert cli._check_parent_bindings(bindings)
    assert bindings[flag + '_fingerprints_verified'] is False


@pytest.mark.parametrize('change', ['missing', 'extra', 'reordered'])
def test_parent_requires_exact_sixteen_query_inventory(cli, bindings, change):
    queries = bindings['queries']
    if change == 'missing':
        queries.pop()
    elif change == 'extra':
        queries.append(deepcopy(queries[0]))
    else:
        queries.reverse()
    assert cli._check_parent_bindings(bindings) and not bindings['source_fingerprints_verified']


def test_canonical_execution_sources_and_all_summary_fields_are_replayed(cli, report):
    assert_recorded_sources(cli, report, source_count=103)
    fields = set(COUNTS) | {'stop_permissions_verified', 'native_stop_permissions_respected',
                            'cases_passed', 'case_diagnostics'}
    expected = {key: report[key] for key in fields}
    for key in fields:
        del report[key]
    assert len(fields) == 18 and cli.validate_result(report) == []
    assert {key: report[key] for key in fields} == expected
    assert {key: report[key] for key in COUNTS} == COUNTS
    assert report['stop_permissions_verified'] is True
    assert report['native_stop_permissions_respected'] is False


def _observations(report, fault):
    child = child_observations(report, 'stop_permissions_verified', poisoned_counts=tuple(COUNTS))
    child['native_stop_permissions_respected'] = True
    query = child['queries'][1]  # First boarding forbidden, still retain unmodified native paths.
    def feeder(field):
        return next(item for item in query[field] if item['route_id'].endswith('_FEEDER'))

    if fault == 'erased-native-findings':
        query['native_permission_findings'].clear()
    elif fault == 'missing-exclusion':
        query['excluded_candidates'].pop()
    elif fault == 'changed-permissions':
        feeder('stop_permissions_after')['pickups'][1] = 'SCHEDULED'
    elif fault == 'forged-permissions':
        for field in ('stop_permissions_before', 'stop_permissions_after'):
            feeder(field)['pickups'][1] = 'SCHEDULED'
    elif fault == 'conditional-unused-position':
        for field in ('stop_permissions_before', 'stop_permissions_after'):
            query[field][0]['pickups'][0] = 'CALL_AGENCY'
    elif fault == 'missing-permissions':
        del query['stop_permissions_before']
    elif fault == 'forbidden-native-clock':
        next(item for item in query['native_control']['samples'] if item['chains'])['chains'][0][1]['time'] += 1
    elif fault == 'reserved':
        child.update(routing_ready=True, production_correction=True)
    return child


@pytest.mark.parametrize('fault', [None, 'erased-native-findings', 'missing-exclusion',
    'changed-permissions', 'forged-permissions', 'conditional-unused-position',
    'missing-permissions', 'forbidden-native-clock', 'reserved', 'changed-feed', 'timeout', 'nonzero', 'oversize'])
def test_real_parent_revalidates_permission_evidence_and_cleans_worker_failures(
        cli, report, tmp_path, monkeypatch, capsys, fault):
    result, code = replay_cli_process(cli, report, tmp_path, monkeypatch, capsys, fault, _observations,
        workspace_prefix='homereach-stop-permissions-',
        changed_feed='stop-permissions-projected-mixed_no_first_pickup.gtfs.zip',
        verified_field='stop_permissions_verified', archive_count=32)
    if code == 0:
        assert {key: result[key] for key in COUNTS} == COUNTS
        assert result['native_stop_permissions_respected'] is False and result['cases_passed'] == 16
        assert result['input_fingerprints_verified'] and result['source_fingerprints_verified']
        assert result['protected_inputs_unchanged']
    assert result['status'] in cli_output(cli, monkeypatch, capsys, 'inspect_stop_permissions', result, code)
