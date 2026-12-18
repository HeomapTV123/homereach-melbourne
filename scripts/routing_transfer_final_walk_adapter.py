"""Rank complete two-bus journeys using each terminal's measured final walk."""
from __future__ import annotations

from copy import deepcopy
from datetime import timedelta

import routing_transfer_candidates_adapter as frozen
from routing_all_paths_adapter import PAD_SECONDS, _bus_details, _walk
from routing_interstop_chronology_adapter import _snapshot


def _rides(query):
    groups, identifiers, indices = ([], []), set(), set()
    for ride in query["native_catalog_before"]["schedules"]:
        identity = ride["scoped_trip_id"]
        position = ride["pattern_index"], ride["trip_index"]
        if identity in identifiers or position in indices:
            raise ValueError("Repeated schedule identity.")
        identifiers.add(identity)
        indices.add(position)
        if ride["service_code"] not in query["active_service_bits"]:
            continue
        stops = ride["stop_ids"]
        if stops == ["INTERSTOP_A", "INTERSTOP_B_IN"]:
            group = groups[0]
        elif stops in (["INTERSTOP_B_OUT", "INTERSTOP_C"], ["INTERSTOP_B_OUT", "INTERSTOP_D"]):
            group = groups[1]
        else:
            raise ValueError("A schedule leaves the reviewed five-stop corridors.")
        arrivals, departures = ride["arrivals"], ride["departures"]
        if (ride["frequency_based"] is not False or len(ride["stop_indices"]) != 2
                or len(arrivals) != 2 or len(departures) != 2
                or any(type(value) is not int or value < 0 for value in arrivals + departures)
                or not arrivals[0] <= departures[0] < arrivals[1] <= departures[1]):
            raise ValueError("Invalid two-stop scheduled trip.")
        group.append(ride)
    if any(len(group) > 2 for group in groups):
        raise ValueError("This experiment permits at most two feeders and two onward trips.")
    return groups


def _walks(query):
    costs = query["native_control"]["costs_before"]
    if costs != query["walks_before"]["costs"]:
        raise ValueError("Native endpoint costs differ from the cached walking paths.")
    for role in ("access", "egress"):
        paths = query["walks_before"]["paths"][role]
        expected = {(item["mode"], item["stop_index"], item["stop_id"], item["seconds"])
                    for item in costs[role]}
        observed = {(item["mode"], item["stop_index"], item["stop_id"], item["travel_time_seconds"])
                    for item in paths}
        if len(paths) != len(expected) or observed != expected:
            raise ValueError("An endpoint walking cost lacks its unique measured path.")
    access, = costs["access"]
    if access["mode"] != "WALK" or access["stop_id"] != "INTERSTOP_A":
        raise ValueError("Unexpected access stop or mode.")
    egress = {}
    for cost in costs["egress"]:
        stop = cost["stop_id"]
        if cost["mode"] != "WALK" or stop not in ("INTERSTOP_C", "INTERSTOP_D") or stop in egress:
            raise ValueError("Expected one measured final walk from each terminal.")
        egress[stop] = frozen._seconds(cost["seconds"], "final walk")
    if set(egress) != {"INTERSTOP_C", "INTERSTOP_D"}:
        raise ValueError("A terminal walking path is missing.")
    control, = [item for item in query["walking_controls"] if item["id"] == "transfer"]
    transfer, = control["rows"]
    if transfer["mode"] != "WALK" or transfer["geometry_nonempty"] is not True:
        raise ValueError("The physical transfer must have a measured walking path.")
    return (frozen._seconds(access["seconds"], "access"),
            frozen._seconds(transfer["travel_time_seconds"], "transfer"), egress, transfer)


def plan(query):
    """Enumerate active pairs without substituting native membership for feasibility."""
    feeders, onwards = _rides(query)
    access, transfer, walks, _ = _walks(query)
    maximum = frozen._seconds(query["max_time_seconds"], "journey limit")
    maximum_walk = frozen._seconds(query["max_time_walking_seconds"], "walking limit")
    if query["max_public_transport_rides"] != 2:
        raise ValueError("A two-ride request is required.")
    control = query["native_control"]
    if type(control["samples"]) is not list or len(control["samples"]) > 60:
        raise ValueError("Unsupported departure sample inventory.")
    result, previous = [], -1
    for sample in control["samples"]:
        start = sample["departure_seconds"]
        if (type(start) is not int or start <= previous
                or not control["request"]["from_time"] <= start < control["request"]["to_time"]):
            raise ValueError("The sampled departures must be ordered within the request window.")
        previous = start
        references = frozen._native_references(sample, query["native_catalog_before"]["schedules"])
        choices = []
        for first in feeders:
            if first["departures"][0] <= start + access + 60:
                continue
            for second in onwards:
                end_stop = second["stop_ids"][-1]
                walk = walks[end_stop]
                arrival = second["arrivals"][-1] + PAD_SECONDS + walk
                if (second["departures"][0] <= first["arrivals"][-1] + transfer + 60
                        or access + transfer + walk > maximum_walk or arrival - start > maximum):
                    continue
                index = references.get((first["scoped_trip_id"], second["scoped_trip_id"]))
                choices.append(dict(first=first, second=second, arrival_with_pad=arrival,
                                    origin="native" if index is not None else "timetable",
                                    native_path_index=index, end_stop_id=end_stop, egress_seconds=walk))
        choices.sort(key=lambda item: (item["first"]["departures"][0], item["second"]["departures"][0],
                                      item["first"]["scoped_trip_id"], item["second"]["scoped_trip_id"]))
        result.append(dict(departure_seconds=start, choices=choices))
    return result


def _trips(planner, classes, modes, query, plans):
    """Copy every cached walk and bind its own passenger clock before serialization."""
    from shapely.geometry import mapping

    access, duration, _, observed = _walks(query)
    stops = {stop["stop_id"]: stop["stop_index"] for stop in query["native_catalog_before"]["stops"]}
    transfer = planner._transit_transfer_path(stops["INTERSTOP_B_IN"], stops["INTERSTOP_B_OUT"])
    if (type(transfer) is not classes["TransferLeg"] or transfer.travel_time.total_seconds() != duration
            or transfer.distance != observed["distance_m"]
            or tuple(map(tuple, mapping(transfer.geometry)["coordinates"]))
            != tuple(map(tuple, observed["geometry"]["coordinates"]))):
        raise ValueError("The live transfer differs from its independent walking control.")
    midnight = planner.request.departure.replace(hour=0, minute=0, second=0, microsecond=0)
    details, result = {}, []

    def clock(seconds):
        return midnight + timedelta(seconds=seconds)

    def bus(ride, ready):
        key = ride["pattern_index"], ride["trip_index"]
        if key not in details:
            details[key] = _bus_details(planner, dict(pattern=key[0], board_stop_position=0,
                                                     alight_stop_position=1), ride)
        return classes["TransitLeg"](transport_mode=modes.BUS, **details[key],
            departure_time=clock(ride["departures"][0]),
            travel_time=timedelta(seconds=ride["arrivals"][-1] - ride["departures"][0]),
            wait_time=timedelta(seconds=ride["departures"][0] - ready))

    for sample in plans:
        start = sample["departure_seconds"]
        for choice in sample["choices"]:
            first, second = choice["first"], choice["second"]
            alight = first["arrivals"][-1]
            final_start = second["arrivals"][-1] + PAD_SECONDS
            access_path = planner._transit_access_paths[modes.WALK][first["stop_indices"][0]]
            final_path = planner._transit_egress_paths[modes.WALK][second["stop_indices"][-1]]
            legs = (_walk(access_path, clock(start), clock(start + access)),
                    bus(first, start + access),
                    _walk(transfer, clock(alight), clock(alight + duration)),
                    bus(second, alight + duration),
                    _walk(final_path, clock(final_start), clock(choice["arrival_with_pad"])))
            trip = classes["Trip"]([])
            for leg in reversed(legs):
                trip = leg + trip
            result.append(trip)
    return result, midnight


def materialize(planner, classes, modes, query):
    plans = plan(query)
    reversed_query = deepcopy(query)
    reversed_query["native_catalog_before"]["schedules"].reverse()
    for sample in reversed_query["native_control"]["samples"]:
        sample["chains"].reverse()

    def identities(items):
        return [dict(sample, choices=[{key: value for key, value in choice.items()
                                      if key != "native_path_index"} for choice in sample["choices"]])
                for sample in items]

    if identities(plans) != identities(plan(reversed_query)):
        raise ValueError("Candidate content depends on native or timetable ordering.")
    trips, midnight = _trips(planner, classes, modes, query, plans)
    rows, _ = _snapshot(trips)
    candidates, decisions = frozen._rank(plans, rows, midnight)
    choices = [choice for sample in plans for choice in sample["choices"]]
    for item, choice in zip(candidates, choices, strict=True):
        item.update(end_stop_id=choice["end_stop_id"], egress_seconds=choice["egress_seconds"])
    for item in decisions:
        if item["option"] is None:
            item.update(end_stop_id=None, egress_seconds=None)
    return dict(rows=rows, candidates=candidates, decisions=decisions, order_invariant=True)
