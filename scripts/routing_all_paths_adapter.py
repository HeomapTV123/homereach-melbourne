"""Materialize each one-ride chain from one combined synthetic R5 search.

Keep the native start grid (including empty samples). Each option indexes a
whole r5py Trip in this destination's table. Never key a trip by start alone.
"""
from __future__ import annotations

from copy import copy
from datetime import datetime, timedelta

from routing_interstop_chronology_adapter import _snapshot


PAD_SECONDS = 60


def _identify(chain, catalog):
    access, bus, end = chain
    schedule = catalog[bus["pattern"], bus["trip"]]
    start, finish = bus["board_stop_position"], bus["alight_stop_position"]
    if not (access["access_mode"] == end["egress_mode"] == "WALK" and bus["round"] == 1
            and 0 <= start < finish < len(schedule["stop_indices"])
            and schedule["stop_indices"][start] == access["stop"]
            and schedule["stop_indices"][finish] == bus["stop"]
            and schedule["departures"][start] == bus["board_time"]
            and schedule["arrivals"][finish] == bus["time"]
            and bus["board_time"] > access["time"] + 60
            and bus["board_time"] < bus["time"] < end["time"]):
        raise ValueError("Invalid scheduled ride or endpoint time.")
    return bus["board_time"], schedule["scoped_trip_id"]


def _ordered(chains, catalog):
    identified = [(_identify(chain, catalog), chain) for chain in chains]
    if len({key for key, _ in identified}) != len(identified):
        raise ValueError("Repeated boarding in the combined one-ride fixture.")
    return sorted(identified, key=lambda entry: entry[0])


def _bus_details(planner, bus, schedule):
    """Take only the boarded hops from the live pattern, including intermediate stops."""
    import shapely

    layer = planner.transport_network.transit_layer
    pattern = layer.trip_patterns[bus["pattern"]]
    route = layer.routes[pattern.routeIndex]
    if str(route.route_id) != schedule["route_id"] or int(route.route_type) != 3:
        raise ValueError("Unexpected route in the combined bus network.")
    start, finish = bus["board_stop_position"], bus["alight_stop_position"]
    hops = list(pattern.getHopGeometries(layer))[start:finish]
    geometry = shapely.line_merge(shapely.MultiLineString([
        shapely.from_wkt(str(hop.toText())) for hop in hops
    ]))
    projected = shapely.transform(geometry, planner._crs_transformer_function, interleaved=False)
    return dict(feed=schedule["scoped_trip_id"].split(":", 1)[0],
                agency_id=str(route.agency_id), route_id=str(route.route_id),
                start_stop_id=schedule["stop_ids"][start], end_stop_id=schedule["stop_ids"][finish],
                geometry=geometry, distance=projected.length)


def _walk(cached, departure, arrival):
    leg = copy(cached)
    if leg is cached or departure + leg.travel_time != arrival:
        raise ValueError("Cached walk does not match the native chain.")
    leg.departure_time, leg.arrival_time, leg.wait_time = departure, arrival, timedelta(0)
    return leg


def _materializer(planner, classes, modes, midnight, catalog):
    """Scope the hop cache to one passenger request. Every leg gets its own clock."""
    details = {}

    def build(start, chain):
        access, bus, end = chain
        key = bus["pattern"], bus["trip"], bus["board_stop_position"], bus["alight_stop_position"]
        if key not in details:
            details[key] = _bus_details(planner, bus, catalog[key[:2]])
        first = _walk(planner._transit_access_paths[modes.WALK][access["stop"]],
                      midnight + timedelta(seconds=start), midnight + timedelta(seconds=access["time"]))
        ride = classes["TransitLeg"](
            transport_mode=modes.BUS, departure_time=midnight + timedelta(seconds=bus["board_time"]),
            travel_time=timedelta(seconds=bus["time"] - bus["board_time"]),
            wait_time=timedelta(seconds=bus["board_time"] - access["time"]), **details[key])
        last = _walk(planner._transit_egress_paths[modes.WALK][bus["stop"]],
                     midnight + timedelta(seconds=bus["time"] + PAD_SECONDS),
                     midnight + timedelta(seconds=end["time"] + PAD_SECONDS))
        return first + (ride + (last + classes["Trip"]([])))

    return build


def _rank(rows, metadata, midnight):
    """Score complete serialized options. Each decision points back to all three legs."""
    candidates, decisions = [], []
    for start, paths in metadata:
        scores = []
        for (board, service), chain in paths:
            option = len(candidates)
            first, bus, last = rows[3 * option:3 * option + 3]
            if any(row["option"] != option or row["segment"] != index
                   for index, row in enumerate((first, bus, last))):
                raise ValueError("Inconsistent serialized option.")
            arrival = datetime.fromisoformat(last["departure_time"]) + timedelta(seconds=last["travel_time_seconds"])
            seconds = (arrival - midnight).total_seconds()
            if seconds != chain[-1]["time"] + PAD_SECONDS:
                raise ValueError("Final arrival differs from the padded native arrival.")
            candidates.append(dict(option=option, departure_seconds=start, scoped_trip_id=service,
                                   arrival_with_pad=int(seconds)))
            scores.append((seconds, board, service, option))
        best = min(scores, default=None)
        if best != min(reversed(scores), default=None):
            raise ValueError("Choice changed with path order.")
        decisions.append(candidates[best[-1]] if best else dict(
            option=None, departure_seconds=start, scoped_trip_id=None, arrival_with_pad=None))
    if len(rows) != 3 * len(candidates):
        raise ValueError("Unexpected serialized legs.")
    return candidates, decisions


def materialize(planner, classes, modes, samples, schedules):
    """Serialize the original search results without calling TripPlanner.transit_paths."""
    midnight = planner.request.departure.replace(hour=0, minute=0, second=0, microsecond=0)
    catalog = {(row["pattern_index"], row["trip_index"]): row for row in schedules}
    build = _materializer(planner, classes, modes, midnight, catalog)
    trips, metadata = [], []
    for sample in samples:
        start, chains = sample["departure_seconds"], sample["chains"]
        paths = _ordered(chains, catalog)
        if paths != _ordered(reversed(chains), catalog):
            raise ValueError("Option identities depend on native ordering.")
        metadata.append((start, paths))
        trips.extend(build(start, chain) for _, chain in paths)
    rows, _ = _snapshot(trips)
    candidates, decisions = _rank(rows, metadata, midnight)
    return dict(rows=rows, candidates=candidates, decisions=decisions, order_invariant=True)
