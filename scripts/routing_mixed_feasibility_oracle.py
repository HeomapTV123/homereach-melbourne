"""Reconstruct every sampled connection from its original timetable and measured walks."""
from __future__ import annotations

from datetime import datetime, timedelta
import hashlib

import routing_alternatives_oracle as prior
import routing_boarding_boundary_native as boundary
import routing_mixed_feasibility_fixture as fixture
import routing_query_isolation_oracle as isolation


native, four_stop, chronology = prior.native, prior.four_stop, prior.chronology
_equal, _require = four_stop._equal, four_stop._require
_ANCHOR = datetime(2026, 10, 13)
_GAPS = {"recover": (60, 120, 150), "exhausted": (58, 60), "valid": (61, 120)}
CASE_IDS = tuple(f"{family}_{scenario}" for family in ("mixed", "same_day") for scenario in _GAPS)


def _projection(name, ledger, calendar):
    """Verify even inactive clocks on all source dates against independent Wednesday times."""
    _equal(ledger, fixture.expected_ledger(name), "Complete mixed-service projection ledger")
    _equal(ledger["calendar_decisions"], four_stop.expected_decisions(calendar), "Service calendars")
    gaps = _GAPS[name.rsplit("_", 1)[1]]
    days = []
    for row in four_stop.expected_instances(calendar):
        if row["original_trip_id"] == "INTERSTOP_AB":
            shift = 86400 if name.startswith("mixed_") else 0
            rides = [("EARLY", 3840 + shift, 4199 + shift), ("LATE", 3900 + shift, 4200 + shift)]
        else:
            rides = [(str(gap), 4867 + gap, 5167 + gap) for gap in gaps]
        day = datetime.fromisoformat(row["original_service_date"])
        for suffix, departure, arrival in rides:
            trip = row["original_trip_id"] + "_" + suffix
            projected = row["projected_trip_id"] + "_" + suffix if row["active"] else None
            ride = dict(row, original_trip_id=trip, projected_trip_id=projected)
            clocks = [day + timedelta(seconds=t) for t in (departure, arrival)]
            for field in ("arrivals", "departures"):
                ride["original_" + field] = [departure, arrival]
                ride["civil_" + field] = [clock.isoformat() for clock in clocks]
                ride["projected_" + field] = ([int((t - _ANCHOR).total_seconds()) for t in clocks]
                                              if row["active"] else None)
            days.append(ride)
    _equal(ledger["instances"], days, "Independent mixed-service identities and clocks")
    return [row for row in days if row["active"]]


def _catalog(query, rides, excluded):
    """Retain the original feed scope and derive compact indexes from surviving trips."""
    prefix = "projected-" + query["id"] + ".gtfs:"
    if excluded is not None:
        _equal(excluded, prefix + "HRP_20261014_INTERSTOP_BC_60", "Private exclusion identity")
        _require(any(prefix + r["projected_trip_id"] == excluded for r in rides[2:]),
                 "Excluded trip absent from original onward service.")
    stops = dict(enumerate(four_stop.STOPS))
    services = [rides[0]["projected_service_id"], rides[2]["projected_service_id"]]
    schedules = {}
    for pattern, trips in enumerate((rides[:2], rides[2:])):
        survivors = [r for r in trips if prefix + r["projected_trip_id"] != excluded]
        for index, ride in enumerate(survivors):
            trip = ride["projected_trip_id"]
            schedules[pattern, index] = {
                "pattern_index": pattern, "trip_index": index, "service_code": pattern,
                "trip_id": trip, "scoped_trip_id": prefix + trip, "route_id": ride["original_route_id"],
                "stop_indices": [0, 1] if pattern == 0 else [2, 3], "stop_ids": ride["original_stop_ids"],
                "arrivals": ride["projected_arrivals"], "departures": ride["projected_departures"],
                "frequency_based": False,
            }
    expected = {
        "services": [{"service_code": i, "service_id": s} for i, s in enumerate(services)],
        "stops": [{"stop_index": i, "stop_id": s, "scoped_stop_id": prefix + s} for i, s in stops.items()],
        "schedules": list(schedules.values()),
    }
    for phase in ("before", "after"):
        _equal(query["native_catalog_" + phase], expected, "Complete native catalog " + phase)
    _equal(query["active_service_bits"], [0, 1], "Active native service codes")
    return stops, schedules


def _first_departure(schedules, pattern, ready):
    eligible = [s for (p, _), s in schedules.items() if p == pattern and s["departures"][0] > ready + 60]
    return min(eligible, key=lambda s: s["departures"][0], default=None)


def _sample_choices(query, calendar, stops, schedules, rides, walks, transfers):
    """A single search can board different first buses across its departure window."""
    control = query["native_control"]
    boundary._native_schema(control)
    for key in ("request", "request_after"):
        _equal(control[key], four_stop.request_spec(), "Native request " + key)
    for key in ("costs_before", "costs_after"):
        _equal(control[key], walks["costs"], "Measured endpoint costs " + key)
    _equal(control["active_services"], [0, 1], "Active router services")
    samples = control["samples"]
    _require(type(samples) is list and len(samples) == 60, "Expected all 60 native samples.")
    choices = {}
    seconds = chronology._native_duration(query)
    by_id = {ride["projected_trip_id"]: ride for ride in rides}
    for row in samples:
        start = row["departure_seconds"]
        _require(type(start) is int and 90000 <= start < 90360 and start not in choices,
                 "Duplicate or invalid native sample key.")
        _equal(row["derived_civil_departure"], (_ANCHOR + timedelta(seconds=start)).isoformat(),
               "Sample date and civil departure")
        first = _first_departure(schedules, 0, start + walks["costs"]["access"][0]["seconds"])
        second = _first_departure(schedules, 1, first["arrivals"][1] + seconds) if first else None
        chains = row["chains"]
        _require(type(chains) is list and len(chains) == int(second is not None),
                 "Path count differs from independently feasible connections.")
        if second is None:
            choices[start] = None
            continue
        # The frozen four-stop checks use generic ride labels. Preserve actual
        # projected identities, service dates, route and schedule indexes.
        pair = (first, second)
        selected = {(s["pattern_index"], s["trip_index"]): s for s in pair}
        trips = [by_id[s["trip_id"]] for s in pair]
        aliases = {ride["projected_trip_id"]: dict(ride, original_trip_id=label)
                   for ride, label in zip(trips, calendar["expected_trip_ids"], strict=True)}
        four_stop._native_chain(chains[0], start, calendar, stops, selected, aliases, [0, 1],
                                walks["costs"], transfers)
        choices[start] = (trips, selected, aliases)
    _equal(list(choices), sorted(choices), "Native sample order")
    return choices


def _check_raw(group, audit, query, calendar, catalog, context, gap):
    option = group[0]["option"]
    chronology._extras(audit["raw_leg_extras"][5*option:5*option+5], group, "Original", catalog)
    for row in group:
        _require(all(float(row[k]).is_integer() for k in ("travel_time_seconds", "wait_time_seconds")),
                 "Expected integral durations and waits.")
        _equal(chronology._datetime(row["departure_time"]).isoformat(timespec="seconds"),
               row["departure_time"], "Integral departure")
    for field in ("geometry", "distance_m", "travel_time_seconds"):
        _equal(group[2][field], query["walking_controls"][2]["rows"][0][field], "Transfer WALK " + field)
    _equal(group[2]["departure_time"], (chronology._arrival(group[1]) + timedelta(seconds=60)).isoformat(),
           "Raw transfer departure")
    _equal(group[2]["wait_time_seconds"], 59.0, "Raw transfer wait")
    _equal(group[3]["wait_time_seconds"], float(gap + 1), "Raw BUS wait")
    bindings, account, _, errors = four_stop._option(calendar, option, group, *context)
    # The raw WALK begins a minute late. A physical gap of 121 seconds
    # still leaves 61 seconds even on this displaced timeline.
    expected = list(chronology.ORIGINAL_FAILURES)
    if gap > 120:
        expected.pop(1)
    _equal(errors, expected, "Original timing defects")
    _equal(account["accounted_minus_elapsed_seconds"], 60.0, "Original timing overcount")
    return bindings, account["elapsed_seconds"]


def _assess(query, calendar, choices, references, walks, transfers, physical):
    audit = query["boarding_assessment"]
    raw = chronology._groups(query["rows"], "Original")
    copies = chronology._groups(audit["corrected_rows"], "Corrected")
    seconds = chronology._native_duration(query)
    source = chronology.ROOT / chronology.ADAPTER_SOURCE_PATH
    fixed = {
        "case_id": query["id"], "raw_options": len(raw), "native_transfer_seconds": seconds,
        "upstream_source_sha256": chronology.UPSTREAM_SOURCE_SHA256,
        "chronology_source_sha256": hashlib.sha256(source.read_bytes().replace(b"\r\n", b"\n")).hexdigest(),
        "original_trips_unchanged": True, "serialized_rows_match_cache": True,
        "planner_bindings_unchanged": True, "request_unchanged": True,
    }
    arrays = {"corrected_rows", "raw_leg_extras", "corrected_leg_extras", "modifications",
              "accepted_indices", "rejections"}
    boundary._fields(audit, set(fixed) | arrays | {"outcome"}, "per-option assessment")
    for key, expected in fixed.items():
        _equal(audit[key], expected, "Assessment " + key)
    for key, groups in (("raw_leg_extras", raw), ("corrected_leg_extras", copies)):
        _require(type(audit[key]) is list and len(audit[key]) == 5 * len(groups), "Incomplete " + key)
    result = dict.fromkeys(choices)
    accepted, modifications, refusals = [], [], []
    for i, group in enumerate(raw):
        start = int((chronology._datetime(group[0]["departure_time"]) - _ANCHOR).total_seconds())
        _require(choices.get(start) is not None and result[start] is None,
                 "Duplicate or unobserved serialized departure.")
        (first, second), selected, aliases = choices[start]
        gap = second["projected_departures"][0] - first["projected_arrivals"][1] - physical
        catalog = dict(query["native_catalog_before"], schedules=list(selected.values()))
        context = (aliases, selected, references, walks, transfers)
        ids, elapsed = _check_raw(group, audit, query, calendar, catalog, context, gap)
        corrected = None
        if gap <= 60:
            refusals.append({"option": i, "reason": prior.boundary.SLACK_REASON})
        else:
            corrected = len(accepted)
            _require(corrected < len(copies), "Missing an accepted copy.")
            copy = copies[corrected]
            offset = corrected * 5
            chronology._extras(audit["corrected_leg_extras"][offset:offset+5], copy, "Corrected", catalog)
            restored = [dict(row, option=i) for row in copy]
            modifications.append(chronology._modification(group, restored, seconds))
            after_ids, account, _, errors = four_stop._option(calendar, i, restored, *context)
            _equal(errors, [], "Corrected itinerary chronology")
            _equal(after_ids, ids, "Preserved service identities")
            _equal(account["elapsed_seconds"], elapsed, "Preserved elapsed time")
            accepted.append(i)
        result[start] = {"raw_option": i, "corrected_option": corrected,
                         "first_trip_id": first["original_trip_id"], "second_trip_id": second["original_trip_id"],
                         "scoped_trip_id": selected[1, ids[1]["trip_index"]]["scoped_trip_id"],
                         "physical_gap_seconds": gap}
    _equal(len(raw), sum(c is not None for c in choices.values()), "Native-to-serialized coverage")
    _equal(len(copies), len(accepted), "Exact accepted copy count")
    _equal(audit["accepted_indices"], accepted, "Accepted original option indices")
    _equal(audit["modifications"], modifications, "Complete correction inventory")
    _equal(audit["rejections"], refusals, "Complete refusal inventory")
    outcome = ("mixed" if accepted and refusals else "accepted" if accepted else
               "rejected" if refusals else "no_native_path")
    _equal(audit["outcome"], outcome, "Per-option physical outcome")
    return result


def inspect_query(query, ledger, references, *, excluded=None):
    """Return one independently verified choice or None for every native sample."""
    name = query["id"]
    _require(name in CASE_IDS, "Unknown mixed-feasibility timetable.")
    native._query(query, {"id": name})
    calendar = {"id": "mixed_day_transfer" if name.startswith("mixed_") else "same_day_transfer",
                "expected_trip_ids": ["INTERSTOP_AB", "INTERSTOP_BC"]}
    rides = _projection(name, ledger, calendar)
    stops, schedules = _catalog(query, rides, excluded)
    transfers, walks, _, physical = boundary._walking(query, stops, calendar, references)
    choices = _sample_choices(query, calendar, stops, schedules, rides, walks, transfers)
    return _assess(query, calendar, choices, references, walks, transfers, physical)


def _scope(report):
    _require(report.get("status") in ("completed", "passed") and report.get("problems", []) == []
             and "error" not in report, "Incomplete mixed-feasibility experiment.")
    expected = {
        "networks_attempted": 6, "scenario_copies_attempted": 4, "queries_attempted": 10,
        "native_queries_attempted": 10, "walking_queries_attempted": 40, "control_queries_attempted": 0,
        "itinerary_mode": "isolated_legs", "transit_itinerary_serialization_used": True,
        "native_transit_router_modified": False, "fixed_artificial_access_egress_costs": False,
        "explicit_egress_pad_seconds": 60, "interstop_transfer_model": "unchanged_native_street_transfers",
        "physical_transfer_model": "interstop_B_IN_to_B_OUT_native_street_walk",
        "boarding_model": "post_serialization_per_option", "retry_model": "private_r5_remove_trips_scenario_copy",
        "request_source_sha256": four_stop.reviewed.REQUEST_SOURCE_SHA256,
        "transfer_source_sha256": four_stop.TRANSFER_SOURCE_SHA256,
    }
    for key, value in expected.items():
        _equal(report.get(key), value, "Mixed-feasibility scope " + key)
    for field, names in (("queries", CASE_IDS), ("merged", CASE_IDS),
                         ("retries", tuple(k for k in CASE_IDS if not k.endswith("_valid")))):
        _require(type(report[field]) is list, "Expected a list of " + field)
        _equal([item["id"] for item in report[field]], list(names), "Exact " + field + " inventory")
    _require(type(report["projections"]) is dict and set(report["projections"]) == set(CASE_IDS),
             "Incomplete ledger inventory.")
    lifecycle = {
        "schema_version": 1, "stage": "synthetic_mixed_feasibility", "synthetic_fixture_only": True,
        "real_project_datasets_read": 0, "melbourne_journeys_computed": 0, "routing_ready": False,
        "production_correction": False, "date_service_projection_used": True,
        "fixed_fixture_walking_correction": True, "temporary_workspace_created": True,
        "temporary_workspace_removed": True, "protected_inputs_unchanged": True,
        "case_definitions": [{"id": key, "projection_key": key, "family": "mixed_feasibility",
                              "civil_departure": four_stop.CIVIL} for key in CASE_IDS],
    }
    if lifecycle.keys() & report.keys() or report["status"] == "passed":
        for key, value in lifecycle.items():
            _equal(report.get(key), value, "Parent scope " + key)
    isolation._runtime(report)


def _paired_query(item, first, observations, ledger, references):
    boundary._fields(item, ("id", "excluded_scoped_trip_id", "query", "isolation"), "mixed retry")
    _equal(item["isolation"], {k: v for k, v in isolation.ISOLATION.items() if k != "control_phases"},
           "Private R5 scenario sharing")
    rejected = {c["scoped_trip_id"] for c in observations.values() if c and c["corrected_option"] is None}
    valid = {c["scoped_trip_id"] for c in observations.values() if c and c["corrected_option"] is not None}
    _require(len(rejected) == 1 and rejected == valid, "No shared valid and refused service.")
    excluded, = rejected
    _equal(item["excluded_scoped_trip_id"], excluded, "Exact rejected service instance")
    private = item["query"]
    for key in ("id", "street_transfers_before", "walking_controls", "clock_alignment", "walking_index"):
        _equal(private[key], first[key], "Unchanged retry " + key)
    fallback = inspect_query(private, ledger, references, excluded=excluded)
    _equal(list(fallback), list(observations), "Paired native departure grid")
    _equal(private["boarding_assessment"]["rejections"], [], "No further retries")
    return fallback


def _best(start, rides, access, walk):
    """Enumerate both incoming trips and every physical onward connection.

    Equal final arrivals prefer the earlier feeder. The walks and egress pad
    are common to all feasible pairs in this bounded experiment.
    """
    reachable = [a for a in rides[:2] if a["projected_departures"][0] > start + access + 60]
    pairs = [(a, b) for a in reachable for b in rides[2:]
             if b["projected_departures"][0] > a["projected_arrivals"][1] + walk + 60]
    return min(pairs, key=lambda pair: (pair[1]["projected_arrivals"][1], pair[0]["projected_departures"][0]),
               default=None)


def _merged(first, item, merged, ledger, original, fallback):
    """Cross-check each decision and every final leg without calling the selector."""
    active = [r for r in ledger["instances"] if r["active"]]
    access = first["native_control"]["costs_before"]["access"][0]["seconds"]
    walk = first["walking_controls"][2]["rows"][0]["travel_time_seconds"]
    counts = {"retained": 0, "recovered": 0, "no_feasible_connection": 0, "no_native_path": 0}
    expected, rows = [], []
    for sec, initial in original.items():
        best = _best(sec, active, access, walk)
        source = option = final = None
        ids = []
        if initial is None:
            outcome = "no_native_path"
            _require(best is None, "Search lost a reachable feeder or onward ride.")
        elif best is None:
            _require(initial["corrected_option"] is None and fallback[sec] is None,
                     "Infeasible connection was returned.")
            outcome = "no_feasible_connection"
        else:
            if initial["corrected_option"] is not None:
                outcome, source, selected, query = "retained", "original", initial, first
            else:
                outcome, source, selected, query = "recovered", "retry", fallback[sec], item["query"]
            _require(selected is not None and selected["corrected_option"] is not None,
                     "Physically feasible journey missing.")
            _equal([selected["first_trip_id"], selected["second_trip_id"]],
                   [r["original_trip_id"] for r in best], "Best original physically feasible pair")
            _equal(selected["first_trip_id"], initial["first_trip_id"], "Preserve original feeder")
            ids = ["projected-" + first["id"] + ".gtfs:" + r["projected_trip_id"] for r in best]
            option = selected["corrected_option"]
            final = len(rows) // 5
            start = 5 * option
            corrected = query["boarding_assessment"]["corrected_rows"][start:start+5]
            rows.extend(dict(leg, option=final) for leg in corrected)
        counts[outcome] += 1
        expected.append({"departure_seconds": sec, "outcome": outcome, "source": source,
                         "source_option": option, "final_option": final, "scoped_trip_ids": ids})
    _equal(merged, {"id": first["id"], "samples": expected, "rows": rows}, "Merged samples and final itineraries")
    _require(counts["retained"] and counts["no_native_path"], "Missing original success or late-departure controls.")
    if first["id"].endswith("_recover"):
        _require(counts["recovered"] > 0, "No observed recoveries.")
    if first["id"].endswith("_exhausted"):
        _require(counts["no_feasible_connection"] > 0, "No observed missed connections.")
    return {"id": first["id"], "status": "passed", "retried": item is not None,
            "retained_options": counts["retained"], "recovered_options": counts["recovered"],
            "no_feasible_options": counts["no_feasible_connection"], "no_native_samples": counts["no_native_path"],
            "final_options": len(rows) // 5,
            "ignored_retry_options": sum(x is not None for x in fallback.values()) - counts["recovered"]}


def validate_mixed_feasibility(report):
    """Reconstruct original and private alternatives before accepting any merged output."""
    if type(report) is not dict:
        return ["Expected a mixed feasibility report object."]
    diagnostics, problems = [], []
    try:
        _scope(report)
        references = four_stop.walking_references()
        retries = {item["id"]: item for item in report["retries"]}
        for first, merged in zip(report["queries"], report["merged"], strict=True):
            name = first["id"]
            ledger = report["projections"][name]
            original = inspect_query(first, ledger, references)
            item = retries.get(name)
            _equal(first["boarding_assessment"]["outcome"], "mixed" if item else "accepted",
                   "Expected refusal and acceptance within the same original search")
            fallback = _paired_query(item, first, original, ledger, references) if item else {}
            diagnostics.append(_merged(first, item, merged, ledger, original, fallback))
    except prior.ERRORS as error:
        problems.append("Mixed feasibility: " + str(error))
    passed = not problems and len(diagnostics) == len(CASE_IDS)
    report.update(mixed_feasibility_verified=passed, case_diagnostics=diagnostics, cases_passed=len(diagnostics),
                  retries_checked=sum(d["retried"] for d in diagnostics))
    for field in ("retained_options", "recovered_options", "no_feasible_options", "no_native_samples",
                  "final_options", "ignored_retry_options"):
        report[field] = sum(item[field] for item in diagnostics)
    return problems
