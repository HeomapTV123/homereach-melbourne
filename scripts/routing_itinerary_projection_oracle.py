"""Independent acceptance for the bounded two-stop Python itinerary experiment.

The frozen native oracle supplies original calendars and schedules, independently
of the projection helper. Serialized BUS rows have no trip/service-date fields:
the identity records below are explicitly inferred by a unique match to that
independently validated native catalog. They are not native back-pointer evidence
or identity fields returned by the pinned Python serializer.
"""
from __future__ import annotations

from datetime import datetime, timedelta
import math

import routing_service_day_fixture as fixture
import routing_service_day_projection_oracle as native_oracle


ANCHOR_DATETIME = "2026-10-13T00:00:00"
CLOCK_ADAPTER_NAME = "r5py-projected-itinerary-clock"
# Reviewed wheel members, not imported from the request-alignment implementation.
CLOCK_SOURCE_SHA256 = {
    "r5/regional_task.py": "2cb5729eb461fc66d7e482f833373121e87e8b21cc68f81f46cc4d5ea8be6876",
    "r5/trip_planner.py": "541bcf3ec644bb717195518699ad540d1c448330539e26b1f36cd850ff7674a7",
    "r5/detailed_itineraries.py": "a8f56be6c13c2493ef8d967dd4716d71ca2725c1cd9cc94b64b2b31e4d3c00f0",
    "r5/trip.py": "ae7b1123d35d780cc5c10a407bc61dfb6017f919586259139b68f637422e96a9",
    "r5/trip_leg.py": "1270678a17061467609296084bcf283bd472728729d13680614f839d6a9a31ea",
}
REQUEST_SOURCE_SHA256 = {name: CLOCK_SOURCE_SHA256[name]
                         for name in ("r5/regional_task.py", "r5/trip_planner.py")}
CASES = tuple(case for case in native_oracle.CASES if case["family"] == "service_day")
IDENTITY_BASIS = "inferred_unique_match_to_independently_validated_native_schedule"
MAX_PROBLEM_EXAMPLES = 20
_VALIDATION_ERRORS = (KeyError, TypeError, ValueError, OverflowError, IndexError)


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _local_datetime(value):
    _require(isinstance(value, str) and value == value.strip(), "Malformed serialized local datetime.")
    result = datetime.fromisoformat(value)
    _require(result.tzinfo is None, "Expected the fixed fixture's naive local datetime convention.")
    return result


def _finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def _scope(report):
    expected = {"transit_itinerary_serialization_used": True,
                "native_transit_router_modified": False,
                "fixed_artificial_access_egress_costs": False}
    for name, value in expected.items():
        _require(report.get(name) is value, "Serialized experiment scope differs: " + name)
    _require(report.get("production_correction", False) is False,
             "Serialized experiment scope differs: production_correction")
    _require(native_oracle._equal(report.get("request_source_sha256"), REQUEST_SOURCE_SHA256),
             "The reviewed request and serializer source fingerprints were not verified.")


def _catalog(report):
    """Check all original exclusions and all eight independently expected instances."""
    fixed = CASES[0]
    instances = native_oracle._projection(report.get("projection"), fixed)
    before, after = report.get("native_catalog_before"), report.get("native_catalog_after")
    names = {"services", "stops", "schedules"}
    _require(isinstance(before, dict) and set(before) == names
             and isinstance(after, dict) and set(after) == names,
             "Missing or malformed native catalog snapshots.")
    observed = dict(before)
    observed.update({name + "_after": after[name] for name in names})
    services, _, schedules = native_oracle._catalog(observed, fixed, instances)
    active = report.get("active_service_bits")
    _require(isinstance(active, list) and all(type(code) is int for code in active)
             and active == sorted(services),
             "The projected native active-service bitset differs from the anchor calendar.")
    return instances, schedules


def _clock_alignment(observed, case):
    audit = observed.get("clock_alignment")
    _require(isinstance(audit, dict), "Missing Python/native clock-alignment audit.")
    expected = {"name": CLOCK_ADAPTER_NAME, "version": 1, "r5py": "1.1.7",
                "source_sha256": CLOCK_SOURCE_SHA256,
                "civil_departure": case["civil_departure"], "anchor_datetime": ANCHOR_DATETIME,
                "applied": True, "restored": True, "requests_attempted": 1}
    for name, value in expected.items():
        _require(native_oracle._equal(audit.get(name), value), "Clock-alignment audit differs: " + name)
    requests = audit.get("requests")
    _require(isinstance(requests, list) and len(requests) == 1 and isinstance(requests[0], dict),
             "Clock alignment requires exactly one observed planner request.")
    entry = requests[0]
    civil = _local_datetime(case["civil_departure"])
    after = native_oracle.request_spec(case)
    before = dict(after, native_date=civil.date().isoformat(),
                  from_time=civil.hour * 3600 + civil.minute * 60,
                  to_time=civil.hour * 3600 + civil.minute * 60 + 360)
    entries = {"civil_departure": case["civil_departure"],
               "python_departure_before": case["civil_departure"],
               "python_departure_after": ANCHOR_DATETIME,
               "python_departure_after_routing": ANCHOR_DATETIME,
               "request_before": before, "request_after": after,
               "request_after_routing": after,
               "nonclock_settings_unchanged": True, "request_unchanged_after_routing": True}
    for name, value in entries.items():
        _require(native_oracle._equal(entry.get(name), value), "Python/native request alignment differs: " + name)


def _identity_and_duration(case, rows, instances, schedules):
    """Bind raw serialized clocks to the verified catalog, without editing rows."""
    expected = next(row for row in native_oracle.BOUNDARY_CASES if row[0] == case["id"])
    groups = {}
    for row in rows:
        groups.setdefault(row["option"], []).append(row)
    bindings, accounting = [], []
    anchor = datetime(2026, 10, 13)
    for option, legs in sorted(groups.items()):
        legs = sorted(legs, key=lambda row: row["segment"])
        _require([(row["segment"], row["mode"]) for row in legs]
                 == [(0, "WALK"), (1, "BUS"), (2, "WALK")],
                 "Identity binding requires a complete WALK/BUS/WALK option.")
        bus = legs[1]
        departure = _local_datetime(bus["departure_time"])
        arrival = departure + timedelta(seconds=bus["travel_time_seconds"])
        matching = [schedule for schedule in schedules.values()
                    if (schedule["route_id"] == bus["route_id"]
                        and schedule["stop_ids"] == [bus["start_stop_id"], bus["end_stop_id"]]
                        and anchor + timedelta(seconds=schedule["departures"][0]) == departure
                        and anchor + timedelta(seconds=schedule["arrivals"][1]) == arrival)]
        _require(len(matching) == 1, "Serialized BUS identity has no unique validated native schedule match.")
        schedule = matching[0]
        instance = instances[schedule["trip_id"]]
        _require((instance["original_trip_id"], instance["original_service_date"]) == expected[2:],
                 "Serialized BUS identity differs from the independent original trip/service date.")
        binding = {"option": option, "identity_basis": IDENTITY_BASIS}
        binding.update({name: instance[name] for name in
                        ("original_trip_id", "original_route_id", "original_service_id",
                         "original_service_date", "projected_trip_id", "projected_service_id")})
        binding.update({name: schedule[name] for name in ("pattern_index", "trip_index", "service_code")})
        bindings.append(binding)

        departures = [_local_datetime(row["departure_time"]) for row in legs]
        durations = [row["travel_time_seconds"] for row in legs]
        waits = [row["wait_time_seconds"] for row in legs]
        _require(all(_finite(value) and value > 0 for value in durations)
                 and all(_finite(value) and value >= 0 for value in waits),
                 "Malformed serialized duration-accounting values.")
        elapsed = (departures[2] + timedelta(seconds=durations[2]) - departures[0]).total_seconds()
        pad = (departures[2] - arrival).total_seconds()
        travel, waiting = sum(durations), sum(waits)
        accounted = travel + waiting + 60.0
        _require(math.isclose(pad, 60.0, rel_tol=0.0, abs_tol=1e-6),
                 "Serialized duration accounting lost the pinned 60-second egress pad.")
        _require(math.isclose(elapsed, accounted, rel_tol=0.0, abs_tol=1e-6),
                 "Serialized elapsed time differs from travel, waiting and egress-pad accounting.")
        accounting.append({"option": option, "elapsed_seconds": elapsed,
                           "travel_seconds": travel, "waiting_seconds": waiting,
                           "egress_pad_seconds": pad, "accounted_seconds": accounted})
    return bindings, accounting


def validate_projection_itineraries(report: dict) -> list[str]:
    """Add reproducible diagnostics; never relabel or repair returned itineraries.

    The parent also invokes the existing service-day validator, including its
    full walking geometry/duration, pinned runtime and adapter checks. This
    oracle adds coherent request clocks, complete native timetable acceptance,
    explicitly inferred original identities and total duration accounting.
    """
    if not isinstance(report, dict):
        return ["The serialized projection report must be a dictionary."]
    problems, global_problems = [], []
    instances, schedules = {}, {}
    report["projection_catalog_verified"] = False
    try:
        _scope(report)
    except _VALIDATION_ERRORS as error:
        global_problems.append(str(error))
    try:
        instances, schedules = _catalog(report)
        report["projection_catalog_verified"] = True
    except _VALIDATION_ERRORS as error:
        global_problems.append("Projection/catalog: " + str(error))
    observations = report.get("queries")
    if not isinstance(observations, list) or len(observations) != len(CASES):
        global_problems.append("Expected exactly twelve serialized service-day observations.")
    if not isinstance(observations, list):
        observations = []
    diagnostics = []
    for index, case in enumerate(CASES):
        local_problems, bindings, accounting = [], [], []
        check = {"options_checked": 0}
        try:
            observed = observations[index] if index < len(observations) else None
            _require(isinstance(observed, dict), "Missing serialized case observation.")
            _require(observed.get("id") == case["id"]
                     and observed.get("departure") == case["civil_departure"],
                     "Serialized query identity or original civil departure differs.")
            _require(not observed.get("error"), "Serialized query failed: " + str(observed.get("error")))
            _clock_alignment(observed, case)
            original_case = next(c for c in fixture.CASES if c["id"] == case["id"])
            check = fixture.validate_case(original_case, observed.get("rows"))
            local_problems.extend(check["problems"])
            if not check["problem_count"] and report["projection_catalog_verified"]:
                bindings, accounting = _identity_and_duration(case, observed["rows"], instances, schedules)
        except _VALIDATION_ERRORS as error:
            local_problems.append(str(error))
        failed = bool(global_problems or local_problems)
        count = (len(local_problems) - len(check.get("problems", []))
                 + check.get("problem_count", 0))
        diagnostics.append({"id": case["id"], "status": "failed" if failed else "passed",
                            "options_checked": check["options_checked"],
                            "identity_bindings": bindings, "duration_accounting": accounting,
                            "problem_count": len(global_problems) + count,
                            "problems": (global_problems + local_problems)[:MAX_PROBLEM_EXAMPLES]})
        problems.extend(case["id"] + ": " + message for message in local_problems)
    report["itinerary_projection_diagnostics"] = diagnostics
    report["cases_passed"] = sum(case["status"] == "passed" for case in diagnostics)
    return sorted(set(global_problems + problems))
