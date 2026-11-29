"""Independent oracle for the fixed-date native service-instance experiment.

Expected timetables, calendars and original identities below are declarations,
not values read from the projection implementation or its returned evidence.
This accepts only the reviewed fictional dates and the native transit-only
model. It cannot certify normal itinerary serialization or production routing.
"""
from __future__ import annotations

import csv
from datetime import date, datetime, timedelta
import hashlib
from io import StringIO
import re


ANCHOR_DATE = "2026-10-13"
SOURCE_DATES = ("2026-10-12", "2026-10-13", "2026-10-14", "2026-10-15")
TIMEZONE = "Australia/Melbourne"
PROJECTION_ID = "homereach_service_instance_projection_v1"
MAX_SAMPLES = 60
MAX_PROBLEM_EXAMPLES = 20
STATE_INTS = ("time", "board_time", "pattern", "trip", "round", "stop",
              "board_stop_position", "alight_stop_position")
MEMBERS = {"agency.txt", "stops.txt", "routes.txt", "trips.txt", "stop_times.txt",
           "calendar.txt", "shapes.txt", "feed_info.txt"}

# (first raw departure/arrival, original first-service date, second raw
# departure/arrival, removed service). These are independent integer oracles.
TRANSFER_TIMES = {
    "mixed_day_transfer": (90300, 90600, "2026-10-13", 4500, 4800, None),
    "same_day_transfer": (3900, 4200, "2026-10-14", 4500, 4800, None),
    "mixed_remove_first": (90300, 90600, "2026-10-13", 4500, 4800, "TRANSFER_FIRST"),
    "mixed_remove_second": (90300, 90600, "2026-10-13", 4500, 4800, "TRANSFER_SECOND"),
    "mixed_impossible_connection": (90300, 90600, "2026-10-13", 4140, 4440, None),
    "same_day_remove_first": (3900, 4200, "2026-10-14", 4500, 4800, "TRANSFER_FIRST"),
    "same_day_remove_second": (3900, 4200, "2026-10-14", 4500, 4800, "TRANSFER_SECOND"),
    "same_day_impossible_connection": (3900, 4200, "2026-10-14", 4140, 4440, None),
}
# Original trip: route, service, original arrival/departure seconds at both stops.
BOUNDARY_TIMES = {
    "SD_TRIP_DAY": ("SD_DAY", "SD_TUESDAY", 29100, 29400),
    "SD_TRIP_WEDNESDAY": ("SD_WEDNESDAY", "SD_WEDNESDAY", 32700, 33000),
    "SD_TRIP_ADDED_DAY": ("SD_ADDED_DAY", "SD_ADDED", 36300, 36600),
    "SD_TRIP_REMOVED_DAY": ("SD_REMOVED_DAY", "SD_REMOVED", 39900, 40200),
    "SD_TRIP_CROSS": ("SD_CROSS_MIDNIGHT", "SD_TUESDAY", 86280, 86580),
    "SD_TRIP_24": ("SD_AFTER_24", "SD_TUESDAY", 87300, 87600),
    "SD_TRIP_25": ("SD_AFTER_25", "SD_TUESDAY", 90300, 90600),
    "SD_TRIP_32": ("SD_AFTER_32", "SD_TUESDAY", 117720, 118020),
    "SD_TRIP_ADDED": ("SD_ADDED", "SD_ADDED", 93900, 94200),
    "SD_TRIP_REMOVED": ("SD_REMOVED", "SD_REMOVED", 97500, 97800),
}
# case, civil query, required original trip, original service date.
BOUNDARY_CASES = (
    ("daytime_control", "2026-10-13T08:00:00", "SD_TRIP_DAY", "2026-10-13"),
    ("next_date_daytime_control", "2026-10-14T09:00:00", "SD_TRIP_WEDNESDAY", "2026-10-14"),
    ("daytime_calendar_addition", "2026-10-13T10:00:00", "SD_TRIP_ADDED_DAY", "2026-10-13"),
    ("daytime_calendar_removal", "2026-10-13T11:00:00", None, None),
    ("midnight_crossing", "2026-10-13T23:50:00", "SD_TRIP_CROSS", "2026-10-13"),
    ("previous_service_24h", "2026-10-14T00:10:00", "SD_TRIP_24", "2026-10-13"),
    ("previous_service_25h", "2026-10-14T01:00:00", "SD_TRIP_25", "2026-10-13"),
    ("previous_service_32h", "2026-10-14T08:37:00", "SD_TRIP_32", "2026-10-13"),
    ("calendar_addition", "2026-10-14T02:00:00", "SD_TRIP_ADDED", "2026-10-13"),
    ("calendar_removal", "2026-10-14T03:00:00", None, None),
    ("same_date_must_not_wrap", "2026-10-13T01:00:00", None, None),
    ("inactive_date", "2026-10-15T01:00:00", None, None),
)
CASES = tuple(
    {"id": key, "family": "transfer", "projection_key": key,
     "civil_departure": "2026-10-14T01:00:00",
     "expected_trip_ids": ["TRANSFER_AB", "TRANSFER_BC"] if key in
     {"mixed_day_transfer", "same_day_transfer"} else []}
    for key in TRANSFER_TIMES
) + tuple(
    {"id": key, "family": "service_day", "projection_key": "service_day",
     "civil_departure": civil, "expected_trip_ids": [trip] if trip else []}
    for key, civil, trip, _ in BOUNDARY_CASES
)

# Filled with the frozen, independently reviewed source archive/table digests.
# No runtime fixture generator or projection implementation supplies these.
TRANSFER_SHARED_TABLE_HASHES = {'agency.txt': '423785bce33f28d4b2e0e2db6c478f04d746ecb94ade2bdb2451062577a8d7f4',
 'stops.txt': '00d2252461b436e6ca9db2156f9bf71a11b1eb9ca828043a494d4a83b0fd40e6',
 'routes.txt': 'de1d88d65ac4f069a516f03b57225766f4940daebce0c07e61f920328e2913db',
 'trips.txt': 'c06faf12ee4afe3980e9f5c8fac26948c34cce49717322eb59389c5d06d5a41a',
 'shapes.txt': '1c101444db26e01ef9698d1d38c54e7b40bda6899783773b1b096805a2856512'}
SOURCE_FINGERPRINTS = {
    "service_day": {'sha256': '581f81b650f152e21a03a89f50714e9a330e55110d552a5bb641cc3552bafd33',
 'tables': {'agency.txt': '4c8189ad205cb9496fdec3bc6b1a0361a44c5526b6b752edf53a40ae2fbd0c69',
            'stops.txt': '24a122f2e1387f2ee4024fab30cab5f96672a1e5a6c8c5558411a190c8393a27',
            'routes.txt': '65f8739ece494f5aabb7513210e1d241ede4e605d690e3c0d3581f6451bdba89',
            'trips.txt': 'd8875d65e8f8b3365f2bb35c1043752437f2f6bdab514856d3675870162912bd',
            'stop_times.txt': '1e33462ad7831f33563896d1a1806e7649b1ac0451c295e2430377c5b25e3672',
            'calendar.txt': '75949370b11d4b16ce2c52043d2e06b2c54c451313ff206c56eb07437022162a',
            'shapes.txt': '6aaeafbe6e4e70ed106cf14d221383b72c6b89439355ee1a80f2cd5524e3b0d1',
            'feed_info.txt': '54a27212667c09ac38988a3a3ffb786d1c3e2dfa1adf0f3d465970513dc794e4',
            'calendar_dates.txt': '0d453aeea7711b4dd5e503e83b3285f93973d0c286c18bf2ac155c6d3d4fc574'}},
    **{key: {"sha256": digest, "tables": {**TRANSFER_SHARED_TABLE_HASHES, **tables}}
       for key, (digest, tables) in {'mixed_day_transfer': ('fffe475c3cc628cbad5335367aa3cadbb5744d55175c42479f3885a2b184133e',
                        {'stop_times.txt': '9b3b14215bd193794d8cec67eb8eb52d4b449f4171ca5cbcd26d2d0065acb012',
                         'calendar.txt': '69e199598001282c73deeeac96828bab938ddbff9a4a9bd8d2e4b79be44b8fe1',
                         'feed_info.txt': '23cbb66ddba0166e03e0fe7c5ee08884122842bec3a6fd6210e8e576b6209407'}),
 'same_day_transfer': ('8785924315f2a8bea31123f191c75b088b844c8139e70a0b89e69507d77c3c1c',
                       {'stop_times.txt': '31e6a18978024672e2d8125cef7f466ffb06ed6e0fd6c467c3d13ec6193afdbd',
                        'calendar.txt': '5c3bfa0aeff9953bcb316daa1a5cc0e44eeb032ebeffdc61ecc0c694410820de',
                        'feed_info.txt': '4e5461da6cfc58aeaae369ee5b3bca6712b9372821305fedaf737a56e7176dfe'}),
 'mixed_remove_first': ('d962ed32f8462eab580aa1a561b1e047d6e004028a85f909089d072dea7b1658',
                        {'stop_times.txt': '9b3b14215bd193794d8cec67eb8eb52d4b449f4171ca5cbcd26d2d0065acb012',
                         'calendar.txt': '69e199598001282c73deeeac96828bab938ddbff9a4a9bd8d2e4b79be44b8fe1',
                         'calendar_dates.txt': 'f729d6399ca7f39d4ead223ba8ce735bd0f56ff14479bed998e69bb248945938',
                         'feed_info.txt': '77d1feb6a90770cd6b5d1098aa252e2e8136cf964c1340af35886eb1417afa75'}),
 'mixed_remove_second': ('8294646979c5f529df92397f6dc2f7026ac78c2778b4f66b4009c5047e639349',
                         {'stop_times.txt': '9b3b14215bd193794d8cec67eb8eb52d4b449f4171ca5cbcd26d2d0065acb012',
                          'calendar.txt': '69e199598001282c73deeeac96828bab938ddbff9a4a9bd8d2e4b79be44b8fe1',
                          'calendar_dates.txt': '78aef7f948bd4486bc7cd12d8e79952b80716c2e8fd36f4309eccfcb9de3c7c6',
                          'feed_info.txt': '16dc5dc86b210e8fc0061d710a60b436569a91e4ad90673c74427de768217908'}),
 'mixed_impossible_connection': ('b27b6740f341b647a412db45c840657dab64486244d82cac7f3eef3aad12d88b',
                                 {'stop_times.txt': '92844bc8876049b775e790eecbe6ece0ca1337c90d329207f5333228a35c6338',
                                  'calendar.txt': '69e199598001282c73deeeac96828bab938ddbff9a4a9bd8d2e4b79be44b8fe1',
                                  'feed_info.txt': '40bb5628ac84389cb6e31b1e973f1b6a726deaa73d761513eeeb76fe62f9c077'}),
 'same_day_remove_first': ('7be34ded957dd4cab2c80958416b5a689b09fb990f2816e129bec363d548596c',
                           {'stop_times.txt': '31e6a18978024672e2d8125cef7f466ffb06ed6e0fd6c467c3d13ec6193afdbd',
                            'calendar.txt': '5c3bfa0aeff9953bcb316daa1a5cc0e44eeb032ebeffdc61ecc0c694410820de',
                            'calendar_dates.txt': '7518c6ea4334d02e7ee81aeaf30c43ebe5744cba56ec08b9d1029af3c6c0a898',
                            'feed_info.txt': 'c4e006f6e5f188340ea55d368bbb4357db8b5b7be00d75944da0b2ce585fd925'}),
 'same_day_remove_second': ('bc4c5c4191026a81a968d6f3cf2454bdd283012c4b20fbc1f721dfb3ab81a2ca',
                            {'stop_times.txt': '31e6a18978024672e2d8125cef7f466ffb06ed6e0fd6c467c3d13ec6193afdbd',
                             'calendar.txt': '5c3bfa0aeff9953bcb316daa1a5cc0e44eeb032ebeffdc61ecc0c694410820de',
                             'calendar_dates.txt': '78aef7f948bd4486bc7cd12d8e79952b80716c2e8fd36f4309eccfcb9de3c7c6',
                             'feed_info.txt': '73ccbf55347175e3183ecbb8b57614f27f4e905e2a1ec17a005c7c76f71766af'}),
 'same_day_impossible_connection': ('7331e900f1f0b20086cbc499fa2d68cc8abcbbc7ada69bc999bf1b894e1f0ff7',
                                    {'stop_times.txt': 'd459e010151d7d35dc2f19b26d063644d14b5cdcf5d9495e02f27792bc92f0e7',
                                     'calendar.txt': '5c3bfa0aeff9953bcb316daa1a5cc0e44eeb032ebeffdc61ecc0c694410820de',
                                     'feed_info.txt': 'c9e473fadc89ddae1001993914b0c39da76dbebc1a179136ab72dc0cacda52c5'})}.items()},
}



def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _equal(actual, expected):
    if type(actual) is not type(expected):
        return False
    if isinstance(expected, dict):
        return set(actual) == set(expected) and all(_equal(actual[k], v) for k, v in expected.items())
    if isinstance(expected, (list, tuple)):
        return len(actual) == len(expected) and all(_equal(a, b) for a, b in zip(actual, expected))
    return actual == expected


def _known_case(case):
    _require(any(_equal(case, fixed) for fixed in CASES), "Unknown or altered projection case.")
    return case


def endpoint_stop_ids(case):
    return ("TRANSFER_A", "TRANSFER_C") if _known_case(case)["family"] == "transfer" else ("SMOKE_WEST", "SMOKE_EAST")


def request_spec(case):
    """Independent native request oracle; not used to construct the engine query."""
    _known_case(case)
    start = int((datetime.fromisoformat(case["civil_departure"]) - datetime(2026, 10, 13)).total_seconds())
    transfer = case["family"] == "transfer"
    return {
        "native_date": ANCHOR_DATE, "from_time": start, "to_time": start + 360,
        "from_lon": 0.0061, "from_lat": 0.018, "to_lon": 0.0299, "to_lat": 0.018,
        "monte_carlo_draws": 60, "max_trip_duration_minutes": 30 if transfer else 20,
        "max_rides": 2 if transfer else 1, "suboptimal_minutes": 5, "walk_speed_mps": 1.0,
        "reverse_search": False, "transit_modes": ["BUS"], "access_modes": ["WALK"], "egress_modes": ["WALK"],
    }


def expected_source_schedules(case):
    """Independent original timetable, including removed and inactive services."""
    if _known_case(case)["family"] == "service_day":
        return {trip: (route, service, [start, end], ["SMOKE_WEST", "SMOKE_EAST"])
                for trip, (route, service, start, end) in BOUNDARY_TIMES.items()}
    first, end, _, second, last, _ = TRANSFER_TIMES[case["id"]]
    return {
        "TRANSFER_AB": ("TRANSFER_ROUTE_AB", "TRANSFER_FIRST", [first, end], ["TRANSFER_A", "TRANSFER_B"]),
        "TRANSFER_BC": ("TRANSFER_ROUTE_BC", "TRANSFER_SECOND", [second, last], ["TRANSFER_B", "TRANSFER_C"]),
    }


def _calendar(case):
    # service: ordinary active date, date-specific exception (if present).
    if case["family"] == "service_day":
        return {"SD_TUESDAY": ("2026-10-13", None), "SD_WEDNESDAY": ("2026-10-14", None),
                "SD_ADDED": (None, ("2026-10-13", 1)), "SD_REMOVED": ("2026-10-13", ("2026-10-13", 2))}
    _, _, first_date, _, _, removed = TRANSFER_TIMES[case["id"]]
    return {service: (day, (day, 2) if removed == service else None)
            for service, day in (("TRANSFER_FIRST", first_date), ("TRANSFER_SECOND", "2026-10-14"))}


def _projected_id(original, day):
    return "HRP_" + day.replace("-", "") + "_" + original


def expected_decisions(case):
    result = []
    for day in SOURCE_DATES:
        for service, (normal_date, exception) in _calendar(case).items():
            code = exception[1] if exception and exception[0] == day else None
            active = code == 1 or (code is None and day == normal_date)
            result.append({"original_service_id": service, "original_service_date": day,
                           "calendar_in_range": True, "calendar_weekday_active": day == normal_date,
                           "calendar_exception_type": code, "active": active,
                           "projected_service_id": _projected_id(service, day) if active else None})
    return result


def expected_instances(case):
    decisions = {(r["original_service_id"], r["original_service_date"]): r for r in expected_decisions(case)}
    result = []
    for day in SOURCE_DATES:
        offset = (date.fromisoformat(day) - date(2026, 10, 13)).days * 86400
        for trip, (route, service, times, stops) in expected_source_schedules(case).items():
            active = decisions[service, day]["active"]
            projected = [v + offset for v in times] if active else None
            clocks = [(datetime.fromisoformat(day) + timedelta(seconds=v)).isoformat() for v in times]
            result.append({"original_trip_id": trip, "original_route_id": route,
                           "original_service_id": service, "original_service_date": day, "active": active,
                           "projected_trip_id": _projected_id(trip, day) if active else None,
                           "projected_service_id": _projected_id(service, day) if active else None,
                           "original_stop_ids": list(stops), "original_arrivals": list(times), "original_departures": list(times),
                           "projected_arrivals": projected, "projected_departures": projected,
                           "civil_arrivals": list(clocks), "civil_departures": list(clocks)})
    return result


def _coverage(case):
    cases = [c for c in CASES if c["projection_key"] == case["projection_key"]]
    queries = []
    for item in cases:
        query = datetime.fromisoformat(item["civil_departure"])
        latest = query + timedelta(seconds=2160)
        earliest_day = query.date() - timedelta(days=1)
        required = [(earliest_day + timedelta(days=i)).isoformat()
                    for i in range((latest.date() - earliest_day).days + 1)]
        queries.append({"id": item["id"], "civil_departure": item["civil_departure"],
                        "latest_arrival": latest.isoformat(), "earliest_service_date": earliest_day.isoformat(),
                        "latest_service_date": latest.date().isoformat(), "required_service_dates": required, "covered": True})
    return {"max_source_seconds_cap": 118020, "lookback_days": 1, "query_window_seconds": 360,
            "max_trip_duration_minutes": 30, "scope": "fixed_non_dst_fixture_dates",
            "all_required_dates_covered": True, "queries": queries}


def _calendar_hash(case):
    stream = StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(("service_id", "monday", "tuesday", "wednesday", "thursday", "friday",
                     "saturday", "sunday", "start_date", "end_date"))
    for row in expected_decisions(case):
        if row["active"]:
            writer.writerow((row["projected_service_id"], "0", "1", "0", "0", "0", "0", "0", "20261013", "20261013"))
    return hashlib.sha256(stream.getvalue().encode("utf-8")).hexdigest()


def _hashes(value, names):
    return (isinstance(value, dict) and set(value) == set(names)
            and all(isinstance(v, str) and re.fullmatch(r"[0-9a-f]{64}", v) for v in value.values()))


def _projection(observed, case):
    key = case["projection_key"]
    _require(isinstance(observed, dict), "Missing service-instance projection audit.")
    metadata = {"schema_version": 1, "projection_id": PROJECTION_ID, "fixture_kind": case["family"],
                "case_id": case["id"] if case["family"] == "transfer" else None,
                "anchor_date": ANCHOR_DATE, "timezone": TIMEZONE, "source_dates": list(SOURCE_DATES),
                "max_source_seconds": max(max(row[2]) for row in expected_source_schedules(case).values()),
                "original_source_unchanged": True, "production_ready": False}
    for name, value in metadata.items():
        _require(_equal(observed.get(name), value), "Projection metadata differs: " + name)
    golden = SOURCE_FINGERPRINTS[key]
    _require(observed.get("source_sha256") == golden["sha256"]
             and _equal(observed.get("source_table_sha256"), golden["tables"]), "Projection source fingerprints differ from the frozen fixture.")
    _require(_hashes({"projected": observed.get("projected_sha256")}, {"projected"})
             and _hashes(observed.get("projected_table_sha256"), MEMBERS), "Missing or malformed projected archive/table fingerprints.")
    hashes = observed["projected_table_sha256"]
    for name in ("agency.txt", "stops.txt", "routes.txt", "shapes.txt"):
        _require(hashes[name] == golden["tables"][name], "Projection changed a protected non-timetable table.")
    _require(hashes["calendar.txt"] == _calendar_hash(case), "Projected calendar is not exclusively active on the anchor date.")
    _require(_equal(observed.get("calendar_decisions"), expected_decisions(case)), "Original-date calendar decision ledger differs from the oracle.")
    instances = expected_instances(case)
    _require(_equal(observed.get("instances"), instances), "Service-instance identity, original clock or projected clock ledger differs from the oracle.")
    _require(_equal(observed.get("coverage"), _coverage(case)), "Source-date coverage differs from the bounded independent oracle.")
    return {row["projected_trip_id"]: row for row in instances if row["active"]}


def _catalog(observed, case, instances):
    endpoint_ids = endpoint_stop_ids(case)
    expected_stops = {"TRANSFER_A", "TRANSFER_B", "TRANSFER_C"} if case["family"] == "transfer" else set(endpoint_ids)
    services, stops, schedules = (observed.get(k) for k in ("services", "stops", "schedules"))
    expected_services = {row["projected_service_id"] for row in instances.values()}
    _require(isinstance(services, list) and len(services) == len(expected_services)
             and isinstance(stops, list) and len(stops) == len(expected_stops)
             and isinstance(schedules, list) and len(schedules) == len(instances), "Incomplete native projected catalog.")
    service_map, stop_map, schedule_map = {}, {}, {}
    for rows, index_name, id_name, mapping, expected in (
        (services, "service_code", "service_id", service_map, expected_services),
        (stops, "stop_index", "stop_id", stop_map, expected_stops),
    ):
        for row in rows:
            _require(isinstance(row, dict) and type(row.get(index_name)) is int and row[index_name] >= 0
                     and isinstance(row.get(id_name), str) and row[index_name] not in mapping, "Malformed or duplicate native catalog identity.")
            mapping[row[index_name]] = row[id_name]
        _require(sorted(mapping) == list(range(len(expected))) and set(mapping.values()) == expected,
                 "Native projected identity or index inventory differs from the oracle.")
    for row in stops:
        scoped = row.get("scoped_stop_id")
        _require(isinstance(scoped, str) and scoped.rpartition(":")[0] and scoped.split(":")[-1] == row["stop_id"], "Invalid scoped native stop identity.")
    seen = set()
    for row in schedules:
        _require(isinstance(row, dict) and all(type(row.get(k)) is int and row[k] >= 0
                 for k in ("pattern_index", "trip_index", "service_code")), "Malformed native schedule indexes.")
        trip, key = row.get("trip_id"), (row["pattern_index"], row["trip_index"])
        _require(isinstance(trip, str) and trip in instances and trip not in seen and key not in schedule_map,
                 "Duplicate, collapsed or unexpected projected trip identity.")
        expected = instances[trip]
        scoped = row.get("scoped_trip_id")
        _require(row.get("route_id") == expected["original_route_id"]
                 and service_map.get(row["service_code"]) == expected["projected_service_id"]
                 and row.get("frequency_based") is False and isinstance(scoped, str)
                 and scoped.rpartition(":")[0] and scoped.split(":")[-1] == trip
                 and _equal(row.get("arrivals"), expected["projected_arrivals"])
                 and _equal(row.get("departures"), expected["projected_departures"])
                 and _equal(row.get("stop_ids"), expected["original_stop_ids"]), "Native schedule disagrees with the independently projected original instance.")
        indices = row.get("stop_indices")
        _require(isinstance(indices, list) and len(indices) == 2 and all(type(i) is int for i in indices)
                 and [stop_map.get(i) for i in indices] == expected["original_stop_ids"], "Native schedule stop indexes disagree with the stop catalog.")
        seen.add(trip)
        schedule_map[key] = row
    patterns = sorted({key[0] for key in schedule_map})
    _require(patterns == list(range(len(patterns))) and all(
        sorted(key[1] for key in schedule_map if key[0] == pattern)
        == list(range(sum(key[0] == pattern for key in schedule_map))) for pattern in patterns),
        "Native projected pattern/trip index inventory is incomplete.")
    for name in ("services", "stops", "schedules"):
        _require(_equal(observed.get(name + "_after"), observed.get(name)), "Native projected " + name + " mutated during routing.")
    return service_map, stop_map, schedule_map


def _costs(observed, case, stops):
    expected = {}
    for role, stop in zip(("access", "egress"), endpoint_stop_ids(case)):
        index = next(i for i, name in stops.items() if name == stop)
        expected[role] = [{"mode": "WALK", "stop_index": index, "stop_id": stop, "seconds": 12}]
    _require(_equal(observed.get("costs_before"), expected) and _equal(observed.get("costs_after"), expected),
             "Artificial access/egress cost maps changed or allow an unintended endpoint.")


def _transfers(model, stops):
    _require(isinstance(model, dict) and set(model) == {"name", "applied", "original", "scoped", "scoped_after", "restored", "after"}
             and model.get("name") == "fictional_same_stop_transfers_only" and model.get("applied") is True,
             "Missing explicit same-stop transit model.")
    scoped = [{"stop_index": i, "stop_id": stops[i], "transfers": []} for i in sorted(stops)]
    _require(_equal(model.get("scoped"), scoped) and _equal(model.get("scoped_after"), scoped), "Interstop transfers were not consistently disabled.")
    original = model.get("original")
    _require(isinstance(original, list) and len(original) == len(stops), "Incomplete original street-transfer inventory.")
    for row, fixed in zip(original, scoped):
        _require(isinstance(row, dict) and type(row.get("stop_index")) is int
                 and row["stop_index"] == fixed["stop_index"] and row.get("stop_id") == fixed["stop_id"]
                 and isinstance(row.get("transfers"), list) and len(row["transfers"]) <= len(stops), "Malformed original street-transfer row.")
        seen = set()
        for item in row["transfers"]:
            _require(isinstance(item, dict) and type(item.get("to_stop_index")) is int
                     and item["to_stop_index"] in stops and item["to_stop_index"] not in seen
                     and item.get("to_stop_id") == stops[item["to_stop_index"]]
                     and type(item.get("distance_mm")) is int and 0 <= item["distance_mm"] <= 2147483647, "Malformed original transfer target.")
            seen.add(item["to_stop_index"])
    _require(model.get("restored") is True and _equal(model.get("after"), original), "Original street transfers were not restored.")


def _required_instances(case):
    if case["family"] == "transfer":
        first_date = TRANSFER_TIMES[case["id"]][2]
        return [("TRANSFER_AB", first_date), ("TRANSFER_BC", "2026-10-14")]
    fixed = next(row for row in BOUNDARY_CASES if row[0] == case["id"])
    return [(fixed[2], fixed[3])] if fixed[2] else []


def _chain(chain, sample, case, stops, schedules, instances, active):
    rides = 2 if case["family"] == "transfer" else 1
    _require(isinstance(chain, list) and len(chain) == rides + 2
             and all(isinstance(s, dict) and all(type(s.get(k)) is int for k in STATE_INTS) for s in chain),
             "Missing or malformed complete native state chain.")
    access, egress = chain[0], chain[-1]
    source, destination = endpoint_stop_ids(case)
    _require(stops.get(access["stop"]) == source and access["time"] == sample + 12
             and access["pattern"] == -1 and access["trip"] == -1 and access["round"] == 0
             and access["board_time"] == -1 and access["board_stop_position"] == -1 and access["alight_stop_position"] == -1
             and egress["stop"] == -1 and egress["pattern"] == -1 and egress["trip"] == -1 and egress["round"] == 0
             and egress["board_time"] == 0 and egress["board_stop_position"] == 0 and egress["alight_stop_position"] == 0
             and all(s.get("access_mode") == "WALK" for s in chain) and egress.get("egress_mode") == "WALK"
             and all(s.get("egress_mode") is None for s in chain[:-1]), "Native access/egress state does not match its sampled query.")
    _require(bool(case["expected_trip_ids"]), "A negative calendar/date/connection control returned a native path.")
    required = _required_instances(case)
    previous = access
    for number, (ride, identity) in enumerate(zip(chain[1:-1], required), 1):
        schedule = schedules.get((ride["pattern"], ride["trip"]))
        _require(schedule is not None and schedule["service_code"] in active, "Native path refers to an unknown or inactive projected schedule.")
        instance = instances[schedule["trip_id"]]
        _require((instance["original_trip_id"], instance["original_service_date"]) == identity,
                 "Native path uses a collapsed, stale or wrong original service instance.")
        _require(ride["round"] == number and ride["board_stop_position"] == 0 and ride["alight_stop_position"] == 1
                 and stops.get(previous["stop"]) == instance["original_stop_ids"][0]
                 and stops.get(ride["stop"]) == instance["original_stop_ids"][1], "Native BUS order, stop continuity or positions are incorrect.")
        _require(ride["board_time"] == schedule["departures"][0] and ride["time"] == schedule["arrivals"][1]
                 and ride["board_time"] > previous["time"] + 60, "Native timetable or strict boarding slack is violated.")
        for value, expected in ((ride["board_time"], instance["civil_departures"][0]), (ride["time"], instance["civil_arrivals"][1])):
            _require((datetime(2026, 10, 13) + timedelta(seconds=value)).isoformat() == expected, "Native anchor clock disagrees with the original service date.")
        previous = ride
    limit = request_spec(case)["max_trip_duration_minutes"] * 60
    _require(stops.get(previous["stop"]) == destination and egress["time"] == previous["time"] + 12
             and 0 < egress["time"] - sample <= limit, "Native egress or overall duration violates the transit-only model.")


def _case_observation(observed, case, instances):
    _require(isinstance(observed, dict) and all(observed.get(k) == case[k] for k in
             ("id", "family", "projection_key", "civil_departure")), "Missing, reordered or altered projected native case.")
    _require(not observed.get("error"), "Native projected query failed: " + str(observed.get("error")))
    _require(observed.get("network_timezone") == TIMEZONE, "Unexpected native network timezone.")
    request = request_spec(case)
    _require(_equal(observed.get("request"), request) and _equal(observed.get("request_after"), request), "Native anchored request differs or mutated.")
    services, stops, schedules = _catalog(observed, case, instances)
    _costs(observed, case, stops)
    _transfers(observed.get("transfer_model"), stops)
    active = observed.get("active_services")
    _require(_equal(active, sorted(services)), "Projected anchor does not activate exactly the independent service-instance set.")
    samples = observed.get("samples")
    _require(isinstance(samples, list) and len(samples) == MAX_SAMPLES, "Native sample inventory is missing or incomplete.")
    keys, path_count = [], 0
    for row in samples:
        _require(isinstance(row, dict) and type(row.get("departure_seconds")) is int
                 and request["from_time"] <= row["departure_seconds"] < request["to_time"], "Malformed or out-of-window native sample key.")
        key = row["departure_seconds"]
        expected_civil = (datetime(2026, 10, 13) + timedelta(seconds=key)).isoformat()
        _require(row.get("derived_civil_departure") == expected_civil, "Derived sample date differs from its anchor and clock.")
        chains = row.get("chains")
        _require(isinstance(chains, list) and len(chains) <= 10, "Malformed or unbounded native sample path list.")
        for chain in chains:
            _chain(chain, key, case, stops, schedules, instances, active)
        keys.append(key)
        path_count += len(chains)
    _require(keys == sorted(set(keys)), "Native sample keys are duplicated or reordered.")
    _require(not case["expected_trip_ids"] or path_count > 0, "The required projected native itinerary is missing.")
    return len(keys), path_count


def validate_cases(report):
    """Validate every declared case, all native chains and all source-date ledgers."""
    problems, diagnostics = [], []
    projections = report.get("projections")
    expected_keys = {case["projection_key"] for case in CASES}
    if not isinstance(projections, dict) or set(projections) != expected_keys:
        problems.append("Missing or extra service-instance projection audits.")
        projections = projections if isinstance(projections, dict) else {}
    observations = report.get("cases")
    if not isinstance(observations, list) or len(observations) != len(CASES):
        problems.append("Missing or extra projected native cases.")
        observations = observations if isinstance(observations, list) else []
    for index, case in enumerate(CASES):
        result = {"id": case["id"], "family": case["family"], "projection_key": case["projection_key"],
                  "expected_trip_ids": list(case["expected_trip_ids"]), "native_samples_checked": 0,
                  "native_paths_checked": 0, "problems": []}
        try:
            instances = _projection(projections.get(case["projection_key"]), case)
            samples, paths = _case_observation(observations[index] if index < len(observations) else None, case, instances)
            result.update(native_samples_checked=samples, native_paths_checked=paths)
        except (KeyError, ValueError, TypeError, OverflowError, StopIteration) as error:
            result["problems"].append(str(error)[:500])
        result["status"] = "failed" if result["problems"] else "passed"
        result["problem_count"] = len(result["problems"])
        problems.extend(case["id"] + ": " + message for message in result["problems"])
        diagnostics.append(result)
    report["case_diagnostics"] = diagnostics
    report["cases_passed"] = sum(row["status"] == "passed" for row in diagnostics)
    report["transfer_cases_passed"] = sum(row["status"] == "passed" for row in diagnostics[:8])
    report["service_day_cases_passed"] = sum(row["status"] == "passed" for row in diagnostics[8:])
    return problems[:MAX_PROBLEM_EXAMPLES]
