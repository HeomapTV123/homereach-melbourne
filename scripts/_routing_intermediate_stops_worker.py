"""Observe complete native position chains and serialize their travelled segments."""
from __future__ import annotations

from contextlib import ExitStack
from datetime import datetime, timedelta
import json
from pathlib import Path
import sys
import traceback
import warnings

if __name__ == '__main__':
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import _routing_transfer_final_walk_worker as accepted
import routing_intermediate_stops_adapter as adapter
import routing_intermediate_stops_fixture as fixture


base, native, scopes = accepted.base, accepted.native, accepted.scopes
WORKSPACE_PREFIX = 'homereach-intermediate-stops-'


def _controls(longitude):
    destination = (longitude, .018)
    return (dict(id='access_B_IN', origin=fixture.ORIGIN, destination=(.012, .018)),
            dict(id='egress_D', origin=(.024, .018), destination=destination),
            dict(id='egress_C', origin=(.030, .018), destination=destination))


def _request(engine, network, case):
    mode = engine.r5py.TransportMode
    destination = case['destination_lon'], .018
    request = engine.RegionalTask(network, origin=engine.Point(*fixture.ORIGIN),
        destinations=base._points(engine, destination, native.smoke.DESTINATION_ID),
        departure=datetime.fromisoformat(case['civil_departure']),
        departure_time_window=timedelta(seconds=fixture.QUERY_WINDOW_SECONDS),
        transport_modes=[mode.BUS], access_modes=[mode.WALK], egress_modes=[mode.WALK],
        max_time=timedelta(minutes=fixture.MAX_TRIP_DURATION_MINUTES),
        max_time_walking=timedelta(seconds=fixture.MAX_WALKING_SECONDS),
        max_public_transport_rides=1, speed_walking=native.smoke.WALK_SPEED_KMH)
    request._regional_task.toLon, request._regional_task.toLat = destination
    return request


def _align_request(request, request_class, network, longitude):
    civil = '2026-10-14T01:00:00'
    if (type(request) is not request_class or request.transport_network is not network
            or request.departure != datetime.fromisoformat(civil)
            or str(network.timezone) != 'Australia/Melbourne'
            or request.departure_time_window != timedelta(seconds=360)
            or request.max_time != timedelta(seconds=2400)
            or request.max_time_walking != timedelta(seconds=1200)
            or longitude not in (.027266, .027270, .027275)):
        raise ValueError('Unexpected intermediate-stop passenger request.')
    before = scopes.prior.native_request_fields(request._regional_task)
    expected = dict(native_date='2026-10-14', from_time=3600, to_time=3960,
        from_lon=.0121, from_lat=.018, to_lon=longitude, to_lat=.018, monte_carlo_draws=60,
        max_trip_duration_minutes=40, max_rides=1, suboptimal_minutes=5, walk_speed_mps=1.0,
        reverse_search=False, transit_modes=['BUS'], access_modes=['WALK'], egress_modes=['WALK'])
    if before != expected or scopes.prior.base._native_walking(request) != {'max_walk_minutes': 20, 'street_time_minutes': 40}:
        raise ValueError('The native request differs from the declared one-ride position experiment.')
    return scopes.prior.clock_base._rebase(request,
        dict(native_date='2026-10-13', from_time=90000, to_time=90360), civil, before)


def _capture_passenger(engine, network, case, report, planner_class, classes, graph):
    query = dict(id=case['id'], projection_key=case['projection_key'], departure=case['civil_departure'],
        origin_lon=fixture.ORIGIN[0], destination_lon=case['destination_lon'],
        departure_time_window_seconds=fixture.QUERY_WINDOW_SECONDS,
        max_time_seconds=fixture.MAX_TRIP_DURATION_MINUTES * 60,
        max_time_walking_seconds=fixture.MAX_WALKING_SECONDS, max_public_transport_rides=1,
        transport_modes=['BUS'], geometry_crs='EPSG:4326', walking_controls=[], walking_index=graph)
    report['queries'].append(query)
    with accepted._network_evidence(engine, network, query):
        for control in _controls(case['destination_lon']):
            report['walking_queries_attempted'] += 1
            query['walking_controls'].append(base._walking_control(engine, network, control, case['civil_departure']))
        request = _request(engine, network, case)
        query['clock_alignment'] = _align_request(request, engine.RegionalTask, network, case['destination_lon'])
        planner = planner_class(network, request)
        planner.MAX_ACCESS_TIME = timedelta(seconds=fixture.ACCESS_SEARCH_SECONDS)
        planner.MAX_EGRESS_TIME = timedelta(seconds=fixture.EGRESS_SEARCH_SECONDS)
        query['walking_limits'] = dict(scope='planner_instance', before=accepted._walking_settings(planner, request))
        query['walks_before'] = scopes.prior.base._endpoint_walks(planner)
        try:
            base._native_control(engine, network, request, planner, query, report)
            query.update(adapter.materialize(planner, classes, engine.r5py.TransportMode, query))
            if 'transit_paths' in vars(planner):
                raise ValueError('Segment materialization triggered an extra transit search.')
        finally:
            scopes.prior.clock_base._capture_exit(request, query['clock_alignment'])
            query['walks_after'] = scopes.prior.base._endpoint_walks(planner)
            query['walking_limits']['after'] = accepted._walking_settings(planner, request)
        if (query['walks_before'] != query['walks_after']
                or query['walking_limits']['before'] != query['walking_limits']['after']
                or not query['clock_alignment']['request_unchanged_after_routing']):
            raise ValueError('Routing changed passenger clocks, walking bounds or cached endpoint paths.')


def execute(work, report):
    native.verify_engine_inputs(work)
    report['projections'] = fixture.verify_inputs(work)
    engine = native.initialize_engine(work, report)
    planner_class, request_class, classes, hashes, bindings = accepted._verified_runtime(engine.r5py)
    if request_class is not engine.RegionalTask:
        raise ValueError('Unexpected regional request implementation.')
    report['serializer_source_sha256'] = hashes
    report['transfer_source_sha256'] = base.verify_transfer_serializer(engine.r5py)
    with ExitStack() as stack:
        report['itinerary_adapter'] = stack.enter_context(base.isolate_cached_legs(engine.r5py))
        origin = stack.enter_context(base.correct_street_origins(engine.r5py, work, work / native.smoke.ENGINE_NAME))
        geometry = stack.enter_context(base.correct_street_geometries(engine.r5py))
        report['walking_correction'] = dict(origin=origin, geometry=geometry)
        for source in fixture.SOURCE_FIXTURES:
            report['networks_attempted'] += 1
            network = engine.r5py.TransportNetwork(
                work / 'streets.osm.pbf', [work / source['projected_name']], allow_errors=False)
            with scopes.corrected_index(network) as graph:
                for case in fixture.QUERY_CASES:
                    if case['projection_key'] == source['key']:
                        _capture_passenger(engine, network, case, report, planner_class, classes, graph)
    if any(getattr(owner, name) is not original for owner, name, original in bindings):
        raise ValueError('An upstream serializer or planner binding was not restored.')
    report['status'] = 'completed'


def main():
    work = Path.cwd().resolve()
    if not work.name.startswith(WORKSPACE_PREFIX) or work.is_relative_to(native.smoke.ROOT):
        raise ValueError('Use run_routing_intermediate_stops_test.py in its external temporary workspace.')
    report = dict(status='failed', queries=[], native_queries_attempted=0, networks_attempted=0,
        walking_queries_attempted=0, scenario_copies_attempted=0, controls_read=0,
        fallback_queries_attempted=0, native_transit_router_modified=False,
        fixed_artificial_access_egress_costs=False, explicit_egress_pad_seconds=60,
        interstop_transfer_model='unchanged_native_street_transfers', physical_transfer_model='none_one_ride_only',
        selection_policy=list(adapter.SELECTION_POLICY))
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always')
        try:
            execute(work, report)
        except Exception as error:
            report['error'] = f'{type(error).__name__}: {error}'
            traceback.print_exc()
        report['warnings'] = sorted({str(item.message) for item in caught})
    with (work / 'worker-result.json').open('x', encoding='utf-8') as output:
        json.dump(report, output, ensure_ascii=False, allow_nan=False)
    return int(report['status'] != 'completed')


if __name__ == '__main__':
    raise SystemExit(main())
