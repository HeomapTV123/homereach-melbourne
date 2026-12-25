"""Native permission capture and failure cleanup stay inside the worker scopes."""
from copy import deepcopy
from datetime import timedelta
import importlib
from pathlib import Path
from types import SimpleNamespace

import pytest

from routing_retry_runner_helpers import assert_worker_restoration


ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def worker(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / 'scripts'))
    module = importlib.import_module('_routing_stop_permissions_worker')
    monkeypatch.setattr(module.native, 'initialize_engine', lambda *_: pytest.fail('Unexpected native engine'))
    return module


def test_capture_retains_full_native_enum_vectors_and_pattern_identity(worker):
    names = ['SCHEDULED', 'NONE', 'CALL_AGENCY', 'COORDINATE_WITH_DRIVER']
    values = [SimpleNamespace(name=lambda value=value: value) for value in names]
    patterns = [SimpleNamespace(routeIndex=1, stops=[4, 0, 1, 3], pickups=values, dropoffs=values[::-1]),
                SimpleNamespace(routeIndex=0, stops=[1, 2, 4, 3], pickups=values[::-1], dropoffs=values)]
    stop_ids = {i: 'fixture.gtfs:INTERSTOP_' + name for i, name in enumerate(['A', 'B_IN', 'B_OUT', 'C', 'D'])}
    layer = SimpleNamespace(trip_patterns=patterns, get_stop_id_from_index=stop_ids.__getitem__,
        routes=[SimpleNamespace(route_id='onward'), SimpleNamespace(route_id='feeder')])
    actual = worker._stop_permissions(SimpleNamespace(transit_layer=layer))
    assert actual == [dict(pattern_index=number, route_id=route, stop_indices=stops,
        stop_ids=[stop_ids[stop].split(':')[-1] for stop in stops], pickups=pickups, dropoffs=dropoffs)
        for number, route, stops, pickups, dropoffs in [
            (0, 'feeder', [4, 0, 1, 3], names, names[::-1]),
            (1, 'onward', [1, 2, 4, 3], names[::-1], names)]]
    actual[0]['stop_indices'].clear()
    actual[1]['pickups'][0] = 'altered'
    assert patterns[0].stops == [4, 0, 1, 3] and values[0].name() == 'SCHEDULED'


@pytest.mark.parametrize('change', [None, 'native_hops', 'stop_permissions', 'raised'])
def test_pattern_exit_captures_both_inventories_and_rejects_mutation(worker, monkeypatch, change):
    current = dict(native_hops=[{'hop': 'original'}], stop_permissions=[{'permission': 'NONE'}])
    monkeypatch.setattr(worker.previous, '_native_hops', lambda _: deepcopy(current['native_hops']))
    monkeypatch.setattr(worker, '_stop_permissions', lambda _: deepcopy(current['stop_permissions']))
    query = {}

    def exercise():
        with worker._pattern_evidence(object(), query):
            if change == 'raised':
                raise RuntimeError('injected passenger failure')
            if change:
                current[change].clear()

    if change:
        with pytest.raises((RuntimeError, ValueError), match='failure|changed'):
            exercise()
    else:
        exercise()
    assert set(query) == {'native_hops_before', 'native_hops_after', 'stop_permissions_before', 'stop_permissions_after'}
    assert query['native_hops_before'] == [{'hop': 'original'}]
    assert query['stop_permissions_before'] == [{'permission': 'NONE'}]
    for name in current:
        assert query[name + '_after'] == current[name]


@pytest.mark.parametrize('change', [None, 'walking_limits', 'walks', 'request', 'raised'])
def test_passenger_exit_always_captures_clocks_walks_and_limits(worker, monkeypatch, change):
    planner = SimpleNamespace(MAX_ACCESS_TIME=timedelta(seconds=300), MAX_EGRESS_TIME=timedelta(seconds=420))
    request, alignment, events = object(), {}, []
    walks = dict(access=[12], egress=[364, 304])
    monkeypatch.setattr(worker.accepted, '_walking_settings', lambda p, r: dict(
        access=int(p.MAX_ACCESS_TIME.total_seconds()), egress=int(p.MAX_EGRESS_TIME.total_seconds())))
    monkeypatch.setattr(worker.scopes.prior.base, '_endpoint_walks', lambda p: deepcopy(walks))

    def capture_exit(actual_request, observed):
        assert actual_request is request and observed is alignment
        events.append('exit')
        observed['request_unchanged_after_routing'] = change != 'request'

    monkeypatch.setattr(worker.scopes.prior.clock_base, '_capture_exit', capture_exit)
    query = {}

    def exercise():
        with worker._passenger_evidence(planner, request, query, alignment):
            if change == 'raised':
                raise RuntimeError('injected materialization failure')
            if change == 'walking_limits':
                planner.MAX_ACCESS_TIME += timedelta(seconds=1)
            elif change == 'walks':
                walks['access'][0] += 1

    if change:
        with pytest.raises((RuntimeError, ValueError), match='failure|changed'):
            exercise()
    else:
        exercise()
    assert events == ['exit']
    assert query['walks_before'] == dict(access=[12], egress=[364, 304])
    assert query['walks_after'] == walks
    assert query['walking_limits']['before'] == dict(access=300, egress=420)
    assert query['walking_limits']['after']['access'] == (301 if change == 'walking_limits' else 300)


@pytest.mark.parametrize('changed_binding', [False, True])
def test_all_sixteen_networks_leave_runtime_bindings_restored(worker, tmp_path, monkeypatch, changed_binding):
    assert_worker_restoration(worker, tmp_path, monkeypatch, changed_binding,
        error_match='binding', expected_networks=16)
