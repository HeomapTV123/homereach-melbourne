"""Reconstruct every feasible option on the combined four-stop calendar.

Only the native chain order may vary. Candidate positions, complete three-leg
groups and winning references are derived from the frozen schedule and walks.
"""
from __future__ import annotations

import routing_final_walk_oracle as prior
from routing_interstop_chronology_oracle import UPSTREAM_SOURCE_SHA256


_expect, _equal, _require = prior._expect, prior._equal, prior._require
TRIPS = tuple("both.gtfs:" + route for route in prior.ROUTES)
TOTALS = ("native_samples", "candidate_options", "candidate_legs", "dual_samples",
          "no_path_samples", "final_options", "local_selected", "express_selected",
          "time_improvements", "ties")


def _scope(report):
    _require(report["status"] in ("completed", "passed") and "error" not in report,
             "Worker did not complete cleanly.")
    _equal(report.get("problems", []), [], "Worker problems")
    _expect(report, native_queries_attempted=3, single_service_searches=0,
            native_transit_router_modified=False, fixed_artificial_access_egress_costs=False,
            explicit_egress_pad_seconds=60, serializer_source_sha256=UPSTREAM_SOURCE_SHA256,
            request_source_sha256=prior.prior.reviewed.REQUEST_SOURCE_SHA256)
    if report["status"] == "passed" or "stage" in report:
        _expect(report, status="passed", stage="synthetic_all_paths", schema_version=1,
                synthetic_fixture_only=True, real_project_datasets_read=0, melbourne_journeys_computed=0,
                routing_ready=False, production_correction=False, date_service_projection_used=False,
                fixed_fixture_walking_correction=True, protected_inputs_unchanged=True,
                temporary_workspace_created=True, temporary_workspace_removed=True, problems=[],
                input_fingerprints_verified=True, source_fingerprints_verified=True)
    engine = report["engine"]
    _expect(engine, r5py="1.1.7", sha256=prior.prior.ENGINE_SHA256, jvm_started=True,
            classpath_verified=True, temporary_directory_verified=True, python_routing_jobs=1,
            default_configuration_files=[])
    _require(type(engine["java_version"]) is str and engine["java_version"].startswith("21.")
             and type(engine["max_heap_bytes"]) is int and 0 < engine["max_heap_bytes"] <= 1024 ** 3,
             "Unexpected JVM or heap.")
    prior.prior.reviewed._global_corrections(report, engine)
    _expect(report["itinerary_adapter"], legs_snapshotted=585)
    _expect(report["walking_correction"]["geometry"], segments_constructed=9)
    _expect(report["walking_correction"]["origin"], routers_created=6, origins_initialized=6,
            states_registered=9, reverse_states_rebuilt=6)
    networks = report["networks"]
    _require(type(networks) is list and len(networks) == 1, "Expected only the combined calendar.")
    network = networks[0]
    _expect(network, id="both")
    _require(type(network["queries"]) is list, "Expected a list of destination queries.")
    prior._network(network)
    return network["queries"]


def _native_samples(query, longitude, walks):
    request = dict(prior.prior.request_spec(), from_time=28800, to_time=29160,
                   from_lon=0.0299, to_lon=longitude, max_rides=1)
    _expect(query, walks_before=walks, walks_after=walks, access_limit_seconds=300,
            egress_limit_seconds=420, order_invariant=True)
    control = query["native_control"]
    samples = control["samples"]
    _require(type(samples) is list, "Expected a list of native departures.")
    _equal(control, dict(request=request, request_after=request, costs_before=walks["costs"],
                         costs_after=walks["costs"], active_services=[0, 1], samples=samples),
           "Combined native request")
    return samples


def _boardable(sample, start, lengths):
    # The passenger must reach C strictly more than a minute before boarding.
    rides = [i for i, times in enumerate(prior.CLOCKS) if start + 12 + 60 < times[0]]
    chains = sample["chains"]
    _require(type(chains) is list and len(chains) == len(rides), "Unexpected native path count.")
    _equal(sample, dict(departure_seconds=start, derived_civil_departure=prior._stamp(start),
                        chains=chains), "Native departure")
    expected = [prior._chain(start, i, lengths[i]) for i in rides]
    _equal(sorted(chains, key=lambda chain: chain[1]["pattern"]), expected, "Feasible native chains")
    return sorted(rides, key=lambda i: (prior.CLOCKS[i][0], TRIPS[i]))


def _query(longitude, query):
    walks = prior._walks(longitude)
    lengths = [leg["seconds"] for leg in walks["costs"]["egress"]]
    ends = [times[-1] + length + 60 for times, length in zip(prior.CLOCKS, lengths, strict=True)]
    samples = _native_samples(query, longitude, walks)
    rows = query["rows"]
    _require(type(rows) is list, "Expected a list of serialized candidate legs.")
    candidates, decisions = [], []
    dual = 0
    for offset, sample in zip(prior.OFFSETS, samples, strict=True):
        start = 28800 + offset
        rides = _boardable(sample, start, lengths)
        dual += int(len(rides) == 2)
        available = {}
        for i in rides:
            option = len(candidates)
            group = rows[3 * option:3 * option + 3]
            _require(len(group) == 3, "Incomplete candidate leg group.")
            prior._legs(group, option, start, i, walks["paths"])
            available[i] = dict(option=option, departure_seconds=start,
                                scoped_trip_id=TRIPS[i], arrival_with_pad=ends[i])
            candidates.append(available[i])
        # Equal arrivals favour the earlier boarding, then the scoped trip ID.
        winner = min(rides, key=lambda i: (ends[i], prior.CLOCKS[i][0], TRIPS[i]), default=None)
        decisions.append(available[winner] if rides else dict(
            option=None, departure_seconds=start, scoped_trip_id=None, arrival_with_pad=None))
    _require(len(rows) == 3 * len(candidates), "Unexpected extra candidate legs.")
    _equal(query["candidates"], candidates, "Ordered candidate identities and arrivals")
    _equal(query["decisions"], decisions, "Winning candidate references")
    selected = [d["scoped_trip_id"] for d in decisions if d["option"] is not None]
    return dict(destination_lon=longitude, express_walk_seconds=lengths[0], local_walk_seconds=lengths[1],
                native_samples=len(samples), candidate_options=len(candidates), candidate_legs=len(rows),
                dual_samples=dual, no_path_samples=len(samples)-len(selected), final_options=len(selected),
                local_selected=selected.count(TRIPS[1]), express_selected=selected.count(TRIPS[0]),
                time_improvements=dual if ends[1] < ends[0] else 0, ties=dual if ends[0] == ends[1] else 0)


def validate_all_paths(report):
    """Regenerate the summary and reject any missing, duplicated or misranked journey."""
    if type(report) is not dict:
        return ["Expected an all paths report object."]
    diagnostics, problems = [], []
    try:
        queries = _scope(report)
        for longitude, query in zip(prior.SPLITS, queries, strict=True):
            diagnostics.append(_query(longitude, query))
    except prior.prior.ERRORS as error:
        problems.append("All paths validation failed. " + str(error))
    report.update(all_paths_verified=not problems, cases_passed=len(diagnostics), case_diagnostics=diagnostics)
    for field in TOTALS:
        report[field] = sum(case[field] for case in diagnostics)
    return problems
