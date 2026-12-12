"""Independent acceptance for the fixed three-stop Python itinerary experiment.

This oracle uses the reviewed original-date calendar/schedule declarations and
the committed street XML. Neither the projection helper nor the new runtime
adapter supplies its expectations. Serialized BUS identity is explicitly
inferred from a unique independently checked native schedule, not represented
as a trip/service-date field returned by r5py. Raw observations are never fixed.
"""
from __future__ import annotations

from datetime import datetime, timedelta
import hashlib
import math
from pathlib import Path
import re
import xml.etree.ElementTree as ET

import routing_service_day_projection_oracle as native_oracle
import routing_walk_geometry as geometry


CASES = tuple(case for case in native_oracle.CASES if case["family"] == "transfer")
ANCHOR_DATETIME = "2026-10-13T00:00:00"
ENGINE_SHA256 = "d50be106cadd7b636cfc0e209052767d7df570629f79fdf98ecd5cf5d2d89be7"
CLOCK_SOURCE_SHA256 = {
    "r5/regional_task.py": "2cb5729eb461fc66d7e482f833373121e87e8b21cc68f81f46cc4d5ea8be6876",
    "r5/trip_planner.py": "541bcf3ec644bb717195518699ad540d1c448330539e26b1f36cd850ff7674a7",
    "r5/detailed_itineraries.py": "a8f56be6c13c2493ef8d967dd4716d71ca2725c1cd9cc94b64b2b31e4d3c00f0",
    "r5/trip.py": "ae7b1123d35d780cc5c10a407bc61dfb6017f919586259139b68f637422e96a9",
    "r5/trip_leg.py": "1270678a17061467609296084bcf283bd472728729d13680614f839d6a9a31ea",
}
REQUEST_SOURCE_SHA256 = {name: CLOCK_SOURCE_SHA256[name]
                         for name in ("r5/regional_task.py", "r5/trip_planner.py")}
REFERENCE_XML = Path(__file__).resolve().parents[1] / "tests/fixtures/routing_smoke/streets.osm"
REFERENCE_XML_SHA256 = "d6244955cb3a5e85fce78833749350bce47cf657b963374c74eb23ab78c64f3c"
CONTROL_ENDPOINTS = {
    "direct": ((0.0061, 0.018), (0.0299, 0.018)),
    "access": ((0.0061, 0.018), (0.006, 0.018)),
    "transfer_stop": ((0.0179, 0.018), (0.0181, 0.018)),
    "egress": ((0.03, 0.018), (0.0299, 0.018)),
}
IDENTITY_BASIS = "inferred_unique_match_to_independently_validated_native_schedule"
MAX_PROBLEM_EXAMPLES = 20
_VALIDATION_ERRORS = (KeyError, TypeError, ValueError, OverflowError, IndexError)


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _equal(actual, expected, label):
    _require(native_oracle._equal(actual, expected), label + " differs from the independent contract.")


def _finite(value, *, positive=False):
    return type(value) in (int, float) and math.isfinite(value) and (value > 0 if positive else value >= 0)


def _datetime(value):
    _require(isinstance(value, str) and value == value.strip(), "Malformed serialized local datetime.")
    result = datetime.fromisoformat(value)
    _require(result.tzinfo is None, "Expected the fixed fixture's naive local datetime convention.")
    return result


def _hash(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def walking_references():
    """Independently prove the walking row and the 300-second endpoint boundary."""
    data = REFERENCE_XML.read_bytes().replace(b"\r\n", b"\n")
    _require(hashlib.sha256(data).hexdigest() == REFERENCE_XML_SHA256,
             "The independent street XML fingerprint changed.")
    root = ET.fromstring(data)
    nodes = {int(node.attrib["id"]): geometry._point((float(node.attrib["lon"]), float(node.attrib["lat"])))
             for node in root.findall("node")}
    pairs = {**CONTROL_ENDPOINTS,
             "bus_ab": ((0.006, 0.018), (0.018, 0.018)),
             "bus_bc": ((0.018, 0.018), (0.03, 0.018))}
    references = {}
    for role, (start, end) in pairs.items():
        path = geometry._reference_path(root, nodes, start, end)
        distance = geometry._length(path)
        references[role] = {"start": list(start), "end": list(end),
                            "path": [list(point) for point in path], "distance_m": distance,
                            "length_tolerance_m": max(2.0, 0.002 * distance)}
    stops = {"TRANSFER_A": (0.006, 0.018), "TRANSFER_B": (0.018, 0.018), "TRANSFER_C": (0.03, 0.018)}
    for role, endpoint, allowed in (("access", CONTROL_ENDPOINTS["direct"][0], "TRANSFER_A"),
                                     ("egress", CONTROL_ENDPOINTS["direct"][1], "TRANSFER_C")):
        for name, stop in stops.items():
            distance = geometry._length(geometry._reference_path(root, nodes, endpoint, stop))
            _require(distance < 300 if name == allowed else distance > 300,
                     "The independent " + role + " walking boundary no longer isolates " + allowed + ".")
    return references


def _line(value, label):
    _require(isinstance(value, dict) and value.get("type") == "LineString",
             label + " requires a raw LineString geometry.")
    values = value.get("coordinates")
    _require(isinstance(values, (list, tuple)) and len(values) >= 2,
             label + " requires at least two geometry coordinates.")
    points = [geometry._point(point) for point in values]
    _require(geometry._length(points) > 0, label + " geometry has zero length.")
    return points


def _forward_path(points, reference, label):
    _require(geometry.haversine_m(points[0], reference["start"]) <= 2.0
             and geometry.haversine_m(points[-1], reference["end"]) <= 2.0,
             label + " geometry does not follow the forward endpoints.")
    low, high = sorted((reference["start"][0], reference["end"][0]))
    latitude = reference["start"][1]
    for point in points:
        nearest = (min(high, max(low, point[0])), latitude)
        _require(geometry.haversine_m(point, nearest) <= 2.0,
                 label + " geometry leaves the independently proved street path.")


def _walk(row, reference, label):
    _require(isinstance(row, dict) and row.get("mode") == "WALK", label + " is not a WALK path.")
    distance, duration = row.get("distance_m"), row.get("travel_time_seconds")
    _require(_finite(distance, positive=True) and _finite(duration, positive=True),
             label + " has malformed walking distance or duration.")
    points = _line(row.get("geometry"), label)
    _forward_path(points, reference, label)
    length, tolerance = geometry._length(points), reference["length_tolerance_m"]
    _require(abs(length - distance) <= tolerance
             and abs(distance - reference["distance_m"]) <= tolerance,
             label + " walking distance disagrees with the geometry or independent street path.")
    _require(abs(duration - reference["distance_m"]) <= tolerance,
             label + " walking duration disagrees with the independent one-metre-per-second path.")
    return {"role": label, "reported_distance_m": distance, "travel_time_seconds": duration,
            "reference_distance_m": reference["distance_m"], "geometry_length_m": length,
            "orientation": "forward"}


def _bus_geometry(row, reference):
    points = _line(row.get("geometry"), "BUS")
    _forward_path(points, reference, "BUS")
    length = geometry._length(points)
    _require(abs(length - reference["distance_m"]) <= 2.0,
             "BUS geometry backtracks or has an incorrect independently proved length.")
    # The serializer measures BUS lines in its projected CRS; the independent
    # reference uses a sphere. This reviewed 0.5% allowance is only for length.
    _require(abs(row["distance_m"] - length) <= max(2.0, 0.005 * reference["distance_m"]),
             "BUS reported distance disagrees with its raw geometry.")


def _global_corrections(report, engine):
    isolation = report.get("itinerary_adapter")
    _require(isinstance(isolation, dict), "Missing cached-leg isolation audit.")
    expected = {"name": "r5py-cached-leg-isolation", "version": 1, "r5py": "1.1.7",
                "source_sha256": {name: CLOCK_SOURCE_SHA256[name] for name in
                                  ("r5/trip_leg.py", "r5/trip_planner.py", "r5/trip.py")},
                "applied": True, "restored": True}
    for name, value in expected.items():
        _equal(isolation.get(name), value, "Cached-leg isolation " + name)
    _require(type(isolation.get("legs_snapshotted")) is int and isolation["legs_snapshotted"] > 0,
             "Cached-leg isolation did not snapshot any returned legs.")
    correction = report.get("walking_correction")
    _require(isinstance(correction, dict), "Missing walking correction audits.")
    for role, adapter_name in (("origin", "r5-walk-origin-correction"),
                               ("geometry", "r5py-native-split-walking-geometry")):
        audit = correction.get(role)
        _require(isinstance(audit, dict), "Missing walking " + role + " audit.")
        expected = {"name": adapter_name, "version": 1, "r5py": "1.1.7",
                    "source_sha256": {"r5/trip_planner.py": CLOCK_SOURCE_SHA256["r5/trip_planner.py"]},
                    "applied": True, "restored": True}
        for name, value in expected.items():
            _equal(audit.get(name), value, "Walking " + role + " " + name)
    origin = correction["origin"]
    for name in ("routers_created", "origins_initialized", "reverse_states_rebuilt", "states_registered"):
        _require(type(origin.get(name)) is int and origin[name] > 0, "Walking origin counter missing: " + name)
    _equal(origin.get("helper_loader_closed"), True, "Walking origin helper loader closure")
    _equal(origin.get("scope"), "fresh WALK searches; reverse point-to-point refused", "Walking origin scope")
    helper = origin.get("helper")
    _require(isinstance(helper, dict), "Missing temporary walking-origin helper compilation audit.")
    expected = {"java_source_sha256": "f35f65457ba7dfeb976c50d874ffcbf0be4b4187f8bc55e88e62f31a72a6d5f5",
                "compiler_java_version": engine["java_version"], "compiled_in_temporary_workspace": True,
                "original_jar_sha256": ENGINE_SHA256}
    for name, value in expected.items():
        _equal(helper.get(name), value, "Walking origin helper " + name)
    _require(_hash(helper.get("class_sha256")), "Malformed walking-origin helper class fingerprint.")
    audit = correction["geometry"]
    _equal(audit.get("native_costs_preserved"), True, "Walking geometry native costs")
    _require(type(audit.get("segments_constructed")) is int and audit["segments_constructed"] > 0,
             "Walking geometry correction did not construct any segments.")


def _scope(report):
    expected = {"networks_attempted": 8, "queries_attempted": 8, "walking_queries_attempted": 32,
                "itinerary_mode": "isolated_legs", "transit_itinerary_serialization_used": True,
                "native_transit_router_modified": False, "fixed_artificial_access_egress_costs": False,
                "interstop_transfer_model": "unchanged_native_street_transfers",
                "physical_transfer_model": "same_stop_B_zero_distance",
                "request_source_sha256": REQUEST_SOURCE_SHA256}
    for name, value in expected.items():
        _equal(report.get(name), value, "Serialized experiment scope " + name)
    for name in ("production_correction", "routing_ready"):
        _equal(report.get(name, False), False, "Serialized experiment scope " + name)
    engine = report.get("engine")
    _require(isinstance(engine, dict), "Missing pinned runtime audit.")
    expected = {"r5py": "1.1.7", "sha256": ENGINE_SHA256, "jvm_started": True,
                "classpath_verified": True, "temporary_directory_verified": True,
                "python_routing_jobs": 1, "default_configuration_files": [],
                "python_guard_scope": "Python file mutations and socket operations; not a Java/native sandbox"}
    for name, value in expected.items():
        _equal(engine.get(name), value, "Pinned runtime " + name)
    _require(isinstance(engine.get("java_version"), str) and engine["java_version"].startswith("21."),
             "Pinned runtime requires Java 21.")
    _require(type(engine.get("max_heap_bytes")) is int and 0 < engine["max_heap_bytes"] <= 1024 ** 3,
             "Pinned runtime heap exceeds the one-GiB bound or is malformed.")
    _require(isinstance(engine.get("rasterio_imported"), str) and bool(engine["rasterio_imported"]),
             "Pinned runtime did not record its rasterio import.")
    _global_corrections(report, engine)


def _catalog(observed, projection, case):
    instances = native_oracle._projection(projection, case)
    before, after = observed.get("native_catalog_before"), observed.get("native_catalog_after")
    names = {"services", "stops", "schedules"}
    _require(isinstance(before, dict) and set(before) == names
             and isinstance(after, dict) and set(after) == names, "Missing or malformed complete native catalog snapshots.")
    catalog = dict(before)
    catalog.update({name + "_after": after[name] for name in names})
    services, stops, schedules = native_oracle._catalog(catalog, case, instances)
    _equal(observed.get("active_service_bits"), sorted(services), "Projected active-service bitset")
    transfers = [{"stop_index": index, "stop_id": stops[index], "transfers": []} for index in sorted(stops)]
    for name in ("street_transfers_before", "street_transfers_after"):
        _equal(observed.get(name), transfers, "Unchanged native street transfer inventory " + name)
    return instances, schedules, stops


def _index_and_bounds(observed):
    audit = observed.get("walking_index")
    _require(isinstance(audit, dict), "Missing three-stop walking index audit.")
    expected = {"name": "homereach_three_stop_transfer_spatial_index", "version": 1,
                "engine_sha256": ENGINE_SHA256, "fixture_xml_sha256": REFERENCE_XML_SHA256,
                "vertex_count": 52, "directed_edge_count": 174, "street_pairs": 84,
                "connector_pairs": 3, "coverage_after": {"edge_points_checked": 420, "missing_edge_candidates": 0},
                "applied": True, "restored": True, "network_unchanged": True}
    for name, value in expected.items():
        _equal(audit.get(name), value, "Walking index " + name)
    _require(_hash(audit.get("source_sha256")), "Malformed walking index source fingerprint.")
    _require(_hash(audit.get("graph_sha256_before"))
             and audit.get("graph_sha256_after") == audit["graph_sha256_before"],
             "Walking index changed the street graph fingerprint.")
    links = audit.get("linked_stop_vertices")
    _require(isinstance(links, dict) and set(links) == {"TRANSFER_A", "TRANSFER_B", "TRANSFER_C"}
             and all(type(value) is int and 0 <= value < 52 for value in links.values())
             and len(set(links.values())) == 3, "Walking index has malformed or collapsed stop links.")
    audit = observed.get("walking_limits")
    _require(isinstance(audit, dict), "Missing actual endpoint walking-bound audit.")
    expected = {"name": "r5py-three-stop-endpoint-walk-bounds", "version": 1, "r5py": "1.1.7",
                "source_sha256": CLOCK_SOURCE_SHA256, "original_access_seconds": 3600,
                "original_egress_seconds": 3600, "scoped_access_seconds": 300, "scoped_egress_seconds": 300,
                "after_access_seconds": 3600, "after_egress_seconds": 3600,
                "applied": True, "restored": True, "scoped_settings_unchanged": True}
    for name, value in expected.items():
        _equal(audit.get(name), value, "Endpoint walking bounds " + name)


def _endpoint_walks(value, stops, references):
    _require(isinstance(value, dict) and set(value) == {"costs", "paths"},
             "Missing actual endpoint walking costs and cached paths.")
    for name in ("costs", "paths"):
        _require(isinstance(value[name], dict) and set(value[name]) == {"access", "egress"},
                 "Actual endpoint walking inventory is incomplete.")
    checks = []
    for role, stop in (("access", "TRANSFER_A"), ("egress", "TRANSFER_C")):
        costs, paths = value["costs"][role], value["paths"][role]
        _require(isinstance(costs, list) and len(costs) == 1
                 and isinstance(paths, list) and len(paths) == 1,
                 "Actual " + role + " must reach only the independently bounded stop.")
        cost, path = costs[0], paths[0]
        _require(isinstance(cost, dict) and isinstance(path, dict), "Malformed actual endpoint walking record.")
        index = next(index for index, name in stops.items() if name == stop)
        for name, expected in (("mode", "WALK"), ("stop_index", index), ("stop_id", stop)):
            _equal(cost.get(name), expected, "Actual " + role + " cost " + name)
            _equal(path.get(name), expected, "Cached " + role + " path " + name)
        checks.append(_walk(path, references[role], "cached_" + role))
        seconds = cost.get("seconds")
        _require(type(seconds) is int and 0 < seconds <= 300
                 and seconds == round(path["travel_time_seconds"]),
                 "Actual " + role + " cost violates the 300-second path bound.")
    return checks


def _clock(observed, case, stops, references):
    audit = observed.get("clock_alignment")
    _require(isinstance(audit, dict), "Missing Python/native clock-alignment audit.")
    expected = {"name": "r5py-three-stop-projected-itinerary-clock", "version": 1, "r5py": "1.1.7",
                "source_sha256": CLOCK_SOURCE_SHA256, "civil_departure": case["civil_departure"],
                "anchor_datetime": ANCHOR_DATETIME, "applied": True, "restored": True, "requests_attempted": 1}
    for name, value in expected.items():
        _equal(audit.get(name), value, "Clock alignment " + name)
    requests = audit.get("requests")
    _require(isinstance(requests, list) and len(requests) == 1 and isinstance(requests[0], dict),
             "Clock alignment requires exactly one observed planner request.")
    entry, civil = requests[0], _datetime(case["civil_departure"])
    after = native_oracle.request_spec(case)
    seconds = civil.hour * 3600 + civil.minute * 60 + civil.second
    before = dict(after, native_date=civil.date().isoformat(), from_time=seconds, to_time=seconds + 360)
    expected = {"civil_departure": case["civil_departure"], "python_departure_before": case["civil_departure"],
                "python_departure_after": ANCHOR_DATETIME, "python_departure_after_routing": ANCHOR_DATETIME,
                "request_before": before, "request_after": after, "request_after_routing": after,
                "nonclock_settings_unchanged": True, "request_unchanged_after_routing": True,
                "endpoint_walks_unchanged_after_routing": True}
    for name in ("native_walking_before", "native_walking_after", "native_walking_after_routing"):
        expected[name] = {"max_walk_minutes": 5, "street_time_minutes": 30}
    for name, value in expected.items():
        _equal(entry.get(name), value, "Python/native request alignment " + name)
    walks = entry.get("endpoint_walks_before")
    checks = _endpoint_walks(walks, stops, references)
    _equal(entry.get("endpoint_walks_after_routing"), walks, "Cached endpoint walks after routing")
    return checks, {role: walks["paths"][role][0] for role in ("access", "egress")}


def _controls(observed, case, references):
    controls = observed.get("walking_controls")
    _require(isinstance(controls, list) and len(controls) == 4, "Exactly four independent WALK controls are required.")
    checks = []
    for control, (role, (start, end)) in zip(controls, CONTROL_ENDPOINTS.items()):
        _require(isinstance(control, dict), "Malformed independent WALK control.")
        expected = {"id": role, "origin": list(start), "destination": list(end),
                    "departure": case["civil_departure"], "departure_time_window_seconds": 360,
                    "max_time_seconds": 5400, "max_time_walking_seconds": 5400,
                    "transport_modes": ["WALK"], "geometry_crs": "EPSG:4326"}
        for name, value in expected.items():
            _equal(control.get(name), value, "Independent WALK control " + name)
        _require(not control.get("error"), "Independent WALK control returned an error.")
        rows = control.get("rows")
        _require(isinstance(rows, list) and len(rows) == 1 and isinstance(rows[0], dict),
                 "Independent WALK control must return exactly one raw leg.")
        row = rows[0]
        for name, value in {"from_id": "synthetic_origin", "to_id": "synthetic_destination",
                            "option": 0, "segment": 0, "geometry_nonempty": True, "departure_time": "NaT"}.items():
            _equal(row.get(name), value, "Independent WALK control row " + name)
        _require(_finite(row.get("wait_time_seconds")) and row["wait_time_seconds"] == 0,
                 "Independent WALK control must not contain waiting time.")
        checks.append(_walk(row, references[role], "control_" + role))
    return checks


def _binding(case, option, row, departure, arrival, instances, schedules):
    anchor = datetime(2026, 10, 13)
    matching = [schedule for schedule in schedules.values()
                if schedule["route_id"] == row["route_id"]
                and schedule["stop_ids"] == [row["start_stop_id"], row["end_stop_id"]]
                and anchor + timedelta(seconds=schedule["departures"][0]) == departure
                and anchor + timedelta(seconds=schedule["arrivals"][1]) == arrival]
    _require(len(matching) == 1, "Serialized BUS identity has no unique validated native schedule match.")
    schedule = matching[0]
    instance = instances[schedule["trip_id"]]
    expected = ("TRANSFER_AB", native_oracle.TRANSFER_TIMES[case["id"]][2]) if row["segment"] == 1 else ("TRANSFER_BC", "2026-10-14")
    _equal((instance["original_trip_id"], instance["original_service_date"]), expected,
           "Serialized BUS original trip/service date")
    result = {"option": option, "segment": row["segment"], "identity_basis": IDENTITY_BASIS}
    result.update({name: instance[name] for name in ("original_trip_id", "original_route_id", "original_service_id",
                   "original_service_date", "projected_trip_id", "projected_service_id")})
    result.update({name: schedule[name] for name in ("pattern_index", "trip_index", "service_code")})
    return result


def _option(case, option, rows, instances, schedules, references, endpoint_paths):
    legs = sorted(rows, key=lambda row: row["segment"])
    _equal([(row["segment"], row.get("mode")) for row in legs],
           [(0, "WALK"), (1, "BUS"), (2, "BUS"), (3, "WALK")],
           "Complete WALK/BUS/BUS/WALK option")
    for row in legs:
        for name, value in (("from_id", "synthetic_origin"), ("to_id", "synthetic_destination"), ("geometry_nonempty", True)):
            _equal(row.get(name), value, "Serialized itinerary " + name)
        _require(_finite(row.get("travel_time_seconds"), positive=True)
                 and _finite(row.get("distance_m"), positive=True)
                 and _finite(row.get("wait_time_seconds")), "Malformed serialized duration, distance or waiting time.")
    departures = [_datetime(row.get("departure_time")) for row in legs]
    durations = [row["travel_time_seconds"] for row in legs]
    waits = [row["wait_time_seconds"] for row in legs]
    arrivals = [departure + timedelta(seconds=duration) for departure, duration in zip(departures, durations)]
    civil = _datetime(case["civil_departure"])
    _require(civil <= departures[0] < civil + timedelta(seconds=360),
             "Serialized departure lies outside the reviewed civil query window.")
    _require(waits[0] == 0 and waits[3] == 0, "Serialized endpoint WALK legs contain waiting time.")
    checks = []
    for index, role in ((0, "access"), (3, "egress")):
        checks.append(_walk(legs[index], references[role], "serialized_" + role))
        for name in ("travel_time_seconds", "distance_m", "geometry"):
            _equal(legs[index].get(name), endpoint_paths[role].get(name), "Serialized-to-cached " + role + " " + name)
    bindings = []
    for index, route, start, end, role in ((1, "TRANSFER_ROUTE_AB", "TRANSFER_A", "TRANSFER_B", "bus_ab"),
                                          (2, "TRANSFER_ROUTE_BC", "TRANSFER_B", "TRANSFER_C", "bus_bc")):
        row = legs[index]
        for name, value in (("agency_id", "TRANSFER"), ("route_id", route), ("start_stop_id", start), ("end_stop_id", end)):
            _equal(row.get(name), value, "Serialized BUS " + name)
        _bus_geometry(row, references[role])
        gap = (departures[index] - arrivals[index - 1]).total_seconds()
        _require(gap > 60.0, "Serialized itinerary violates strict 60-second boarding slack.")
        _require(math.isclose(waits[index], gap, rel_tol=0.0, abs_tol=1e-6),
                 "Serialized BUS waiting time differs from chronological waiting.")
        bindings.append(_binding(case, option, row, departures[index], arrivals[index], instances, schedules))
    pad = (departures[3] - arrivals[2]).total_seconds()
    _require(math.isclose(pad, 60.0, rel_tol=0.0, abs_tol=1e-6),
             "Serialized duration accounting lost the pinned 60-second egress pad.")
    elapsed = (arrivals[3] - departures[0]).total_seconds()
    travel, waiting = sum(durations), sum(waits)
    accounted = travel + waiting + pad
    _require(0 < elapsed <= 1800 and math.isclose(elapsed, accounted, rel_tol=0.0, abs_tol=1e-6),
             "Serialized elapsed time exceeds its bound or differs from travel, waiting and egress-pad accounting.")
    account = {"option": option, "elapsed_seconds": elapsed, "travel_seconds": travel,
               "waiting_seconds": waiting, "transfer_wait_seconds": waits[2],
               "physical_transfer_walk_seconds": 0.0, "egress_pad_seconds": pad, "accounted_seconds": accounted}
    return bindings, account, checks


def _itineraries(observed, case, instances, schedules, references, endpoint_paths):
    rows = observed.get("rows")
    _require(isinstance(rows, list), "Missing raw serialized itinerary rows.")
    if not case["expected_trip_ids"]:
        _require(not rows, "A negative calendar/connection control returned a serialized itinerary.")
        return [], [], []
    _require(bool(rows), "The required serialized two-BUS itinerary is missing.")
    groups = {}
    for row in rows:
        _require(isinstance(row, dict) and all(type(row.get(name)) is int and row[name] >= 0 for name in ("option", "segment")),
                 "Malformed or noninteger serialized option/segment identity.")
        groups.setdefault(row["option"], []).append(row)
    bindings, accounting, walks = [], [], []
    for option, legs in sorted(groups.items()):
        identities, account, checks = _option(case, option, legs, instances, schedules, references, endpoint_paths)
        bindings.extend(identities)
        accounting.append(account)
        walks.extend(checks)
    return bindings, accounting, walks


def validate_transfer_itineraries(report: dict) -> list[str]:
    """Recompute acceptance and diagnostics without modifying raw evidence."""
    if not isinstance(report, dict):
        return ["The serialized transfer report must be a dictionary."]
    global_problems, problems, references = [], [], {}
    try:
        _scope(report)
        references = walking_references()
    except (*_VALIDATION_ERRORS, OSError, ET.ParseError) as error:
        global_problems.append(str(error))
    projections = report.get("projections")
    if not isinstance(projections, dict) or set(projections) != {case["id"] for case in CASES}:
        global_problems.append("Expected exactly eight complete transfer projection audits.")
    if not isinstance(projections, dict):
        projections = {}
    observations = report.get("queries")
    if not isinstance(observations, list) or len(observations) != len(CASES):
        global_problems.append("Expected exactly eight serialized transfer observations.")
    if not isinstance(observations, list):
        observations = []
    diagnostics = []
    for index, case in enumerate(CASES):
        local, bindings, accounting, walks = [], [], [], []
        try:
            observed = observations[index] if index < len(observations) else None
            _require(isinstance(observed, dict), "Missing serialized transfer observation.")
            expected = {"id": case["id"], "departure": case["civil_departure"],
                        "departure_time_window_seconds": 360, "max_time_seconds": 1800,
                        "max_time_walking_seconds": 300, "max_public_transport_rides": 2,
                        "transport_modes": ["BUS"], "network_timezone": "Australia/Melbourne", "geometry_crs": "EPSG:4326"}
            for name, value in expected.items():
                _equal(observed.get(name), value, "Serialized transfer query " + name)
            _require(not observed.get("error"), "Serialized transfer query failed: " + str(observed.get("error")))
            instances, schedules, stops = _catalog(observed, projections.get(case["id"]), case)
            _index_and_bounds(observed)
            checks, endpoint_paths = _clock(observed, case, stops, references)
            walks.extend(checks)
            walks.extend(_controls(observed, case, references))
            bindings, accounting, checks = _itineraries(observed, case, instances, schedules, references, endpoint_paths)
            walks.extend(checks)
        except _VALIDATION_ERRORS as error:
            local.append(str(error))
        combined = global_problems + local
        diagnostics.append({"id": case["id"], "status": "failed" if combined else "passed",
                            "options_checked": len(accounting), "bus_legs_checked": len(bindings),
                            "identity_bindings": bindings, "duration_accounting": accounting,
                            "walking_observations": walks, "problem_count": len(combined),
                            "problems": combined[:MAX_PROBLEM_EXAMPLES]})
        problems.extend(case["id"] + ": " + message for message in local)
    report["case_diagnostics"] = diagnostics
    report["cases_passed"] = sum(row["status"] == "passed" for row in diagnostics)
    report["positive_cases_passed"] = sum(row["status"] == "passed" and bool(case["expected_trip_ids"])
                                           for row, case in zip(diagnostics, CASES))
    report["negative_cases_passed"] = sum(row["status"] == "passed" and not case["expected_trip_ids"]
                                           for row, case in zip(diagnostics, CASES))
    return sorted(set(global_problems + problems))
