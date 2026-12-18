"""Validate the original route choice, then each bounded exclusion retry offline.

Native selection, physical boarding, and the final journey are different
claims. Recompute each from the retained observations. The final choice must
be a real accepted option on the original departure grid, tied to an active
trip of the original timetable. A scheduled later bus alone is insufficient.
"""
from __future__ import annotations

import hashlib

import routing_alternatives_native as native
import routing_boarding_boundary_oracle as boundary
import routing_interstop_chronology_oracle as chronology
import routing_interstop_transfer_oracle as four_stop


_equal, _require = four_stop._equal, four_stop._require
ERRORS = (*boundary.ERRORS, AttributeError)


def _scope(report):
    _require(report.get("status") in ("completed", "passed") and report.get("problems", []) == []
             and "error" not in report, "Incomplete alternative search.")
    count = len(native.CASES)
    expected = {
        "networks_attempted": count, "queries_attempted": count, "native_queries_attempted": count,
        "walking_queries_attempted": 4 * count, "itinerary_mode": "isolated_legs",
        "transit_itinerary_serialization_used": True, "native_transit_router_modified": False,
        "fixed_artificial_access_egress_costs": False, "explicit_egress_pad_seconds": 60,
        "interstop_transfer_model": "unchanged_native_street_transfers",
        "physical_transfer_model": "interstop_B_IN_to_B_OUT_native_street_walk",
        "boarding_model": "post_serialization_whole_query",
        "retry_model": "one_fresh_synthetic_network_excluding_refused_trip",
        "request_source_sha256": four_stop.reviewed.REQUEST_SOURCE_SHA256,
        "transfer_source_sha256": four_stop.TRANSFER_SOURCE_SHA256,
    }
    for key, value in expected.items():
        _equal(report.get(key), value, "Alternatives scope " + key)
    names = [c["id"] for c in native.CASES]
    _require(type(report["queries"]) is list and len(report["queries"]) == count
             and type(report["projections"]) is dict and set(report["projections"]) == set(names),
             "Incomplete query or projection inventory.")
    # The isolated worker lacks lifecycle fields. A retained parent report
    # must include all of them, even during replay with status reset.
    lifecycle = {
        "schema_version": 1, "stage": "synthetic_alternatives", "synthetic_fixture_only": True,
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
    rows = sum(len(q["rows"]) for q in report["queries"])
    _equal(report["itinerary_adapter"]["legs_snapshotted"], rows, "Original leg inventory")
    searches = count * 6 + rows // 5
    origin = report["walking_correction"]["origin"]
    for key in ("routers_created", "origins_initialized", "states_registered"):
        _equal(origin[key], searches, "WALK " + key)
    _equal(origin["reverse_states_rebuilt"], count * 2, "Reverse WALK searches")
    _equal(report["walking_correction"]["geometry"]["segments_constructed"], searches, "WALK segments")


def _physical(query, case, info, references, digest):
    """Check each serialized leg and bind it to the actual selected schedule."""
    audit = query["boarding_assessment"]
    raw = chronology._groups(query["rows"], "Original")
    copies = chronology._groups(audit["corrected_rows"], "Accepted")
    anchor = chronology._datetime(four_stop.ANCHOR)
    starts = [(chronology._datetime(g[0]["departure_time"]) - anchor).total_seconds() for g in raw]
    _require(sorted(starts) == info["native_departures"], "Original departures differ from native paths.")
    allowed = info["physical_gap_seconds"] > 60
    outcome = "no_native_path" if not raw else "accepted" if allowed else "rejected"
    _equal(len(copies), len(raw) if allowed else 0, "Whole-query physical acceptance")
    changes, refusals, bindings, elapsed = [], [], [], []
    fixed = {
        "case_id": case["id"], "outcome": outcome, "raw_options": len(raw),
        "native_transfer_seconds": chronology._native_duration(query),
        "upstream_source_sha256": chronology.UPSTREAM_SOURCE_SHA256, "chronology_source_sha256": digest,
        "original_trips_unchanged": True, "serialized_rows_match_cache": True,
        "planner_bindings_unchanged": True, "request_unchanged": True,
    }
    arrays = {"corrected_rows", "raw_leg_extras", "corrected_leg_extras", "modifications", "rejections"}
    _equal(set(audit), set(fixed) | arrays, "Boarding audit fields")
    for key, value in fixed.items():
        _equal(audit[key], value, "Boarding audit " + key)

    # The whole catalog was validated by inspect_case. The frozen extras
    # checker expects one schedule per route. Use only the selected schedules
    # for its feed identity check, retaining the real scoped trip IDs.
    catalog = dict(query["native_catalog_before"], schedules=list(info["schedules"].values()))
    for key, rows in (("raw", query["rows"]), ("corrected", audit["corrected_rows"])):
        chronology._extras(audit[key + "_leg_extras"], rows, key, catalog)
    control = query["walking_controls"][2]["rows"][0]
    calendar = native.service_case(case)
    context = (info["instances"], info["schedules"], references, info["walks"], info["transfers"])
    for i, group in enumerate(raw):
        for field in ("distance_m", "travel_time_seconds", "geometry"):
            _equal(group[2][field], control[field], "Transfer WALK " + field)
        for row in group:
            _require(all(float(row[key]).is_integer() for key in ("travel_time_seconds", "wait_time_seconds")),
                     "Serialized travel and waiting times must be integral seconds.")
            _equal(chronology._datetime(row["departure_time"]).isoformat(timespec="seconds"),
                   row["departure_time"], "Integral departure timestamp")
        _equal(group[2]["departure_time"], "2026-10-14T01:11:00", "Upstream WALK departure")
        _equal(group[2]["wait_time_seconds"], 59.0, "Upstream WALK wait")
        _equal(group[3]["wait_time_seconds"], float(info["native_gap_seconds"]), "Upstream BUS wait")
        ids, original, _, errors = four_stop._option(calendar, i, group, *context)
        _equal(errors, list(chronology.ORIGINAL_FAILURES), "Original timing defects")
        _equal(original["accounted_minus_elapsed_seconds"], 60.0, "Original timing overcount")
        if allowed:
            changes.append(chronology._modification(group, copies[i], fixed["native_transfer_seconds"]))
            after_ids, account, _, errors = four_stop._option(calendar, i, copies[i], *context)
            _equal(errors, [], "Corrected itinerary timing")
            _equal(after_ids, ids, "Preserved original services")
            _equal(account["elapsed_seconds"], original["elapsed_seconds"], "Preserved duration")
            elapsed.append(account["elapsed_seconds"])
        else:
            refusals.append({"option": i, "reason": boundary.SLACK_REASON})
        # Restore the true source ID after the shared single-trip checks.
        ids[1]["original_trip_id"] = info["selected_trip_id"]
        bindings.extend(ids)
    _equal(audit["modifications"], changes, "Complete correction inventory")
    _equal(audit["rejections"], refusals, "Complete refusal inventory")
    return {"outcome": outcome, "options_checked": len(raw), "accepted_options": len(copies),
            "rejected_options": len(refusals), "identity_bindings": bindings,
            "accepted_elapsed_range_seconds": [min(elapsed), max(elapsed)] if elapsed else None}


def _case(case, query, projection, references, digest):
    result = {"id": case["id"], "status": "failed", "native_status": "failed",
              "physical_status": "failed", "problems": []}
    try:
        info = native.inspect_case(query, projection, case, references)
        result.update(native_status="passed", native_sample_count=info["native_sample_count"],
                      native_path_count=len(info["native_departures"]), scheduled_gaps_seconds=list(case["gaps"]),
                      selected_trip_id=info["selected_trip_id"], selected_gap_seconds=info["selected_gap"])
        result.update(_physical(query, case, info, references, digest))
        result.update(status="passed", physical_status="passed")
    except ERRORS as error:
        result["problems"].append(str(error))
    return result


def _sample_times(query):
    return [sample["departure_seconds"] for sample in query["native_control"]["samples"]]


def _decisions(report, diagnostics):
    """Compare the selected journey with the best physical trip of the *first* feed."""
    by_id = {d["id"]: d for d in diagnostics}
    queries = {q["id"]: q for q in report["queries"]}
    results, triggers = [], []
    for name, first in by_id.items():
        if name.endswith("_retry"):
            continue
        original = report["projections"][name]["instances"]
        active = [r for r in original if r["active"]]
        walk = queries[name]["walking_controls"][2]["rows"][0]["travel_time_seconds"]
        arrival = active[0]["projected_arrivals"][1] + walk
        feasible = [r for r in active[1:] if r["projected_departures"][0] - arrival > 60]
        best = min(feasible, key=lambda r: r["projected_arrivals"][1], default=None)
        final = first
        retry_id = None
        if first["outcome"] == "rejected":
            retry_id = name + "_retry"
            final = by_id[retry_id]
            removed, = [r for r in active if r["original_trip_id"] == first["selected_trip_id"]]
            triggers.append({"first_id": name, "retry_id": retry_id,
                             "excluded_projected_trip_id": removed["projected_trip_id"]})
            _equal(report["projections"][retry_id]["instances"],
                   [r for r in original if r["original_trip_id"] != first["selected_trip_id"]],
                   "Retry removed only the refused trip across service dates")
            _equal(_sample_times(queries[retry_id]), _sample_times(queries[name]), "Paired departure grid")
        if best:
            _equal(final["outcome"], "accepted", "Physically feasible journey")
            _equal(final["selected_trip_id"], best["original_trip_id"], "Best physical arrival")
            _equal(final["accepted_options"], first["native_path_count"], "All initial options covered")
            outcome = "recovered" if retry_id else "accepted_first_search"
        else:
            _equal(final["outcome"], "no_native_path", "Exhausted retry evidence")
            _equal(final["accepted_options"], 0, "No invented journeys")
            outcome = "no_feasible_connection"
        results.append({"id": name, "first_trip_id": first["selected_trip_id"], "retry_id": retry_id,
                        "outcome": outcome, "selected_trip_id": final["selected_trip_id"],
                        "boarding_time": best["civil_departures"][0] if best else None,
                        "options": final["accepted_options"]})
    _equal(report["retry_triggers"], triggers, "Exact refusal and retry pairs")
    _equal(len(triggers), 4, "Bounded retries")
    return results


def validate_alternatives(report):
    """Derive all decisions from observations. Never trust previously saved summaries."""
    if type(report) is not dict:
        return ["Expected an alternatives report object."]
    problems, diagnostics, decisions = [], [], []
    try:
        _scope(report)
        references = four_stop.walking_references()
        source = chronology.ROOT / chronology.ADAPTER_SOURCE_PATH
        digest = hashlib.sha256(source.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
        for case, observed in zip(native.CASES, report["queries"], strict=True):
            detail = _case(case, observed, report["projections"][case["id"]], references, digest)
            diagnostics.append(detail)
            problems.extend(case["id"] + ": " + p for p in detail["problems"])
        if not problems:
            decisions = _decisions(report, diagnostics)
            _equal(len(decisions), 8, "Completed journey choices")
    except ERRORS as error:
        problems.append("Alternatives experiment: " + str(error))
    report.update(case_diagnostics=diagnostics, decisions=decisions,
                  alternatives_verified=not problems and len(decisions) == 8,
                  retries_checked=sum(d["retry_id"] is not None for d in decisions),
                  recovered_options=sum(d["options"] for d in decisions if d["outcome"] == "recovered"),
                  no_feasible_cases=sum(d["outcome"] == "no_feasible_connection" for d in decisions))
    for name, key in (("cases_passed", "status"), ("native_cases_passed", "native_status"),
                      ("physical_cases_passed", "physical_status")):
        report[name] = sum(d[key] == "passed" for d in diagnostics)
    for name, key in (("native_samples", "native_sample_count"), ("native_paths", "native_path_count"),
                      ("options_checked", "options_checked"), ("accepted_options", "accepted_options"),
                      ("rejected_options", "rejected_options")):
        report[name] = sum(d.get(key, 0) for d in diagnostics)
    return problems
