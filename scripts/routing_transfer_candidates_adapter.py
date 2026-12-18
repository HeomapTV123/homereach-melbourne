"""Enumerate one-transfer candidates on the reviewed four-stop corridor.

Native paths record which pairs R5 returned. Active schedules and measured
walking paths determine the complete set of physically feasible pairs.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta
from math import isfinite

from routing_all_paths_adapter import PAD_SECONDS, _bus_details, _walk
from routing_interstop_chronology_adapter import _snapshot


def _seconds(value, label):
    if type(value) not in (int, float) or not isfinite(value) or value <= 0 or int(value) != value:
        raise ValueError("Expected positive whole seconds for " + label)
    return int(value)


def _schedules(query):
    active = query["active_service_bits"]
    schedules = query["native_catalog_before"]["schedules"]
    ids, indices, result = set(), set(), [[], []]
    corridors = (["INTERSTOP_A", "INTERSTOP_B_IN"], ["INTERSTOP_B_OUT", "INTERSTOP_C"])
    for ride in schedules:
        identifier, index = ride["scoped_trip_id"], (ride["pattern_index"], ride["trip_index"])
        if identifier in ids or index in indices:
            raise ValueError("Duplicate trip identity in the native catalog.")
        ids.add(identifier)
        indices.add(index)
        if ride["service_code"] not in active:
            continue
        if ride["frequency_based"] is not False or ride["stop_ids"] not in corridors:
            raise ValueError("Expected scheduled trips on the reviewed two corridors.")
        arrivals, departures = ride["arrivals"], ride["departures"]
        if (len(arrivals) != 2 or len(departures) != 2 or len(ride["stop_indices"]) != 2
                or any(type(t) is not int or t < 0 for t in [*arrivals, *departures])
                or not arrivals[0] <= departures[0] < arrivals[1] <= departures[1]):
            raise ValueError("Invalid two-stop scheduled clock.")
        result[corridors.index(ride["stop_ids"])].append(ride)
    if any(len(rides) > 2 for rides in result):
        raise ValueError("The bounded corridor supports at most two trips on each leg.")
    return [sorted(rides, key=lambda r: (r["departures"][0], r["scoped_trip_id"])) for rides in result]


def _walking(query):
    control = query["native_control"]
    access, = control["costs_before"]["access"]
    egress, = control["costs_before"]["egress"]
    transfer, = [c for c in query["walking_controls"] if c["id"] == "transfer"]
    leg, = transfer["rows"]
    if (access["stop_id"] != "INTERSTOP_A" or egress["stop_id"] != "INTERSTOP_C"
            or access["mode"] != "WALK" or egress["mode"] != "WALK" or leg["mode"] != "WALK"
            or leg["geometry_nonempty"] is not True):
        raise ValueError("Wrong walking path for the transfer corridor.")
    lengths = (_seconds(access["seconds"], "access"), _seconds(leg["travel_time_seconds"], "transfer"),
               _seconds(egress["seconds"], "egress"))
    return lengths, leg


def _native_references(sample, schedules):
    identities = {(r["pattern_index"], r["trip_index"]): r for r in schedules}
    references = {}
    for index, chain in enumerate(sample["chains"]):
        if len(chain) != 5:
            raise ValueError("Expected one complete native transfer chain.")
        pair = []
        for state in (chain[1], chain[3]):
            ride = identities[state["pattern"], state["trip"]]
            if (state["board_time"] != ride["departures"][0] or state["time"] != ride["arrivals"][1]
                    or state["board_stop_position"] != 0 or state["alight_stop_position"] != 1):
                raise ValueError("Native path does not match the live schedule.")
            pair.append(ride["scoped_trip_id"])
        identity = tuple(pair)
        if identity in references:
            raise ValueError("Repeated native pair for one start.")
        references[identity] = index
    return references


def plan(query):
    """Order feasible pairs using the catalog alone and attach native identity references."""
    feeders, onward = _schedules(query)
    lengths, _ = _walking(query)
    access, transfer, egress = lengths
    maximum = _seconds(query["max_time_seconds"], "journey limit")
    walking_limit = _seconds(query["max_time_walking_seconds"], "walking limit")
    if query["max_public_transport_rides"] != 2:
        raise ValueError("Expected a request allowing two rides.")
    samples = query["native_control"]["samples"]
    if not isinstance(samples, list) or len(samples) > 60:
        raise ValueError("Native sample inventory exceeds the reviewed window.")
    result, previous = [], -1
    request = query["native_control"]["request"]
    for sample in samples:
        start = sample["departure_seconds"]
        if type(start) is not int or start <= previous or not request["from_time"] <= start < request["to_time"]:
            raise ValueError("Duplicate, unordered or out-of-window departure.")
        previous = start
        native = _native_references(sample, query["native_catalog_before"]["schedules"])
        choices = []
        for first in feeders:
            if first["departures"][0] <= start + access + 60:
                continue
            for second in onward:
                if second["departures"][0] <= first["arrivals"][1] + transfer + 60:
                    continue
                arrival = second["arrivals"][1] + PAD_SECONDS + egress
                if sum(lengths) > walking_limit or arrival - start > maximum:
                    continue
                identity = first["scoped_trip_id"], second["scoped_trip_id"]
                path = native.get(identity)
                choices.append(dict(first=first, second=second, arrival_with_pad=arrival,
                                    origin="native" if path is not None else "timetable",
                                    native_path_index=path))
        choices.sort(key=lambda c: (c["first"]["departures"][0], c["second"]["departures"][0],
                                    c["first"]["scoped_trip_id"], c["second"]["scoped_trip_id"]))
        result.append(dict(departure_seconds=start, choices=choices))
    return result


def _build(planner, classes, modes, query):
    """Cache live route geometry and copy each leg before assigning passenger clocks."""
    from shapely.geometry import mapping

    lengths, path = _walking(query)
    midnight = planner.request.departure.replace(hour=0, minute=0, second=0, microsecond=0)
    stops = {s["stop_id"]: s["stop_index"] for s in query["native_catalog_before"]["stops"]}
    transfer = planner._transit_transfer_path(stops["INTERSTOP_B_IN"], stops["INTERSTOP_B_OUT"])
    if (type(transfer) is not classes["TransferLeg"] or transfer.travel_time.total_seconds() != lengths[1]
            or transfer.distance != path["distance_m"]
            or tuple(map(tuple, mapping(transfer.geometry)["coordinates"])) != tuple(map(tuple, path["geometry"]["coordinates"]))):
        raise ValueError("Live transfer path differs from the independent walking control.")
    details = {}
    def clock(seconds):
        return midnight + timedelta(seconds=seconds)

    def bus(ride, ready):
        key = ride["pattern_index"], ride["trip_index"]
        if key not in details:
            details[key] = _bus_details(planner, dict(pattern=key[0], board_stop_position=0,
                                                     alight_stop_position=1), ride)
        return classes["TransitLeg"](
            transport_mode=modes.BUS, departure_time=clock(ride["departures"][0]),
            travel_time=timedelta(seconds=ride["arrivals"][1] - ride["departures"][0]),
            wait_time=timedelta(seconds=ride["departures"][0] - ready), **details[key])

    def build(start, choice):
        first, second = choice["first"], choice["second"]
        alight = first["arrivals"][1]
        final = second["arrivals"][1] + PAD_SECONDS
        legs = [
            _walk(planner._transit_access_paths[modes.WALK][first["stop_indices"][0]],
                  clock(start), clock(start + lengths[0])),
            bus(first, start + lengths[0]),
            _walk(transfer, clock(alight), clock(alight + lengths[1])),
            bus(second, alight + lengths[1]),
            _walk(planner._transit_egress_paths[modes.WALK][second["stop_indices"][1]],
                  clock(final), clock(final + lengths[2])),
        ]
        trip = classes["Trip"]([])
        for leg in reversed(legs):
            trip = leg + trip
        return trip

    return build, midnight


def _rank(plans, rows, midnight):
    candidates, decisions = [], []
    for sample in plans:
        start = sample["departure_seconds"]
        scores = []
        for choice in sample["choices"]:
            option = len(candidates)
            group = rows[5 * option:5 * option + 5]
            if len(group) != 5 or any(r["option"] != option or r["segment"] != i
                                      for i, r in enumerate(group)):
                raise ValueError("Incomplete serialized transfer option.")
            end = datetime.fromisoformat(group[4]["departure_time"]) + timedelta(seconds=group[4]["travel_time_seconds"])
            arrival = (end - midnight).total_seconds()
            if arrival != choice["arrival_with_pad"]:
                raise ValueError("Serialized destination arrival disagrees with the timetable.")
            first, second = choice["first"], choice["second"]
            ids = [first["scoped_trip_id"], second["scoped_trip_id"]]
            candidates.append(dict(option=option, departure_seconds=start, scoped_trip_ids=ids,
                                   arrival_with_pad=int(arrival), origin=choice["origin"],
                                   native_path_index=choice["native_path_index"]))
            scores.append((arrival, first["departures"][0], second["departures"][0], *ids, option))
        best = min(scores, default=None)
        decisions.append(candidates[best[-1]] if best else dict(
            option=None, departure_seconds=start, scoped_trip_ids=[], arrival_with_pad=None,
            origin=None, native_path_index=None))
    if len(rows) != 5 * len(candidates):
        raise ValueError("Unexpected extra serialized legs.")
    return candidates, decisions


def materialize(planner, classes, modes, query):
    def without_path_indices(items):
        # References follow the input native list. Candidate content must stay identical.
        return [dict(sample, choices=[{key: value for key, value in choice.items()
                                      if key != "native_path_index"} for choice in sample["choices"]])
                for sample in items]

    plans = plan(query)
    reversed_query = deepcopy(query)
    reversed_query["native_catalog_before"]["schedules"].reverse()
    for sample in reversed_query["native_control"]["samples"]:
        sample["chains"].reverse()
    if without_path_indices(plans) != without_path_indices(plan(reversed_query)):
        raise ValueError("Transfer options depend on schedule ordering.")
    build, midnight = _build(planner, classes, modes, query)
    trips = [build(s["departure_seconds"], c) for s in plans for c in s["choices"]]
    rows, _ = _snapshot(trips)
    candidates, decisions = _rank(plans, rows, midnight)
    return dict(rows=rows, candidates=candidates, decisions=decisions, order_invariant=True)
