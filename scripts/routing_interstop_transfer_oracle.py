"""Independent four-stop feasibility and serialized-itinerary acceptance.

The original calendars, schedule integers and geometry below are declarations.
No candidate fixture or adapter supplies expectations. Native feasibility and
Python acceptance are separate results: a successful native path cannot excuse
an inconsistent serialized transfer, and raw observations are never repaired.
"""
from __future__ import annotations

import csv
from datetime import date, datetime, timedelta
import hashlib
from io import StringIO
import math
import xml.etree.ElementTree as ET

import routing_service_day_projection_oracle as strict
import routing_transfer_itinerary_oracle as reviewed
import routing_walk_geometry as geometry


CIVIL = "2026-10-14T01:00:00"
ANCHOR = "2026-10-13T00:00:00"
SOURCE_DATES = ("2026-10-12", "2026-10-13", "2026-10-14", "2026-10-15")
TIMES = {
    "mixed_day_transfer": (90300, 90600, "2026-10-13", 4980, 5280, None),
    "same_day_transfer": (3900, 4200, "2026-10-14", 4980, 5280, None),
    "mixed_remove_first": (90300, 90600, "2026-10-13", 4980, 5280, "INTERSTOP_FIRST"),
    "mixed_remove_second": (90300, 90600, "2026-10-13", 4980, 5280, "INTERSTOP_SECOND"),
    "mixed_too_short_walk": (90300, 90600, "2026-10-13", 4320, 4620, None),
    "same_day_remove_first": (3900, 4200, "2026-10-14", 4980, 5280, "INTERSTOP_FIRST"),
    "same_day_remove_second": (3900, 4200, "2026-10-14", 4980, 5280, "INTERSTOP_SECOND"),
    "same_day_too_short_walk": (3900, 4200, "2026-10-14", 4320, 4620, None),
}
CASES = tuple({"id": name, "civil_departure": CIVIL,
               "expected_trip_ids": ["INTERSTOP_AB", "INTERSTOP_BC"]
               if name in ("mixed_day_transfer", "same_day_transfer") else []} for name in TIMES)
STOPS = {"INTERSTOP_A": (0.006, 0.018), "INTERSTOP_B_IN": (0.012, 0.018),
         "INTERSTOP_B_OUT": (0.018, 0.018), "INTERSTOP_C": (0.030, 0.018)}
CONTROL_ENDPOINTS = {"direct": ((0.0061, 0.018), (0.0299, 0.018)),
                     "access": ((0.0061, 0.018), STOPS["INTERSTOP_A"]),
                     "transfer": (STOPS["INTERSTOP_B_IN"], STOPS["INTERSTOP_B_OUT"]),
                     "egress": (STOPS["INTERSTOP_C"], (0.0299, 0.018))}
ENGINE_SHA256 = reviewed.ENGINE_SHA256
CLOCK_SOURCE_SHA256 = dict(reviewed.CLOCK_SOURCE_SHA256)
TRANSFER_SOURCE_SHA256 = {
    "r5/transfer_leg.py": "36516659d0defcce9f4e59716efa2214e770d75438a020dfc751113432d16ee1",
    "r5/direct_leg.py": "8b25383a67eec7434d37931a2ef5055a03cc21aa6b9d191ffdadaeb6950bad1e",
    "r5/transport_network.py": "bf830fcbec6325e61421449337d2a7d581bb13641bfbf92e841b4f481b2069a1",
}
REFERENCE_XML = reviewed.REFERENCE_XML
REFERENCE_XML_SHA256 = reviewed.REFERENCE_XML_SHA256
IDENTITY_BASIS = reviewed.IDENTITY_BASIS
MAX_PROBLEM_EXAMPLES = 20
ERRORS = (KeyError, TypeError, ValueError, OverflowError, IndexError)
_require = reviewed._require
_equal = reviewed._equal
_finite = reviewed._finite
_datetime = reviewed._datetime
_hash = reviewed._hash

# Reviewed original ZIP/table fingerprints; populated as literal declarations,
# independently of candidate modules or their runtime audit values.
SOURCE_FINGERPRINTS = {'mixed_day_transfer': {'sha256': '8ffbc75722a9cdb304e738e8d5ce4345e104b18159ada140052492aff9faa4e5',
                        'tables': {'agency.txt': 'd0a633b6b0044abef25820ec5513ce36addebcb380d004f427d76ad17671fca3',
                                   'calendar.txt': '1f078e5f8463bcdf445a2163016d82711a750b63a13a4fb05f2dfd8ffdcb5b41',
                                   'feed_info.txt': '25ad83b22578c22941a98a03ce7e2fecdaa18b7fd446a0707b8330c8cdf23745',
                                   'routes.txt': '22933eea72ed2ab29498e678a0b64cbf6aaf46bf4c11f7be86c15a43048f5599',
                                   'shapes.txt': '8596c4e8d2cbb2abb8f76739c124c349504911fdc8d893b52a9c9a4612b6e3cb',
                                   'stop_times.txt': 'ba19c43b23de0bb64652bb652088d293e13a2a61ab66c20bfec05dcb144e07a8',
                                   'stops.txt': '38c119e8e12efe234ea881a2213ad935e273af4261eccc2e06c2f2b159f57eb5',
                                   'trips.txt': '6ebca635028b348d86327307d85c70d847840795e726e4a0a052ebe797ca9625'}},
 'mixed_remove_first': {'sha256': '7a7449a4655565e0d590b9aed8c6c0b7ae8d08f9851115dbfd9574a8c63db885',
                        'tables': {'agency.txt': 'd0a633b6b0044abef25820ec5513ce36addebcb380d004f427d76ad17671fca3',
                                   'calendar.txt': '1f078e5f8463bcdf445a2163016d82711a750b63a13a4fb05f2dfd8ffdcb5b41',
                                   'calendar_dates.txt': '89a09e63871682996415a776b903838ff27cb4816c9dcb93be5385b1105b573d',
                                   'feed_info.txt': '25e8a20a96ba846dc6dc885b6e902028fcc1661ce18c3e8f222709fd72fb87a7',
                                   'routes.txt': '22933eea72ed2ab29498e678a0b64cbf6aaf46bf4c11f7be86c15a43048f5599',
                                   'shapes.txt': '8596c4e8d2cbb2abb8f76739c124c349504911fdc8d893b52a9c9a4612b6e3cb',
                                   'stop_times.txt': 'ba19c43b23de0bb64652bb652088d293e13a2a61ab66c20bfec05dcb144e07a8',
                                   'stops.txt': '38c119e8e12efe234ea881a2213ad935e273af4261eccc2e06c2f2b159f57eb5',
                                   'trips.txt': '6ebca635028b348d86327307d85c70d847840795e726e4a0a052ebe797ca9625'}},
 'mixed_remove_second': {'sha256': '8403f2d5f83f2f8c0272da86982ebc616437873d11c2ab835e22185f66e3c226',
                         'tables': {'agency.txt': 'd0a633b6b0044abef25820ec5513ce36addebcb380d004f427d76ad17671fca3',
                                    'calendar.txt': '1f078e5f8463bcdf445a2163016d82711a750b63a13a4fb05f2dfd8ffdcb5b41',
                                    'calendar_dates.txt': 'adba04aae208c4e5c41e826fcb27d67f24519fd8b3bbfd99d398701eca01889b',
                                    'feed_info.txt': '0975a218519e67806a996dab235f3c033c49a33634043a778363481dcb558b76',
                                    'routes.txt': '22933eea72ed2ab29498e678a0b64cbf6aaf46bf4c11f7be86c15a43048f5599',
                                    'shapes.txt': '8596c4e8d2cbb2abb8f76739c124c349504911fdc8d893b52a9c9a4612b6e3cb',
                                    'stop_times.txt': 'ba19c43b23de0bb64652bb652088d293e13a2a61ab66c20bfec05dcb144e07a8',
                                    'stops.txt': '38c119e8e12efe234ea881a2213ad935e273af4261eccc2e06c2f2b159f57eb5',
                                    'trips.txt': '6ebca635028b348d86327307d85c70d847840795e726e4a0a052ebe797ca9625'}},
 'mixed_too_short_walk': {'sha256': '3c66e4d9d86f95e278bd21b5c09b546c112e1db62007dd99679f4b42407c1d57',
                          'tables': {'agency.txt': 'd0a633b6b0044abef25820ec5513ce36addebcb380d004f427d76ad17671fca3',
                                     'calendar.txt': '1f078e5f8463bcdf445a2163016d82711a750b63a13a4fb05f2dfd8ffdcb5b41',
                                     'feed_info.txt': '32043611e07621c7a26e795da0d727b73f27a801f7fb87497f7a3170036b3827',
                                     'routes.txt': '22933eea72ed2ab29498e678a0b64cbf6aaf46bf4c11f7be86c15a43048f5599',
                                     'shapes.txt': '8596c4e8d2cbb2abb8f76739c124c349504911fdc8d893b52a9c9a4612b6e3cb',
                                     'stop_times.txt': '2c06726638f41336063f0a2e137ba6dd93c298c6d543ea9ae996de120a8dce79',
                                     'stops.txt': '38c119e8e12efe234ea881a2213ad935e273af4261eccc2e06c2f2b159f57eb5',
                                     'trips.txt': '6ebca635028b348d86327307d85c70d847840795e726e4a0a052ebe797ca9625'}},
 'same_day_remove_first': {'sha256': '751dbbc21ebf13bd461ac852b7313f6d203a31d09560412edc76ce88390b4740',
                           'tables': {'agency.txt': 'd0a633b6b0044abef25820ec5513ce36addebcb380d004f427d76ad17671fca3',
                                      'calendar.txt': '2581ff869451e3cba7466451bc9b6503c684abe62efb2251e9898415e250d05a',
                                      'calendar_dates.txt': 'c8dace96cf4491e3343fa644d5f1ba09659a37215672858d6a069d4cd2510f5d',
                                      'feed_info.txt': 'e5bfe2660d54133e5433046113a7e46cada2c10d036d53728360071966c55a1f',
                                      'routes.txt': '22933eea72ed2ab29498e678a0b64cbf6aaf46bf4c11f7be86c15a43048f5599',
                                      'shapes.txt': '8596c4e8d2cbb2abb8f76739c124c349504911fdc8d893b52a9c9a4612b6e3cb',
                                      'stop_times.txt': 'f807c4d73edbe61999714ce5738fd503220658525b16832499ab8156e633f117',
                                      'stops.txt': '38c119e8e12efe234ea881a2213ad935e273af4261eccc2e06c2f2b159f57eb5',
                                      'trips.txt': '6ebca635028b348d86327307d85c70d847840795e726e4a0a052ebe797ca9625'}},
 'same_day_remove_second': {'sha256': '08b39aa98344b56c73bb6f8d58b8cde496811f893ee6d6daac17c173a9ab6269',
                            'tables': {'agency.txt': 'd0a633b6b0044abef25820ec5513ce36addebcb380d004f427d76ad17671fca3',
                                       'calendar.txt': '2581ff869451e3cba7466451bc9b6503c684abe62efb2251e9898415e250d05a',
                                       'calendar_dates.txt': 'adba04aae208c4e5c41e826fcb27d67f24519fd8b3bbfd99d398701eca01889b',
                                       'feed_info.txt': 'fca9ac45660f08f33445ff1aa003f91b05cacd8cd0d887570ae54ba9ec2170ab',
                                       'routes.txt': '22933eea72ed2ab29498e678a0b64cbf6aaf46bf4c11f7be86c15a43048f5599',
                                       'shapes.txt': '8596c4e8d2cbb2abb8f76739c124c349504911fdc8d893b52a9c9a4612b6e3cb',
                                       'stop_times.txt': 'f807c4d73edbe61999714ce5738fd503220658525b16832499ab8156e633f117',
                                       'stops.txt': '38c119e8e12efe234ea881a2213ad935e273af4261eccc2e06c2f2b159f57eb5',
                                       'trips.txt': '6ebca635028b348d86327307d85c70d847840795e726e4a0a052ebe797ca9625'}},
 'same_day_too_short_walk': {'sha256': 'e3f79163ec8a74b0ba0a83d3090f847beebd55dd8731c0b686629cc3eb5a1b2e',
                             'tables': {'agency.txt': 'd0a633b6b0044abef25820ec5513ce36addebcb380d004f427d76ad17671fca3',
                                        'calendar.txt': '2581ff869451e3cba7466451bc9b6503c684abe62efb2251e9898415e250d05a',
                                        'feed_info.txt': '806200e5cd20581b20f82bee6a8019127a61c59de869c1e5a8435c490bb6d192',
                                        'routes.txt': '22933eea72ed2ab29498e678a0b64cbf6aaf46bf4c11f7be86c15a43048f5599',
                                        'shapes.txt': '8596c4e8d2cbb2abb8f76739c124c349504911fdc8d893b52a9c9a4612b6e3cb',
                                        'stop_times.txt': '0d19745d1e3c7c99a13f295edf24c857327f95ac4676f50a361b732ca09c2227',
                                        'stops.txt': '38c119e8e12efe234ea881a2213ad935e273af4261eccc2e06c2f2b159f57eb5',
                                        'trips.txt': '6ebca635028b348d86327307d85c70d847840795e726e4a0a052ebe797ca9625'}},
 'same_day_transfer': {'sha256': '9342a39edc51f2003a231fc1b1043642ed336804ef4210b3a6ff2036fa48b408',
                       'tables': {'agency.txt': 'd0a633b6b0044abef25820ec5513ce36addebcb380d004f427d76ad17671fca3',
                                  'calendar.txt': '2581ff869451e3cba7466451bc9b6503c684abe62efb2251e9898415e250d05a',
                                  'feed_info.txt': '8f029a9ae1a7a4bfc7ce9218d28a18de128d59feb4b77a0bbf92e150ff0bb0d2',
                                  'routes.txt': '22933eea72ed2ab29498e678a0b64cbf6aaf46bf4c11f7be86c15a43048f5599',
                                  'shapes.txt': '8596c4e8d2cbb2abb8f76739c124c349504911fdc8d893b52a9c9a4612b6e3cb',
                                  'stop_times.txt': 'f807c4d73edbe61999714ce5738fd503220658525b16832499ab8156e633f117',
                                  'stops.txt': '38c119e8e12efe234ea881a2213ad935e273af4261eccc2e06c2f2b159f57eb5',
                                  'trips.txt': '6ebca635028b348d86327307d85c70d847840795e726e4a0a052ebe797ca9625'}}}


def request_spec():
    return {"native_date": "2026-10-13", "from_time": 90000, "to_time": 90360,
            "from_lon": 0.0061, "from_lat": 0.018, "to_lon": 0.0299, "to_lat": 0.018,
            "monte_carlo_draws": 60, "max_trip_duration_minutes": 30, "max_rides": 2,
            "suboptimal_minutes": 5, "walk_speed_mps": 1.0, "reverse_search": False,
            "transit_modes": ["BUS"], "access_modes": ["WALK"], "egress_modes": ["WALK"]}


def expected_schedules(case):
    first, last, _, second, end, _ = TIMES[case["id"]]
    return {"INTERSTOP_AB": ("INTERSTOP_ROUTE_AB", "INTERSTOP_FIRST", [first, last],
                             ["INTERSTOP_A", "INTERSTOP_B_IN"]),
            "INTERSTOP_BC": ("INTERSTOP_ROUTE_BC", "INTERSTOP_SECOND", [second, end],
                             ["INTERSTOP_B_OUT", "INTERSTOP_C"])}


def expected_decisions(case):
    _, _, first_date, _, _, removed = TIMES[case["id"]]
    rows = []
    for day in SOURCE_DATES:
        for service, normal in (("INTERSTOP_FIRST", first_date), ("INTERSTOP_SECOND", "2026-10-14")):
            exception = 2 if service == removed and day == normal else None
            active = day == normal and exception is None
            rows.append({"original_service_id": service, "original_service_date": day,
                         "calendar_in_range": True, "calendar_weekday_active": day == normal,
                         "calendar_exception_type": exception, "active": active,
                         "projected_service_id": strict._projected_id(service, day) if active else None})
    return rows


def expected_instances(case):
    decisions = {(r["original_service_id"], r["original_service_date"]): r for r in expected_decisions(case)}
    result = []
    for day in SOURCE_DATES:
        offset = (date.fromisoformat(day) - date(2026, 10, 13)).days * 86400
        for trip, (route, service, times, stops) in expected_schedules(case).items():
            active = decisions[service, day]["active"]
            clocks = [(datetime.fromisoformat(day) + timedelta(seconds=v)).isoformat() for v in times]
            projected = [v + offset for v in times] if active else None
            result.append({"original_trip_id": trip, "original_route_id": route,
                "original_service_id": service, "original_service_date": day, "active": active,
                "projected_trip_id": strict._projected_id(trip, day) if active else None,
                "projected_service_id": strict._projected_id(service, day) if active else None,
                "original_stop_ids": list(stops), "original_arrivals": list(times), "original_departures": list(times),
                "projected_arrivals": projected, "projected_departures": projected,
                "civil_arrivals": list(clocks), "civil_departures": list(clocks)})
    return result


def _calendar_hash(case):
    stream = StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(("service_id", "monday", "tuesday", "wednesday", "thursday", "friday",
                     "saturday", "sunday", "start_date", "end_date"))
    for row in expected_decisions(case):
        if row["active"]:
            writer.writerow((row["projected_service_id"], "0", "1", "0", "0", "0", "0", "0", "20261013", "20261013"))
    return hashlib.sha256(stream.getvalue().encode("utf-8")).hexdigest()


def _projection(observed, case):
    _require(isinstance(observed, dict), "Missing interstop projection audit.")
    expected = {"schema_version": 1, "projection_id": "homereach_interstop_service_instance_projection_v1",
                "fixture_kind": "interstop_transfer", "case_id": case["id"], "anchor_date": "2026-10-13",
                "timezone": "Australia/Melbourne", "source_dates": list(SOURCE_DATES),
                "max_source_seconds": max(max(row[2]) for row in expected_schedules(case).values()),
                "original_source_unchanged": True, "production_ready": False}
    for key, value in expected.items():
        _equal(observed.get(key), value, "Projection metadata " + key)
    golden = SOURCE_FINGERPRINTS[case["id"]]
    _equal(observed.get("source_sha256"), golden["sha256"], "Projection source archive fingerprint")
    _equal(observed.get("source_table_sha256"), golden["tables"], "Projection source table fingerprints")
    hashes = observed.get("projected_table_sha256")
    _require(_hash(observed.get("projected_sha256")) and strict._hashes(hashes, strict.MEMBERS),
             "Missing or malformed projected archive/table fingerprints.")
    for key in ("agency.txt", "stops.txt", "routes.txt", "shapes.txt"):
        _equal(hashes[key], golden["tables"][key], "Protected projected " + key)
    _equal(hashes["calendar.txt"], _calendar_hash(case), "Projected anchor calendar")
    _equal(observed.get("calendar_decisions"), expected_decisions(case), "Original-date calendar decisions")
    instances = expected_instances(case)
    _equal(observed.get("instances"), instances, "Original and projected service-instance identities and clocks")
    coverage = {"max_source_seconds_cap": 90600, "lookback_days": 1, "query_window_seconds": 360,
                "max_trip_duration_minutes": 30, "scope": "fixed_non_dst_fixture_dates",
                "all_required_dates_covered": True, "queries": [{"id": case["id"], "civil_departure": CIVIL,
                    "latest_arrival": "2026-10-14T01:36:00", "earliest_service_date": "2026-10-13",
                    "latest_service_date": "2026-10-14", "required_service_dates": ["2026-10-13", "2026-10-14"],
                    "covered": True}]}
    _equal(observed.get("coverage"), coverage, "Independent source-date coverage")
    return {row["projected_trip_id"]: row for row in instances if row["active"]}


def walking_references():
    data = REFERENCE_XML.read_bytes().replace(b"\r\n", b"\n")
    _require(hashlib.sha256(data).hexdigest() == REFERENCE_XML_SHA256,
             "The independent street XML fingerprint changed.")
    root = ET.fromstring(data)
    nodes = {int(node.attrib["id"]): geometry._point((float(node.attrib["lon"]), float(node.attrib["lat"])))
             for node in root.findall("node")}
    pairs = {**CONTROL_ENDPOINTS, "bus_ab": (STOPS["INTERSTOP_A"], STOPS["INTERSTOP_B_IN"]),
             "bus_bc": (STOPS["INTERSTOP_B_OUT"], STOPS["INTERSTOP_C"])}
    result = {}
    for role, (start, end) in pairs.items():
        path = geometry._reference_path(root, nodes, start, end)
        distance = geometry._length(path)
        result[role] = {"start": list(start), "end": list(end), "path": [list(p) for p in path],
                        "distance_m": distance, "length_tolerance_m": max(2.0, 0.002 * distance)}
    for role, endpoint, permitted in (("access", CONTROL_ENDPOINTS["direct"][0], "INTERSTOP_A"),
                                      ("egress", CONTROL_ENDPOINTS["direct"][1], "INTERSTOP_C")):
        for stop, point in STOPS.items():
            distance = geometry._length(geometry._reference_path(root, nodes, endpoint, point))
            _require(distance < 300 if stop == permitted else distance > 300,
                     "The independent endpoint walking bound no longer isolates " + permitted + ".")
    _require(600 < result["transfer"]["distance_m"] < 900 < result["direct"]["distance_m"],
             "The genuine street transfer or forbidden direct walk boundary changed.")
    return result


def _scope(report):
    _require(not report.get("error"), "Four-stop execution failed: " + str(report.get("error")))
    expected = {"networks_attempted": 8, "queries_attempted": 8, "native_queries_attempted": 8,
                "walking_queries_attempted": 32, "itinerary_mode": "isolated_legs",
                "transit_itinerary_serialization_used": True, "native_transit_router_modified": False,
                "fixed_artificial_access_egress_costs": False,
                "interstop_transfer_model": "unchanged_native_street_transfers",
                "physical_transfer_model": "interstop_B_IN_to_B_OUT_native_street_walk",
                "request_source_sha256": reviewed.REQUEST_SOURCE_SHA256,
                "transfer_source_sha256": TRANSFER_SOURCE_SHA256}
    for key, value in expected.items():
        _equal(report.get(key), value, "Four-stop experiment scope " + key)
    for key in ("production_correction", "routing_ready"):
        _equal(report.get(key, False), False, "Four-stop experiment scope " + key)
    engine = report.get("engine")
    _require(isinstance(engine, dict), "Missing pinned runtime audit.")
    expected = {"r5py": "1.1.7", "sha256": ENGINE_SHA256, "jvm_started": True,
                "classpath_verified": True, "temporary_directory_verified": True,
                "python_routing_jobs": 1, "default_configuration_files": [],
                "python_guard_scope": "Python file mutations and socket operations; not a Java/native sandbox"}
    for key, value in expected.items():
        _equal(engine.get(key), value, "Pinned runtime " + key)
    _require(isinstance(engine.get("java_version"), str) and engine["java_version"].startswith("21."),
             "Pinned runtime requires Java 21.")
    _require(type(engine.get("max_heap_bytes")) is int and 0 < engine["max_heap_bytes"] <= 1024 ** 3,
             "Pinned runtime heap exceeds one GiB or is malformed.")
    _require(isinstance(engine.get("rasterio_imported"), str) and bool(engine["rasterio_imported"]),
             "Pinned runtime did not record its rasterio import.")
    reviewed._global_corrections(report, engine)


def _catalog(observed, instances):
    before, after = observed.get("native_catalog_before"), observed.get("native_catalog_after")
    _require(isinstance(before, dict) and set(before) == {"services", "stops", "schedules"},
             "Missing or malformed complete native catalog snapshot.")
    _equal(after, before, "Native catalog after routing")
    services, stops, schedules = (before[k] for k in ("services", "stops", "schedules"))
    expected_services = {row["projected_service_id"] for row in instances.values()}
    _require(isinstance(services, list) and len(services) == len(expected_services)
             and isinstance(stops, list) and len(stops) == 4
             and isinstance(schedules, list) and len(schedules) == len(instances), "Incomplete native projected catalog.")
    service_map, stop_map, schedule_map = {}, {}, {}
    for rows, index, identity, target, expected in (
        (services, "service_code", "service_id", service_map, expected_services),
        (stops, "stop_index", "stop_id", stop_map, set(STOPS)),
    ):
        for row in rows:
            _require(isinstance(row, dict) and type(row.get(index)) is int and row[index] >= 0
                     and isinstance(row.get(identity), str) and row[index] not in target,
                     "Malformed or duplicate native catalog identity.")
            target[row[index]] = row[identity]
        _require(sorted(target) == list(range(len(expected))) and set(target.values()) == expected,
                 "Native projected identity or index inventory differs from the oracle.")
    for row in stops:
        scoped = row.get("scoped_stop_id")
        _require(isinstance(scoped, str) and scoped.rpartition(":")[0] and scoped.split(":")[-1] == row["stop_id"],
                 "Invalid scoped native stop identity.")
    seen = set()
    for row in schedules:
        _require(isinstance(row, dict) and all(type(row.get(k)) is int and row[k] >= 0
                 for k in ("pattern_index", "trip_index", "service_code")), "Malformed native schedule indexes.")
        trip, key = row.get("trip_id"), (row["pattern_index"], row["trip_index"])
        _require(isinstance(trip, str) and trip in instances and trip not in seen and key not in schedule_map,
                 "Duplicate, collapsed or unexpected projected trip identity.")
        instance, scoped = instances[trip], row.get("scoped_trip_id")
        _require(row.get("route_id") == instance["original_route_id"]
                 and service_map.get(row["service_code"]) == instance["projected_service_id"]
                 and row.get("frequency_based") is False and isinstance(scoped, str)
                 and scoped.rpartition(":")[0] and scoped.split(":")[-1] == trip,
                 "Native route/service/trip identity differs from the original instance.")
        for field, expected in (("arrivals", instance["projected_arrivals"]),
                                ("departures", instance["projected_departures"]), ("stop_ids", instance["original_stop_ids"])):
            _equal(row.get(field), expected, "Native projected schedule " + field)
        indices = row.get("stop_indices")
        _require(isinstance(indices, list) and len(indices) == 2 and all(type(i) is int for i in indices)
                 and [stop_map.get(i) for i in indices] == instance["original_stop_ids"],
                 "Native schedule stop indexes disagree with the stop catalog.")
        seen.add(trip)
        schedule_map[key] = row
    patterns = sorted({key[0] for key in schedule_map})
    _require(patterns == list(range(len(patterns))) and all(
        sorted(key[1] for key in schedule_map if key[0] == pattern) == [0] for pattern in patterns),
        "Native pattern/trip index inventory is incomplete.")
    _equal(observed.get("active_service_bits"), sorted(service_map), "Projected active-service bitset")
    return service_map, stop_map, schedule_map


def _transfers(observed, case, stops, references):
    before = observed.get("street_transfers_before")
    _equal(observed.get("street_transfers_after"), before, "Unchanged native street transfer inventory")
    _require(isinstance(before, list) and len(before) == 4, "Incomplete native street transfer inventory.")
    first = TIMES[case["id"]][5] != "INTERSTOP_FIRST"
    second = TIMES[case["id"]][5] != "INTERSTOP_SECOND"
    targets = {"INTERSTOP_A": {"INTERSTOP_B_IN"} if first else set(),
               "INTERSTOP_B_IN": ({"INTERSTOP_A"} if first else set()) | ({"INTERSTOP_B_OUT"} if second else set()),
               "INTERSTOP_B_OUT": {"INTERSTOP_B_IN"} if first else set(), "INTERSTOP_C": set()}
    result = {}
    for index, row in zip(sorted(stops), before):
        _require(isinstance(row, dict), "Malformed native transfer row.")
        _equal(row.get("stop_index"), index, "Native transfer source index")
        source = stops[index]
        _equal(row.get("stop_id"), source, "Native transfer source stop")
        edges = row.get("transfers")
        _require(isinstance(edges, list) and len(edges) == len(targets[source]), "Native transfer target count differs.")
        seen = set()
        for edge in edges:
            _require(isinstance(edge, dict) and type(edge.get("to_stop_index")) is int,
                     "Malformed native transfer target index.")
            destination = stops.get(edge["to_stop_index"])
            _require(destination in targets[source] and destination not in seen
                     and edge.get("to_stop_id") == destination, "Unexpected, duplicate or collapsed native transfer target.")
            mm = edge.get("distance_mm")
            reference = references["transfer" if {source, destination} == {"INTERSTOP_B_IN", "INTERSTOP_B_OUT"} else "bus_ab"]
            _require(type(mm) is int and 0 < mm <= 1_000_000
                     and abs(mm / 1000 - reference["distance_m"]) <= reference["length_tolerance_m"],
                     "Native transfer millimetres disagree with the independently proved street path.")
            seen.add(destination)
            result[source, destination] = mm
    return result


def _index_and_bounds(observed):
    audit = observed.get("walking_index")
    _require(isinstance(audit, dict), "Missing four-stop walking index audit.")
    expected = {"name": "homereach_four_stop_interstop_spatial_index", "version": 1,
                "engine_sha256": ENGINE_SHA256, "fixture_xml_sha256": REFERENCE_XML_SHA256,
                "vertex_count": 53, "directed_edge_count": 176, "street_pairs": 84, "connector_pairs": 4,
                "coverage_after": {"edge_points_checked": 420, "missing_edge_candidates": 0},
                "applied": True, "restored": True, "network_unchanged": True}
    for key, value in expected.items():
        _equal(audit.get(key), value, "Four-stop walking index " + key)
    _require(_hash(audit.get("source_sha256")) and _hash(audit.get("graph_sha256_before"))
             and audit.get("graph_sha256_after") == audit["graph_sha256_before"], "Walking index fingerprint changed or malformed.")
    links = audit.get("linked_stop_vertices")
    _require(isinstance(links, dict) and set(links) == set(STOPS)
             and all(type(v) is int and 0 <= v < 53 for v in links.values()) and len(set(links.values())) == 4,
             "Walking index has malformed or collapsed stop links.")
    audit = observed.get("walking_limits")
    _require(isinstance(audit, dict), "Missing actual endpoint walking-bound audit.")
    # This unchanged helper is independent of graph size; retain its real name.
    expected = {"name": "r5py-three-stop-endpoint-walk-bounds", "version": 1, "r5py": "1.1.7",
                "source_sha256": CLOCK_SOURCE_SHA256, "original_access_seconds": 3600, "original_egress_seconds": 3600,
                "scoped_access_seconds": 300, "scoped_egress_seconds": 300, "after_access_seconds": 3600,
                "after_egress_seconds": 3600, "applied": True, "restored": True, "scoped_settings_unchanged": True}
    for key, value in expected.items():
        _equal(audit.get(key), value, "Endpoint walking bounds " + key)


def _endpoint_walks(value, stops, references):
    _require(isinstance(value, dict) and set(value) == {"costs", "paths"}, "Missing actual endpoint costs and cached paths.")
    for field in ("costs", "paths"):
        _require(isinstance(value[field], dict) and set(value[field]) == {"access", "egress"}, "Incomplete endpoint walking inventory.")
    checks = []
    for role, stop in (("access", "INTERSTOP_A"), ("egress", "INTERSTOP_C")):
        costs, paths = value["costs"][role], value["paths"][role]
        _require(isinstance(costs, list) and len(costs) == 1 and isinstance(paths, list) and len(paths) == 1,
                 "Actual " + role + " must reach only the independently bounded stop.")
        cost, path = costs[0], paths[0]
        _require(isinstance(cost, dict) and isinstance(path, dict), "Malformed endpoint walking record.")
        index = next(i for i, name in stops.items() if name == stop)
        for key, expected in (("mode", "WALK"), ("stop_index", index), ("stop_id", stop)):
            _equal(cost.get(key), expected, "Actual " + role + " cost " + key)
            _equal(path.get(key), expected, "Cached " + role + " path " + key)
        checks.append(reviewed._walk(path, references[role], "cached_" + role))
        seconds = cost.get("seconds")
        _require(type(seconds) is int and 0 < seconds <= 300 and seconds == round(path["travel_time_seconds"]),
                 "Actual " + role + " cost violates the 300-second path bound.")
    return checks


def _clock(observed, stops, references):
    audit = observed.get("clock_alignment")
    _require(isinstance(audit, dict), "Missing Python/native clock-alignment audit.")
    expected = {"name": "r5py-four-stop-interstop-projected-itinerary-clock", "version": 1, "r5py": "1.1.7",
                "source_sha256": CLOCK_SOURCE_SHA256, "civil_departure": CIVIL, "anchor_datetime": ANCHOR,
                "applied": True, "restored": True, "requests_attempted": 1, "native_observations": 1}
    for key, value in expected.items():
        _equal(audit.get(key), value, "Clock alignment " + key)
    requests = audit.get("requests")
    _require(isinstance(requests, list) and len(requests) == 1 and isinstance(requests[0], dict),
             "Clock alignment requires exactly one observed planner request.")
    entry, after = requests[0], request_spec()
    before = dict(after, native_date="2026-10-14", from_time=3600, to_time=3960)
    expected = {"civil_departure": CIVIL, "python_departure_before": CIVIL, "python_departure_after": ANCHOR,
                "python_departure_after_routing": ANCHOR, "request_before": before, "request_after": after,
                "request_after_routing": after, "nonclock_settings_unchanged": True,
                "request_unchanged_after_routing": True, "endpoint_walks_unchanged_after_routing": True}
    for key in ("native_walking_before", "native_walking_after", "native_walking_after_routing"):
        expected[key] = {"max_walk_minutes": 15, "street_time_minutes": 30}
    for key, value in expected.items():
        _equal(entry.get(key), value, "Python/native request alignment " + key)
    walks = entry.get("endpoint_walks_before")
    checks = _endpoint_walks(walks, stops, references)
    _equal(entry.get("endpoint_walks_after_routing"), walks, "Cached endpoint walks after routing")
    return checks, walks


def _controls(observed, references):
    controls = observed.get("walking_controls")
    _require(isinstance(controls, list) and len(controls) == 4, "Exactly four independent WALK controls are required.")
    checks = []
    for control, (role, (start, end)) in zip(controls, CONTROL_ENDPOINTS.items()):
        _require(isinstance(control, dict), "Malformed independent WALK control.")
        expected = {"id": role, "origin": list(start), "destination": list(end), "departure": CIVIL,
                    "departure_time_window_seconds": 360, "max_time_seconds": 5400, "max_time_walking_seconds": 5400,
                    "transport_modes": ["WALK"], "geometry_crs": "EPSG:4326"}
        for key, value in expected.items():
            _equal(control.get(key), value, "Independent WALK control " + key)
        _require(not control.get("error"), "Independent WALK control returned an error.")
        rows = control.get("rows")
        _require(isinstance(rows, list) and len(rows) == 1 and isinstance(rows[0], dict),
                 "Independent WALK control must return exactly one raw leg.")
        row = rows[0]
        for key, value in {"from_id": "synthetic_origin", "to_id": "synthetic_destination", "option": 0,
                           "segment": 0, "geometry_nonempty": True, "departure_time": "NaT"}.items():
            _equal(row.get(key), value, "Independent WALK control row " + key)
        _require(_finite(row.get("wait_time_seconds")) and row["wait_time_seconds"] == 0,
                 "Independent WALK control contains waiting time.")
        checks.append(reviewed._walk(row, references[role], "control_" + role))
    return checks


def _native_chain(chain, sample, case, stops, schedules, instances, active, costs, transfers):
    _require(isinstance(chain, list) and len(chain) == 5
             and all(isinstance(s, dict) and all(type(s.get(k)) is int for k in strict.STATE_INTS) for s in chain),
             "Missing or malformed complete five-state native chain.")
    _require(bool(case["expected_trip_ids"]), "A negative calendar/walk-time control returned a native path.")
    access, first, transfer, second, egress = chain
    _require(stops.get(access["stop"]) == "INTERSTOP_A" and access["time"] == sample + costs["access"][0]["seconds"]
             and all(access[k] == -1 for k in ("pattern", "trip", "board_time", "board_stop_position", "alight_stop_position"))
             and access["round"] == 0, "Native access state differs from its actual cached cost.")
    _require(all(s.get("access_mode") == "WALK" for s in chain) and egress.get("egress_mode") == "WALK"
             and all(s.get("egress_mode") is None for s in chain[:-1]), "Native endpoint modes are malformed.")
    expected = ((first, access, 1, "INTERSTOP_AB", TIMES[case["id"]][2]),
                (second, transfer, 2, "INTERSTOP_BC", "2026-10-14"))
    for ride, previous, round_number, original_trip, service_day in expected:
        schedule = schedules.get((ride["pattern"], ride["trip"]))
        _require(schedule is not None and schedule["service_code"] in active, "Native BUS uses an unknown or inactive schedule.")
        instance = instances[schedule["trip_id"]]
        _equal((instance["original_trip_id"], instance["original_service_date"]), (original_trip, service_day),
               "Native original trip/service date")
        _require(ride["round"] == round_number and ride["board_stop_position"] == 0 and ride["alight_stop_position"] == 1
                 and stops.get(previous["stop"]) == instance["original_stop_ids"][0]
                 and stops.get(ride["stop"]) == instance["original_stop_ids"][1], "Native BUS order or stop continuity is incorrect.")
        _require(ride["board_time"] == schedule["departures"][0] and ride["time"] == schedule["arrivals"][1]
                 and ride["board_time"] > previous["time"] + 60, "Native timetable or strict 60-second boarding slack is violated.")
    mm = transfers["INTERSTOP_B_IN", "INTERSTOP_B_OUT"]
    duration = mm // 1000  # Pinned R5 truncates millimetres / (1000 * walkSpeed=1).
    _require(duration + costs["access"][0]["seconds"] + costs["egress"][0]["seconds"] <= 900,
             "Native total walking exceeds the 900-second bound.")
    _require(stops.get(transfer["stop"]) == "INTERSTOP_B_OUT" and transfer["time"] == first["time"] + duration
             and transfer["round"] == 1
             and all(transfer[k] == -1 for k in ("pattern", "trip", "board_time", "board_stop_position", "alight_stop_position")),
             "Native street-transfer state disagrees with its preserved millimetre cost.")
    _require(egress["stop"] == egress["pattern"] == egress["trip"] == -1
             and all(egress[k] == 0 for k in ("round", "board_time", "board_stop_position", "alight_stop_position"))
             and egress["time"] == second["time"] + costs["egress"][0]["seconds"]
             and 0 < egress["time"] - sample <= 1800, "Native egress or total duration differs from its actual cached cost.")


def _native(observed, case, stops, schedules, instances, services, walks, transfers):
    control = observed.get("native_control")
    _require(isinstance(control, dict), "Missing separate native feasibility control.")
    _require(not control.get("error"), "Native feasibility control returned an error.")
    for key in ("request", "request_after"):
        _equal(control.get(key), request_spec(), "Native control " + key)
    for key in ("costs_before", "costs_after"):
        _equal(control.get(key), walks["costs"], "Native actual cached endpoint " + key)
    _equal(control.get("active_services"), sorted(services), "Native active service set")
    samples = control.get("samples")
    _require(isinstance(samples, list) and len(samples) == 60, "Native sample inventory must contain all 60 observations.")
    keys, feasible_departures = [], []
    for row in samples:
        _require(isinstance(row, dict) and type(row.get("departure_seconds")) is int
                 and 90000 <= row["departure_seconds"] < 90360, "Malformed or out-of-window native sample key.")
        sample = row["departure_seconds"]
        _equal(row.get("derived_civil_departure"), (datetime(2026, 10, 13) + timedelta(seconds=sample)).isoformat(),
               "Derived native sample civil departure")
        chains = row.get("chains")
        _require(isinstance(chains, list) and len(chains) <= 10, "Malformed or unbounded native sample paths.")
        feasible = bool(case["expected_trip_ids"]) and sample + walks["costs"]["access"][0]["seconds"] + 60 < 90300
        _require(len(chains) == int(feasible),
                 "Native sample path count differs from the independently feasible unique two-BUS connection.")
        for chain in chains:
            _native_chain(chain, sample, case, stops, schedules, instances, sorted(services), walks["costs"], transfers)
        keys.append(sample)
        feasible_departures.extend([sample] * len(chains))
    _require(keys == sorted(set(keys)), "Native sample keys are duplicated or reordered.")
    _require(not case["expected_trip_ids"] or feasible_departures, "The required native interstop path is missing.")
    return len(keys), feasible_departures


def _binding(case, option, row, departure, arrival, instances, schedules):
    anchor = datetime(2026, 10, 13)
    candidates = [s for s in schedules.values() if s["route_id"] == row["route_id"]
                  and s["stop_ids"] == [row["start_stop_id"], row["end_stop_id"]]
                  and anchor + timedelta(seconds=s["departures"][0]) == departure
                  and anchor + timedelta(seconds=s["arrivals"][1]) == arrival]
    _require(len(candidates) == 1, "Serialized BUS identity has no unique validated native schedule match.")
    schedule = candidates[0]
    instance = instances[schedule["trip_id"]]
    expected = ("INTERSTOP_AB", TIMES[case["id"]][2]) if row["segment"] == 1 else ("INTERSTOP_BC", "2026-10-14")
    _equal((instance["original_trip_id"], instance["original_service_date"]), expected, "Serialized BUS original trip/service date")
    result = {"option": option, "segment": row["segment"], "identity_basis": IDENTITY_BASIS}
    result.update({k: instance[k] for k in ("original_trip_id", "original_route_id", "original_service_id",
                   "original_service_date", "projected_trip_id", "projected_service_id")})
    result.update({k: schedule[k] for k in ("pattern_index", "trip_index", "service_code")})
    return result


def _option(case, option, rows, instances, schedules, references, walks, transfers):
    legs = sorted(rows, key=lambda row: row["segment"])
    _equal([(r["segment"], r.get("mode")) for r in legs],
           [(0, "WALK"), (1, "BUS"), (2, "WALK"), (3, "BUS"), (4, "WALK")],
           "Complete WALK/BUS/WALK/BUS/WALK option")
    for row in legs:
        for key, value in (("from_id", "synthetic_origin"), ("to_id", "synthetic_destination"), ("geometry_nonempty", True)):
            _equal(row.get(key), value, "Serialized itinerary " + key)
        _require(_finite(row.get("travel_time_seconds"), positive=True)
                 and _finite(row.get("distance_m"), positive=True) and _finite(row.get("wait_time_seconds")),
                 "Malformed serialized duration, distance or waiting time.")
    departures = [_datetime(r.get("departure_time")) for r in legs]
    durations, waits = ([r[k] for r in legs] for k in ("travel_time_seconds", "wait_time_seconds"))
    arrivals = [departure + timedelta(seconds=duration) for departure, duration in zip(departures, durations)]
    _require(_datetime(CIVIL) <= departures[0] < _datetime(CIVIL) + timedelta(seconds=360),
             "Serialized departure lies outside the civil query window.")
    checks, bindings = [], []
    for index, role in ((0, "access"), (2, "transfer"), (4, "egress")):
        checks.append(reviewed._walk(legs[index], references[role], "serialized_" + role))
        for key in ("agency_id", "route_id", "start_stop_id", "end_stop_id"):
            _equal(legs[index].get(key), None, "Serialized WALK " + key)
        if role != "transfer":
            for key in ("travel_time_seconds", "distance_m", "geometry"):
                _equal(legs[index].get(key), walks["paths"][role][0].get(key), "Serialized-to-cached " + role + " " + key)
    for index, route, start, end, role in ((1, "INTERSTOP_ROUTE_AB", "INTERSTOP_A", "INTERSTOP_B_IN", "bus_ab"),
                                         (3, "INTERSTOP_ROUTE_BC", "INTERSTOP_B_OUT", "INTERSTOP_C", "bus_bc")):
        row = legs[index]
        for key, value in (("agency_id", "INTERSTOP"), ("route_id", route), ("start_stop_id", start), ("end_stop_id", end)):
            _equal(row.get(key), value, "Serialized BUS " + key)
        reviewed._bus_geometry(row, references[role])
        bindings.append(_binding(case, option, row, departures[index], arrivals[index], instances, schedules))
    problems, timing = [], []
    if waits[0] != 0 or waits[4] != 0:
        problems.append("Serialized endpoint WALK legs contain waiting time.")
    for index in (1, 2, 3):
        gap = (departures[index] - arrivals[index - 1]).total_seconds()
        delta = waits[index] - gap
        timing.append({"segment": index, "mode": legs[index]["mode"],
                       "previous_arrival": arrivals[index - 1].isoformat(),
                       "departure": departures[index].isoformat(), "chronological_gap_seconds": gap,
                       "reported_wait_seconds": waits[index], "wait_minus_gap_seconds": delta})
        if gap < 0:
            problems.append(f"Segment {index} departs before the preceding leg arrives.")
        if index in (1, 3) and gap <= 60:
            problems.append(f"Segment {index} BUS violates strict 60-second boarding slack after the serialized preceding leg.")
        if not math.isclose(delta, 0.0, rel_tol=0.0, abs_tol=1e-6):
            problems.append(f"Segment {index} reported wait differs from its chronological gap by {delta:g} seconds.")
    pad = (departures[4] - arrivals[3]).total_seconds()
    if not math.isclose(pad, 60.0, rel_tol=0.0, abs_tol=1e-6):
        problems.append("Serialized egress does not retain the separately documented 60-second pad.")
    elapsed = (arrivals[4] - departures[0]).total_seconds()
    travel, waiting = sum(durations), sum(waits)
    raw_sum, accounted = travel + waiting, travel + waiting + pad
    if not (0 < elapsed <= 1800):
        problems.append("Serialized elapsed time exceeds the 30-minute bound.")
    if not math.isclose(elapsed, accounted, rel_tol=0.0, abs_tol=1e-6):
        problems.append("Serialized duration accounting differs from travel, reported waits and the explicit egress pad.")
    native_seconds = transfers["INTERSTOP_B_IN", "INTERSTOP_B_OUT"] // 1000
    walking_seconds = sum(durations[index] for index in (0, 2, 4))
    if walking_seconds > 900:
        problems.append("Serialized total walking exceeds the 900-second bound.")
    account = {"option": option, "elapsed_seconds": elapsed, "travel_seconds": travel, "waiting_seconds": waiting,
               "total_walking_seconds": walking_seconds,
               "physical_transfer_walk_seconds": durations[2], "native_transfer_seconds": native_seconds,
               "native_transfer_distance_mm": transfers["INTERSTOP_B_IN", "INTERSTOP_B_OUT"],
               "transfer_pre_walk_gap_seconds": timing[1]["chronological_gap_seconds"],
               "transfer_reported_wait_seconds": waits[2], "second_bus_reported_wait_seconds": waits[3],
               "second_bus_chronological_wait_seconds": timing[2]["chronological_gap_seconds"],
               "egress_pad_seconds": pad, "raw_travel_plus_wait_seconds": raw_sum,
               "chronological_pre_leg_gaps_seconds": sum(item["chronological_gap_seconds"] for item in timing),
               "reported_minus_chronological_wait_seconds": waiting - sum(item["chronological_gap_seconds"] for item in timing),
               "raw_sum_matches_elapsed": math.isclose(raw_sum, elapsed, rel_tol=0.0, abs_tol=1e-6),
               "accounted_seconds": accounted, "accounted_minus_elapsed_seconds": accounted - elapsed,
               "leg_timing": timing, "problems": list(problems)}
    return bindings, account, checks, problems


def _itineraries(observed, case, instances, schedules, references, walks, transfers):
    rows = observed.get("rows")
    _require(isinstance(rows, list), "Missing raw serialized itinerary rows.")
    if not case["expected_trip_ids"]:
        _require(not rows, "A negative calendar/walk-time control returned a serialized itinerary.")
        return [], [], [], [], 0
    _require(bool(rows), "The required serialized interstop itinerary is missing.")
    groups = {}
    for row in rows:
        _require(isinstance(row, dict) and all(type(row.get(k)) is int and row[k] >= 0 for k in ("option", "segment")),
                 "Malformed or noninteger serialized option/segment identity.")
        groups.setdefault(row["option"], []).append(row)
    bindings, accounting, checks, problems = [], [], [], []
    for option, legs in sorted(groups.items()):
        try:
            identities, account, walks_checked, errors = _option(case, option, legs, instances, schedules, references, walks, transfers)
            bindings.extend(identities)
            accounting.append(account)
            checks.extend(walks_checked)
            problems.extend(f"Option {option}: {error}" for error in errors)
        except ERRORS as error:
            problems.append(f"Option {option}: {error}")
    return bindings, accounting, checks, problems, len(groups)


def validate_interstop_transfer(report: dict) -> list[str]:
    """Recompute both verdicts and diagnostics; never mutate raw evidence."""
    if not isinstance(report, dict):
        return ["The interstop transfer report must be a dictionary."]
    global_problems, problems, references = [], [], {}
    try:
        _scope(report)
        references = walking_references()
    except (*ERRORS, OSError, ET.ParseError) as error:
        global_problems.append(str(error))
    projections, queries = report.get("projections"), report.get("queries")
    if not isinstance(projections, dict) or set(projections) != set(TIMES):
        global_problems.append("Expected exactly eight complete interstop projection audits.")
    if not isinstance(queries, list) or len(queries) != 8:
        global_problems.append("Expected exactly eight interstop observations.")
    projections = projections if isinstance(projections, dict) else {}
    queries = queries if isinstance(queries, list) else []
    diagnostics = []
    for index, case in enumerate(CASES):
        common, native_errors, python_errors = [], [], []
        bindings, accounting, walking = [], [], []
        sample_count = options = 0
        native_departures, python_departures, departures_match = [], [], None
        ready = False
        try:
            observed = queries[index] if index < len(queries) else None
            _require(isinstance(observed, dict), "Missing interstop observation.")
            expected = {"id": case["id"], "departure": CIVIL, "departure_time_window_seconds": 360,
                        "max_time_seconds": 1800, "max_time_walking_seconds": 900, "max_public_transport_rides": 2,
                        "transport_modes": ["BUS"], "network_timezone": "Australia/Melbourne", "geometry_crs": "EPSG:4326"}
            for key, value in expected.items():
                _equal(observed.get(key), value, "Interstop query " + key)
            _require(not observed.get("error"), "Interstop query failed: " + str(observed.get("error")))
            instances = _projection(projections.get(case["id"]), case)
            services, stops, schedules = _catalog(observed, instances)
            transfers = _transfers(observed, case, stops, references)
            _index_and_bounds(observed)
            checks, walks = _clock(observed, stops, references)
            walking.extend(checks)
            walking.extend(_controls(observed, references))
            ready = not global_problems
        except ERRORS as error:
            common.append(str(error))
        if ready:
            try:
                sample_count, native_departures = _native(observed, case, stops, schedules, instances, services, walks, transfers)
            except ERRORS as error:
                native_errors.append(str(error))
            try:
                bindings, accounting, checks, python_errors, options = _itineraries(
                    observed, case, instances, schedules, references, walks, transfers)
                walking.extend(checks)
                for row in observed["rows"]:
                    if row["segment"] == 0:
                        seconds = (_datetime(row["departure_time"]) - datetime(2026, 10, 13)).total_seconds()
                        _require(seconds.is_integer(), "Serialized sample departure is not an integer second.")
                        python_departures.append(int(seconds))
                python_departures.sort()
                if not native_errors:
                    departures_match = native_departures == python_departures
                    if not departures_match:
                        python_errors.append("Serialized option departures differ from the independently feasible native sample paths.")
            except ERRORS as error:
                python_errors.append(str(error))
        native_combined = global_problems + common + native_errors
        python_combined = global_problems + common + python_errors
        combined = list(dict.fromkeys(native_combined + python_combined))
        diagnostics.append({"id": case["id"], "status": "failed" if combined else "passed",
            "native_status": "failed" if native_combined else "passed", "native_sample_count": sample_count,
            "native_path_count": len(native_departures), "native_problems": native_combined[:MAX_PROBLEM_EXAMPLES],
            "native_feasible_departure_seconds": native_departures, "serialized_departure_seconds": python_departures,
            "native_python_departures_match": departures_match,
            "python_status": "failed" if python_combined else "passed", "options_checked": options,
            "bus_legs_checked": len(bindings), "identity_bindings": bindings, "duration_accounting": accounting,
            "walking_observations": walking, "python_problems": python_combined[:MAX_PROBLEM_EXAMPLES],
            "problem_count": len(combined), "problems": combined[:MAX_PROBLEM_EXAMPLES]})
        problems.extend(case["id"] + ": " + message for message in common + native_errors + python_errors)
    report["case_diagnostics"] = diagnostics
    report["cases_passed"] = sum(r["status"] == "passed" for r in diagnostics)
    report["positive_cases_passed"] = sum(r["status"] == "passed" and bool(c["expected_trip_ids"]) for r, c in zip(diagnostics, CASES))
    report["negative_cases_passed"] = sum(r["status"] == "passed" and not c["expected_trip_ids"] for r, c in zip(diagnostics, CASES))
    report["native_cases_passed"] = sum(r["native_status"] == "passed" for r in diagnostics)
    report["python_cases_passed"] = sum(r["python_status"] == "passed" for r in diagnostics)
    return sorted(set(global_problems + problems))
