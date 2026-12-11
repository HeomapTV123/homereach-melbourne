"""Check native path availability and physical boarding outcomes separately.

Every native departure must survive in the original table. An expected physical
rejection is a passing observation only with an explicit reason for every
upstream option and no usable copies. Missing evidence always fails.
"""
from __future__ import annotations

from datetime import timedelta
import hashlib
import xml.etree.ElementTree as ET

import routing_boarding_boundary_native as native
import routing_interstop_chronology_oracle as chronology
import routing_interstop_transfer_oracle as four_stop


_require, _equal = four_stop._require, four_stop._equal
ERRORS = (*four_stop.ERRORS, OSError, ET.ParseError)
SLACK_REASON = ("Physical transfer violates strict 60-second boarding slack"
                "; no itinerary is filtered or rescheduled.")


def _scope(report):
    _require(report.get("status") in ("completed", "passed") and not report.get("problems"),
             "Incomplete or unsuccessful boarding run.")
    _require("error" not in report, "Boarding experiment failed: " + str(report.get("error")))
    expected = {
        "networks_attempted": 6, "queries_attempted": 6, "native_queries_attempted": 6,
        "walking_queries_attempted": 24, "itinerary_mode": "isolated_legs",
        "transit_itinerary_serialization_used": True, "native_transit_router_modified": False,
        "fixed_artificial_access_egress_costs": False, "explicit_egress_pad_seconds": 60,
        "interstop_transfer_model": "unchanged_native_street_transfers",
        "physical_transfer_model": "interstop_B_IN_to_B_OUT_native_street_walk",
        "boarding_model": "post_serialization_whole_query",
        "request_source_sha256": four_stop.reviewed.REQUEST_SOURCE_SHA256,
        "transfer_source_sha256": four_stop.TRANSFER_SOURCE_SHA256,
    }
    for key, value in expected.items():
        _equal(report.get(key), value, "Boarding scope " + key)
    # A replay includes parent-owned lifecycle fields absent during child validation.
    for key, value in (("routing_ready", False), ("production_correction", False),
                       ("synthetic_fixture_only", True), ("real_project_datasets_read", 0),
                       ("melbourne_journeys_computed", 0), ("date_service_projection_used", True),
                       ("fixed_fixture_walking_correction", True), ("stage", "synthetic_boarding_boundary"),
                       ("protected_inputs_unchanged", True), ("temporary_workspace_created", True),
                       ("temporary_workspace_removed", True)):
        if key in report:
            _equal(report[key], value, "Parent scope " + key)
    ids = [case["id"] for case in native.CASES]
    if "case_definitions" in report:
        _equal(report["case_definitions"], [
            {"id": name, "projection_key": name, "family": "boarding_boundary", "civil_departure": four_stop.CIVIL}
            for name in ids], "Parent cases")
    _require(isinstance(report.get("queries"), list) and len(report["queries"]) == len(ids)
             and isinstance(report.get("projections"), dict) and set(report["projections"]) == set(ids),
             "Expected six complete, distinct boarding observations and ledgers.")
    _runtime(report)


def _runtime(report):
    engine = report.get("engine")
    _require(isinstance(engine, dict), "Missing runtime evidence.")
    expected = {"r5py": "1.1.7", "sha256": four_stop.ENGINE_SHA256, "jvm_started": True,
                "classpath_verified": True, "temporary_directory_verified": True,
                "python_routing_jobs": 1, "default_configuration_files": [],
                "python_guard_scope": "Python file mutations and socket operations; not a Java/native sandbox"}
    for field, value in expected.items():
        _equal(engine.get(field), value, "Engine " + field)
    _require(type(engine.get("java_version")) is str and engine["java_version"].startswith("21.")
             and type(engine.get("max_heap_bytes")) is int and 0 < engine["max_heap_bytes"] <= 1024 ** 3
             and type(engine.get("rasterio_imported")) is str and engine["rasterio_imported"],
             "Invalid Java, memory or rasterio evidence.")
    four_stop.reviewed._global_corrections(report, engine)
    rows = sum(len(q["rows"]) for q in report["queries"])
    _equal(report["itinerary_adapter"]["legs_snapshotted"], rows, "All original leg snapshots")
    # Four controls and two endpoint searches per network, then a fresh
    # interstop WALK for every option, including those ultimately rejected.
    searches = 24 + 12 + rows // 5
    origin = report["walking_correction"]["origin"]
    for key in ("routers_created", "origins_initialized", "states_registered"):
        _equal(origin[key], searches, "WALK " + key)
    _equal(origin["reverse_states_rebuilt"], 12, "Reverse endpoint states")
    _equal(report["walking_correction"]["geometry"]["segments_constructed"], searches,
           "Every constructed WALK segment")


def _original_option(case, index, group, info, references, control):
    """Independently reproduce the upstream clock defect, including rejected legs."""
    for row in group:
        departure = chronology._datetime(row["departure_time"])
        _require(departure.isoformat(timespec="seconds") == row["departure_time"]
                 and float(row["travel_time_seconds"]).is_integer()
                 and float(row["wait_time_seconds"]).is_integer(), "Expected integral leg times.")
    for field in ("distance_m", "travel_time_seconds", "geometry"):
        _equal(group[2][field], control[field], "Transfer compared with the independent walk " + field)
    first_arrival = chronology._arrival(group[1])
    physical = group[2]["travel_time_seconds"]
    departure = chronology._datetime(group[3]["departure_time"])
    gap = (departure - first_arrival).total_seconds() - physical
    _equal(gap, float(info["physical_gap_seconds"]), "Physical slack from the serialized itinerary")
    _equal(group[2]["departure_time"], (first_arrival + timedelta(seconds=60)).isoformat(),
           "Original transfer departure")
    _equal(group[2]["wait_time_seconds"], 59.0, "Original transfer wait")
    _equal(group[3]["wait_time_seconds"], float(info["native_gap_seconds"]), "Original BUS wait")
    bindings, account, _, errors = four_stop._option(
        native.service_case(case), index, group, info["instances"], info["schedules"],
        references, info["walks"], info["transfers"])
    _equal(errors, list(chronology.ORIGINAL_FAILURES), "Original chronology defects")
    _equal(account["accounted_minus_elapsed_seconds"], 60.0, "Original explicit pad overcount")
    return bindings, account


def _decision(observed, case, info, references, digest):
    audit = observed["boarding_assessment"]
    raw = chronology._groups(observed["rows"], "Upstream")
    native_departures = info["native_departures"]
    anchor = chronology._datetime(four_stop.ANCHOR)
    departures = [(chronology._datetime(g[0]["departure_time"]) - anchor).total_seconds() for g in raw]
    _require(sorted(departures) == native_departures, "Original options differ from native departures.")
    physical_ok = info["physical_gap_seconds"] > 60
    outcome = "no_native_path" if not native_departures else "accepted" if physical_ok else "rejected"
    static = {
        "case_id": case["id"], "outcome": outcome, "raw_options": len(raw),
        "native_transfer_seconds": chronology._native_duration(observed),
        "upstream_source_sha256": chronology.UPSTREAM_SOURCE_SHA256, "chronology_source_sha256": digest,
        "original_trips_unchanged": True, "serialized_rows_match_cache": True,
        "planner_bindings_unchanged": True, "request_unchanged": True,
    }
    arrays = {"raw_leg_extras", "corrected_leg_extras", "corrected_rows", "modifications", "rejections"}
    _require(isinstance(audit, dict) and set(audit) == set(static) | arrays, "Incomplete boarding audit.")
    for key, value in static.items():
        _equal(audit[key], value, "Boarding audit " + key)
    corrected = chronology._groups(audit["corrected_rows"], "Accepted")
    _equal(len(corrected), len(raw) if physical_ok else 0, "Whole-query physical acceptance")
    for key, rows in (("raw", observed["rows"]), ("corrected", audit["corrected_rows"])):
        chronology._extras(audit[key + "_leg_extras"], rows, key, observed["native_catalog_before"])
    bindings, original_accounts, accepted_accounts, modifications, rejections = [], [], [], [], []
    control = observed["walking_controls"][2]["rows"][0]
    for i, group in enumerate(raw):
        ids, original = _original_option(case, i, group, info, references, control)
        bindings.extend(ids)
        original_accounts.append(original)
        if not physical_ok:
            rejections.append({"option": i, "reason": SLACK_REASON})
            continue
        modifications.append(chronology._modification(group, corrected[i], static["native_transfer_seconds"]))
        after_ids, account, _, errors = four_stop._option(
            native.service_case(case), i, corrected[i], info["instances"], info["schedules"],
            references, info["walks"], info["transfers"])
        _equal(errors, [], "Accepted itinerary chronology")
        _equal(after_ids, ids, "Preserved service identities")
        _equal(account["elapsed_seconds"], original["elapsed_seconds"], "Preserved elapsed time")
        accepted_accounts.append(account)
    _equal(audit["modifications"], modifications, "Exact correction ledger")
    _equal(audit["rejections"], rejections, "Complete boarding rejection ledger")
    return {"outcome": outcome, "physical_boarding_allowed": physical_ok,
            "options_checked": len(raw), "accepted_options": len(corrected), "rejected_options": len(rejections),
            "identity_bindings": bindings, "original_duration_accounts": original_accounts,
            "accepted_duration_accounts": accepted_accounts}


def _case(observed, projection, case, references, digest):
    detail = {"id": case["id"], "status": "failed", "native_status": "failed",
              "physical_status": "failed", "problems": []}
    try:
        info = native.inspect_case(observed, projection, case, references)
        detail.update(native_status="passed", native_sample_count=info["native_sample_count"],
                      native_path_count=len(info["native_departures"]),
                      native_gap_seconds=info["native_gap_seconds"], physical_gap_seconds=info["physical_gap_seconds"],
                      walking_observations=info["walking_observations"])
        detail.update(_decision(observed, case, info, references, digest))
        detail.update(status="passed", physical_status="passed")
    except ERRORS as error:
        detail["problems"].append(str(error))
    return detail


def validate_boarding_boundary(report):
    """Recompute all diagnostics from retained observations without running the engine."""
    if not isinstance(report, dict):
        return ["Expected a boarding boundary report object."]
    problems, diagnostics = [], []
    try:
        _scope(report)
        references = four_stop.walking_references()
        source = chronology.ROOT / chronology.ADAPTER_SOURCE_PATH
        digest = hashlib.sha256(source.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
        for case, observed in zip(native.CASES, report["queries"], strict=True):
            detail = _case(observed, report["projections"][case["id"]], case, references, digest)
            diagnostics.append(detail)
            problems.extend(case["id"] + ": " + p for p in detail["problems"])
    except ERRORS as error:
        problems.append("Boarding experiment: " + str(error))
    report["case_diagnostics"] = diagnostics
    for name, key in (("cases_passed", "status"), ("native_cases_passed", "native_status"),
                      ("physical_cases_passed", "physical_status")):
        report[name] = sum(d[key] == "passed" for d in diagnostics)
    for name, key in (("native_samples", "native_sample_count"), ("native_paths", "native_path_count"),
                      ("options_checked", "options_checked"), ("accepted_options", "accepted_options"),
                      ("rejected_options", "rejected_options")):
        report[name] = sum(d.get(key, 0) for d in diagnostics)
    report["no_native_path_cases"] = sum(d.get("outcome") == "no_native_path" for d in diagnostics)
    report["boarding_boundary_verified"] = not problems and report["cases_passed"] == 6
    return problems
