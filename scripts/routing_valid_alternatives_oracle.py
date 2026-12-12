"""Rank feasible journeys independently and verify the decision to skip each search."""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta

from routing_alternatives_oracle import ERRORS
import routing_competing_arrivals_oracle as competing
import routing_valid_alternatives_fixture as fixture
import routing_mixed_feasibility_oracle as prior

_equal, _require = prior._equal, prior._require
# Absolute Wednesday arrival at C, independently of the fixture's ride durations.
ARRIVALS = {"express": 5168, "faster": 5227, "tied": 5228, "slower": 5229}
CASE_IDS = tuple(f"{family}_{label}" for family in ("mixed", "same_day") for label in ARRIVALS)
RETRY_IDS = tuple(key for key in CASE_IDS if key.endswith(("_express", "_faster")))


def _projection(name, ledger, calendar):
    _equal(ledger, fixture.expected_ledger(name), "Bound valid alternatives timetable")
    family, label = name.rsplit("_", 1)
    template = family + "_valid"
    original = prior.fixture.expected_ledger(template)
    # Verify all template clocks independently, then substitute just the one
    # terminal time on each date, including inactive service dates.
    prior._projection(template, original, calendar)
    _equal(ledger["calendar_decisions"], original["calendar_decisions"], "Original service decisions")
    expected = deepcopy(original["instances"])
    for ride in expected:
        if ride["original_trip_id"] != "INTERSTOP_BC_120":
            continue
        day = datetime.fromisoformat(ride["original_service_date"])
        for field in ("arrivals", "departures"):
            ride["original_" + field][1] = ARRIVALS[label]
            ride["civil_" + field][1] = (day + timedelta(seconds=ARRIVALS[label])).isoformat()
            if ride["active"]:
                ride["projected_" + field][1] = 86400 + ARRIVALS[label]
    _equal(ledger["instances"], expected, "All original service identities and clocks")
    return [row for row in expected if row["active"]]


def _scope(report):
    _require(report.get("status") in ("completed", "passed") and report.get("problems", []) == []
             and "error" not in report, "Incomplete valid alternatives experiment.")
    expected = {
        "networks_attempted": 8, "scenario_copies_attempted": 4, "queries_attempted": 12,
        "native_queries_attempted": 12, "walking_queries_attempted": 48, "control_queries_attempted": 0,
        "itinerary_mode": "isolated_legs", "transit_itinerary_serialization_used": True,
        "native_transit_router_modified": False, "fixed_artificial_access_egress_costs": False,
        "explicit_egress_pad_seconds": 60, "interstop_transfer_model": "unchanged_native_street_transfers",
        "physical_transfer_model": "interstop_B_IN_to_B_OUT_native_street_walk",
        "boarding_model": "post_serialization_per_option", "retry_model": "private_r5_remove_trips_scenario_copy",
        "request_source_sha256": prior.four_stop.reviewed.REQUEST_SOURCE_SHA256,
        "transfer_source_sha256": prior.four_stop.TRANSFER_SOURCE_SHA256,
    }
    for key, value in expected.items():
        _equal(report.get(key), value, "Scope " + key)
    for field in ("queries", "retries", "baseline_samples", "screening", "merged"):
        _require(type(report[field]) is list, "Missing ordered " + field)
        ids = RETRY_IDS if field == "retries" else CASE_IDS
        _equal([row["id"] for row in report[field]], list(ids), "Complete ordered " + field)
    _require(type(report["projections"]) is dict and set(report["projections"]) == set(CASE_IDS),
             "Incomplete valid alternatives ledger inventory.")
    lifecycle = {
        "schema_version": 1, "stage": "synthetic_valid_alternatives", "synthetic_fixture_only": True,
        "real_project_datasets_read": 0, "melbourne_journeys_computed": 0, "routing_ready": False,
        "production_correction": False, "date_service_projection_used": True,
        "fixed_fixture_walking_correction": True, "temporary_workspace_created": True,
        "temporary_workspace_removed": True, "protected_inputs_unchanged": True,
        "case_definitions": [{"id": key, "projection_key": key, "family": "valid_alternatives",
                              "civil_departure": prior.four_stop.CIVIL} for key in CASE_IDS],
    }
    if lifecycle.keys() & report.keys() or report["status"] == "passed":
        for key, value in lifecycle.items():
            _equal(report.get(key), value, "Parent scope " + key)
    prior.isolation._runtime(report)


def _compare(active, first, item, original, alternative, screen, baseline, merged):
    """Validate both the untouched first result and every selected five-leg copy."""
    name = first["id"]
    prefix = "projected-" + name + ".gtfs:"
    feeders = {r["original_trip_id"]: prefix + r["projected_trip_id"] for r in active[:2]}
    early, late = active[2:]
    gain = early["projected_arrivals"][1] - late["projected_arrivals"][1]
    _equal(screen, {"id": name, "original_trip": prefix + early["projected_trip_id"],
                    "alternative_trip": prefix + late["projected_trip_id"],
                    "scheduled_gain_seconds": gain, "search_required": gain > 0}, "Schedule comparison")
    _equal(item is not None, gain > 0, "Strictly beneficial search")
    access = first["native_control"]["costs_before"]["access"][0]["seconds"]
    walk = first["walking_controls"][2]["rows"][0]["travel_time_seconds"]
    before, final, rows = [], [], []
    losses, savings = [], []
    for sec, old in original.items():
        best = competing._rank(sec, active, access, walk)
        index = len(rows) // 5
        before.append(competing._decision(sec, old, "original", index, feeders))
        if old is None:
            _require(best is None and alternative.get(sec) is None, "A reachable journey was lost.")
            final.append(before[-1])
            continue
        _require(best is not None and old["physical_gap_seconds"] > 60,
                 "Original must be physically feasible.")
        _equal(old["first_trip_id"], best[0]["original_trip_id"], "Best feeder identity")
        _equal(old["second_trip_id"], early["original_trip_id"], "Initial onward identity")
        loss = early["projected_arrivals"][1] - best[1]["projected_arrivals"][1]
        losses.append(loss)
        candidate, query, source = old, first, "original"
        if loss > 0:
            candidate, query, source = alternative[sec], item["query"], "retry"
            _require(candidate is not None, "Missing observed improvement.")
            _equal(candidate["first_trip_id"], old["first_trip_id"], "Original feeder preserved")
        _equal(candidate["second_trip_id"], best[1]["original_trip_id"], "Earliest arrival and tie break")
        decision = competing._decision(sec, candidate, source, index, feeders)
        if loss > 0:
            decision["outcome"] = "improved"
        final.append(decision)
        start = 5 * candidate["corrected_option"]
        group = query["boarding_assessment"]["corrected_rows"][start:start+5]
        rows.extend(dict(leg, option=index) for leg in group)
        old_end = first["boarding_assessment"]["corrected_rows"][old["corrected_option"]*5+4]
        saved = (prior.chronology._arrival(old_end) - prior.chronology._arrival(group[4])).total_seconds()
        _equal(saved, float(loss), "Measured end-to-end saving")
        savings.append(int(saved))
    _equal(baseline, {"id": name, "samples": before}, "Original valid decisions")
    _equal(merged, {"id": name, "samples": final, "rows": rows}, "Optimal final decisions and observed legs")
    _require(0 < len(losses) < 60 and set(losses) == {max(0, gain)}, "Missing required control cohort.")
    improved = sum(x > 0 for x in savings)
    return dict(id=name, status="passed", retries_checked=int(item is not None),
                searches_avoided=int(item is None), original_options=len(losses),
                retained_options=len(losses)-improved, improved_options=improved,
                no_native_samples=60-len(losses), final_options=len(rows)//5,
                baseline_suboptimal_options=sum(x > 0 for x in losses), saved_seconds_per_journey=savings[0])


def validate_valid_alternatives(report):
    """Reconstruct all clocks, opportunities and choices without the worker's selector."""
    if type(report) is not dict:
        return ["Expected a valid alternatives report object."]
    diagnostics, problems = [], []
    try:
        _scope(report)
        references = prior.four_stop.walking_references()
        private = {entry["id"]: entry for entry in report["retries"]}
        grid = None
        for first, screen, baseline, merged in zip(report["queries"], report["screening"],
                                                  report["baseline_samples"], report["merged"], strict=True):
            name = first["id"]
            calendar = {"id": "mixed_day_transfer" if name.startswith("mixed_") else "same_day_transfer",
                        "expected_trip_ids": ["INTERSTOP_AB", "INTERSTOP_BC"]}
            active = _projection(name, report["projections"][name], calendar)
            original = competing._inspect(first, name, calendar, active, references)
            _equal(first["boarding_assessment"]["outcome"], "accepted", "All originals feasible")
            _require({entry["first_trip_id"] for entry in original.values() if entry} ==
                     {ride["original_trip_id"] for ride in active[:2]}, "Both feeders must be represented.")
            if grid is None:
                grid = list(original)
            _equal(list(original), grid, "Same departure grid across timetables")
            item = private.get(name)
            alternative = (competing._private(item, first, calendar, active, references, 1, grid)
                           if item is not None else {})
            diagnostics.append(_compare(active, first, item, original, alternative, screen, baseline, merged))
    except ERRORS as error:
        problems.append("Valid alternatives: " + str(error))
    report.update(valid_alternatives_verified=not problems and len(diagnostics) == len(CASE_IDS),
                  case_diagnostics=diagnostics, cases_passed=len(diagnostics))
    for field in ("retries_checked", "searches_avoided", "original_options", "retained_options",
                  "improved_options", "no_native_samples", "final_options", "baseline_suboptimal_options"):
        report[field] = sum(entry[field] for entry in diagnostics)
    return problems
