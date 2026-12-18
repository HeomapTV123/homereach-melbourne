"""Independently reconstruct two interior rides and their physical transfer.

The original dated four-stop patterns, complete native hops, passenger positions,
five-state chains and five-leg alternatives are declarations here. Only frozen
street, clock and correction-audit helpers are reused. No new fixture, adapter,
worker, runner or routing engine supplies expected results.
"""
from __future__ import annotations

from datetime import datetime, timedelta
import hashlib
import json

import routing_transfer_final_walk_oracle as previous


_equal, _require = previous._equal, previous._require
_expect, _fields, _stamp = previous._expect, previous._fields, previous._stamp
baseline, chronology = previous.frozen, previous.chronology
FAMILIES, CIVIL, ANCHOR = previous.FAMILIES, previous.CIVIL, previous.ANCHOR
STOPS, ORIGIN = dict(previous.STOPS), (0.0061, 0.018)
FEEDER_STOPS = ["INTERSTOP_" + name for name in ("D", "A", "B_IN", "C")]
ONWARD_STOPS = ["INTERSTOP_" + name for name in ("B_IN", "B_OUT", "D", "C")]
FEEDER_INDICES, ONWARD_INDICES = [4, 0, 1, 3], [1, 2, 4, 3]
FEEDER_ROUTE, ONWARD_ROUTE = "INTERSTOP_ROUTE_POSITION_FEEDER", "INTERSTOP_ROUTE_POSITION_ONWARD"
LABELS = {"d_faster": "slower", "tied": "tied", "c_faster": "faster"}
DESTINATIONS = {label: previous.DESTINATIONS[old] for label, old in LABELS.items()}
CASE_IDS = tuple(f"{family}_{label}" for family in FAMILIES for label in DESTINATIONS)
SELECTION_POLICY = ["destination_arrival", "ride_count", "boarding_times", "scoped_trip_ids",
                    "board_stop_positions", "alight_stop_positions"]
FEEDER_ARRIVALS, FEEDER_DEPARTURES = (3300, 3810, 4199, 6600), (3300, 3840, 4229, 6600)
ONWARD_ARRIVALS, ONWARD_DEPARTURES = (3300, 4920, 5228, 5288), (3300, 4987, 5258, 5288)
# Sum only the travelled EPSG:4326 -> EPSG:32631 hops. The full feeder
# backtracks D -> A -> B_IN -> C; its passenger uses just A -> B_IN.
BUS_DISTANCE_M = {"AB": 668.5666471481375, "BD": 668.5592962420229, "BC": 1337.1149281634666}
# Literal archive and canonical table-inventory pins, independently calculated
# after reviewing every CSV member of the four generated archives.
FINGERPRINTS = {
    "mixed": {
        "source_sha256": "39e4163c4528130e01a4a06728e40eea9bb52a293b7a17a3818672bfca65d6a8",
        "projected_sha256": "e6f3971d2b0e4ce8926f00e2b8290fb40caead82685c2a7c200e963d6592f7a7",
        "source_table_sha256": "1b6b1f0485ade43ccd09320dbbb58e90069b6b928543544463c6b9085897721e",
        "projected_table_sha256": "d008f42f9ea13e7702c34a91bf1df92b439d0b8f0016232855ae69ca35ab620c",
    },
    "same_day": {
        "source_sha256": "538cda61b5d80323eee36c2bb9be5efbe789d88ec67f10a6390c2039397cc40c",
        "projected_sha256": "96314b9e15838d94ddeb8f23f01e7e2a01a4831445246e4b99861a2cc88b4b62",
        "source_table_sha256": "265e75987c0812a5592b377ee74ef8ac80a5d626c0a0628eaa755355f425c6b5",
        "projected_table_sha256": "b3fc01804830bfb65013e80f62849989db4a3e9e9c4c037e29d23f26c6fad83b",
    },
}
TOTALS = ("native_samples", "native_options", "candidate_options", "candidate_legs", "added_options",
    "final_options", "no_path_samples", "first_intermediate_boardings", "first_intermediate_alightings",
    "onward_intermediate_boardings", "onward_intermediate_alightings", "terminal_alightings",
    "destination_ties", "feeder_tie_samples", "later_feeder_only_samples", "stop_only_mistakes", "saved_1_second")
QUERY_FIELDS = ("id", "projection_key", "departure", "origin_lon", "destination_lon",
    "departure_time_window_seconds", "max_time_seconds", "max_time_walking_seconds",
    "max_public_transport_rides", "transport_modes", "network_timezone", "geometry_crs", "order_invariant",
    "native_catalog_before", "native_catalog_after", "native_hops_before", "native_hops_after",
    "active_service_bits", "walking_controls", "street_transfers_before", "street_transfers_after",
    "walking_index", "walking_limits", "clock_alignment", "walks_before", "walks_after", "native_control",
    "rows", "candidates", "decisions")


def expected_instances(family):
    """Derive twelve original instances, including all nine inactive dates/trips."""
    _require(family in FAMILIES, "Unknown transfer-position calendar family.")
    first_day = "2026-10-13" if family == "mixed" else "2026-10-14"
    declarations = (
        ("FEEDER_EARLY", FEEDER_ROUTE, "FIRST", FEEDER_STOPS, FEEDER_ARRIVALS, FEEDER_DEPARTURES, 0),
        ("FEEDER_LATE", FEEDER_ROUTE, "FIRST", FEEDER_STOPS, FEEDER_ARRIVALS, FEEDER_DEPARTURES, 60),
        ("ONWARD", ONWARD_ROUTE, "SECOND", ONWARD_STOPS, ONWARD_ARRIVALS, ONWARD_DEPARTURES, 0),
    )
    result = []
    for day in previous.SOURCE_DATES:
        for suffix, route, service, stops, arrivals, departures, offset in declarations:
            trip = "INTERSTOP_POSITION_" + suffix
            first = service == "FIRST"
            service = "INTERSTOP_" + service
            shift = offset + (86400 if family == "mixed" and first else 0)
            arrivals = [value + shift for value in arrivals]
            departures = [value + shift for value in departures]
            active = day == (first_day if first else "2026-10-14")
            civil_arrivals = [datetime.fromisoformat(day) + timedelta(seconds=value) for value in arrivals]
            civil_departures = [datetime.fromisoformat(day) + timedelta(seconds=value) for value in departures]
            result.append(dict(original_trip_id=trip, original_route_id=route, original_service_id=service,
                original_service_date=day, active=active,
                projected_trip_id=previous._projected(trip, day) if active else None,
                projected_service_id=previous._projected(service, day) if active else None,
                original_stop_ids=stops.copy(), original_arrivals=arrivals, original_departures=departures,
                projected_arrivals=[int((clock - ANCHOR).total_seconds()) for clock in civil_arrivals] if active else None,
                projected_departures=[int((clock - ANCHOR).total_seconds()) for clock in civil_departures] if active else None,
                civil_arrivals=[clock.isoformat() for clock in civil_arrivals],
                civil_departures=[clock.isoformat() for clock in civil_departures]))
    return result


def _projection(family, ledger):
    identity = dict(schema_version=1, projection_id="homereach_transfer_positions_projection_v1",
        fixture_kind="transfer_positions", case_id=family, anchor_date="2026-10-13", timezone="Australia/Melbourne",
        source_dates=list(previous.SOURCE_DATES), max_source_seconds=93060 if family == "mixed" else 6660,
        original_source_unchanged=True, production_ready=False, calendar_decisions=previous._calendar(family),
        instances=expected_instances(family))
    coverage = dict(max_source_seconds_cap=93060, lookback_days=1, query_window_seconds=360,
        max_trip_duration_minutes=40, scope="fixed_non_dst_fixture_dates", all_required_dates_covered=True,
        queries=[dict(id=f"{family}_{label}", civil_departure=CIVIL, latest_arrival="2026-10-14T01:46:00",
            earliest_service_date="2026-10-13", latest_service_date="2026-10-14",
            required_service_dates=["2026-10-13", "2026-10-14"], covered=True) for label in DESTINATIONS])
    pins = FINGERPRINTS[family]
    _require(set(pins) == {"source_sha256", "projected_sha256", "source_table_sha256", "projected_table_sha256"},
             "Independent source and projected feed pins are incomplete.")
    _fields(ledger, (*identity, "coverage", *pins), "Transfer-position projection ledger")
    _expect(ledger, **identity, coverage=coverage)
    for key, pinned in pins.items():
        observed = ledger[key]
        if key.endswith("table_sha256"):
            _require(baseline.strict._hashes(observed, baseline.strict.MEMBERS), "Incomplete table inventory.")
            observed = hashlib.sha256(json.dumps(observed, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        _equal(observed, pinned, "Pinned transfer-position " + key)
    for table in ("agency.txt", "stops.txt", "routes.txt", "shapes.txt"):
        _equal(ledger["source_table_sha256"][table], ledger["projected_table_sha256"][table],
               "Projection preserves " + table)
    return [ride for ride in identity["instances"] if ride["active"]]


def _prefix(family):
    return "transfer-positions-projected-" + family + ".gtfs:"


def _catalog(query, active):
    catalog = query["native_catalog_before"]
    _fields(catalog, ("stops", "services", "schedules"), "Transfer-position native catalog")
    _equal(query["native_catalog_after"], catalog, "Unchanged complete native catalog")
    prefix, stops = _prefix(query["projection_key"]), list(STOPS)
    _equal(sorted(catalog["stops"], key=lambda row: row["stop_index"]),
        [dict(stop_index=i, stop_id=stop, scoped_stop_id=prefix + stop) for i, stop in enumerate(stops)],
        "All five global stop identities")
    services = list(dict.fromkeys(ride["projected_service_id"] for ride in active))
    _equal(sorted(catalog["services"], key=lambda row: row["service_code"]),
        [dict(service_code=i, service_id=value) for i, value in enumerate(services)], "Both original dated services")
    _equal(sorted(query["active_service_bits"]), [0, 1], "Both dated service bits are active")
    by_id, result, seen = {ride["projected_trip_id"]: ride for ride in active}, {}, set()
    patterns = {}
    for observed in catalog["schedules"]:
        trip = observed["trip_id"]
        _require(trip in by_id and trip not in seen, "Unknown or repeated native scheduled trip.")
        ride = by_id[trip]
        index = observed["pattern_index"], observed["trip_index"]
        _require(all(type(value) is int and value >= 0 for value in index) and index not in result,
                 "Ambiguous native pattern and trip coordinates.")
        route = ride["original_route_id"]
        _equal(observed, dict(pattern_index=index[0], trip_index=index[1], trip_id=trip,
            scoped_trip_id=prefix + trip, route_id=route,
            service_code=services.index(ride["projected_service_id"]), stop_ids=ride["original_stop_ids"],
            stop_indices=[stops.index(stop) for stop in ride["original_stop_ids"]],
            arrivals=ride["projected_arrivals"], departures=ride["projected_departures"], frequency_based=False),
            "Complete native four-stop schedule, calendar date and dwell clocks")
        patterns.setdefault(route, set()).add(index[0])
        result[index], seen = observed, seen | {trip}
    _equal(seen, set(by_id), "All three original active scheduled instances")
    _require(set(patterns) == {FEEDER_ROUTE, ONWARD_ROUTE} and all(len(values) == 1 for values in patterns.values()),
             "Both feeder trips must share one pattern and the onward trip another.")
    _equal({index[0] for index in result}, {0, 1}, "Exactly two complete native patterns")
    for pattern in (0, 1):
        indices = {index[1] for index in result if index[0] == pattern}
        _equal(indices, set(range(len(indices))), "Complete trip indices within each pattern")
    return result


def _hops(query, schedules):
    """Check unused and travelled hops, including the feeder's backtracking prefix."""
    _equal(query["native_hops_after"], query["native_hops_before"], "Unchanged full native hop geometries")
    patterns = {ride["pattern_index"]: ride for ride in schedules.values()}
    expected = []
    for index, ride in sorted(patterns.items()):
        points = [list(STOPS[stop]) for stop in ride["stop_ids"]]
        expected.append(dict(pattern_index=index, route_id=ride["route_id"], stop_indices=ride["stop_indices"],
            hops=[dict(type="LineString", coordinates=[start, end]) for start, end in zip(points, points[1:])]))
    _equal(query["native_hops_before"], expected, "Every complete native pattern hop and global endpoint")


def _references(longitude):
    references = previous._references(longitude)
    # The onward pattern actually visits D before C. Both points and the interior
    # D vertex belong in the selected C geometry, even though they are collinear.
    path = [list(STOPS[stop]) for stop in ONWARD_STOPS[1:]]
    distance = baseline.geometry._length(path)
    references["bus_BC"] = dict(start=path[0], end=path[-1], path=path, distance_m=distance,
                                length_tolerance_m=max(2.0, 0.002 * distance))
    return references


def _transfers(query):
    """Accept exactly four complete nearest-pattern transfer inventories.

    Adjacent street edges are 666799 mm and all second neighbours exceed R5's
    1000 m limit. B_IN's own prefix is removed before pruning, so its A and B_OUT
    targets are mandatory. At B_OUT both patterns have the same nearest pair
    (B_IN, D): one shared encounter order picks the same target for both. Keeping
    both would incorrectly treat their equal-distance choices as independent.
    """
    before = query["street_transfers_before"]
    _equal(query["street_transfers_after"], before, "Unchanged native transfer pruning result")
    _require(type(before) is list and len(before) == 5, "Complete native transfer origins required.")
    _equal(sorted(row["stop_index"] for row in before), list(range(5)), "Unique global transfer origins")
    allowed = ({(1,)}, {(0, 2)}, {(1,), (4,)}, {(4,)}, {(3,), (2, 3)})
    names = list(STOPS)
    for row in before:
        source = row["stop_index"]
        _require(type(source) is int and 0 <= source < 5, "Invalid native transfer origin index.")
        retained = row["transfers"]
        _require(type(retained) is list, "Expected native transfer targets.")
        targets = tuple(sorted(edge["to_stop_index"] for edge in retained))
        _require(all(type(target) is int for target in targets) and targets in allowed[source],
                 "Native targets violate correlated nearest-pattern pruning.")
        expected = dict(stop_index=source, stop_id=names[source], transfers=[
            dict(to_stop_index=target, to_stop_id=names[target], distance_mm=666799) for target in targets])
        _equal(dict(row, transfers=sorted(retained, key=lambda edge: edge["to_stop_index"])), expected,
               "Native transfer lengths and complete global stop identities")


def _native_chain(chain, start, schedules, walks):
    _require(type(chain) is list and len(chain) == 5, "Native transfer journey requires five complete states.")
    first = schedules[chain[1]["pattern"], chain[1]["trip"]]
    second = schedules[chain[3]["pattern"], chain[3]["trip"]]
    _equal(first["stop_ids"], FEEDER_STOPS, "Native feeder full pattern")
    _equal(second["stop_ids"], ONWARD_STOPS, "Native onward full pattern")
    alight = chain[3]["alight_stop_position"]
    _require(type(alight) is int and alight in (2, 3), "Onward alight must be pattern position D=2 or C=3.")
    end = ONWARD_STOPS[alight]
    egress = next(cost["seconds"] for cost in walks["costs"]["egress"] if cost["stop_id"] == end)
    foot = dict(pattern=-1, trip=-1, board_time=-1, board_stop_position=-1, alight_stop_position=-1,
                access_mode="WALK", egress_mode=None)

    def bus(ride, round_number, position):
        return dict(time=ride["arrivals"][position], board_time=ride["departures"][1],
            pattern=ride["pattern_index"], trip=ride["trip_index"], round=round_number,
            stop=ride["stop_indices"][position], board_stop_position=1, alight_stop_position=position,
            access_mode="WALK", egress_mode=None)

    expected = [dict(foot, time=start + 12, round=0, stop=0), bus(first, 1, 2),
        dict(foot, time=first["arrivals"][2] + 666, round=1, stop=2), bus(second, 2, alight),
        dict(foot, time=second["arrivals"][alight] + egress, round=0, stop=-1, board_time=0,
             board_stop_position=0, alight_stop_position=0, egress_mode="WALK")]
    _equal(chain, expected, "Every native state, position, transfer clock and unpadded terminal")
    _require(first["departures"][1] > start + 72
        and second["departures"][1] > first["arrivals"][2] + 666 + 60,
        "Native boarding violates the strict minute boundary.")
    _require(12 + 666 + egress <= 1200 and 0 < expected[-1]["time"] - start <= 2400,
             "Native journey exceeds its walking or total duration bound.")
    return (first["scoped_trip_id"], second["scoped_trip_id"]), (1, 1), (2, alight)


def _identity_order(choice):
    first, second, alight = choice
    return ((first["projected_departures"][1], second["projected_departures"][1]),
        (first["projected_trip_id"], second["projected_trip_id"]), (1, 1), (2, alight))


def _score(choice, egress):
    _, second, alight = choice
    arrival = second["projected_arrivals"][alight] + 60 + egress[second["original_stop_ids"][alight]]
    return arrival, 2, *_identity_order(choice)


def feasible_journeys(start, active, egress, *, maximum=2400, maximum_walk=1200):
    """Enumerate both dated feeders and both alights using the physical 667 s walk.

    Frozen street bounds isolate access A and egress D/C. Both full-pattern
    prefixes depart before the query, and the feeder C suffix exceeds even the
    latest request's forty-minute limit. This leaves the interior A -> B_IN ride,
    physical B_IN -> B_OUT transfer and interior B_OUT -> D/C ride.
    """
    result = []
    feeders = [ride for ride in active if ride["original_route_id"] == FEEDER_ROUTE]
    onboards = [ride for ride in active if ride["original_route_id"] == ONWARD_ROUTE]
    for first in feeders:
        board, arrival = first["projected_departures"][1], first["projected_arrivals"][2]
        if board <= start + 72 or arrival <= board:
            continue
        for second in onboards:
            departure = second["projected_departures"][1]
            if departure <= arrival + 667 + 60:
                continue
            for alight in (2, 3):
                choice, end = (first, second, alight), second["original_stop_ids"][alight]
                if (second["projected_arrivals"][alight] > departure and 12 + 667 + egress[end] <= maximum_walk
                        and _score(choice, egress)[0] - start <= maximum):
                    result.append(choice)
    return sorted(result, key=_identity_order)


def _legs(group, option, start, choice, walks, controls, references):
    first, second, alight = choice
    first_board, first_arrival = first["projected_departures"][1], first["projected_arrivals"][2]
    second_board, second_arrival = second["projected_departures"][1], second["projected_arrivals"][alight]
    end = second["original_stop_ids"][alight]
    access = walks["paths"]["access"][0]
    egress = next(path for path in walks["paths"]["egress"] if path["stop_id"] == end)
    clocks = ((start, 12, 0), (first_board, first_arrival - first_board, first_board - start - 12),
        (first_arrival, 667, 0), (second_board, second_arrival - second_board, second_board - first_arrival - 667),
        (second_arrival + 60, egress["travel_time_seconds"], 0))
    for segment, (row, (clock, duration, wait)) in enumerate(zip(group, clocks, strict=True)):
        common = dict(from_id="synthetic_origin", to_id="synthetic_destination", option=option, segment=segment,
            departure_time=_stamp(clock), travel_time_seconds=float(duration), wait_time_seconds=float(wait),
            geometry_nonempty=True)
        if segment in (1, 3):
            ride, position = (first, 2) if segment == 1 else (second, alight)
            role = "AB" if segment == 1 else "BD" if alight == 2 else "BC"
            reference = references["bus_" + role]
            baseline.reviewed._bus_geometry(row, reference)
            _require(abs(row["distance_m"] - BUS_DISTANCE_M[role]) < 1e-6,
                     "Selected-hop BUS projected distance changed.")
            expected = dict(common, mode="BUS", agency_id="INTERSTOP", route_id=ride["original_route_id"],
                start_stop_id=ride["original_stop_ids"][1], end_stop_id=ride["original_stop_ids"][position],
                distance_m=row["distance_m"], geometry=dict(type="LineString", coordinates=reference["path"]))
        else:
            path = {0: access, 2: controls["transfer"], 4: egress}[segment]
            expected = dict(common, mode="WALK", agency_id=None, route_id=None, start_stop_id=None,
                            end_stop_id=None, distance_m=path["distance_m"], geometry=path["geometry"])
        _equal(row, expected, "Complete position-specific physical candidate leg")
    _require(clocks[1][2] > 60 and clocks[3][2] > 60, "Each physical boarding requires more than sixty seconds.")
    _equal(sum(row["travel_time_seconds"] + row["wait_time_seconds"] for row in group) + 60,
        second_arrival + 60 + egress["travel_time_seconds"] - start,
        "Journey accounts for both waits, the physical transfer, interior dwell and exactly one final pad")


def _identity(choice, prefix):
    first, second, alight = choice
    return (prefix + first["projected_trip_id"], prefix + second["projected_trip_id"]), (1, 1), (2, alight)


def _candidate(option, row_start, start, choice, egress, native, prefix):
    first, second, alight = choice
    identity = _identity(choice, prefix)
    end = second["original_stop_ids"][alight]
    return dict(option=option, row_start=row_start, leg_count=5, ride_count=2, journey_kind="transfer",
        departure_seconds=start, scoped_trip_ids=list(identity[0]),
        boarding_seconds=[first["projected_departures"][1], second["projected_departures"][1]],
        board_stop_positions=list(identity[1]), alight_stop_positions=list(identity[2]),
        alighting_seconds=[first["projected_arrivals"][2], second["projected_arrivals"][alight]],
        arrival_with_pad=_score(choice, egress)[0], origin="native" if identity in native else "timetable",
        native_path_index=native.get(identity), start_stop_id="INTERSTOP_A", end_stop_id=end,
        egress_seconds=egress[end])


def _empty(start):
    return dict(option=None, row_start=None, leg_count=0, ride_count=0, journey_kind=None, departure_seconds=start,
        scoped_trip_ids=[], boarding_seconds=[], board_stop_positions=[], alight_stop_positions=[], alighting_seconds=[],
        arrival_with_pad=None, origin=None, native_path_index=None, start_stop_id=None, end_stop_id=None,
        egress_seconds=None)


def _query(query, active):
    _fields(query, QUERY_FIELDS, "Transfer-position query")
    family = query["projection_key"]
    label = query["id"].removeprefix(family + "_")
    _expect(query, id=family + "_" + label, departure=CIVIL, origin_lon=ORIGIN[0], destination_lon=DESTINATIONS[label],
        departure_time_window_seconds=360, max_time_seconds=2400, max_time_walking_seconds=1200,
        max_public_transport_rides=2, transport_modes=["BUS"], network_timezone="Australia/Melbourne",
        geometry_crs="EPSG:4326", order_invariant=True)
    schedules = _catalog(query, active)
    _hops(query, schedules)
    references = _references(query["destination_lon"])
    walks = previous._walks(query, LABELS[label], references)
    controls = previous._controls(query, references)
    previous._index(query)
    _transfers(query)
    previous._clock(query, walks)
    for phase in ("before", "after"):
        _fields(query["native_control"]["costs_" + phase], ("access", "egress"), "Native walking cost inventory")
    samples, rows = query["native_control"]["samples"], query["rows"]
    _require(type(rows) is list, "Candidate rows must be an ordered list.")
    _equal([sample["departure_seconds"] for sample in samples], [90000 + t for t in previous.OFFSETS],
           "Complete transfer-position native departure grid")
    egress = {cost["stop_id"]: cost["seconds"] for cost in walks["costs"]["egress"]}
    totals, candidates, decisions, row_start = dict.fromkeys(TOTALS, 0), [], [], 0
    prefix = _prefix(family)
    for sample in samples:
        start = sample["departure_seconds"]
        _fields(sample, ("departure_seconds", "derived_civil_departure", "chains"), "Native departure sample")
        _equal(sample["derived_civil_departure"], _stamp(start), "Civil sample clock")
        _require(type(sample["chains"]) is list and len(sample["chains"]) <= 2, "Unbounded native alternatives.")
        native = {}
        for index, chain in enumerate(sample["chains"]):
            identity = _native_chain(chain, start, schedules, walks)
            _require(identity not in native, "Duplicated native trip and full stop-position identity.")
            native[identity] = index
        journeys = feasible_journeys(start, active, egress)
        # The feeder pattern scan keeps its first catchable trip. Both onward
        # alights remain distinct paths, even though their two trip IDs agree.
        first_by_alight = {}
        for choice in journeys:
            first_by_alight.setdefault(choice[2], choice)
        _equal(set(native), {_identity(choice, prefix) for choice in first_by_alight.values()},
               "Both onward alights through the first catchable dated feeder")
        totals["native_options"] += len(native)
        sample_candidates = []
        for choice in journeys:
            candidate = _candidate(len(candidates), row_start, start, choice, egress, native, prefix)
            group = rows[row_start:row_start + 5]
            _require(len(group) == 5, "Incomplete five-leg candidate rows.")
            for row in group:
                _fields(row, chronology.ROW_FIELDS, "Candidate serialized row")
            _legs(group, candidate["option"], start, choice, walks, controls, references)
            candidates.append(candidate)
            sample_candidates.append(candidate)
            row_start += 5
        if not journeys:
            decisions.append(_empty(start))
            totals["no_path_samples"] += 1
            continue
        selected_index = min(range(len(journeys)), key=lambda i: _score(journeys[i], egress))
        selected = sample_candidates[selected_index]
        decisions.append(selected)
        totals["first_intermediate_boardings"] += int(selected["board_stop_positions"][0] == 1)
        totals["first_intermediate_alightings"] += int(selected["alight_stop_positions"][0] == 2)
        totals["onward_intermediate_boardings"] += int(selected["board_stop_positions"][1] == 1)
        totals["onward_intermediate_alightings"] += int(selected["alight_stop_positions"][1] == 2)
        totals["terminal_alightings"] += int(selected["alight_stop_positions"][1] == 3)
        totals["later_feeder_only_samples"] += int(all(
            choice[0]["original_trip_id"].endswith("_LATE") for choice in journeys))
        best = [item for item in sample_candidates if item["arrival_with_pad"] == selected["arrival_with_pad"]]
        totals["destination_ties"] += int(len({item["alight_stop_positions"][1] for item in best}) > 1)
        totals["feeder_tie_samples"] += int(len({item["scoped_trip_ids"][0] for item in best}) > 1)
        stop_choice = min(journeys, key=lambda choice: (
            choice[1]["projected_arrivals"][choice[2]], *_identity_order(choice)))
        lost = _score(stop_choice, egress)[0] - selected["arrival_with_pad"]
        totals["stop_only_mistakes"] += int(lost > 0)
        totals["saved_1_second"] += int(lost == 1)
    _equal(row_start, len(rows), "No trailing or hidden candidate rows")
    _equal(query["candidates"], candidates, "Every candidate identity, position, clock, row span and native provenance")
    _equal(query["decisions"], decisions, "Full six-key selection including both trip and alight ties")
    totals.update(native_samples=len(samples), candidate_options=len(candidates), candidate_legs=row_start,
        added_options=len(candidates) - totals["native_options"], final_options=len(samples) - totals["no_path_samples"])
    onward, = [ride for ride in active if ride["original_route_id"] == ONWARD_ROUTE]
    return dict(id=query["id"], **totals, d_walk_seconds=egress["INTERSTOP_D"], c_walk_seconds=egress["INTERSTOP_C"],
        d_arrival_with_pad=onward["projected_arrivals"][2] + 60 + egress["INTERSTOP_D"],
        c_arrival_with_pad=onward["projected_arrivals"][3] + 60 + egress["INTERSTOP_C"])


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
        _expect(report, status="passed", stage="synthetic_transfer_positions", schema_version=1,
            synthetic_fixture_only=True, real_project_datasets_read=0, melbourne_journeys_computed=0,
            routing_ready=False, production_correction=False, date_service_projection_used=True,
            fixed_fixture_walking_correction=True, protected_inputs_unchanged=True,
            temporary_workspace_created=True, temporary_workspace_removed=True,
            input_fingerprints_verified=True, source_fingerprints_verified=True)
    _equal(set(report["projections"]), set(FAMILIES), "Both original service-date calendar ledgers")
    _equal([query["id"] for query in report["queries"]], list(CASE_IDS), "Six transfer-position queries")
    engine = report["engine"]
    _expect(engine, r5py="1.1.7", sha256=baseline.ENGINE_SHA256, jvm_started=True, classpath_verified=True,
        temporary_directory_verified=True, python_routing_jobs=1, default_configuration_files=[],
        python_guard_scope="Python file mutations and socket operations; not a Java/native sandbox")
    _require(type(engine["java_version"]) is str and engine["java_version"].startswith("21.")
        and type(engine["max_heap_bytes"]) is int and 0 < engine["max_heap_bytes"] <= 1024 ** 3
        and type(engine["rasterio_imported"]) is str and engine["rasterio_imported"], "Invalid native runtime audit.")
    baseline.reviewed._global_corrections(report, engine)
    # Per query: five controls + two endpoint routers + one physical-transfer
    # router. Their states are five controls, one access, two egress, one transfer.
    _expect(report["itinerary_adapter"], legs_snapshotted=3900)
    _expect(report["walking_correction"]["origin"], routers_created=48, origins_initialized=48,
            states_registered=54, reverse_states_rebuilt=12)
    _expect(report["walking_correction"]["geometry"], segments_constructed=54)
    _equal(report["warnings"], ["The currently loaded GTFS data sets do not define any services on 2026-10-14."],
           "Retained original service-date warning")


def validate_transfer_positions(report):
    """Recompute all twenty derived fields without changing any raw observation."""
    if type(report) is not dict:
        return ["Expected a transfer-position report object."]
    problems, diagnostics = [], []
    try:
        _scope(report)
        active = {family: _projection(family, report["projections"][family]) for family in FAMILIES}
        for query in report["queries"]:
            diagnostics.append(_query(query, active[query["projection_key"]]))
    except previous.ERRORS as error:
        problems.append("Transfer-position validation failed. " + str(error))
    report.update(transfer_positions_verified=not problems, cases_passed=len(diagnostics), case_diagnostics=diagnostics)
    for field in TOTALS:
        report[field] = sum(case[field] for case in diagnostics)
    return problems
