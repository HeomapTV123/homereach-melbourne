"""Replay private-network retries against the original eight synthetic timetables.

The first search determines which service instance may be excluded. No retry
ledger is trusted. Reconstruct the surviving schedules and compacted indices
from the original projection, then check the new native and physical paths.
"""
from __future__ import annotations

import hashlib

import routing_alternatives_oracle as prior
import routing_boarding_boundary_native as boundary


native, four_stop, chronology = prior.native, prior.four_stop, prior.chronology
_equal, _require = four_stop._equal, four_stop._require
CASES = tuple(case for case in native.CASES if not case["id"].endswith("_retry"))
ISOLATION = {
    "control_phases": ["before_copy", "private_ready", "after_retry"],
    "base_network_retained": True, "distinct_network": True, "distinct_transit_layer": True,
    "shared_edge_store": True, "shared_vertex_store": True, "shared_first_pattern": True,
    "distinct_second_pattern": True, "shared_surviving_schedules": True,
    "base_catalog_unchanged": True, "base_transfers_unchanged": True,
    "private_catalog_unchanged": True, "private_transfers_unchanged": True,
}


def _scope(report):
    _require(report.get("status") in ("completed", "passed") and report.get("problems", []) == []
             and "error" not in report and "retry_triggers" not in report, "Incomplete isolation experiment.")
    expected = {
        "networks_attempted": 8, "scenario_copies_attempted": 4, "queries_attempted": 12,
        "native_queries_attempted": 24, "walking_queries_attempted": 48, "control_queries_attempted": 12,
        "itinerary_mode": "isolated_legs", "transit_itinerary_serialization_used": True,
        "native_transit_router_modified": False, "fixed_artificial_access_egress_costs": False,
        "explicit_egress_pad_seconds": 60, "interstop_transfer_model": "unchanged_native_street_transfers",
        "physical_transfer_model": "interstop_B_IN_to_B_OUT_native_street_walk",
        "boarding_model": "post_serialization_whole_query",
        "retry_model": "private_r5_remove_trips_scenario_copy",
        "request_source_sha256": four_stop.reviewed.REQUEST_SOURCE_SHA256,
        "transfer_source_sha256": four_stop.TRANSFER_SOURCE_SHA256,
    }
    for key, value in expected.items():
        _equal(report.get(key), value, "Query isolation scope " + key)
    names = [case["id"] for case in CASES]
    _require(type(report["queries"]) is list and len(report["queries"]) == len(names)
             and type(report["projections"]) is dict and set(report["projections"]) == set(names)
             and type(report["retries"]) is list and len(report["retries"]) == 4,
             "Expected eight original timetables and four private retries.")
    lifecycle = {
        "schema_version": 1, "stage": "synthetic_query_isolation", "synthetic_fixture_only": True,
        "real_project_datasets_read": 0, "melbourne_journeys_computed": 0, "routing_ready": False,
        "production_correction": False, "date_service_projection_used": True,
        "fixed_fixture_walking_correction": True, "temporary_workspace_created": True,
        "temporary_workspace_removed": True, "protected_inputs_unchanged": True,
        "case_definitions": [{"id": key, "projection_key": key, "family": "alternatives",
                              "civil_departure": four_stop.CIVIL} for key in names],
    }
    if lifecycle.keys() & report.keys() or report["status"] == "passed":
        for key, value in lifecycle.items():
            _equal(report.get(key), value, "Parent scope " + key)
    _runtime(report)


def _runtime(report):
    engine = report["engine"]
    for key, value in {
        "r5py": "1.1.7", "sha256": four_stop.ENGINE_SHA256, "jvm_started": True,
        "classpath_verified": True, "temporary_directory_verified": True, "python_routing_jobs": 1,
        "default_configuration_files": [],
        "python_guard_scope": "Python file mutations and socket operations; not a Java/native sandbox",
    }.items():
        _equal(engine[key], value, "Engine " + key)
    _require(type(engine["java_version"]) is str and engine["java_version"].startswith("21.")
             and type(engine["max_heap_bytes"]) is int and 0 < engine["max_heap_bytes"] <= 1024 ** 3
             and type(engine["rasterio_imported"]) is str and engine["rasterio_imported"],
             "Invalid JVM or rasterio evidence.")
    four_stop.reviewed._global_corrections(report, engine)
    queries = report["queries"] + [item["query"] for item in report["retries"]]
    rows = sum(len(query["rows"]) for query in queries)
    _equal(report["itinerary_adapter"]["legs_snapshotted"], rows, "All original leg snapshots")
    # Four WALK controls and two endpoint searches per itinerary query.
    # Each independent passenger control needs two endpoint searches only.
    controls = report["control_queries_attempted"]
    searches = len(queries) * 6 + rows // 5 + controls * 2
    origin = report["walking_correction"]["origin"]
    for key in ("routers_created", "origins_initialized", "states_registered"):
        _equal(origin[key], searches, "WALK " + key)
    _equal(origin["reverse_states_rebuilt"], (len(queries) + controls) * 2, "Reverse WALK states")
    _equal(report["walking_correction"]["geometry"]["segments_constructed"], searches, "WALK segments")


def _retry_observation(query, case, survivors, references, digest):
    """Check one actual R5 retry using the original feed prefix and original clock."""
    calendar = native.service_case(case)
    native._query(query, case)
    services, stops, schedules = native._catalog(query, case, survivors)
    transfers, walks, _, seconds = boundary._walking(query, stops, calendar, references)
    first, *others = survivors
    arrival = first["projected_arrivals"][1]
    native_seconds = transfers["INTERSTOP_B_IN", "INTERSTOP_B_OUT"] // 1000
    intervals = [ride["projected_departures"][0] - arrival for ride in others]
    chosen = next((i for i, interval in enumerate(intervals) if interval > native_seconds + 60), None)
    selected = others[chosen] if chosen is not None else None
    interval = intervals[chosen if selected else 0]
    # The older four-stop chain and leg validators use a single BC label.
    # Alias that label only in their view, preserving the actual projected ID.
    instances = {first["projected_trip_id"]: first}
    view = {(0, 0): schedules[0, 0]}
    if selected:
        instances[selected["projected_trip_id"]] = dict(selected, original_trip_id="INTERSTOP_BC")
        view[1, chosen] = schedules[1, chosen]
    rides = ["INTERSTOP_AB", "INTERSTOP_BC"] if selected else []
    samples, departures = four_stop._native(
        query, dict(calendar, expected_trip_ids=rides), stops, view, instances, services, walks, transfers)
    boundary._native_schema(query["native_control"])
    info = {
        "instances": instances, "schedules": view, "walks": walks, "transfers": transfers,
        "native_departures": departures, "native_gap_seconds": interval - native_seconds,
        "physical_gap_seconds": interval - seconds, "selected_trip_id": selected["original_trip_id"] if selected else None,
    }
    detail = prior._physical(query, case, info, references, digest)
    return dict(detail, id=case["id"], status="passed", native_sample_count=samples,
                native_path_count=len(departures), selected_trip_id=info["selected_trip_id"],
                scheduled_gaps_seconds=[t - seconds for t in intervals],
                selected_gap_seconds=interval - seconds if selected else None)


def _retry(item, case, original, first, active, references, digest):
    boundary._fields(item, ("id", "excluded_scoped_trip_id", "query", "controls", "isolation"), "private retry")
    _equal(item["id"], case["id"], "Refused query")
    _equal(item["isolation"], ISOLATION, "Network sharing and control phases")
    removed, = [ride for ride in active[1:] if ride["original_trip_id"] == first["selected_trip_id"]]
    scoped = f'projected-{case["id"]}.gtfs:' + removed["projected_trip_id"]
    _equal(item["excluded_scoped_trip_id"], scoped, "Feed-qualified refused service instance")
    survivors = [ride for ride in active if ride["projected_trip_id"] != removed["projected_trip_id"]]
    query = item["query"]
    detail = _retry_observation(query, case, survivors, references, digest)
    _equal(prior._sample_times(query), prior._sample_times(original), "Paired departure grid")
    for key in ("street_transfers_before", "walking_controls", "clock_alignment"):
        _equal(query[key], original[key], "Preserved " + key)
    controls = item["controls"]
    _require(type(controls) is list and len(controls) == 3, "Missing a base-network passenger control.")
    counts = [_control(control, original) for control in controls]
    _require(all(type(count) is int and count > 0 for count in counts), "Control lost the excluded trip.")
    _equal(controls[1:], [controls[0], controls[0]], "Passenger controls before, during and after retry")
    return dict(detail, controls_checked=len(controls), control_paths_using_excluded_trip=sum(counts))


def _decision(first, final, query, active):
    """Recover the best physical arrival from *every* active original connection."""
    walk = query["walking_controls"][2]["rows"][0]["travel_time_seconds"]
    ready = active[0]["projected_arrivals"][1] + walk
    feasible = [ride for ride in active[1:] if ride["projected_departures"][0] > ready + 60]
    best = min(feasible, key=lambda ride: ride["projected_arrivals"][1], default=None)
    retried = first["outcome"] == "rejected"
    if best:
        _equal(final["outcome"], "accepted", "Physically feasible journey")
        _equal(final["selected_trip_id"], best["original_trip_id"], "Best physical arrival")
        _equal(final["accepted_options"], first["native_path_count"], "All original departures covered")
        outcome = "recovered" if retried else "accepted_first_search"
    else:
        _equal(final["outcome"], "no_native_path", "Exhausted private retry")
        _equal(final["accepted_options"], 0, "No invented journeys")
        outcome = "no_feasible_connection"
    return {"id": first["id"], "first_trip_id": first["selected_trip_id"], "retried": retried,
            "outcome": outcome, "selected_trip_id": final["selected_trip_id"],
            "boarding_time": best["civil_departures"][0] if best else None, "options": final["accepted_options"]}


def _decisions(report, diagnostics, references, digest):
    decisions, retries = [], []
    for case, query, first in zip(CASES, report["queries"], diagnostics, strict=True):
        ledger = report["projections"][case["id"]]
        active = [ride for ride in ledger["instances"] if ride["active"]]
        final = first
        if first["outcome"] == "rejected":
            item = report["retries"][len(retries)]
            final = _retry(item, case, query, first, active, references, digest)
            retries.append(final)
        decisions.append(_decision(first, final, query, active))
    _equal(len(retries), 4, "One private retry per complete physical refusal")
    return decisions, retries


def validate_isolation(report: dict) -> list[str]:
    """Recompute journey choices, isolation and all counters from retained observations."""
    if type(report) is not dict:
        return ["Expected a query isolation report object."]
    problems, diagnostics, decisions, retries = [], [], [], []
    try:
        _scope(report)
        references = four_stop.walking_references()
        source = chronology.ROOT / chronology.ADAPTER_SOURCE_PATH
        digest = hashlib.sha256(source.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
        for case, query in zip(CASES, report["queries"], strict=True):
            detail = prior._case(case, query, report["projections"][case["id"]], references, digest)
            diagnostics.append(detail)
            problems.extend(case["id"] + ": " + p for p in detail["problems"])
        if not problems:
            decisions, retries = _decisions(report, diagnostics, references, digest)
    except prior.ERRORS as error:
        problems.append("Query isolation experiment: " + str(error))
    report.update(case_diagnostics=diagnostics, retry_diagnostics=retries, decisions=decisions,
                  query_isolation_verified=not problems and len(decisions) == len(CASES),
                  retries_checked=len(retries), controls_checked=sum(r["controls_checked"] for r in retries),
                  control_paths_using_excluded_trip=sum(r["control_paths_using_excluded_trip"] for r in retries),
                  recovered_options=sum(d["options"] for d in decisions if d["outcome"] == "recovered"),
                  no_feasible_cases=sum(d["outcome"] == "no_feasible_connection" for d in decisions))
    for name, key in (("cases_passed", "status"), ("native_cases_passed", "native_status"),
                      ("physical_cases_passed", "physical_status")):
        report[name] = sum(d[key] == "passed" for d in diagnostics)
    for name, key in (("native_samples", "native_sample_count"), ("native_paths", "native_path_count"),
                      ("options_checked", "options_checked"), ("accepted_options", "accepted_options"),
                      ("rejected_options", "rejected_options")):
        report[name] = sum(d.get(key, 0) for d in diagnostics + retries)
    return problems


def _direct_chain(start, schedule):
    """Independently reconstruct all three states of the second passenger's journey."""
    walk = {"pattern": -1, "trip": -1, "round": 0, "access_mode": "WALK"}
    return [
        dict(walk, stop=2, time=start + 12, board_time=-1, board_stop_position=-1,
             alight_stop_position=-1, egress_mode=None),
        {"stop": 3, "pattern": 1, "trip": schedule["trip_index"], "round": 1,
         "time": schedule["arrivals"][1], "board_time": schedule["departures"][0],
         "board_stop_position": 0, "alight_stop_position": 1, "access_mode": "WALK", "egress_mode": None},
        dict(walk, stop=-1, time=schedule["arrivals"][1] + 12, board_time=0, board_stop_position=0,
             alight_stop_position=0, egress_mode="WALK"),
    ]


def _control(control, original):
    """Test an independent passenger against the full, already verified base schedule."""
    from datetime import datetime, timedelta

    preserved = ("network_timezone", "native_catalog_before", "native_catalog_after", "street_transfers_before",
                 "street_transfers_after", "active_service_bits", "walking_index", "walking_limits")
    boundary._fields(control, (*preserved, "walks_before", "walks_after", "native_control"), "base control")
    for field in preserved:
        _equal(control[field], original[field], "Base passenger " + field)
    request = dict(four_stop.request_spec(), from_lon=0.0181, from_time=91250, to_time=91610, max_rides=1)
    endpoint = original["clock_alignment"]["requests"][0]["endpoint_walks_before"]
    identity = {"mode": "WALK", "stop_id": "INTERSTOP_B_OUT", "stop_index": 2}
    geometry = {"type": "LineString", "coordinates": [[0.0181, 0.018], [0.018, 0.018]]}
    walks = {
        "costs": {"access": [dict(identity, seconds=12)], "egress": endpoint["costs"]["egress"]},
        "paths": {"access": [dict(identity, travel_time_seconds=12.0, distance_m=11.1, geometry=geometry)],
                  "egress": endpoint["paths"]["egress"]},
    }
    for field in ("walks_before", "walks_after"):
        _equal(control[field], walks, "Second passenger endpoint paths and costs")
    schedules = original["native_catalog_before"]["schedules"][1:]
    first_ride = original["native_catalog_before"]["schedules"][0]
    ready = first_ride["arrivals"][1] + original["walking_controls"][2]["rows"][0]["travel_time_seconds"]
    refused, = [s for s in schedules if s["departures"][0] == ready + 60]
    samples, retained = [], 0
    # R5's pinned sampler uses the same offsets for these equal-width windows.
    # Require even the later departures where the second passenger has no bus.
    for offset in prior._sample_times(original):
        start = offset - 90000 + request["from_time"]
        civil = datetime(2026, 10, 13) + timedelta(seconds=start)
        feasible = [s for s in schedules if s["departures"][0] > start + 12 + 60]
        chosen = min(feasible, key=lambda s: s["arrivals"][1], default=None)
        samples.append({"departure_seconds": start, "derived_civil_departure": civil.isoformat(),
                        "chains": [_direct_chain(start, chosen)] if chosen else []})
        retained += int(chosen is refused)
    _equal(control["native_control"], {
        "request": request, "request_after": request, "costs_before": walks["costs"], "costs_after": walks["costs"],
        "active_services": [0, 1], "samples": samples,
    }, "Complete native passenger control")
    _require(retained > 0, "Second passenger did not catch the refused bus.")
    return retained
