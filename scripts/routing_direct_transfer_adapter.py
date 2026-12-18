"""Enumerate and compare bounded direct and one-transfer bus journeys."""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta
from itertools import product

from routing_all_paths_adapter import PAD_SECONDS, _bus_details, _walk
from routing_interstop_chronology_adapter import _snapshot
from routing_transfer_candidates_adapter import _seconds
from routing_transfer_final_walk_adapter import _walks


SELECTION_POLICY = ["destination_arrival", "ride_count", "boarding_times", "scoped_trip_ids"]
CORRIDORS = {
    ("INTERSTOP_A", "INTERSTOP_B_IN"): "feeder",
    ("INTERSTOP_B_OUT", "INTERSTOP_C"): "onward",
    ("INTERSTOP_A", "INTERSTOP_D"): "direct",
}


def _schedules(query):
    groups = {name: [] for name in CORRIDORS.values()}
    catalog = query["native_catalog_before"]
    stops = {s["stop_id"]: s["stop_index"] for s in catalog["stops"]}
    identities, positions = set(), set()
    for ride in catalog["schedules"]:
        identity = ride["scoped_trip_id"]
        position = ride["pattern_index"], ride["trip_index"]
        if identity in identities or position in positions:
            raise ValueError("A scheduled trip identity or native position is repeated.")
        identities.add(identity)
        positions.add(position)
        if ride["service_code"] not in query["active_service_bits"]:
            continue
        corridor = tuple(ride["stop_ids"])
        arrivals, departures = ride["arrivals"], ride["departures"]
        if (corridor not in CORRIDORS or ride["frequency_based"] is not False
                or len(arrivals) != 2 or len(departures) != 2
                or ride["stop_indices"] != [stops[name] for name in corridor]
                or any(type(value) is not int or value < 0 for value in arrivals + departures)
                or not arrivals[0] <= departures[0] < arrivals[1] <= departures[1]):
            raise ValueError("Expected valid scheduled clocks on the three declared corridors.")
        groups[CORRIDORS[corridor]].append(ride)
    if len(groups["feeder"]) > 2 or len(groups["onward"]) > 1 or len(groups["direct"]) > 1:
        raise ValueError("The bounded fixture permits two feeders, one onward bus and one direct bus.")
    return groups


def _native_transfer(query, source, target):
    matches = [item["distance_mm"] for stop in query["street_transfers_before"]
               if stop["stop_index"] == source for item in stop["transfers"]
               if item["to_stop_index"] == target]
    if len(matches) != 1 or type(matches[0]) is not int or matches[0] <= 0:
        raise ValueError("The native walking transfer must have one measured street distance.")
    return matches[0] // 1000


def _native_references(sample, query, access_seconds, egress_seconds):
    """Keep variable-length trip identities and each path's actual observed index."""
    schedules = {(r["pattern_index"], r["trip_index"]): r
                 for r in query["native_catalog_before"]["schedules"]}
    foot = dict(board_time=-1, pattern=-1, trip=-1, board_stop_position=-1,
                alight_stop_position=-1, access_mode="WALK", egress_mode=None)
    references = {}
    for index, chain in enumerate(sample["chains"]):
        if type(chain) is not list or len(chain) not in (3, 5):
            raise ValueError("A native path must contain one or two complete rides.")
        rides = [schedules[state["pattern"], state["trip"]] for state in chain[1:-1:2]]
        corridor_names = [CORRIDORS.get(tuple(ride["stop_ids"])) for ride in rides]
        if corridor_names not in (["direct"], ["feeder", "onward"]):
            raise ValueError("The native path does not follow a direct or transfer corridor.")
        ready = sample["departure_seconds"] + access_seconds
        expected = [dict(foot, time=ready, round=0, stop=rides[0]["stop_indices"][0])]
        for number, ride in enumerate(rides, 1):
            if (ride["service_code"] not in query["active_service_bits"]
                    or ride["departures"][0] <= ready + 60):
                raise ValueError("A native path uses an inactive or unboardable ride.")
            expected.append(dict(time=ride["arrivals"][-1], board_time=ride["departures"][0],
                pattern=ride["pattern_index"], trip=ride["trip_index"], round=number,
                stop=ride["stop_indices"][-1], board_stop_position=0, alight_stop_position=1,
                access_mode="WALK", egress_mode=None))
            if number < len(rides):
                target = rides[number]["stop_indices"][0]
                ready = ride["arrivals"][-1] + _native_transfer(query, ride["stop_indices"][-1], target)
                expected.append(dict(foot, time=ready, round=number, stop=target))
        last = rides[-1]
        expected.append(dict(foot, time=last["arrivals"][-1] + egress_seconds[last["stop_ids"][-1]],
            round=0, stop=-1, board_time=0, board_stop_position=0, alight_stop_position=0, egress_mode="WALK"))
        identity = tuple(ride["scoped_trip_id"] for ride in rides)
        if chain != expected or identity in references:
            raise ValueError("Native states are inconsistent with the schedules, walks or path identity.")
        references[identity] = index
    return references


def _choice_order(choice):
    rides = choice["rides"]
    return (len(rides), tuple(ride["departures"][0] for ride in rides),
            tuple(ride["scoped_trip_id"] for ride in rides))


def plan(query):
    """Feasibility comes from dated timetables and physical walks for both ride counts."""
    groups = _schedules(query)
    access, transfer, egress, _ = _walks(query)
    maximum = _seconds(query["max_time_seconds"], "journey limit")
    walk_limit = _seconds(query["max_time_walking_seconds"], "walking limit")
    if query["max_public_transport_rides"] != 2:
        raise ValueError("This comparison requires a request allowing up to two rides.")
    control = query["native_control"]
    if type(control["samples"]) is not list or len(control["samples"]) > 60:
        raise ValueError("The departure inventory exceeds the bounded native sample window.")
    combinations = [[ride] for ride in groups["direct"]]
    combinations.extend([first, second] for first, second in product(groups["feeder"], groups["onward"]))
    result, previous = [], -1
    for sample in control["samples"]:
        start = sample["departure_seconds"]
        if (type(start) is not int or start <= previous
                or not control["request"]["from_time"] <= start < control["request"]["to_time"]):
            raise ValueError("Departures must be unique, ordered and inside the request window.")
        previous = start
        references = _native_references(sample, query, access, egress)
        choices = []
        for rides in combinations:
            first, last = rides[0], rides[-1]
            terminal = last["stop_ids"][-1]
            finish = last["arrivals"][-1] + PAD_SECONDS + egress[terminal]
            changing = len(rides) == 2
            if (first["departures"][0] <= start + access + 60
                    or changing and last["departures"][0] <= first["arrivals"][-1] + transfer + 60
                    or access + egress[terminal] + (transfer if changing else 0) > walk_limit
                    or finish - start > maximum):
                continue
            identity = tuple(ride["scoped_trip_id"] for ride in rides)
            native_index = references.get(identity)
            choices.append(dict(rides=rides, ride_count=len(rides),
                journey_kind="transfer" if changing else "direct", arrival_with_pad=finish,
                origin="native" if native_index is not None else "timetable", native_path_index=native_index,
                end_stop_id=terminal, egress_seconds=egress[terminal]))
        result.append(dict(departure_seconds=start, choices=sorted(choices, key=_choice_order)))
    return result


def _materializer(planner, classes, modes, query):
    from shapely.geometry import mapping

    access, transfer_seconds, _, measured = _walks(query)
    midnight = planner.request.departure.replace(hour=0, minute=0, second=0, microsecond=0)
    indices = {s["stop_id"]: s["stop_index"] for s in query["native_catalog_before"]["stops"]}
    transfer = None
    details = {}

    def clock(seconds):
        return midnight + timedelta(seconds=seconds)

    def transfer_path():
        nonlocal transfer
        if transfer is None:
            transfer = planner._transit_transfer_path(indices["INTERSTOP_B_IN"], indices["INTERSTOP_B_OUT"])
            coordinates = tuple(map(tuple, mapping(transfer.geometry)["coordinates"]))
            if (type(transfer) is not classes["TransferLeg"]
                    or transfer.travel_time.total_seconds() != transfer_seconds
                    or transfer.distance != measured["distance_m"]
                    or coordinates != tuple(map(tuple, measured["geometry"]["coordinates"]))):
                raise ValueError("The live physical transfer differs from its independent walking control.")
        return transfer

    def build(start, choice):
        rides = choice["rides"]
        legs = [_walk(planner._transit_access_paths[modes.WALK][rides[0]["stop_indices"][0]],
                      clock(start), clock(start + access))]
        ready = start + access
        for index, ride in enumerate(rides):
            if index:
                previous_arrival = rides[index - 1]["arrivals"][-1]
                ready = previous_arrival + transfer_seconds
                legs.append(_walk(transfer_path(), clock(previous_arrival), clock(ready)))
            key = ride["pattern_index"], ride["trip_index"]
            if key not in details:
                details[key] = _bus_details(planner,
                    dict(pattern=key[0], board_stop_position=0, alight_stop_position=1), ride)
            legs.append(classes["TransitLeg"](transport_mode=modes.BUS, **details[key],
                departure_time=clock(ride["departures"][0]),
                travel_time=timedelta(seconds=ride["arrivals"][-1] - ride["departures"][0]),
                wait_time=timedelta(seconds=ride["departures"][0] - ready)))
        last = rides[-1]
        legs.append(_walk(planner._transit_egress_paths[modes.WALK][last["stop_indices"][-1]],
                          clock(last["arrivals"][-1] + PAD_SECONDS), clock(choice["arrival_with_pad"])))
        trip = classes["Trip"]([])
        for leg in reversed(legs):
            trip = leg + trip
        return trip

    return build, midnight


def _rank(plans, rows, midnight):
    candidates, decisions, offset = [], [], 0
    for sample in plans:
        current = []
        for choice in sample["choices"]:
            count = 2 * choice["ride_count"] + 1
            option = len(candidates)
            group = rows[offset:offset + count]
            if (len(group) != count or any(row["option"] != option or row["segment"] != i
                                         for i, row in enumerate(group))
                    or [row["mode"] for row in group] != ["WALK", "BUS"] * choice["ride_count"] + ["WALK"]):
                raise ValueError("A mixed-size option has missing, reordered or extra serialized legs.")
            end = datetime.fromisoformat(group[-1]["departure_time"]) + timedelta(seconds=group[-1]["travel_time_seconds"])
            arrival = (end - midnight).total_seconds()
            if arrival != choice["arrival_with_pad"]:
                raise ValueError("The final serialized walk disagrees with the scheduled destination arrival.")
            candidate = dict(option=option, row_start=offset, leg_count=count,
                ride_count=choice["ride_count"], journey_kind=choice["journey_kind"],
                departure_seconds=sample["departure_seconds"],
                scoped_trip_ids=[ride["scoped_trip_id"] for ride in choice["rides"]],
                boarding_seconds=[ride["departures"][0] for ride in choice["rides"]],
                arrival_with_pad=int(arrival), origin=choice["origin"],
                native_path_index=choice["native_path_index"], end_stop_id=choice["end_stop_id"],
                egress_seconds=choice["egress_seconds"])
            candidates.append(candidate)
            current.append(candidate)
            offset += count
        best = min(current, key=lambda c: (c["arrival_with_pad"], c["ride_count"],
                   tuple(c["boarding_seconds"]), tuple(c["scoped_trip_ids"])), default=None)
        decisions.append(deepcopy(best) if best else dict(option=None, row_start=None, leg_count=0,
            ride_count=0, journey_kind=None, departure_seconds=sample["departure_seconds"],
            scoped_trip_ids=[], boarding_seconds=[], arrival_with_pad=None, origin=None,
            native_path_index=None, end_stop_id=None, egress_seconds=None))
    if offset != len(rows):
        raise ValueError("Serialized rows remain outside the complete candidate inventory.")
    return candidates, decisions


def materialize(planner, classes, modes, query):
    plans = plan(query)
    reversed_query = deepcopy(query)
    reversed_query["native_catalog_before"]["schedules"].reverse()
    for sample in reversed_query["native_control"]["samples"]:
        sample["chains"].reverse()

    def semantic(items):
        return [dict(sample, choices=[{k: v for k, v in c.items() if k != "native_path_index"}
                                      for c in sample["choices"]]) for sample in items]

    if semantic(plans) != semantic(plan(reversed_query)):
        raise ValueError("Direct/transfer candidate content depends on input order.")
    build, midnight = _materializer(planner, classes, modes, query)
    trips = [build(sample["departure_seconds"], choice) for sample in plans for choice in sample["choices"]]
    rows, _ = _snapshot(trips)
    candidates, decisions = _rank(plans, rows, midnight)
    return dict(rows=rows, candidates=candidates, decisions=decisions, order_invariant=True)
