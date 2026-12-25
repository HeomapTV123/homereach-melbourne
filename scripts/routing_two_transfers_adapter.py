"""Materialize three scheduled rides with two separately measured transfers.

Native chains remain complete observations. Each connection is checked again
against its own physical walking path before it becomes a passenger choice.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta
from itertools import product
import json
from math import isfinite

import routing_loop_visits_adapter as frozen
import routing_stop_permissions_adapter as permissions
from routing_all_paths_adapter import PAD_SECONDS, _walk
from routing_direct_transfer_adapter import _native_transfer
from routing_interstop_chronology_adapter import _snapshot
from routing_transfer_candidates_adapter import _seconds


SELECTION_POLICY = list(frozen.SELECTION_POLICY)
ROLES = ("FIRST", "MIDDLE", "LAST")
PATTERNS = (("INTERSTOP_A", "INTERSTOP_B_IN"),
            ("INTERSTOP_B_OUT", "INTERSTOP_D"), ("INTERSTOP_C", "INTERSTOP_E"))
STOP_COORDINATES = {"INTERSTOP_" + name: (longitude, .018) for name, longitude in
                    (("A", .006), ("B_IN", .012), ("B_OUT", .018),
                     ("D", .024), ("C", .030), ("E", .036))}
TRANSFERS = (("transfer_first", "INTERSTOP_B_IN", "INTERSTOP_B_OUT"),
             ("transfer_second", "INTERSTOP_D", "INTERSTOP_C"))
ENDPOINTS = {"access": ("INTERSTOP_A", (.0061, .018), (.006, .018)),
             "egress": ("INTERSTOP_E", (.036, .018), (.0359, .018))}
_require, _same = frozen._require, frozen._same


def _schedules(query):
    catalog = query["native_catalog_before"]
    stops = {item["stop_id"]: item["stop_index"] for item in catalog["stops"]}
    _require(len(catalog["stops"]) == len(stops) == 6 and set(stops) == set(STOP_COORDINATES)
             and all(type(value) is int for value in stops.values())
             and set(stops.values()) == set(range(6)), "Expected six distinct physical stop indices.")
    groups, indexed, identities = [[], [], []], {}, set()
    for ride in catalog["schedules"]:
        names = ride["stop_ids"]
        _require(type(names) is list and tuple(names) in PATTERNS, "Unexpected complete two-transfer pattern.")
        role = PATTERNS.index(tuple(names))
        key, identity = (ride["pattern_index"], ride["trip_index"]), ride["scoped_trip_id"]
        _require(all(type(value) is int and value >= 0 for value in key) and key not in indexed,
                 "Duplicate or malformed native schedule indices.")
        _require(type(identity) is str and ":" in identity and identity not in identities
                 and identity.split(":", 1)[1] == ride["trip_id"], "Duplicate or unbound scoped trip identity.")
        _require(ride["route_id"] == "TWOTRANSFER_ROUTE_" + ROLES[role]
                 and _same(ride["stop_indices"], [stops[name] for name in names]),
                 "Native route or stop positions do not bind to the declared role.")
        _require(ride["frequency_based"] is False, "Only scheduled three-ride service is supported.")
        arrivals, departures = ride["arrivals"], ride["departures"]
        _require(all(type(values) is list and len(values) == 2 for values in (arrivals, departures))
                 and all(type(value) is int and value >= 0 for value in arrivals + departures)
                 and arrivals[0] <= departures[0] < arrivals[1] <= departures[1],
                 "Each complete ride requires ordered integer arrival and departure clocks.")
        _require(type(ride["service_code"]) is int and ride["service_code"] >= 0,
                 "A scheduled ride requires a native service code.")
        groups[role].append(ride)
        indexed[key] = ride
        identities.add(identity)
    _require(all(len(group) <= 1 for group in groups), "At most one scheduled trip is declared for each role.")
    _require(all(key[1] == 0 for key in indexed)
             and {key[0] for key in indexed} == set(range(len(indexed))),
             "Available roles require separate complete native patterns with one trip each.")
    active = query["active_service_bits"]
    _require(type(active) is list and all(type(value) is int and value >= 0 for value in active)
             and len(active) == len(set(active)), "Malformed active native service inventory.")
    inventory = permissions._permissions(query, indexed)
    _require(all(value == "SCHEDULED" for item in inventory.values()
                 for action in ("pickups", "dropoffs") for value in item[action]),
             "The declared two-transfer fixture requires all scheduled passenger actions.")
    return groups, indexed, stops


def _geometry(record, start, finish, label):
    geometry = record["geometry"]
    _require(type(geometry) is dict and geometry.get("type") == "LineString",
             label + " requires a directed LineString.")
    points = geometry.get("coordinates")
    _require(type(points) in (list, tuple) and len(points) >= 2
             and all(type(point) in (list, tuple) and len(point) == 2
                     and all(type(value) in (int, float) and isfinite(value) for value in point) for point in points),
             label + " requires finite two-dimensional coordinates.")
    coordinates = tuple(map(tuple, points))
    _require(coordinates[0] == start and coordinates[-1] == finish,
             label + " endpoints or direction changed.")
    distance = record["distance_m"]
    _require(type(distance) in (int, float) and isfinite(distance) and distance > 0,
             label + " requires a positive measured distance.")
    return coordinates


def _native_walk_seconds(query, stops, first, second, receiving_present):
    sources = [row for row in query["street_transfers_before"] if row["stop_index"] == stops[first]]
    _require(len(sources) == 1 and type(sources[0]["stop_index"]) is int
             and sources[0]["stop_id"] == first, "A native transfer source must bind to its physical stop.")
    targets = [edge for edge in sources[0]["transfers"] if edge["to_stop_index"] == stops[second]]
    if not targets:
        _require(not receiving_present, "An available receiving role requires its generated native transfer edge.")
        return None
    _require(len(targets) == 1 and type(targets[0]["to_stop_index"]) is int
             and targets[0]["to_stop_id"] == second, "A native transfer target must bind to its physical stop.")
    return _native_transfer(query, stops[first], stops[second])


def _walks(query, stops):
    control, observed = query["native_control"], query["walks_before"]
    costs = control["costs_before"]
    _require(_same(costs, control["costs_after"]) and _same(costs, observed["costs"]),
             "Native endpoint costs differ from the unchanged cached walking paths.")
    durations = {}
    for role, (name, start, finish) in ENDPOINTS.items():
        entries, paths = costs[role], observed["paths"][role]
        _require(type(entries) is list and type(paths) is list and len(entries) == len(paths) == 1,
                 "Each endpoint requires its one measured stop path.")
        cost, path = entries[0], paths[0]
        _require(all(item["mode"] == "WALK" and item["stop_id"] == name
                     and type(item["stop_index"]) is int and item["stop_index"] == stops[name]
                     for item in (cost, path)), "A cached endpoint path names a different native stop.")
        duration = _seconds(cost["seconds"], role)
        _require(_seconds(path["travel_time_seconds"], role + " path") == duration,
                 "A cached endpoint cost disagrees with its measured path.")
        _geometry(path, start, finish, role)
        durations[role] = duration
    measured, native = [], []
    for index, (identifier, first, second) in enumerate(TRANSFERS):
        controls = [item for item in query["walking_controls"] if item["id"] == identifier]
        _require(len(controls) == 1, "Each directed physical transfer requires its own walking control.")
        value = controls[0]
        _require(tuple(value["origin"]) == STOP_COORDINATES[first]
                 and tuple(value["destination"]) == STOP_COORDINATES[second]
                 and type(value["rows"]) is list and len(value["rows"]) == 1,
                 "A transfer control names the wrong physical endpoints.")
        row = value["rows"][0]
        _require(row["mode"] == "WALK" and row["geometry_nonempty"] is True,
                 "A physical transfer requires a nonempty measured walking path.")
        _geometry(row, STOP_COORDINATES[first], STOP_COORDINATES[second], identifier)
        measured.append(dict(seconds=_seconds(row["travel_time_seconds"], identifier), row=row))
        receiving_present = any(tuple(ride["stop_ids"]) == PATTERNS[index + 1]
                                for ride in query["native_catalog_before"]["schedules"])
        native.append(_native_walk_seconds(query, stops, first, second, receiving_present))
    return durations["access"], measured, native, durations["egress"]


def _identity(rides):
    return tuple(ride["scoped_trip_id"] for ride in rides)


def _description(start, rides):
    return dict(departure_seconds=start, scoped_trip_ids=list(_identity(rides)),
                boarding_seconds=[ride["departures"][0] for ride in rides],
                alighting_seconds=[ride["arrivals"][1] for ride in rides],
                board_stop_positions=[0, 0, 0], alight_stop_positions=[1, 1, 1])


def _transfer_violations(rides, transfers):
    violations = []
    for index, (first, second, transfer) in enumerate(zip(rides, rides[1:], transfers)):
        ready = first["arrivals"][1] + transfer["seconds"]
        departure = second["departures"][0]
        margin = departure - ready
        if margin <= 60:
            violations.append(dict(transfer_index=index, ready_seconds=ready,
                                   departure_seconds=departure, margin_seconds=margin))
    return violations


def _native_rides(chain, start, query, schedules, access, transfers, egress):
    _require(type(chain) is list and len(chain) == 7 and all(type(state) is dict for state in chain),
             "A two-transfer native path requires seven complete states.")
    _require(query["max_public_transport_rides"] == 3,
             "A three-ride native path exceeds the requested ride limit.")
    keys = [(chain[position]["pattern"], chain[position]["trip"]) for position in (1, 3, 5)]
    _require(all(all(type(value) is int for value in key) and key in schedules for key in keys),
             "Native paths must bind to known scheduled trips.")
    rides = [schedules[key] for key in keys]
    _require([tuple(ride["stop_ids"]) for ride in rides] == list(PATTERNS),
             "A native path changes the three declared ride roles.")
    foot = dict(board_time=-1, pattern=-1, trip=-1, board_stop_position=-1,
                alight_stop_position=-1, access_mode="WALK", egress_mode=None)
    ready = start + access
    expected = [dict(foot, time=ready, round=0, stop=rides[0]["stop_indices"][0])]
    for index, ride in enumerate(rides):
        _require(ride["service_code"] in query["active_service_bits"]
                 and ride["departures"][0] > ready + 60,
                 "A native boarding uses inactive service or violates its strict margin.")
        expected.append(dict(time=ride["arrivals"][1], board_time=ride["departures"][0],
            pattern=ride["pattern_index"], trip=ride["trip_index"], round=index + 1,
            stop=ride["stop_indices"][1], board_stop_position=0, alight_stop_position=1,
            access_mode="WALK", egress_mode=None))
        if index < 2:
            ready = ride["arrivals"][1] + transfers[index]
            expected.append(dict(foot, time=ready, round=index + 1, stop=rides[index + 1]["stop_indices"][0]))
    expected.append(dict(foot, time=rides[-1]["arrivals"][1] + egress, round=0, stop=-1,
                         board_time=0, board_stop_position=0, alight_stop_position=0, egress_mode="WALK"))
    _require(_same(chain, expected), "Native states disagree with exact ride, transfer, clock or scalar-type bindings.")
    return rides


def plan(query):
    """Check every physical connection independently of native path membership."""
    groups, schedules, stops = _schedules(query)
    access, transfers, native_transfers, egress = _walks(query, stops)
    maximum = _seconds(query["max_time_seconds"], "journey limit")
    walking_limit = _seconds(query["max_time_walking_seconds"], "walking limit")
    cap = query["max_public_transport_rides"]
    _require(type(cap) is int and cap in (2, 3), "This fixture supports a two- or three-ride request.")
    control = query["native_control"]
    _require(type(control["samples"]) is list and len(control["samples"]) <= 60,
             "Expected at most sixty native departure samples.")
    result, previous = dict(plans=[], rejected_native_paths=[]), -1
    for sample in control["samples"]:
        start = sample["departure_seconds"]
        _require(type(start) is int and previous < start
                 and control["request"]["from_time"] <= start < control["request"]["to_time"],
                 "Departure samples must be unique and ordered within the request window.")
        previous = start
        chains = sample["chains"]
        _require(type(chains) is list and len(chains) <= 10, "Native paths exceed the bounded capture inventory.")
        references = {}
        for index, chain in enumerate(chains):
            rides = _native_rides(chain, start, query, schedules, access, native_transfers, egress)
            references.setdefault(_identity(rides), []).append(index)
            violations = _transfer_violations(rides, transfers)
            if violations:
                result["rejected_native_paths"].append(dict(departure_seconds=start, native_path_index=index,
                    scoped_trip_ids=list(_identity(rides)), violations=violations))
        choices = []
        for rides in product(*groups):
            if cap < 3 or any(ride["service_code"] not in query["active_service_bits"] for ride in rides):
                continue
            finish = rides[-1]["arrivals"][1] + PAD_SECONDS + egress
            if (rides[0]["departures"][0] <= start + access + 60 or _transfer_violations(rides, transfers)
                    or finish - start > maximum
                    or access + sum(item["seconds"] for item in transfers) + egress > walking_limit):
                continue
            indices = references.get(_identity(rides), [])
            choices.append(dict(rides=list(rides), arrival_with_pad=finish,
                origin="native" if indices else "timetable", native_path_indices=list(indices),
                egress_seconds=egress, transfer_seconds=[item["seconds"] for item in transfers]))
        choices.sort(key=lambda choice: (tuple(ride["departures"][0] for ride in choice["rides"]),
                                        _identity(choice["rides"])))
        result["plans"].append(dict(departure_seconds=start, choices=choices))
    return result


def _pattern_geometries(planner, query, schedules):
    import shapely
    from shapely.geometry import shape

    layer = planner.transport_network.transit_layer
    records = query["native_hops_before"]
    _require(type(records) is list and all(type(item["pattern_index"]) is int for item in records),
             "Native hop patterns require integer identities.")
    recorded = {item["pattern_index"]: item for item in records}
    representatives = {ride["pattern_index"]: ride for ride in schedules.values()}
    _require(len(records) == len(recorded) == len(layer.trip_patterns) == len(representatives)
             and set(recorded) == set(representatives), "Each available ride requires its complete native hop.")
    details = {}
    for index, ride in representatives.items():
        pattern = layer.trip_patterns[index]
        route, record = layer.routes[pattern.routeIndex], recorded[index]
        _require(str(route.route_id) == ride["route_id"] == record["route_id"] and int(route.route_type) == 3,
                 "Live and captured BUS route identities disagree.")
        _require(_same([int(stop) for stop in pattern.stops], ride["stop_indices"])
                 and _same(record["stop_indices"], ride["stop_indices"]),
                 "Live and captured complete stop positions disagree.")
        hops = [shapely.from_wkt(str(hop.toText())) for hop in pattern.getHopGeometries(layer)]
        _require(len(hops) == len(record["hops"]) == 1, "A two-stop BUS pattern requires exactly one directed hop.")
        geometry = frozen.ordered_geometry(hops, 0, 1)
        _require(record["hops"][0]["type"] == "LineString"
                 and list(geometry.coords) == list(shape(record["hops"][0]).coords)
                 and tuple(geometry.coords[0]) == STOP_COORDINATES[ride["stop_ids"][0]]
                 and tuple(geometry.coords[-1]) == STOP_COORDINATES[ride["stop_ids"][1]],
                 "Live BUS hop geometry differs from its complete directed capture.")
        details[index] = dict(feed=ride["scoped_trip_id"].split(":", 1)[0], agency_id=str(route.agency_id),
            route_id=str(route.route_id), start_stop_id=ride["stop_ids"][0], end_stop_id=ride["stop_ids"][1],
            geometry=geometry, distance=shapely.transform(
                geometry, planner._crs_transformer_function, interleaved=False).length)
    return details


def _trips(planner, classes, modes, query, plans):
    from shapely.geometry import mapping

    _, schedules, stops = _schedules(query)
    access, transfers, _, egress = _walks(query, stops)
    details = _pattern_geometries(planner, query, schedules)
    live_transfers = []
    for (_, first, second), measured in zip(TRANSFERS, transfers, strict=True):
        leg = planner._transit_transfer_path(stops[first], stops[second])
        row = measured["row"]
        _require(type(leg) is classes["TransferLeg"] and leg.travel_time.total_seconds() == measured["seconds"]
                 and leg.distance == row["distance_m"]
                 and tuple(map(tuple, mapping(leg.geometry)["coordinates"])) == tuple(map(tuple, row["geometry"]["coordinates"])),
                 "A live physical transfer differs from its own independent walking control.")
        live_transfers.append(leg)
    midnight = planner.request.departure.replace(hour=0, minute=0, second=0, microsecond=0)
    trips = []

    def clock(seconds):
        return midnight + timedelta(seconds=seconds)

    for sample in plans:
        start = sample["departure_seconds"]
        for choice in sample["choices"]:
            rides = choice["rides"]
            ready = start + access
            first = planner._transit_access_paths[modes.WALK][rides[0]["stop_indices"][0]]
            legs = [_walk(first, clock(start), clock(ready))]
            for index, ride in enumerate(rides):
                departure, arrival = ride["departures"][0], ride["arrivals"][1]
                legs.append(classes["TransitLeg"](transport_mode=modes.BUS, **details[ride["pattern_index"]],
                    departure_time=clock(departure), travel_time=timedelta(seconds=arrival - departure),
                    wait_time=timedelta(seconds=departure - ready)))
                if index < 2:
                    ready = arrival + transfers[index]["seconds"]
                    legs.append(_walk(live_transfers[index], clock(arrival), clock(ready)))
            final_start = rides[-1]["arrivals"][1] + PAD_SECONDS
            final_path = planner._transit_egress_paths[modes.WALK][rides[-1]["stop_indices"][1]]
            legs.append(_walk(final_path, clock(final_start), clock(final_start + egress)))
            trip = classes["Trip"]([])
            for leg in reversed(legs):
                trip = leg + trip
            trips.append(trip)
    return trips, midnight


def _rank(plans, rows, midnight):
    candidates, decisions, offset = [], [], 0
    for sample in plans:
        current, start = [], sample["departure_seconds"]
        for choice in sample["choices"]:
            group, option = rows[offset:offset + 7], len(candidates)
            _require(len(group) == 7 and [row["mode"] for row in group] == ["WALK", "BUS", "WALK", "BUS", "WALK", "BUS", "WALK"]
                     and all(row["option"] == option and row["segment"] == number for number, row in enumerate(group)),
                     "A three-ride candidate must own seven ordered serialized legs.")
            finish = datetime.fromisoformat(group[-1]["departure_time"]) + timedelta(seconds=group[-1]["travel_time_seconds"])
            _require((finish - midnight).total_seconds() == choice["arrival_with_pad"],
                     "Serialized three-ride arrival differs from its physical timetable choice.")
            candidate = dict(_description(start, choice["rides"]), option=option, row_start=offset,
                leg_count=7, ride_count=3, journey_kind="two_transfers", arrival_with_pad=choice["arrival_with_pad"],
                origin=choice["origin"], native_path_indices=list(choice["native_path_indices"]),
                start_stop_id="INTERSTOP_A", end_stop_id="INTERSTOP_E", egress_seconds=choice["egress_seconds"],
                transfer_seconds=list(choice["transfer_seconds"]))
            candidates.append(candidate)
            current.append(candidate)
            offset += 7
        decisions.append(deepcopy(min(current, key=frozen._score)) if current else frozen._empty(start))
    _require(offset == len(rows), "Serialized rows remain outside the three-ride candidate inventory.")
    return candidates, decisions


def _semantic(result):
    comparable = deepcopy(result)
    for sample in comparable["plans"]:
        for choice in sample["choices"]:
            choice["native_path_count"] = len(choice.pop("native_path_indices"))
    for record in comparable["rejected_native_paths"]:
        record.pop("native_path_index")
    comparable["rejected_native_paths"].sort(key=lambda item: json.dumps(item, sort_keys=True))
    return comparable


def materialize(planner, classes, modes, query):
    result = plan(query)
    reordered = deepcopy(query)
    reordered["native_catalog_before"]["schedules"].reverse()
    reordered["stop_permissions_before"].reverse()
    for sample in reordered["native_control"]["samples"]:
        sample["chains"].reverse()
    _require(_semantic(result) == _semantic(plan(reordered)),
             "Three-ride passenger choices depend on native observation ordering.")
    trips, midnight = _trips(planner, classes, modes, query, result["plans"])
    rows, _ = _snapshot(trips)
    candidates, decisions = _rank(result["plans"], rows, midnight)
    return dict(rows=rows, candidates=candidates, decisions=decisions, order_invariant=True,
                rejected_native_paths=result["rejected_native_paths"])
