"""Replay private searches and independently rank every physically feasible pair."""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta

from routing_alternatives_oracle import ERRORS
import routing_competing_arrivals_fixture as fixture
import routing_mixed_feasibility_oracle as prior

_equal, _require = prior._equal, prior._require
# Absolute Wednesday arrival at C, independently of the fixture's ride durations.
ARRIVALS = {"faster": 5286, "tied": 5287, "slower": 5288}
CASE_IDS = tuple(f"{family}_{label}" for family in ("mixed", "same_day") for label in ARRIVALS)
RETRY_IDS = tuple(key for key in CASE_IDS for _ in range(2 if key.endswith("_faster") else 1))


def _projection(name, ledger, calendar):
    _equal(ledger, fixture.expected_ledger(name), "Bound competing timetable")
    family, label = name.rsplit("_", 1)
    template = family + "_recover"
    original = prior.fixture.expected_ledger(template)
    # Verify all template clocks independently, then substitute just the one
    # terminal time on each date, including inactive service dates.
    prior._projection(template, original, calendar)
    _equal(ledger["calendar_decisions"], original["calendar_decisions"], "Original service decisions")
    expected = deepcopy(original["instances"])
    for ride in expected:
        if ride["original_trip_id"] != "INTERSTOP_BC_150":
            continue
        day = datetime.fromisoformat(ride["original_service_date"])
        for field in ("arrivals", "departures"):
            ride["original_" + field][1] = ARRIVALS[label]
            ride["civil_" + field][1] = (day + timedelta(seconds=ARRIVALS[label])).isoformat()
            if ride["active"]:
                ride["projected_" + field][1] = 86400 + ARRIVALS[label]
    _equal(ledger["instances"], expected, "All competing service identities and clocks")
    return [row for row in expected if row["active"]]


def _inspect(query, name, calendar, rides, references):
    """Check the entire surviving catalog, walks, native paths and physical copies."""
    prior.native._query(query, {"id": name})
    stops, schedules = prior._catalog(query, rides, None)
    transfers, walks, _, physical = prior.boundary._walking(query, stops, calendar, references)
    choices = prior._sample_choices(query, calendar, stops, schedules, rides, walks, transfers)
    return prior._assess(query, calendar, choices, references, walks, transfers, physical)


def _private(item, first, calendar, active, references, depth, grid):
    name = first["id"]
    prior.boundary._fields(item, ("id", "query", "excluded_scoped_trip_id", "isolation"), "private search")
    _equal(item["id"], name, "Private search case")
    prefix = "projected-" + name + ".gtfs:"
    _equal(item["excluded_scoped_trip_id"], prefix + active[1+depth]["projected_trip_id"],
           "Exact removed service at each retry")
    _equal(item["isolation"], {k: v for k, v in prior.isolation.ISOLATION.items() if k != "control_phases"},
           "Private scenario sharing and parent integrity")
    query = item["query"]
    for key in ("id", "street_transfers_before", "walking_controls", "clock_alignment", "walking_index"):
        _equal(query[key], first[key], "Unchanged private " + key)
    remaining = active[:2] + active[2+depth:]
    result = _inspect(query, name, calendar, remaining, references)
    _equal(list(result), grid, "Paired native departure grid")
    _equal(query["boarding_assessment"]["outcome"], "accepted", "Private physical outcome")
    return result


def _scope(report):
    _require(report.get("status") in ("completed", "passed") and report.get("problems", []) == []
             and "error" not in report, "Incomplete competing-arrival experiment.")
    expected = {
        "networks_attempted": 6, "scenario_copies_attempted": 8, "queries_attempted": 14,
        "native_queries_attempted": 14, "walking_queries_attempted": 56, "control_queries_attempted": 0,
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
    for field in ("queries", "retries", "single_retry_samples", "merged"):
        _require(type(report[field]) is list, "Missing ordered " + field)
        ids = RETRY_IDS if field == "retries" else CASE_IDS
        _equal([row["id"] for row in report[field]], list(ids), "Complete ordered " + field)
    _require(type(report["projections"]) is dict and set(report["projections"]) == set(CASE_IDS),
             "Incomplete competing ledger inventory.")
    lifecycle = {
        "schema_version": 1, "stage": "synthetic_competing_arrivals", "synthetic_fixture_only": True,
        "real_project_datasets_read": 0, "melbourne_journeys_computed": 0, "routing_ready": False,
        "production_correction": False, "date_service_projection_used": True,
        "fixed_fixture_walking_correction": True, "temporary_workspace_created": True,
        "temporary_workspace_removed": True, "protected_inputs_unchanged": True,
        "case_definitions": [{"id": key, "projection_key": key, "family": "competing_arrivals",
                              "civil_departure": prior.four_stop.CIVIL} for key in CASE_IDS],
    }
    if lifecycle.keys() & report.keys() or report["status"] == "passed":
        for key, value in lifecycle.items():
            _equal(report.get(key), value, "Parent scope " + key)
    prior.isolation._runtime(report)


def _rank(start, active, access, walk):
    """Minimize arrival, then feeder departure and finally onward departure."""
    feasible = [(a, b) for a in active[:2] for b in active[2:]
                if a["projected_departures"][0] > start + access + 60
                and b["projected_departures"][0] > a["projected_arrivals"][1] + walk + 60]
    return min(feasible, key=lambda pair: (pair[1]["projected_arrivals"][1],
                pair[0]["projected_departures"][0], pair[1]["projected_departures"][0]), default=None)


def _decision(sec, record, source, index, feeders):
    if record is None:
        return dict(departure_seconds=sec, outcome="no_native_path", source=None, source_option=None,
                    final_option=None, scoped_trip_ids=[])
    _require(record["corrected_option"] is not None, "A refused option reached the output.")
    return dict(departure_seconds=sec, outcome="retained" if source == "original" else "recovered",
                source=source, source_option=record["corrected_option"], final_option=index,
                scoped_trip_ids=[feeders[record["first_trip_id"]], record["scoped_trip_id"]])


def _compare(active, queries, observed, baseline, merged):
    first = queries[0]
    name = first["id"]
    access = first["native_control"]["costs_before"]["access"][0]["seconds"]
    walk = first["walking_controls"][2]["rows"][0]["travel_time_seconds"]
    feeders = {r["original_trip_id"]: "projected-" + name + ".gtfs:" + r["projected_trip_id"]
               for r in active[:2]}
    arrivals = {r["original_trip_id"]: r["projected_arrivals"][1] for r in active}
    sources = ["original", "retry", "second_retry"]
    single, final, legs = [], [], []
    missed = improved = retained = recovered = 0
    for sec, original in observed[0].items():
        best = _rank(sec, active, access, walk)
        index = len(legs) // 5
        if original is None:
            _require(best is None and all(q[sec] is None for q in observed), "Inconsistent no-path sample.")
            single.append(_decision(sec, None, None, None, feeders))
            final.append(single[-1])
            continue
        _require(best is not None, "No physical connection for returned departure.")
        refused = original["corrected_option"] is None
        initial = observed[int(refused)][sec]
        _require(initial is not None, "Missing first fallback.")
        single.append(_decision(sec, initial, sources[int(refused)], index, feeders))
        delay = arrivals[initial["second_trip_id"]] - best[1]["projected_arrivals"][1]
        _require(delay in (0, 1), "Unexplained arrival loss in single retry.")
        missed += int(delay > 0)
        winner = [ride["original_trip_id"] for ride in best]
        matches = [i for i, query in enumerate(observed) if query[sec] is not None and
                   [query[sec]["first_trip_id"], query[sec]["second_trip_id"]] == winner]
        _require(len(matches) == 1, "Missing or ambiguous earliest physical pair.")
        pos, = matches
        _require((pos > 0) == refused, "An accepted original was displaced.")
        choice = observed[pos][sec]
        _equal(choice["first_trip_id"], original["first_trip_id"], "Original feeder")
        final.append(_decision(sec, choice, sources[pos], index, feeders))
        offset = choice["corrected_option"] * 5
        rows = queries[pos]["boarding_assessment"]["corrected_rows"][offset:offset+5]
        legs.extend(dict(row, option=index) for row in rows)
        improved += int(arrivals[choice["second_trip_id"]] < arrivals[initial["second_trip_id"]])
        retained += int(not refused)
        recovered += int(refused)
    _equal(baseline, {"id": name, "samples": single}, "All single-retry decisions")
    _equal(merged, {"id": name, "samples": final, "rows": legs}, "Best observed choices and complete final legs")
    _require(retained and recovered and retained + recovered < 60, "Empty departure cohort.")
    _equal(missed, recovered if name.endswith("_faster") else 0, "Single-retry counterexamples")
    _equal(improved, missed, "All and only later winners recovered")
    return dict(id=name, status="passed", retries_checked=len(queries)-1, retained_options=retained,
                recovered_options=recovered, no_native_samples=60-retained-recovered, final_options=len(legs)//5,
                baseline_suboptimal_options=missed, improved_options=improved)


def validate_competing_arrivals(report):
    """Rebuild every decision using only the timetable and fully checked observations."""
    if type(report) is not dict:
        return ["Expected a competing arrivals report object."]
    diagnostics, problems = [], []
    try:
        _scope(report)
        references = prior.four_stop.walking_references()
        grid = None
        for first, baseline, merged in zip(report["queries"], report["single_retry_samples"],
                                            report["merged"], strict=True):
            name = first["id"]
            calendar = {"id": "mixed_day_transfer" if name.startswith("mixed_") else "same_day_transfer",
                        "expected_trip_ids": ["INTERSTOP_AB", "INTERSTOP_BC"]}
            active = _projection(name, report["projections"][name], calendar)
            observed = [_inspect(first, name, calendar, active, references)]
            if grid is None:
                grid = list(observed[0])
            _equal(list(observed[0]), grid, "Matched samples across all six timetables")
            _equal(first["boarding_assessment"]["outcome"], "mixed", "Original boarding outcome")
            queries = [first]
            for item in report["retries"]:
                if item["id"] == name:
                    observed.append(_private(item, first, calendar, active, references, len(queries), grid))
                    queries.append(item["query"])
            diagnostics.append(_compare(active, queries, observed, baseline, merged))
    except ERRORS as error:
        problems.append("Competing arrivals: " + str(error))
    report.update(competing_arrivals_verified=not problems and len(diagnostics) == len(CASE_IDS),
                  case_diagnostics=diagnostics, cases_passed=len(diagnostics))
    for field in ("retries_checked", "retained_options", "recovered_options", "no_native_samples",
                  "final_options", "baseline_suboptimal_options", "improved_options"):
        report[field] = sum(item[field] for item in diagnostics)
    return problems
