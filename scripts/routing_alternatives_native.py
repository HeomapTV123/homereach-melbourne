"""Validate R5's choice across multiple departures of the same fictional route.

Prove the whole timetable first, including departures with no returned path.
Only then restrict the frozen single-connection chain and leg checks to the
earliest bus that R5 could board. The physical decision is a separate check.
"""
from __future__ import annotations

import routing_alternatives_fixture as fixture
import routing_boarding_boundary_native as boundary
import routing_interstop_transfer_oracle as four_stop


_equal, _require = four_stop._equal, four_stop._require
# Independent Wednesday departure clocks in seconds since midnight.
_DEPARTURE = {59: 4926, 60: 4927, 61: 4928, 120: 4987, 150: 5017}
_SCENARIOS = (("tight", (60, 120, 150)), ("tight_retry", (120, 150)),
              ("valid", (61, 120)), ("none", (59, 60)), ("none_retry", (59,)),
              ("native_skip", (59, 120)))


def _cases():
    return tuple({"id": family + "_" + name, "gaps": gaps, "template": template}
                 for family, template in (("mixed", "mixed_day_transfer"), ("same_day", "same_day_transfer"))
                 for name, gaps in _SCENARIOS)


CASES = _cases()


def service_case(case):
    _require(any(four_stop.strict._equal(case, expected) for expected in _cases()),
             "Unknown or altered departure scenario.")
    return {"id": case["template"]}


def _projection(projection, case, calendar):
    """Rebuild the ledger and independently check both active and inactive trip clocks."""
    _equal(projection, fixture.expected_ledger(case["id"]), "Complete alternatives projection ledger")
    _equal(projection["calendar_decisions"], four_stop.expected_decisions(calendar), "Original service dates")
    # Each boundary pair covers all four source dates. Join the alternatives
    # by date, retaining a single first ride and the true identities throughout.
    by_day = {day: [] for day in four_stop.SOURCE_DATES}
    for gap in case["gaps"]:
        start = _DEPARTURE[gap]
        for row in boundary._instances(calendar, (start, start + 300)):
            rides = by_day[row["original_service_date"]]
            if row["original_trip_id"] == "INTERSTOP_AB":
                if not rides:
                    rides.append(row)
                continue
            row["original_trip_id"] += f"_{gap}"
            if row["active"]:
                row["projected_trip_id"] += f"_{gap}"
            rides.append(row)
    rows = [ride for rides in by_day.values() for ride in rides]
    _equal(projection["instances"], rows, "Independent service identities and clocks")
    return [row for row in rows if row["active"]]


def _catalog(observed, case, active):
    """Two patterns, one first ride and every ordered second-ride departure."""
    prefix = "projected-" + case["id"] + ".gtfs:"
    stops = dict(enumerate(four_stop.STOPS))
    services = {index: row["projected_service_id"] for index, row in enumerate(active[:2])}
    schedules = {}
    for index, ride in enumerate(active):
        pattern, trip = (0, 0) if index == 0 else (1, index - 1)
        identity = ride["projected_trip_id"]
        schedules[pattern, trip] = {
            "pattern_index": pattern, "trip_index": trip, "route_id": ride["original_route_id"],
            "trip_id": identity, "scoped_trip_id": prefix + identity, "service_code": pattern,
            "stop_indices": [0, 1] if pattern == 0 else [2, 3], "stop_ids": ride["original_stop_ids"],
            "arrivals": ride["projected_arrivals"], "departures": ride["projected_departures"],
            "frequency_based": False,
        }
    catalog = {
        "services": [{"service_code": i, "service_id": name} for i, name in services.items()],
        "stops": [{"stop_index": i, "stop_id": name, "scoped_stop_id": prefix + name}
                  for i, name in stops.items()],
        "schedules": list(schedules.values()),
    }
    for phase in ("before", "after"):
        _equal(observed["native_catalog_" + phase], catalog, "Complete native catalog " + phase)
    _equal(observed["active_service_bits"], list(services), "Native active services")
    return services, stops, schedules


def _query(observed, case):
    expected = {
        "id": case["id"], "departure": four_stop.CIVIL, "departure_time_window_seconds": 360,
        "max_time_seconds": 1800, "max_time_walking_seconds": 900, "max_public_transport_rides": 2,
        "transport_modes": ["BUS"], "network_timezone": "Australia/Melbourne", "geometry_crs": "EPSG:4326",
    }
    fields = set(expected) | {"walking_controls", "native_catalog_before", "native_catalog_after",
        "street_transfers_before", "street_transfers_after", "active_service_bits", "walking_index",
        "walking_limits", "clock_alignment", "native_control", "rows"}
    _require(type(observed) is dict, "Missing alternatives query.")
    boundary._fields(observed, fields | ({"boarding_assessment"} & observed.keys()), "alternatives query")
    for key, value in expected.items():
        _equal(observed[key], value, "Alternatives query " + key)


def inspect_case(observed, projection, case, references):
    calendar = service_case(case)
    _query(observed, case)
    active = _projection(projection, case, calendar)
    services, stops, schedules = _catalog(observed, case, active)
    transfers, walks, checks, physical_seconds = boundary._walking(observed, stops, calendar, references)

    first, *others = active
    arrival = first["projected_arrivals"][1]
    native_seconds = transfers["INTERSTOP_B_IN", "INTERSTOP_B_OUT"] // 1000
    intervals = [ride["projected_departures"][0] - arrival for ride in others]
    _equal(tuple(t - physical_seconds for t in intervals), case["gaps"], "Physical boarding gaps")
    # Each second ride takes 300 seconds. In this fixed timetable the first
    # feasible departure also arrives first. A no-path control has one bus.
    chosen = next((i for i, t in enumerate(intervals) if t - native_seconds > 60), None)
    interval = intervals[chosen if chosen is not None else 0]
    selected = others[chosen] if chosen is not None else None

    # The frozen chain and serialization validators expect the original BC
    # label. Alias it in a private view only. The native trip index and full
    # projected ID stay unchanged, even when a prior departure was skipped.
    instances = {first["projected_trip_id"]: first}
    view = {(0, 0): schedules[0, 0]}
    if selected:
        instances[selected["projected_trip_id"]] = dict(selected, original_trip_id="INTERSTOP_BC")
        view[1, chosen] = schedules[1, chosen]
    rides = ["INTERSTOP_AB", "INTERSTOP_BC"] if selected else []
    samples, departures = four_stop._native(
        observed, dict(calendar, expected_trip_ids=rides), stops, view, instances, services, walks, transfers)
    boundary._native_schema(observed["native_control"])
    return {
        "instances": instances, "schedules": view, "walks": walks, "transfers": transfers,
        "walking_observations": checks, "native_departures": departures, "native_sample_count": samples,
        "native_gap_seconds": interval - native_seconds, "physical_gap_seconds": interval - physical_seconds,
        "selected_gap": interval - physical_seconds if selected else None,
        "selected_trip_id": selected["original_trip_id"] if selected else None,
    }
