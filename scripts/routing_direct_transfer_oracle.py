"""Independently check direct and one-transfer choices in one native query.

The original five-stop graph, walking paths and clock contracts are reused.
This module adds literal direct-service clocks, complete mixed-length options,
and an explicit preference for fewer rides only after destination arrival.
It imports no new fixture, itinerary adapter, worker, or routing engine.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta
import hashlib
from itertools import product
import json

import routing_transfer_final_walk_oracle as previous


_equal, _require = previous._equal, previous._require
_expect, _fields, _stamp = previous._expect, previous._fields, previous._stamp
baseline, chronology = previous.frozen, previous.chronology
FAMILIES, CIVIL, ANCHOR = previous.FAMILIES, previous.CIVIL, previous.ANCHOR
LABELS = {"direct_faster": "slower", "tied": "tied", "transfer_faster": "faster"}
DESTINATIONS = {label: previous.DESTINATIONS[old] for label, old in LABELS.items()}
CASE_IDS = tuple(f"{family}_{label}" for family in FAMILIES for label in DESTINATIONS)
SELECTION_POLICY = ["destination_arrival", "ride_count", "boarding_times", "scoped_trip_ids"]
DIRECT_DISTANCE_M = 2005.688911374  # Independent EPSG:4326 -> EPSG:32631 endpoint calculation.
FINGERPRINTS = {
    "mixed": {
        "source_sha256": "2049d1179b694fffaf845889137dfc844be87f5b332310d467862200395f715f",
        "projected_sha256": "99a7062e0da3310bc90e442a3428bfede870ed132ca934b7567cc484063d5973",
        "source_table_sha256": "8eac9880563b44394095225a54f456e88eb9071f93ca3d6228ac01ace82603bb",
        "projected_table_sha256": "31c13efb3bfc12a2b2fff7f12e3f4ae2a5ced341d0f1b7ae6062fec5fdd59881",
    },
    "same_day": {
        "source_sha256": "5960b0ca0e08217d5f134ae53078630d154c668614e12954680aa2bbe855498a",
        "projected_sha256": "84b6f445753c9653770d4bde70a0ae06289ffc3ecd5e23de5bcf2e5e0cd791bf",
        "source_table_sha256": "9af3e83c15dd62e0daf0a7c6f910e9f6925ebed7ce7b0100e849da9e08dc78a3",
        "projected_table_sha256": "61a50aa93be5b4a6f8098ab21babecdc3791b13a5de896f9e9542b352255fb74",
    },
}
TOTALS = ("native_samples", "native_options", "candidate_options", "candidate_legs", "added_options",
          "final_options", "no_path_samples", "direct_options", "transfer_options", "direct_winners",
          "transfer_winners", "destination_ties", "direct_only_samples", "stop_only_mistakes", "saved_1_second")
QUERY_FIELDS = ("id", "projection_key", "departure", "destination_lon", "departure_time_window_seconds",
    "max_time_seconds", "max_time_walking_seconds", "max_public_transport_rides", "transport_modes",
    "network_timezone", "geometry_crs", "order_invariant", "native_catalog_before", "native_catalog_after",
    "active_service_bits", "walking_controls", "street_transfers_before", "street_transfers_after", "walking_index",
    "walking_limits", "clock_alignment", "walks_before", "walks_after", "native_control", "rows", "candidates", "decisions")


def expected_instances(family):
    """Keep the dated feeders and C service; independently replace the D service."""
    instances = deepcopy(previous.expected_instances(family))
    for ride in instances:
        if ride["original_trip_id"] != "INTERSTOP_BC_61":
            continue
        day = ride["original_service_date"]
        times = [3930, 5228]
        clocks = [datetime.fromisoformat(day) + timedelta(seconds=value) for value in times]
        projected = [int((clock - ANCHOR).total_seconds()) for clock in clocks] if ride["active"] else None
        ride.update(original_trip_id="INTERSTOP_DIRECT_AD", original_route_id="INTERSTOP_ROUTE_AD",
                    original_stop_ids=["INTERSTOP_A", "INTERSTOP_D"],
                    projected_trip_id=previous._projected("INTERSTOP_DIRECT_AD", day) if ride["active"] else None,
                    original_arrivals=times.copy(), original_departures=times.copy(),
                    civil_arrivals=[clock.isoformat() for clock in clocks],
                    civil_departures=[clock.isoformat() for clock in clocks],
                    projected_arrivals=projected, projected_departures=deepcopy(projected))
    return instances


def _projection(family, ledger):
    identity = dict(schema_version=1, projection_id="homereach_direct_transfer_projection_v1",
        fixture_kind="direct_transfer", case_id=family, anchor_date="2026-10-13", timezone="Australia/Melbourne",
        source_dates=list(previous.SOURCE_DATES), max_source_seconds=90600 if family == "mixed" else 5288,
        original_source_unchanged=True, production_ready=False, calendar_decisions=previous._calendar(family),
        instances=expected_instances(family))
    coverage = dict(max_source_seconds_cap=90600, lookback_days=1, query_window_seconds=360,
        max_trip_duration_minutes=40, scope="fixed_non_dst_fixture_dates", all_required_dates_covered=True,
        queries=[dict(id=f"{family}_{label}", civil_departure=CIVIL, latest_arrival="2026-10-14T01:46:00",
            earliest_service_date="2026-10-13", latest_service_date="2026-10-14",
            required_service_dates=["2026-10-13", "2026-10-14"], covered=True) for label in DESTINATIONS])
    _fields(ledger, (*identity, "coverage", *FINGERPRINTS[family]), "Direct/transfer projection ledger")
    _expect(ledger, **identity, coverage=coverage)
    for key, pinned in FINGERPRINTS[family].items():
        observed = ledger[key]
        if key.endswith("table_sha256"):
            _require(baseline.strict._hashes(observed, baseline.strict.MEMBERS), "Incomplete table inventory.")
            observed = hashlib.sha256(json.dumps(observed, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        _equal(observed, pinned, "Pinned direct/transfer " + key)
    for table in ("agency.txt", "stops.txt", "routes.txt", "shapes.txt"):
        _equal(ledger["source_table_sha256"][table], ledger["projected_table_sha256"][table],
               "Projection preserves " + table)
    return [ride for ride in identity["instances"] if ride["active"]]


def _prefix(family):
    return "direct-transfer-projected-" + family + ".gtfs:"


def _catalog(query, active):
    catalog = query["native_catalog_before"]
    _fields(catalog, ("stops", "services", "schedules"), "Direct/transfer native catalog")
    _equal(query["native_catalog_after"], catalog, "Unchanged direct/transfer catalog")
    prefix = _prefix(query["projection_key"])
    stops = list(previous.STOPS)
    _equal(sorted(catalog["stops"], key=lambda row: row["stop_index"]),
           [dict(stop_index=i, stop_id=stop, scoped_stop_id=prefix + stop) for i, stop in enumerate(stops)],
           "Unchanged five-stop identities")
    services = [active[0]["projected_service_id"], active[2]["projected_service_id"]]
    _equal(sorted(catalog["services"], key=lambda row: row["service_code"]),
           [dict(service_code=i, service_id=value) for i, value in enumerate(services)], "Dated native services")
    _equal(sorted(query["active_service_bits"]), [0, 1], "Both active service dates")
    by_id = {ride["projected_trip_id"]: ride for ride in active}
    result, seen = {}, set()
    for observed in catalog["schedules"]:
        trip = observed["trip_id"]
        _require(trip in by_id and trip not in seen, "Unknown or repeated native scheduled trip.")
        ride = by_id[trip]
        index = observed["pattern_index"], observed["trip_index"]
        _require(all(type(value) is int and value >= 0 for value in index) and index not in result,
                 "Ambiguous native trip coordinates.")
        _equal(observed, dict(pattern_index=index[0], trip_index=index[1], trip_id=trip,
            scoped_trip_id=prefix + trip, route_id=ride["original_route_id"],
            service_code=services.index(ride["projected_service_id"]), stop_ids=ride["original_stop_ids"],
            stop_indices=[stops.index(stop) for stop in ride["original_stop_ids"]],
            arrivals=ride["projected_arrivals"], departures=ride["projected_departures"], frequency_based=False),
            "Complete direct/transfer native schedule")
        result[index] = observed
        seen.add(trip)
    _equal(seen, set(by_id), "All four active scheduled instances")
    _equal(len({index[0] for index in result}), 3, "Three distinct route patterns")
    for corridor in {tuple(ride["original_stop_ids"]) for ride in active}:
        _equal(len({index[0] for index, schedule in result.items()
                    if tuple(schedule["stop_ids"]) == corridor}), 1,
               "One native pattern per independently dated corridor")
    return result


def _references(longitude):
    result = previous._references(longitude)
    path = [[0.006, 0.018], [0.024, 0.018]]
    distance = baseline.geometry._length(path)
    result["bus_AD"] = dict(start=path[0], end=path[-1], path=path, distance_m=distance,
                            length_tolerance_m=max(2.0, 0.002 * distance))
    return result


def _transfers(query):
    """Derive R5's closest-stop-per-pattern pruning on the unchanged street grid.

    TransferFinder's 1000-metre search reaches adjacent 666799-mm edges. Its
    strict improvement check leaves equal-distance ties to map iteration.
    With patterns AB, AD and BC, D therefore keeps one of B_OUT and C; the
    original BD pattern no longer independently retains B_OUT. Street edges
    themselves remain unchanged and every observed transfer must be preserved.

    Pinned upstream source: r5py/r5, tag v7.5.1-r5py,
    src/main/java/com/conveyal/r5/transit/TransferFinder.java,
    findTransfers and retainClosestStopsOnPatterns; the 1000-metre constant
    is TRANSFER_DISTANCE_LIMIT_METERS in the same tag's TransitLayer.java.
    """
    before = query["street_transfers_before"]
    _equal(query["street_transfers_after"], before, "Unchanged native transfer pruning result")
    _require(type(before) is list and len(before) == 5, "Complete native transfer origins required.")
    stops = list(previous.STOPS)
    neighbors = ({1}, {0, 2}, {1, 4}, {4}, {2, 3})
    patterns = ({0, 1}, {0, 4}, {2, 3})
    _equal(sorted(row["stop_index"] for row in before), list(range(5)), "Unique native transfer origins")
    for row in before:
        source = row["stop_index"]
        _require(type(source) is int and 0 <= source < 5, "Invalid native transfer origin index.")
        closest = [neighbors[source] & pattern for pattern in patterns if neighbors[source] & pattern]
        allowed = {frozenset(chosen) for chosen in product(*closest)}
        retained = [edge["to_stop_index"] for edge in row["transfers"]]
        _require(len(retained) == len(set(retained)) and frozenset(retained) in allowed,
                 "Native transfers violate closest-stop-per-pattern pruning.")
        expected = dict(stop_index=source, stop_id=stops[source], transfers=[
            dict(to_stop_index=target, to_stop_id=stops[target], distance_mm=666799) for target in sorted(retained)])
        _equal(dict(row, transfers=sorted(row["transfers"], key=lambda edge: edge["to_stop_index"])), expected,
               "Native transfer distances and target identities")


def _native_chain(chain, start, schedules, walks):
    _require(type(chain) is list and len(chain) in (3, 5), "Native journey needs three or five complete states.")
    if len(chain) == 5:
        return previous._native_chain(chain, start, schedules, walks)
    ride = schedules[chain[1]["pattern"], chain[1]["trip"]]
    _equal(ride["stop_ids"], ["INTERSTOP_A", "INTERSTOP_D"], "Native direct corridor")
    walk = next(cost["seconds"] for cost in walks["costs"]["egress"] if cost["stop_id"] == "INTERSTOP_D")
    foot = dict(pattern=-1, trip=-1, board_time=-1, board_stop_position=-1, alight_stop_position=-1,
                access_mode="WALK", egress_mode=None)
    _equal(chain, [dict(foot, time=start + 12, round=0, stop=0),
        dict(time=ride["arrivals"][-1], board_time=ride["departures"][0], pattern=ride["pattern_index"],
             trip=ride["trip_index"], round=1, stop=4, board_stop_position=0, alight_stop_position=1,
             access_mode="WALK", egress_mode=None),
        dict(foot, time=ride["arrivals"][-1] + walk, round=0, stop=-1, board_time=0,
             board_stop_position=0, alight_stop_position=0, egress_mode="WALK")], "Every direct native state")
    _require(ride["departures"][0] > start + 72 and 12 + walk <= 1200
             and 0 < chain[-1]["time"] - start <= 2400, "Native direct journey violates physical bounds.")
    return (ride["scoped_trip_id"],)


def _identity_order(rides):
    return len(rides), tuple(ride["projected_departures"][0] for ride in rides), tuple(
        ride["projected_trip_id"] for ride in rides)


def _score(rides, egress):
    last = rides[-1]
    arrival = last["projected_arrivals"][-1] + 60 + egress[last["original_stop_ids"][-1]]
    return arrival, *_identity_order(rides)


def feasible_journeys(start, active, egress, *, maximum=2400, maximum_walk=1200):
    """Calculate one- and two-ride choices from original dates and physical walks."""
    early, late, direct, onward = active
    alternatives = [(direct,), (early, onward), (late, onward)]
    result = []
    for rides in alternatives:
        if rides[0]["projected_departures"][0] <= start + 72:
            continue
        transfer = 667 if len(rides) == 2 else 0
        if transfer and onward["projected_departures"][0] <= rides[0]["projected_arrivals"][-1] + transfer + 60:
            continue
        end = rides[-1]["original_stop_ids"][-1]
        if 12 + transfer + egress[end] <= maximum_walk and _score(rides, egress)[0] - start <= maximum:
            result.append(rides)
    return sorted(result, key=_identity_order)


def _direct_legs(group, option, start, ride, walks, references):
    access = walks["paths"]["access"][0]
    egress = next(path for path in walks["paths"]["egress"] if path["stop_id"] == "INTERSTOP_D")
    board, alight = ride["projected_departures"][0], ride["projected_arrivals"][-1]
    clocks = ((start, 12, 0), (board, alight - board, board - start - 12),
              (alight + 60, egress["travel_time_seconds"], 0))
    for segment, (row, (departure, duration, wait)) in enumerate(zip(group, clocks, strict=True)):
        common = dict(from_id="synthetic_origin", to_id="synthetic_destination", option=option, segment=segment,
            departure_time=_stamp(departure), travel_time_seconds=float(duration), wait_time_seconds=float(wait),
            geometry_nonempty=True)
        if segment == 1:
            baseline.reviewed._bus_geometry(row, references["bus_AD"])
            _require(abs(row["distance_m"] - DIRECT_DISTANCE_M) < 1e-6, "Direct BUS projected distance changed.")
            expected = dict(common, mode="BUS", agency_id="INTERSTOP", route_id="INTERSTOP_ROUTE_AD",
                start_stop_id="INTERSTOP_A", end_stop_id="INTERSTOP_D", distance_m=row["distance_m"],
                geometry=dict(type="LineString", coordinates=references["bus_AD"]["path"]))
        else:
            path = access if segment == 0 else egress
            expected = dict(common, mode="WALK", agency_id=None, route_id=None, start_stop_id=None,
                            end_stop_id=None, distance_m=path["distance_m"], geometry=path["geometry"])
        _equal(row, expected, "Complete direct candidate leg")
    _require(clocks[1][2] > 60, "Direct boarding requires more than sixty seconds.")
    _equal(sum(row["travel_time_seconds"] + row["wait_time_seconds"] for row in group) + 60,
           alight + 60 + egress["travel_time_seconds"] - start, "Direct journey includes exactly one final pad")


def _candidate(option, row_start, start, rides, egress, native, prefix):
    identities = tuple(prefix + ride["projected_trip_id"] for ride in rides)
    end = rides[-1]["original_stop_ids"][-1]
    return dict(option=option, row_start=row_start, leg_count=2 * len(rides) + 1, ride_count=len(rides),
        journey_kind="direct" if len(rides) == 1 else "transfer", departure_seconds=start,
        scoped_trip_ids=list(identities), boarding_seconds=[ride["projected_departures"][0] for ride in rides],
        arrival_with_pad=_score(rides, egress)[0], origin="native" if identities in native else "timetable",
        native_path_index=native.get(identities), end_stop_id=end, egress_seconds=egress[end])


def _empty(start):
    return dict(option=None, row_start=None, leg_count=0, ride_count=0, journey_kind=None, departure_seconds=start,
        scoped_trip_ids=[], boarding_seconds=[], arrival_with_pad=None, origin=None, native_path_index=None,
        end_stop_id=None, egress_seconds=None)


def _query(query, active):
    _fields(query, QUERY_FIELDS, "Direct/transfer query")
    family = query["projection_key"]
    label = query["id"].removeprefix(family + "_")
    _expect(query, id=family + "_" + label, departure=CIVIL, destination_lon=DESTINATIONS[label],
        departure_time_window_seconds=360, max_time_seconds=2400, max_time_walking_seconds=1200,
        max_public_transport_rides=2, transport_modes=["BUS"], network_timezone="Australia/Melbourne",
        geometry_crs="EPSG:4326", order_invariant=True)
    catalog = _catalog(query, active)
    references = _references(query["destination_lon"])
    walks = previous._walks(query, LABELS[label], references)
    controls = previous._controls(query, references)
    previous._index(query)
    _transfers(query)
    previous._clock(query, walks)
    samples, rows = query["native_control"]["samples"], query["rows"]
    _require(type(rows) is list, "Candidate rows must be an ordered list.")
    _equal([sample["departure_seconds"] for sample in samples], [90000 + t for t in previous.OFFSETS],
           "Complete direct/transfer departure samples")
    egress = {cost["stop_id"]: cost["seconds"] for cost in walks["costs"]["egress"]}
    totals = dict.fromkeys(TOTALS, 0)
    candidates, decisions, row_start = [], [], 0
    prefix = _prefix(family)
    for sample in samples:
        start = sample["departure_seconds"]
        _fields(sample, ("departure_seconds", "derived_civil_departure", "chains"), "Native departure sample")
        _equal(sample["derived_civil_departure"], _stamp(start), "Civil sample clock")
        _require(type(sample["chains"]) is list and len(sample["chains"]) <= 2, "Unbounded native alternatives.")
        native = {}
        for index, chain in enumerate(sample["chains"]):
            identity = _native_chain(chain, start, catalog, walks)
            _require(identity not in native, "Duplicated native direct/transfer journey.")
            native[identity] = index
        journeys = feasible_journeys(start, active, egress)
        # R5 retains the earliest feeder at C and the direct ride at D.
        first_by_terminal = {}
        for rides in journeys:
            first_by_terminal.setdefault(rides[-1]["original_stop_ids"][-1], rides)
        expected_native = {tuple(prefix + ride["projected_trip_id"] for ride in rides)
                           for rides in first_by_terminal.values()}
        _equal(set(native), expected_native, "Complete observed direct and transfer paths")
        totals["native_options"] += len(native)
        sample_candidates = []
        for rides in journeys:
            candidate = _candidate(len(candidates), row_start, start, rides, egress, native, prefix)
            length = candidate["leg_count"]
            group = rows[row_start:row_start + length]
            _require(len(group) == length, "Incomplete mixed-size candidate rows.")
            for row in group:
                _fields(row, chronology.ROW_FIELDS, "Candidate serialized row")
            if len(rides) == 1:
                _direct_legs(group, candidate["option"], start, rides[0], walks, references)
            else:
                previous._legs(group, candidate["option"], start, rides, walks, controls, references)
            candidates.append(candidate)
            sample_candidates.append(candidate)
            row_start += length
            totals[candidate["journey_kind"] + "_options"] += 1
        if not journeys:
            decisions.append(_empty(start))
            totals["no_path_samples"] += 1
            continue
        selected_index = min(range(len(journeys)), key=lambda i: _score(journeys[i], egress))
        selected = sample_candidates[selected_index]
        decisions.append(selected)
        totals[selected["journey_kind"] + "_winners"] += 1
        kinds = {item["journey_kind"] for item in sample_candidates}
        totals["direct_only_samples"] += int(kinds == {"direct"})
        finishes = {item["journey_kind"]: item["arrival_with_pad"] for item in sample_candidates}
        totals["destination_ties"] += int(len(finishes) == 2 and len(set(finishes.values())) == 1)
        stop_choice = min(journeys, key=lambda rides: (rides[-1]["projected_arrivals"][-1], *_identity_order(rides)))
        lost = _score(stop_choice, egress)[0] - selected["arrival_with_pad"]
        totals["stop_only_mistakes"] += int(lost > 0)
        totals["saved_1_second"] += int(lost == 1)
    _equal(row_start, len(rows), "No trailing or hidden mixed-size option rows")
    _equal(query["candidates"], candidates, "Every candidate identity, row span and native reference")
    _equal(query["decisions"], decisions, "Arrival-first selection and fewer-rides tie rule")
    totals.update(native_samples=len(samples), candidate_options=len(candidates), candidate_legs=row_start,
                  added_options=len(candidates) - totals["native_options"], final_options=len(samples) - totals["no_path_samples"])
    return dict(id=query["id"], **totals, d_walk_seconds=egress["INTERSTOP_D"], c_walk_seconds=egress["INTERSTOP_C"],
        direct_arrival_with_pad=active[2]["projected_arrivals"][-1] + 60 + egress["INTERSTOP_D"],
        transfer_arrival_with_pad=active[3]["projected_arrivals"][-1] + 60 + egress["INTERSTOP_C"])


def _scope(report):
    _require(report["status"] in ("completed", "passed") and "error" not in report, "Native experiment incomplete.")
    _equal(report.get("problems", []), [], "Native experiment problems")
    _expect(report, selection_policy=SELECTION_POLICY, native_queries_attempted=6, networks_attempted=2,
        walking_queries_attempted=30, scenario_copies_attempted=0, controls_read=0, fallback_queries_attempted=0,
        native_transit_router_modified=False, fixed_artificial_access_egress_costs=False, explicit_egress_pad_seconds=60,
        interstop_transfer_model="unchanged_native_street_transfers",
        physical_transfer_model="interstop_B_IN_to_B_OUT_native_street_walk",
        request_source_sha256=baseline.reviewed.REQUEST_SOURCE_SHA256,
        transfer_source_sha256=baseline.TRANSFER_SOURCE_SHA256, serializer_source_sha256=chronology.UPSTREAM_SOURCE_SHA256)
    if report["status"] == "passed" or "stage" in report:
        _expect(report, status="passed", stage="synthetic_direct_transfer", schema_version=1,
            synthetic_fixture_only=True, real_project_datasets_read=0, melbourne_journeys_computed=0,
            routing_ready=False, production_correction=False, date_service_projection_used=True,
            fixed_fixture_walking_correction=True, protected_inputs_unchanged=True,
            temporary_workspace_created=True, temporary_workspace_removed=True,
            input_fingerprints_verified=True, source_fingerprints_verified=True)
    _equal(set(report["projections"]), set(FAMILIES), "Both source-date calendar ledgers")
    _equal([query["id"] for query in report["queries"]], list(CASE_IDS), "Six direct/transfer queries")
    engine = report["engine"]
    _expect(engine, r5py="1.1.7", sha256=baseline.ENGINE_SHA256, jvm_started=True, classpath_verified=True,
            temporary_directory_verified=True, python_routing_jobs=1, default_configuration_files=[],
            python_guard_scope="Python file mutations and socket operations; not a Java/native sandbox")
    _require(type(engine["java_version"]) is str and engine["java_version"].startswith("21.")
             and type(engine["max_heap_bytes"]) is int and 0 < engine["max_heap_bytes"] <= 1024 ** 3
             and type(engine["rasterio_imported"]) is str and engine["rasterio_imported"], "Invalid native runtime audit.")
    baseline.reviewed._global_corrections(report, engine)
    _expect(report["itinerary_adapter"], legs_snapshotted=2742)
    _expect(report["walking_correction"]["origin"], routers_created=48, origins_initialized=48,
            states_registered=54, reverse_states_rebuilt=12)
    _expect(report["walking_correction"]["geometry"], segments_constructed=54)
    _equal(report["warnings"], ["The currently loaded GTFS data sets do not define any services on 2026-10-14."],
           "Retained service-date warning")


def validate_direct_transfer(report):
    """Recompute every derived field while leaving original observations intact."""
    if type(report) is not dict:
        return ["Expected a direct/transfer report object."]
    problems, diagnostics = [], []
    try:
        _scope(report)
        active = {family: _projection(family, report["projections"][family]) for family in FAMILIES}
        diagnostics = [_query(query, active[query["projection_key"]]) for query in report["queries"]]
    except previous.ERRORS as error:
        problems.append("Direct/transfer validation failed. " + str(error))
    report.update(direct_transfer_verified=not problems, cases_passed=len(diagnostics), case_diagnostics=diagnostics)
    for field in TOTALS:
        report[field] = sum(case[field] for case in diagnostics)
    return problems
