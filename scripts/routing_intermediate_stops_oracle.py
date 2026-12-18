"""Independently reconstruct journeys that board and alight within one pattern.

Only the reviewed street graph and independent audit helpers are shared. The
original dated five-stop timetables, dwell treatment, passenger stop positions,
three-leg geometries, complete alternatives and six-key winner are reconstructed
here. No new fixture, adapter, worker or routing engine is imported.
"""
from __future__ import annotations

from datetime import datetime, timedelta
import hashlib
import json
import math
import xml.etree.ElementTree as ET

import routing_transfer_final_walk_oracle as previous


_equal, _require = previous._equal, previous._require
_expect, _fields, _stamp = previous._expect, previous._fields, previous._stamp
baseline, chronology = previous.frozen, previous.chronology
FAMILIES, CIVIL, ANCHOR = previous.FAMILIES, previous.CIVIL, previous.ANCHOR
ORIGIN = (0.0121, 0.018)
STOPS = dict(previous.STOPS)
ROUTE_STOPS = ["INTERSTOP_" + suffix for suffix in ("A", "B_IN", "B_OUT", "D", "C")]
ROUTE_INDICES = [0, 1, 2, 4, 3]
LABELS = {"d_faster": "slower", "tied": "tied", "c_faster": "faster"}
DESTINATIONS = {label: previous.DESTINATIONS[old] for label, old in LABELS.items()}
CASE_IDS = tuple(f"{family}_{label}" for family in FAMILIES for label in DESTINATIONS)
SELECTION_POLICY = ["destination_arrival", "ride_count", "boarding_times", "scoped_trip_ids",
                    "board_stop_positions", "alight_stop_positions"]
ARRIVALS = (3780, 3840, 4200, 5228, 5288)
DEPARTURES = (3780, 3930, 4260, 5258, 5288)
# Independently sum selected EPSG:4326 -> EPSG:32631 shape hops, excluding A.
BUS_DISTANCE_M = {3: 1337.1222642263351, 4: 2005.677896147779}
# The original source archives and canonical table-inventory hashes are pinned
# independently after reviewing their complete CSV members.
FINGERPRINTS = {
    "mixed": {
        "source_sha256": "ec7bfc5b6009ceec77c238181d1addb3b20d3fb8586e2a4bc6a286afd01c05b8",
        "projected_sha256": "7509405d41e301010e0a0241c34667fb3ff886a78161732232f26ea5d9638f54",
        "source_table_sha256": "2780563910e01a7b0060f1ffd2376b811e2d588b46a04ba29bc31333f11f4d5c",
        "projected_table_sha256": "951f1119b77bb96addd4ec6ae50ab0290258429e9681a63876ac02f586b5ab03",
    },
    "same_day": {
        "source_sha256": "567d33e08a8f7147ba4935afee11bbbd432fd47e0f45d194d2e0d39c55cd6547",
        "projected_sha256": "48bbd01f7caa2ca6b13ce79b858c61f72a16b958c478686a3aff144eb3c6f302",
        "source_table_sha256": "e2bbd811879ad429b2be9df559d27b9c39bb72f4e4e556c202cc626855bf7460",
        "projected_table_sha256": "37f8acf0386f195006a402e91087d522a9b8eef4b5c032a64ddfbf1d3c0fea3c",
    },
}
TOTALS = ("native_samples", "native_options", "candidate_options", "candidate_legs", "added_options",
          "final_options", "no_path_samples", "intermediate_boardings", "intermediate_alightings",
          "terminal_alightings", "destination_ties", "later_trip_only_samples", "stop_only_mistakes",
          "saved_1_second")
QUERY_FIELDS = ("id", "projection_key", "departure", "origin_lon", "destination_lon",
    "departure_time_window_seconds", "max_time_seconds", "max_time_walking_seconds",
    "max_public_transport_rides", "transport_modes", "network_timezone", "geometry_crs", "order_invariant",
    "native_catalog_before", "native_catalog_after", "active_service_bits", "walking_controls",
    "street_transfers_before", "street_transfers_after", "walking_index", "walking_limits", "clock_alignment",
    "walks_before", "walks_after", "native_control", "rows", "candidates", "decisions")


def expected_instances(family):
    """Derive all eight original instances, including every inactive date."""
    _require(family in FAMILIES, "Unknown intermediate-stop calendar family.")
    first_day = "2026-10-13" if family == "mixed" else "2026-10-14"
    result = []
    for day in previous.SOURCE_DATES:
        for suffix, service, offset in (("EARLY", "FIRST", 0), ("LATE", "SECOND", 60)):
            trip, service = "INTERSTOP_MULTI_" + suffix, "INTERSTOP_" + service
            shift = offset + (86400 if family == "mixed" and suffix == "EARLY" else 0)
            arrivals = [value + shift for value in ARRIVALS]
            departures = [value + shift for value in DEPARTURES]
            active = day == (first_day if suffix == "EARLY" else "2026-10-14")
            civil_arrivals = [datetime.fromisoformat(day) + timedelta(seconds=value) for value in arrivals]
            civil_departures = [datetime.fromisoformat(day) + timedelta(seconds=value) for value in departures]
            result.append(dict(original_trip_id=trip, original_route_id="INTERSTOP_ROUTE_MULTI",
                original_service_id=service, original_service_date=day, active=active,
                projected_trip_id=previous._projected(trip, day) if active else None,
                projected_service_id=previous._projected(service, day) if active else None,
                original_stop_ids=ROUTE_STOPS.copy(), original_arrivals=arrivals, original_departures=departures,
                projected_arrivals=[int((clock - ANCHOR).total_seconds()) for clock in civil_arrivals] if active else None,
                projected_departures=[int((clock - ANCHOR).total_seconds()) for clock in civil_departures] if active else None,
                civil_arrivals=[clock.isoformat() for clock in civil_arrivals],
                civil_departures=[clock.isoformat() for clock in civil_departures]))
    return result


def _projection(family, ledger):
    identity = dict(schema_version=1, projection_id="homereach_intermediate_stops_projection_v1",
        fixture_kind="intermediate_stops", case_id=family, anchor_date="2026-10-13", timezone="Australia/Melbourne",
        source_dates=list(previous.SOURCE_DATES), max_source_seconds=91688 if family == "mixed" else 5348,
        original_source_unchanged=True, production_ready=False, calendar_decisions=previous._calendar(family),
        instances=expected_instances(family))
    coverage = dict(max_source_seconds_cap=91688, lookback_days=1, query_window_seconds=360,
        max_trip_duration_minutes=40, scope="fixed_non_dst_fixture_dates", all_required_dates_covered=True,
        queries=[dict(id=f"{family}_{label}", civil_departure=CIVIL, latest_arrival="2026-10-14T01:46:00",
            earliest_service_date="2026-10-13", latest_service_date="2026-10-14",
            required_service_dates=["2026-10-13", "2026-10-14"], covered=True) for label in DESTINATIONS])
    pins = FINGERPRINTS[family]
    _require(set(pins) == {"source_sha256", "projected_sha256", "source_table_sha256", "projected_table_sha256"},
             "Independent source and projected feed pins are incomplete.")
    _fields(ledger, (*identity, "coverage", *pins), "Intermediate-stops projection ledger")
    _expect(ledger, **identity, coverage=coverage)
    for key, pinned in pins.items():
        observed = ledger[key]
        if key.endswith("table_sha256"):
            _require(baseline.strict._hashes(observed, baseline.strict.MEMBERS), "Incomplete table inventory.")
            observed = hashlib.sha256(json.dumps(observed, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        _equal(observed, pinned, "Pinned intermediate-stops " + key)
    for table in ("agency.txt", "stops.txt", "routes.txt", "shapes.txt"):
        _equal(ledger["source_table_sha256"][table], ledger["projected_table_sha256"][table],
               "Projection preserves " + table)
    return [ride for ride in identity["instances"] if ride["active"]]


def _prefix(family):
    return "intermediate-stops-projected-" + family + ".gtfs:"


def _catalog(query, active):
    catalog = query["native_catalog_before"]
    _fields(catalog, ("stops", "services", "schedules"), "Intermediate-stops native catalog")
    _equal(query["native_catalog_after"], catalog, "Unchanged intermediate-stops catalog")
    prefix, stops = _prefix(query["projection_key"]), list(STOPS)
    _equal(sorted(catalog["stops"], key=lambda row: row["stop_index"]),
        [dict(stop_index=i, stop_id=stop, scoped_stop_id=prefix + stop) for i, stop in enumerate(stops)],
        "Unchanged global five-stop identities")
    services = [ride["projected_service_id"] for ride in active]
    _equal(sorted(catalog["services"], key=lambda row: row["service_code"]),
        [dict(service_code=i, service_id=value) for i, value in enumerate(services)], "Two dated native services")
    _equal(sorted(query["active_service_bits"]), [0, 1], "Both dated services are active")
    by_id, result, seen = {ride["projected_trip_id"]: ride for ride in active}, {}, set()
    for observed in catalog["schedules"]:
        trip = observed["trip_id"]
        _require(trip in by_id and trip not in seen, "Unknown or repeated native scheduled trip.")
        ride = by_id[trip]
        index = observed["pattern_index"], observed["trip_index"]
        _require(all(type(value) is int and value >= 0 for value in index) and index not in result,
                 "Ambiguous native trip coordinates.")
        _equal(observed, dict(pattern_index=index[0], trip_index=index[1], trip_id=trip,
            scoped_trip_id=prefix + trip, route_id="INTERSTOP_ROUTE_MULTI",
            service_code=services.index(ride["projected_service_id"]), stop_ids=ROUTE_STOPS,
            stop_indices=ROUTE_INDICES, arrivals=ride["projected_arrivals"],
            departures=ride["projected_departures"], frequency_based=False),
            "Complete five-stop schedule, original date and pattern positions")
        result[index], seen = observed, seen | {trip}
    _equal(seen, set(by_id), "Both active five-stop scheduled instances")
    _equal(len({index[0] for index in result}), 1, "Both dated trips share one route pattern")
    return result


def _references(longitude):
    raw = baseline.REFERENCE_XML.read_bytes().replace(b"\r\n", b"\n")
    _equal(hashlib.sha256(raw).hexdigest(), baseline.REFERENCE_XML_SHA256, "Independent street XML")
    root = ET.fromstring(raw)
    nodes = {int(node.attrib["id"]): baseline.geometry._point((float(node.attrib["lon"]), float(node.attrib["lat"])))
             for node in root.findall("node")}
    destination = (longitude, 0.018)
    pairs = dict(access_B_IN=(ORIGIN, STOPS["INTERSTOP_B_IN"]),
        egress_D=(STOPS["INTERSTOP_D"], destination), egress_C=(STOPS["INTERSTOP_C"], destination),
        direct=(ORIGIN, destination))
    result = {}
    for role, (start, end) in pairs.items():
        path = baseline.geometry._reference_path(root, nodes, start, end)
        distance = baseline.geometry._length(path)
        result[role] = dict(start=list(start), end=list(end), path=[list(point) for point in path],
                            distance_m=distance, length_tolerance_m=max(2.0, 0.002 * distance))
    for alight in (3, 4):
        path = [list(STOPS[stop]) for stop in ROUTE_STOPS[1:alight + 1]]
        distance = baseline.geometry._length(path)
        result["bus_" + str(alight)] = dict(start=path[0], end=path[-1], path=path, distance_m=distance,
                                           length_tolerance_m=max(2.0, 0.002 * distance))
    for stop, point in STOPS.items():
        access = baseline.geometry._length(baseline.geometry._reference_path(root, nodes, ORIGIN, point))
        egress = baseline.geometry._length(baseline.geometry._reference_path(root, nodes, point, destination))
        _require((access < 300) == (stop == "INTERSTOP_B_IN"), "Access bound no longer isolates B_IN.")
        _require((egress < 420) == (stop in {"INTERSTOP_D", "INTERSTOP_C"}), "Egress bound no longer isolates D and C.")
    _require(result["direct"]["distance_m"] > 1200, "A forbidden direct walk became reachable.")
    return result


def _walks(query, label, references):
    walks = query["walks_before"]
    _equal(query["walks_after"], walks, "Unchanged endpoint walking paths")
    _fields(walks, ("costs", "paths"), "Endpoint walking evidence")
    # Independently from pinned Split.find: int(1000*cos(.018 degrees))=999
    # fixed units, then int(999/1e7*111111.111*1000)=11099 mm. The zero-length
    # stop connector adds EdgeStore's minimum 1 mm and 1 s: 11100 mm, 12 s.
    lengths = {"INTERSTOP_B_IN": 11100, "INTERSTOP_D": previous.SPLITS[LABELS[label]],
               "INTERSTOP_C": 666799 - previous.SPLITS[LABELS[label]]}
    expected_costs, expected_paths = {}, {}
    for role, names in (("access", ("INTERSTOP_B_IN",)), ("egress", ("INTERSTOP_C", "INTERSTOP_D"))):
        _fields(walks["costs"], ("access", "egress"), "Endpoint cost inventory")
        _fields(walks["paths"], ("access", "egress"), "Endpoint geometry inventory")
        costs, paths = [], []
        for stop in names:
            identity = dict(mode="WALK", stop_id=stop, stop_index=list(STOPS).index(stop))
            seconds = math.ceil(lengths[stop] / 1000)
            reference = references["access_B_IN" if role == "access" else "egress_" + stop[-1]]
            costs.append(dict(identity, seconds=seconds))
            paths.append(dict(identity, travel_time_seconds=float(seconds), distance_m=lengths[stop] / 1000,
                              geometry=dict(type="LineString", coordinates=reference["path"])))
        _equal(sorted(walks["costs"][role], key=lambda row: row["stop_index"]), costs, "Actual " + role + " costs")
        _equal(sorted(walks["paths"][role], key=lambda row: row["stop_index"]), paths, "Complete " + role + " geometry")
        expected_costs[role], expected_paths[role] = costs, paths
    return dict(costs=expected_costs, paths=expected_paths)


def _controls(query, references):
    controls = query["walking_controls"]
    _equal([control["id"] for control in controls], ["access_B_IN", "egress_D", "egress_C"],
           "Three independent walking controls")
    for control in controls:
        _fields(control, ("id", "origin", "destination", "departure", "departure_time_window_seconds",
                          "max_time_seconds", "max_time_walking_seconds", "transport_modes", "geometry_crs", "rows"),
                "Independent walking control")
        reference = references[control["id"]]
        _expect(control, origin=reference["start"], destination=reference["end"], departure=CIVIL,
                departure_time_window_seconds=360, max_time_seconds=5400, max_time_walking_seconds=5400,
                transport_modes=["WALK"], geometry_crs="EPSG:4326")
        _require(len(control["rows"]) == 1, "Incomplete independent WALK control.")
        row, = control["rows"]
        _fields(row, chronology.ROW_FIELDS, "Walking control row")
        _expect(row, from_id="synthetic_origin", to_id="synthetic_destination", option=0, segment=0,
                mode="WALK", departure_time="NaT", wait_time_seconds=0.0, geometry_nonempty=True,
                agency_id=None, route_id=None, start_stop_id=None, end_stop_id=None,
                geometry=dict(type="LineString", coordinates=reference["path"]))
        baseline.reviewed._walk(row, reference, "Independent " + control["id"])


def _clock(query, walks):
    request = dict(native_date="2026-10-13", from_time=90000, to_time=90360,
        from_lon=ORIGIN[0], from_lat=ORIGIN[1], to_lon=query["destination_lon"], to_lat=0.018,
        monte_carlo_draws=60, max_trip_duration_minutes=40, max_rides=1, suboptimal_minutes=5,
        walk_speed_mps=1.0, reverse_search=False, transit_modes=["BUS"], access_modes=["WALK"], egress_modes=["WALK"])
    before = dict(request, native_date="2026-10-14", from_time=3600, to_time=3960)
    _equal(query["clock_alignment"], dict(civil_departure=CIVIL, python_departure_before=CIVIL,
        python_departure_after=ANCHOR.isoformat(), request_before=before, request_after=request,
        nonclock_settings_unchanged=True, request_after_routing=request,
        python_departure_after_routing=ANCHOR.isoformat(), request_unchanged_after_routing=True),
        "Civil and native clock alignment")
    limits = dict(access_limit_seconds=300, egress_limit_seconds=420,
                  native_walking=dict(max_walk_minutes=20, street_time_minutes=40))
    _equal(query["walking_limits"], dict(scope="planner_instance", before=limits, after=limits),
           "Observed passenger walking bounds before and after routing")
    control = query["native_control"]
    _fields(control, ("request", "request_after", "costs_before", "costs_after", "active_services", "samples"),
            "Native observations")
    _expect(control, request=request, request_after=request, active_services=[0, 1])
    for phase in ("before", "after"):
        _fields(control["costs_" + phase], ("access", "egress"), "Native walking cost inventory")
        for role in ("access", "egress"):
            _equal(sorted(control["costs_" + phase][role], key=lambda row: row["stop_index"]),
                   walks["costs"][role], "Unchanged native " + role + " costs")


def _transfers(query):
    """One pattern keeps exactly one nearest adjacent target for each origin.

    The pinned R5 TransferFinder searches 1000 metres and retains one closest
    stop on each pattern. Each adjacent edge is 666799 mm; second neighbours
    exceed the bound. Interior equal-distance ties can retain either neighbour.
    This expected set follows the graph and pattern, not observed link order.
    """
    before = query["street_transfers_before"]
    _equal(query["street_transfers_after"], before, "Unchanged native transfer pruning result")
    _require(type(before) is list and len(before) == 5, "Complete native transfer origins required.")
    neighbors, stops = ({1}, {0, 2}, {1, 4}, {4}, {2, 3}), list(STOPS)
    _equal(sorted(row["stop_index"] for row in before), list(range(5)), "Unique native transfer origins")
    for row in before:
        source = row["stop_index"]
        _require(type(source) is int and 0 <= source < 5, "Invalid native transfer origin index.")
        retained = row["transfers"]
        _require(type(retained) is list and len(retained) == 1,
                 "One route pattern requires one closest transfer target per origin.")
        target = retained[0]["to_stop_index"]
        _require(type(target) is int and target in neighbors[source],
                 "Native transfer target is not an equally closest adjacent stop.")
        _equal(row, dict(stop_index=source, stop_id=stops[source], transfers=[
            dict(to_stop_index=target, to_stop_id=stops[target], distance_mm=666799)]),
            "Native transfer distance and global stop identity")


def _native_chain(chain, start, schedules, walks):
    _require(type(chain) is list and len(chain) == 3, "Native journey needs three complete states.")
    ride = schedules[chain[1]["pattern"], chain[1]["trip"]]
    board, alight = chain[1]["board_stop_position"], chain[1]["alight_stop_position"]
    _require(type(board) is int and board == 1 and type(alight) is int and alight in (3, 4),
             "Native journey must board B_IN and alight at D or C by pattern position.")
    end = ROUTE_STOPS[alight]
    walk = next(cost["seconds"] for cost in walks["costs"]["egress"] if cost["stop_id"] == end)
    foot = dict(pattern=-1, trip=-1, board_time=-1, board_stop_position=-1, alight_stop_position=-1,
                access_mode="WALK", egress_mode=None)
    _equal(chain, [dict(foot, time=start + 12, round=0, stop=1),
        dict(time=ride["arrivals"][alight], board_time=ride["departures"][board], pattern=ride["pattern_index"],
             trip=ride["trip_index"], round=1, stop=ROUTE_INDICES[alight], board_stop_position=board,
             alight_stop_position=alight, access_mode="WALK", egress_mode=None),
        dict(foot, time=ride["arrivals"][alight] + walk, round=0, stop=-1, board_time=0,
             board_stop_position=0, alight_stop_position=0, egress_mode="WALK")],
        "Every native state, intermediate position and unpadded destination clock")
    _require(ride["departures"][board] > start + 72 and 12 + walk <= 1200
             and 0 < chain[-1]["time"] - start <= 2400, "Native journey violates physical bounds.")
    return ride["scoped_trip_id"], board, alight


def _identity_order(choice):
    ride, board, alight = choice
    return ((ride["projected_departures"][board],), (ride["projected_trip_id"],), (board,), (alight,))


def _score(choice, egress):
    ride, board, alight = choice
    arrival = ride["projected_arrivals"][alight] + 60 + egress[ride["original_stop_ids"][alight]]
    return arrival, 1, *_identity_order(choice)


def feasible_journeys(start, active, egress, *, maximum=2400, maximum_walk=1200):
    """Enumerate both dated trips and both allowed alights at the actual board stop."""
    result = []
    for ride in active:
        board = 1
        if ride["projected_departures"][board] <= start + 72:
            continue
        for alight in (3, 4):
            choice, end = (ride, board, alight), ride["original_stop_ids"][alight]
            if (ride["projected_arrivals"][alight] > ride["projected_departures"][board]
                    and 12 + egress[end] <= maximum_walk
                    and _score(choice, egress)[0] - start <= maximum):
                result.append(choice)
    return sorted(result, key=_identity_order)


def _legs(group, option, start, choice, walks, references):
    ride, board, alight = choice
    end = ride["original_stop_ids"][alight]
    access = walks["paths"]["access"][0]
    egress = next(path for path in walks["paths"]["egress"] if path["stop_id"] == end)
    departure, arrival = ride["projected_departures"][board], ride["projected_arrivals"][alight]
    clocks = ((start, 12, 0), (departure, arrival - departure, departure - start - 12),
              (arrival + 60, egress["travel_time_seconds"], 0))
    for segment, (row, (clock, duration, wait)) in enumerate(zip(group, clocks, strict=True)):
        common = dict(from_id="synthetic_origin", to_id="synthetic_destination", option=option, segment=segment,
            departure_time=_stamp(clock), travel_time_seconds=float(duration), wait_time_seconds=float(wait),
            geometry_nonempty=True)
        if segment == 1:
            reference = references["bus_" + str(alight)]
            baseline.reviewed._bus_geometry(row, reference)
            _require(abs(row["distance_m"] - BUS_DISTANCE_M[alight]) < 1e-6,
                     "Selected-hop BUS projected distance changed.")
            expected = dict(common, mode="BUS", agency_id="INTERSTOP", route_id="INTERSTOP_ROUTE_MULTI",
                start_stop_id="INTERSTOP_B_IN", end_stop_id=end, distance_m=row["distance_m"],
                geometry=dict(type="LineString", coordinates=reference["path"]))
        else:
            path = access if segment == 0 else egress
            expected = dict(common, mode="WALK", agency_id=None, route_id=None, start_stop_id=None,
                            end_stop_id=None, distance_m=path["distance_m"], geometry=path["geometry"])
        _equal(row, expected, "Complete position-specific candidate leg")
    _require(clocks[1][2] > 60, "Intermediate boarding requires more than sixty seconds after physical access.")
    _equal(sum(row["travel_time_seconds"] + row["wait_time_seconds"] for row in group) + 60,
           arrival + 60 + egress["travel_time_seconds"] - start,
           "Journey includes boarding wait, interior dwell and exactly one final pad")


def _candidate(option, row_start, start, choice, egress, native, prefix):
    ride, board, alight = choice
    trip, end = prefix + ride["projected_trip_id"], ride["original_stop_ids"][alight]
    identity = trip, board, alight
    return dict(option=option, row_start=row_start, leg_count=3, ride_count=1, journey_kind="direct",
        departure_seconds=start, scoped_trip_ids=[trip], boarding_seconds=[ride["projected_departures"][board]],
        board_stop_positions=[board], alight_stop_positions=[alight], alighting_seconds=[ride["projected_arrivals"][alight]],
        arrival_with_pad=_score(choice, egress)[0], origin="native" if identity in native else "timetable",
        native_path_index=native.get(identity), start_stop_id=ride["original_stop_ids"][board],
        end_stop_id=end, egress_seconds=egress[end])


def _empty(start):
    return dict(option=None, row_start=None, leg_count=0, ride_count=0, journey_kind=None, departure_seconds=start,
        scoped_trip_ids=[], boarding_seconds=[], board_stop_positions=[], alight_stop_positions=[], alighting_seconds=[],
        arrival_with_pad=None, origin=None, native_path_index=None, start_stop_id=None, end_stop_id=None,
        egress_seconds=None)


def _query(query, active):
    _fields(query, QUERY_FIELDS, "Intermediate-stops query")
    family = query["projection_key"]
    label = query["id"].removeprefix(family + "_")
    _expect(query, id=family + "_" + label, departure=CIVIL, origin_lon=ORIGIN[0], destination_lon=DESTINATIONS[label],
        departure_time_window_seconds=360, max_time_seconds=2400, max_time_walking_seconds=1200,
        max_public_transport_rides=1, transport_modes=["BUS"], network_timezone="Australia/Melbourne",
        geometry_crs="EPSG:4326", order_invariant=True)
    catalog = _catalog(query, active)
    references = _references(query["destination_lon"])
    walks = _walks(query, label, references)
    _controls(query, references)
    previous._index(query)
    _transfers(query)
    _clock(query, walks)
    samples, rows = query["native_control"]["samples"], query["rows"]
    _require(type(rows) is list, "Candidate rows must be an ordered list.")
    _equal([sample["departure_seconds"] for sample in samples], [90000 + t for t in previous.OFFSETS],
           "Complete intermediate-stops departure samples")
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
            identity = _native_chain(chain, start, catalog, walks)
            _require(identity not in native, "Duplicated native trip and stop-position identity.")
            native[identity] = index
        journeys = feasible_journeys(start, active, egress)
        # One pattern scan boards its first catchable active trip, retaining both
        # reachable egress stops. Later scheduled services remain separate choices.
        first_by_alight = {}
        for choice in journeys:
            first_by_alight.setdefault(choice[2], choice)
        expected_native = {(prefix + ride["projected_trip_id"], board, alight)
                           for ride, board, alight in first_by_alight.values()}
        _equal(set(native), expected_native, "Both native alights of the first catchable dated trip")
        totals["native_options"] += len(native)
        sample_candidates = []
        for choice in journeys:
            candidate = _candidate(len(candidates), row_start, start, choice, egress, native, prefix)
            group = rows[row_start:row_start + 3]
            _require(len(group) == 3, "Incomplete position-specific candidate rows.")
            for row in group:
                _fields(row, chronology.ROW_FIELDS, "Candidate serialized row")
            _legs(group, candidate["option"], start, choice, walks, references)
            candidates.append(candidate)
            sample_candidates.append(candidate)
            row_start += 3
        if not journeys:
            decisions.append(_empty(start))
            totals["no_path_samples"] += 1
            continue
        selected_index = min(range(len(journeys)), key=lambda i: _score(journeys[i], egress))
        selected = sample_candidates[selected_index]
        decisions.append(selected)
        totals["intermediate_boardings"] += int(selected["board_stop_positions"] == [1])
        totals["intermediate_alightings"] += int(selected["alight_stop_positions"] == [3])
        totals["terminal_alightings"] += int(selected["alight_stop_positions"] == [4])
        totals["later_trip_only_samples"] += int(all(choice[0]["original_trip_id"].endswith("_LATE") for choice in journeys))
        arrivals = [item["arrival_with_pad"] for item in sample_candidates]
        totals["destination_ties"] += int(arrivals.count(min(arrivals)) > 1)
        stop_choice = min(journeys, key=lambda choice: (choice[0]["projected_arrivals"][choice[2]], *_identity_order(choice)))
        lost = _score(stop_choice, egress)[0] - selected["arrival_with_pad"]
        totals["stop_only_mistakes"] += int(lost > 0)
        totals["saved_1_second"] += int(lost == 1)
    _equal(row_start, len(rows), "No trailing or hidden candidate rows")
    _equal(query["candidates"], candidates, "Every candidate trip, stop position, row span and native provenance")
    _equal(query["decisions"], decisions, "Arrival-first selection and explicit stop-position tie rule")
    totals.update(native_samples=len(samples), candidate_options=len(candidates), candidate_legs=row_start,
        added_options=len(candidates) - totals["native_options"], final_options=len(samples) - totals["no_path_samples"])
    return dict(id=query["id"], **totals, d_walk_seconds=egress["INTERSTOP_D"], c_walk_seconds=egress["INTERSTOP_C"],
        early_d_arrival_with_pad=active[0]["projected_arrivals"][3] + 60 + egress["INTERSTOP_D"],
        early_c_arrival_with_pad=active[0]["projected_arrivals"][4] + 60 + egress["INTERSTOP_C"])


def _scope(report):
    _require(report["status"] in ("completed", "passed") and "error" not in report, "Native experiment incomplete.")
    _equal(report.get("problems", []), [], "Native experiment problems")
    _expect(report, selection_policy=SELECTION_POLICY, native_queries_attempted=6, networks_attempted=2,
        walking_queries_attempted=18, scenario_copies_attempted=0, controls_read=0, fallback_queries_attempted=0,
        native_transit_router_modified=False, fixed_artificial_access_egress_costs=False, explicit_egress_pad_seconds=60,
        interstop_transfer_model="unchanged_native_street_transfers", physical_transfer_model="none_one_ride_only",
        request_source_sha256=baseline.reviewed.REQUEST_SOURCE_SHA256,
        transfer_source_sha256=baseline.TRANSFER_SOURCE_SHA256, serializer_source_sha256=chronology.UPSTREAM_SOURCE_SHA256)
    if report["status"] == "passed" or "stage" in report:
        _expect(report, status="passed", stage="synthetic_intermediate_stops", schema_version=1,
            synthetic_fixture_only=True, real_project_datasets_read=0, melbourne_journeys_computed=0,
            routing_ready=False, production_correction=False, date_service_projection_used=True,
            fixed_fixture_walking_correction=True, protected_inputs_unchanged=True,
            temporary_workspace_created=True, temporary_workspace_removed=True,
            input_fingerprints_verified=True, source_fingerprints_verified=True)
    _equal(set(report["projections"]), set(FAMILIES), "Both original service-date calendar ledgers")
    _equal([query["id"] for query in report["queries"]], list(CASE_IDS), "Six intermediate-stops queries")
    engine = report["engine"]
    _expect(engine, r5py="1.1.7", sha256=baseline.ENGINE_SHA256, jvm_started=True, classpath_verified=True,
        temporary_directory_verified=True, python_routing_jobs=1, default_configuration_files=[],
        python_guard_scope="Python file mutations and socket operations; not a Java/native sandbox")
    _require(type(engine["java_version"]) is str and engine["java_version"].startswith("21.")
        and type(engine["max_heap_bytes"]) is int and 0 < engine["max_heap_bytes"] <= 1024 ** 3
        and type(engine["rasterio_imported"]) is str and engine["rasterio_imported"], "Invalid native runtime audit.")
    baseline.reviewed._global_corrections(report, engine)
    _expect(report["itinerary_adapter"], legs_snapshotted=3528)
    _expect(report["walking_correction"]["origin"], routers_created=30, origins_initialized=30,
            states_registered=36, reverse_states_rebuilt=12)
    _expect(report["walking_correction"]["geometry"], segments_constructed=36)
    _equal(report["warnings"], ["The currently loaded GTFS data sets do not define any services on 2026-10-14."],
           "Retained service-date warning")


def validate_intermediate_stops(report):
    """Recompute all 17 derived fields without changing original observations."""
    if type(report) is not dict:
        return ["Expected an intermediate-stops report object."]
    problems, diagnostics = [], []
    try:
        _scope(report)
        active = {family: _projection(family, report["projections"][family]) for family in FAMILIES}
        diagnostics = [_query(query, active[query["projection_key"]]) for query in report["queries"]]
    except previous.ERRORS as error:
        problems.append("Intermediate-stops validation failed. " + str(error))
    report.update(intermediate_stops_verified=not problems, cases_passed=len(diagnostics), case_diagnostics=diagnostics)
    for field in TOTALS:
        report[field] = sum(case[field] for case in diagnostics)
    return problems
