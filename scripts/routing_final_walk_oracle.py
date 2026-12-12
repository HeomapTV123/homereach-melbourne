"""Rebuild all feasible journeys from the fixed timetable and measured walk lengths.

The original Python table is an observation. It may omit a faster native option.
The two single-service calendars provide independent, complete three-leg witnesses.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from math import ceil

import routing_interstop_transfer_oracle as prior


_equal, _require = prior._equal, prior._require
STOPS = tuple(prior.STOPS)
ACTIVE = {"both": [0, 1], "local_only": [1], "express_only": [0]}
ROUTES = ("EXPRESS", "LOCAL")
CLOCKS = ([29100, 29340], [29040, 29220, 29400])
INDICES = ([3, 0], [3, 2, 1])
# Reviewed millimetres along the same 666799 mm A to B_IN street edge.
SPLITS = {0.009266: 362878, 0.00927: 363323, 0.009275: 363878}
OFFSETS = (4, 11, 16, 20, 27, 31, 39, 43, 50, 55, 62, 69, 77, 81, 88, 96, 103, 111, 117, 121,
           127, 130, 136, 144, 151, 157, 162, 168, 171, 178, 184, 189, 192, 197, 201, 205, 213, 221,
           229, 233, 241, 247, 254, 257, 263, 267, 270, 276, 282, 288, 296, 301, 305, 312, 320, 327, 334, 342, 349, 357)
TOTALS = ("both_reachable_samples", "stop_only_mistakes", "destination_ties", "no_path_samples",
          "final_options", "python_slower_options", "python_tie_break_differences", "omitted_native_options")


def _expect(obj, **fields):
    for key, value in fields.items():
        _equal(obj[key], value, key)


def _scope(report):
    _require(report.get("status") in ("completed", "passed") and not report.get("problems", [])
             and "error" not in report, "Worker did not complete cleanly.")
    _expect(report, native_queries_attempted=9, native_transit_router_modified=False,
            fixed_artificial_access_egress_costs=False, explicit_egress_pad_seconds=60,
            request_source_sha256=prior.reviewed.REQUEST_SOURCE_SHA256)
    if report["status"] == "passed" or "stage" in report:
        _expect(report, schema_version=1, stage="synthetic_final_walk", synthetic_fixture_only=True,
                real_project_datasets_read=0, melbourne_journeys_computed=0, routing_ready=False,
                production_correction=False, date_service_projection_used=False,
                fixed_fixture_walking_correction=True, temporary_workspace_created=True,
                temporary_workspace_removed=True, protected_inputs_unchanged=True, problems=[])
    engine = report["engine"]
    _expect(engine, r5py="1.1.7", sha256=prior.ENGINE_SHA256, jvm_started=True, classpath_verified=True,
            temporary_directory_verified=True, python_routing_jobs=1, default_configuration_files=[])
    _require(str(engine["java_version"]).startswith("21.") and type(engine["max_heap_bytes"]) is int
             and 0 < engine["max_heap_bytes"] <= 1024 ** 3, "Unexpected JVM or heap.")
    prior.reviewed._global_corrections(report, engine)
    _expect(report["itinerary_adapter"], legs_snapshotted=927)
    _expect(report["walking_correction"]["geometry"], segments_constructed=27)
    _expect(report["walking_correction"]["origin"], routers_created=18, origins_initialized=18,
            states_registered=27, reverse_states_rebuilt=18)
    _equal([network["id"] for network in report["networks"]], list(ACTIVE), "Three calendars")


def _network(item):
    key = item["id"]
    prefix = key + ".gtfs:"
    catalog = {
        "stops": [dict(stop_index=i, stop_id=s, scoped_stop_id=prefix+s) for i, s in enumerate(STOPS)],
        "services": [dict(service_code=i, service_id=r) for i, r in enumerate(ROUTES)],
        "schedules": [dict(pattern_index=i, trip_index=0, route_id=r, scoped_trip_id=prefix+r, trip_id=r,
                           service_code=i, stop_indices=INDICES[i], stop_ids=[STOPS[j] for j in INDICES[i]],
                           arrivals=CLOCKS[i], departures=CLOCKS[i], frequency_based=False)
                      for i, r in enumerate(ROUTES)],
    }
    transfers = [dict(stop_index=i, stop_id=s, transfers=[
        dict(to_stop_index=j, to_stop_id=STOPS[j], distance_mm=666799) for j in targets])
        for i, (s, targets) in enumerate(zip(STOPS, ((1,), (2, 0), (1,), ()), strict=True))]
    _expect(item, network_timezone="Australia/Melbourne", active_service_bits=ACTIVE[key],
            native_catalog_before=catalog, native_catalog_after=catalog,
            street_transfers_before=transfers, street_transfers_after=transfers)
    index = item["walking_index"]
    graph = "4d88bd70279ddc775dad1081d5f9e7c05ab2928d092438e4ad4b0aadc78b04df"
    _expect(index, name="homereach_four_stop_interstop_spatial_index", version=1,
            graph_sha256_before=graph, graph_sha256_after=graph, engine_sha256=prior.ENGINE_SHA256,
            fixture_xml_sha256=prior.REFERENCE_XML_SHA256, vertex_count=53, directed_edge_count=176,
            street_pairs=84, connector_pairs=4, linked_stop_vertices=dict(zip(STOPS, range(49, 53))),
            coverage_after={"edge_points_checked": 420, "missing_edge_candidates": 0},
            applied=True, restored=True, network_unchanged=True)
    _equal([q["destination_lon"] for q in item["queries"]], list(SPLITS), "Ordered destinations")


def _stamp(seconds):
    return (datetime(2026, 10, 13) + timedelta(seconds=seconds)).isoformat()


def _line(*xs):
    return {"type": "LineString", "coordinates": [[x, 0.018] for x in xs]}


def _walks(x):
    costs, paths = {"access": [], "egress": []}, {"access": [], "egress": []}
    for i, length, shape in ((3, 11254, _line(0.0299, 0.03)), (0, SPLITS[x], _line(0.006, x)),
                             (1, 666799 - SPLITS[x], _line(0.012, x))):
        role = "access" if i == 3 else "egress"
        identity = dict(mode="WALK", stop_id=STOPS[i], stop_index=i)
        seconds = ceil(length / 1000)
        costs[role].append(dict(identity, seconds=seconds))
        paths[role].append(dict(identity, travel_time_seconds=float(seconds), distance_m=length/1000, geometry=shape))
    return dict(costs=costs, paths=paths)


def _chain(start, i, walk):
    times = CLOCKS[i]
    foot = dict(pattern=-1, trip=-1, round=0, access_mode="WALK")
    return [
        dict(foot, stop=3, time=start+12, board_time=-1, board_stop_position=-1, alight_stop_position=-1,
             egress_mode=None),
        dict(stop=i, pattern=i, trip=0, round=1, time=times[-1], board_time=times[0], board_stop_position=0,
             alight_stop_position=len(times)-1, access_mode="WALK", egress_mode=None),
        dict(foot, stop=-1, time=times[-1]+walk, board_time=0, board_stop_position=0, alight_stop_position=0,
             egress_mode="WALK"),
    ]


def _legs(rows, option, start, i, paths):
    """Check complete access, bus and final walk, including the one-minute pad exactly once."""
    departure, arrival = CLOCKS[i][0], CLOCKS[i][-1]
    for segment, leg in enumerate(rows):
        fixed = dict(from_id="synthetic_origin", to_id="synthetic_destination", option=option,
                     segment=segment, geometry_nonempty=True)
        if segment == 1:
            distance = leg["distance_m"]
            _require(prior._finite(distance) and abs(distance - (2674.2445433, 2005.6778961)[i]) < 1e-6,
                     "Unexpected bus distance.")
            expected = dict(fixed, mode="BUS", agency_id="INTERSTOP", route_id=ROUTES[i],
                            start_stop_id=STOPS[3], end_stop_id=STOPS[i], distance_m=distance,
                            departure_time=_stamp(departure), travel_time_seconds=float(arrival-departure),
                            wait_time_seconds=float(departure-start-12),
                            geometry=_line(*(0.03, 0.024, 0.018, 0.012, 0.006)[:5-i]))
        else:
            path = paths["access"][0] if segment == 0 else paths["egress"][i]
            expected = dict(fixed, mode="WALK", agency_id=None, route_id=None, start_stop_id=None,
                            end_stop_id=None, departure_time=_stamp(start if segment == 0 else arrival+60),
                            travel_time_seconds=path["travel_time_seconds"], wait_time_seconds=0.0,
                            distance_m=path["distance_m"], geometry=path["geometry"])
        _equal(leg, expected, "Serialized leg")


def _options(rows, feasible, paths):
    reachable = {_stamp(start): start for start, rides in feasible.items() if rides}
    _require(type(rows) is list and len(rows) == 3*len(reachable), "Incomplete Python options.")
    result = {}
    for offset in range(0, len(rows), 3):
        group = rows[offset:offset+3]
        start = reachable.pop(group[0]["departure_time"])
        i = ROUTES.index(group[1]["route_id"])
        _require(i in feasible[start], "Python selected a missing or unboardable service.")
        _legs(group, offset//3, start, i, paths)
        result[start] = (i, offset//3)
    return result


def _query(key, query, walks, ends):
    control = query["native_control"]
    request = dict(prior.request_spec(), from_time=28800, to_time=29160, from_lon=0.0299,
                   to_lon=query["destination_lon"], max_rides=1)
    _expect(query, access_limit_seconds=300, egress_limit_seconds=420, walks_before=walks, walks_after=walks)
    _expect(control, request=request, request_after=request, costs_before=walks["costs"],
            costs_after=walks["costs"], active_services=ACTIVE[key])
    names = [key + ".gtfs:" + r for r in ROUTES]
    feasible, decisions = {}, []
    for offset, sample in zip(OFFSETS, control["samples"], strict=True):
        start = 28800 + offset
        rides = [i for i in ACTIVE[key] if start + 12 + 60 < CLOCKS[i][0]]
        feasible[start] = rides
        chains = [_chain(start, i, walks["costs"]["egress"][i]["seconds"]) for i in rides]
        _expect(sample, departure_seconds=start, derived_civil_departure=_stamp(start))
        _equal(sorted(sample["chains"], key=lambda c: c[1]["pattern"]), chains, "All feasible paths")
        # On equal end times prefer the earlier departure, even if its terminal is reached later.
        winner = min(rides, key=lambda i: (ends[i], CLOCKS[i][0]), default=None)
        first = min(rides, key=lambda i: CLOCKS[i][-1], default=None)
        decisions.append(dict(departure_seconds=start, by_stop=names[first] if rides else None,
                              by_destination=names[winner] if rides else None,
                              arrival_with_pad=ends[winner] if rides else None))
    _equal(query["decisions"], decisions, "Stop and destination choices")
    return _options(query["rows"], feasible, walks["paths"])


def _compare(x, queries):
    walks = _walks(x)
    lengths = [r["seconds"] for r in walks["costs"]["egress"]]
    ends = [times[-1] + 60 + length for times, length in zip(CLOCKS, lengths, strict=True)]
    both, local, express = [_query(key, q, walks, ends) for key, q in zip(ACTIVE, queries, strict=True)]
    _require(set(both) == set(local) | set(express), "Combined reachability differs from controls.")
    shared = set(local) & set(express)
    # Link each combined native winner to a complete independently serialized control.
    # Never manufacture missing legs by mixing services or editing the raw Python table.
    choices, slower, ties = [], 0, 0
    for start, (original, _) in sorted(both.items()):
        available = [(ends[i], CLOCKS[i][0], i, control[start][1])
                     for i, control in enumerate((express, local)) if start in control]
        end, _, winner, option = min(available)
        slower += int(ends[original] > end)
        ties += int(ends[original] == end and original != winner)
        choices.append(dict(departure_seconds=start, control=ROUTES[winner].lower() + "_only",
                            option=option, destination_arrival=_stamp(end)))
    return dict(destination_lon=x, express_walk_seconds=lengths[0], local_walk_seconds=lengths[1],
                both_reachable_samples=len(shared), stop_only_mistakes=len(shared) if ends[0] > ends[1] else 0,
                destination_ties=len(shared) if ends[0] == ends[1] else 0, no_path_samples=len(OFFSETS)-len(both),
                final_options=len(choices), python_slower_options=slower, python_tie_break_differences=ties,
                omitted_native_options=len(local)+len(express)-len(both), selected_controls=choices)


def validate_final_walk(report):
    """Validate all calendars and recompute the combined decisions without importing the worker."""
    if type(report) is not dict:
        return ["Expected a final walk report object."]
    diagnostics, problems = [], []
    try:
        _scope(report)
        for item in report["networks"]:
            _network(item)
        queries = [item["queries"] for item in report["networks"]]
        for x, *group in zip(SPLITS, *queries, strict=True):
            diagnostics.append(_compare(x, group))
    except prior.ERRORS as error:
        problems.append("Final walk validation failed. " + str(error))
    report.update(final_walk_verified=not problems, cases_passed=len(diagnostics), case_diagnostics=diagnostics)
    for field in TOTALS:
        report[field] = sum(item[field] for item in diagnostics)
    return problems
