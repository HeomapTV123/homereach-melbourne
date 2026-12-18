"""Reconstruct the five-stop experiment from original dates and physical paths.

No new fixture, adapter or worker supplies expectations. Native chains remain
observations whose complete identities and clocks are checked independently.
The final choice includes each terminal's own walk and the explicit minute pad.
"""
from __future__ import annotations

from datetime import datetime, timedelta
import hashlib
import json
import math
from pathlib import Path
import xml.etree.ElementTree as ET

import routing_interstop_transfer_oracle as frozen
import routing_interstop_chronology_oracle as chronology


_equal, _require = frozen._equal, frozen._require
ROOT = Path(__file__).resolve().parents[1]
ANCHOR = datetime(2026, 10, 13)
CIVIL = "2026-10-14T01:00:00"
FAMILIES = ("mixed", "same_day")
DESTINATIONS = {"slower": 0.027266, "tied": 0.027270, "faster": 0.027275}
CASE_IDS = tuple(f"{family}_{label}" for family in FAMILIES for label in DESTINATIONS)
STOPS = dict(frozen.STOPS, INTERSTOP_D=(0.024, 0.018))
ORIGIN = (0.0061, 0.018)
SOURCE_DATES = ("2026-10-12", "2026-10-13", "2026-10-14", "2026-10-15")
OFFSETS = (4, 11, 16, 20, 27, 31, 39, 43, 50, 55, 62, 69, 77, 81, 88, 96, 103, 111, 117, 121,
           127, 130, 136, 144, 151, 157, 162, 168, 171, 178, 184, 189, 192, 197, 201, 205, 213, 221,
           229, 233, 241, 247, 254, 257, 263, 267, 270, 276, 282, 288, 296, 301, 305, 312, 320, 327, 334, 342, 349, 357)
# Millimetres on the unchanged 666799-mm D--C street edge, at each query split.
SPLITS = {"slower": 362878, "tied": 363323, "faster": 363878}
GRAPH_SHA256 = "a6881718922f89d3a13372af48a944c0f65f8600d49802f73346ad358dd3c460"
# EPSG:4326 coordinates projected independently to EPSG:32631, in metres.
BUS_DISTANCE_M = {"AB": 668.566647148, "BD": 668.559296242, "BC": 1337.114928164}
# Original and projected archive bytes and canonical table-hash inventories.
# The calendar/clock fields are separately reconstructed below, including all
# inactive instances; accepting an internally consistent altered feed is forbidden.
FINGERPRINTS = {
    "mixed": {
        "source_sha256": "3d6d3ad95f43c9f3a14ddd119be7c8444621f678c069b82c41021506a2762c0a",
        "projected_sha256": "565ebdd57705b9776233c50c86525e2c79e43f1c6b04306cd6f04b1fecd92533",
        "source_table_sha256": "e6552c3c8320514eceb27e382d146ab1a49ee6df72430163911068f1b54f7452",
        "projected_table_sha256": "549bc0dda990b4946a690b43f7e4709a5639b36d6537cb90685aa4fd854ebcd2",
    },
    "same_day": {
        "source_sha256": "c13a908dac196bea1e89218f167a531d37ae9f556b18fcc834de5b20e41c489e",
        "projected_sha256": "575193e4fd7e56188fc8b8821f5281b1d325d782955c84d827ff4609d349b6d7",
        "source_table_sha256": "9be272b4af03651fcf5395f55ffede434c79db845da2b1cd5395a54c1c403621",
        "projected_table_sha256": "dd127548ddb5e86c571d5edac20f22c3c949a2a2bcf258245f51490176a1010d",
    },
}
TOTALS = ("native_samples", "native_options", "candidate_options", "candidate_legs", "added_options",
          "final_options", "no_path_samples", "stop_only_mistakes", "destination_ties", "saved_1_second")
ERRORS = (KeyError, TypeError, ValueError, OverflowError, IndexError, OSError)


def _expect(record, **fields):
    _require(type(record) is dict, "Expected an evidence object.")
    for key, value in fields.items():
        _equal(record[key], value, key)


def _fields(record, fields, label):
    _require(type(record) is dict and set(record) == set(fields), label + " fields changed.")


def _stamp(seconds):
    return (ANCHOR + timedelta(seconds=seconds)).isoformat()


def _projected(identifier, day):
    return "HRP_" + day.replace("-", "") + "_" + identifier


def expected_instances(family):
    """Calculate original, civil and projected clocks on all four source dates."""
    _require(family in FAMILIES, "Unknown service calendar family.")
    first_date = "2026-10-13" if family == "mixed" else "2026-10-14"
    extended = 86400 if family == "mixed" else 0
    declarations = (
        ("AB_EARLY", "AB", "FIRST", (3840 + extended, 4199 + extended), ("A", "B_IN")),
        ("AB_LATE", "AB", "FIRST", (3900 + extended, 4200 + extended), ("A", "B_IN")),
        ("BC_61", "BD", "SECOND", (4928, 5228), ("B_OUT", "D")),
        ("BC_120", "BC", "SECOND", (4987, 5288), ("B_OUT", "C")),
    )
    result = []
    for day in SOURCE_DATES:
        for trip, route, service, times, stops in declarations:
            trip, route, service = "INTERSTOP_" + trip, "INTERSTOP_ROUTE_" + route, "INTERSTOP_" + service
            active = day == (first_date if service == "INTERSTOP_FIRST" else "2026-10-14")
            clocks = [datetime.fromisoformat(day) + timedelta(seconds=second) for second in times]
            projected = [int((clock - ANCHOR).total_seconds()) for clock in clocks] if active else None
            civil = [clock.isoformat() for clock in clocks]
            result.append(dict(original_trip_id=trip, original_route_id=route,
                original_service_id=service, original_service_date=day, active=active,
                projected_trip_id=_projected(trip, day) if active else None,
                projected_service_id=_projected(service, day) if active else None,
                original_stop_ids=["INTERSTOP_" + stop for stop in stops],
                original_arrivals=list(times), original_departures=list(times),
                projected_arrivals=projected, projected_departures=projected,
                civil_arrivals=civil, civil_departures=civil))
    return result


def _calendar(family):
    first_day = "2026-10-13" if family == "mixed" else "2026-10-14"
    return [dict(original_service_id=service, original_service_date=day,
                 calendar_in_range=True, calendar_weekday_active=day == active_day,
                 calendar_exception_type=None, active=day == active_day,
                 projected_service_id=_projected(service, day) if day == active_day else None)
            for day in SOURCE_DATES
            for service, active_day in (("INTERSTOP_FIRST", first_day), ("INTERSTOP_SECOND", "2026-10-14"))]


def _projection(family, ledger):
    _fields(ledger, ("schema_version", "projection_id", "fixture_kind", "case_id", "anchor_date", "timezone",
        "source_dates", "max_source_seconds", "original_source_unchanged", "production_ready", "calendar_decisions",
        "instances", "coverage", "source_sha256", "projected_sha256", "source_table_sha256", "projected_table_sha256"),
        "Original service projection ledger")
    _expect(ledger, schema_version=1, projection_id="homereach_transfer_final_walk_projection_v1",
            fixture_kind="transfer_final_walk", case_id=family, anchor_date="2026-10-13",
            timezone="Australia/Melbourne", source_dates=list(SOURCE_DATES),
            max_source_seconds=90600 if family == "mixed" else 5288,
            original_source_unchanged=True, production_ready=False,
            calendar_decisions=_calendar(family), instances=expected_instances(family))
    coverage = dict(max_source_seconds_cap=90600, lookback_days=1, query_window_seconds=360,
                    max_trip_duration_minutes=40, scope="fixed_non_dst_fixture_dates",
                    all_required_dates_covered=True, queries=[
        dict(id=f"{family}_{label}", civil_departure=CIVIL, latest_arrival="2026-10-14T01:46:00",
             earliest_service_date="2026-10-13", latest_service_date="2026-10-14",
             required_service_dates=["2026-10-13", "2026-10-14"], covered=True)
        for label in DESTINATIONS])
    _equal(ledger["coverage"], coverage, "Original service-date coverage")
    for field in ("source_sha256", "projected_sha256"):
        _equal(ledger[field], FINGERPRINTS[family][field], "Pinned " + field)
    for field in ("source_table_sha256", "projected_table_sha256"):
        _require(frozen.strict._hashes(ledger[field], frozen.strict.MEMBERS), "Incomplete " + field)
        digest = hashlib.sha256(json.dumps(ledger[field], sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        _equal(digest, FINGERPRINTS[family][field], "Pinned table inventory " + field)
    for table in ("agency.txt", "stops.txt", "routes.txt", "shapes.txt"):
        _equal(ledger["source_table_sha256"][table], ledger["projected_table_sha256"][table],
               "Unchanged projected " + table)
    return [ride for ride in expected_instances(family) if ride["active"]]


def _request(longitude):
    return dict(native_date="2026-10-13", from_time=90000, to_time=90360,
                from_lon=0.0061, from_lat=0.018, to_lon=longitude, to_lat=0.018,
                monte_carlo_draws=60, max_trip_duration_minutes=40, max_rides=2,
                suboptimal_minutes=5, walk_speed_mps=1.0, reverse_search=False,
                transit_modes=["BUS"], access_modes=["WALK"], egress_modes=["WALK"])


def _catalog(query, active):
    """Resolve indexes by service identity; observation ordering carries no meaning."""
    before = query["native_catalog_before"]
    _fields(before, ("stops", "services", "schedules"), "Native catalog")
    _equal(query["native_catalog_after"], before, "Unchanged native catalog")
    prefix = "projected-" + query["projection_key"] + ".gtfs:"
    stops = dict(enumerate(STOPS))
    expected_stops = [dict(stop_index=i, stop_id=name, scoped_stop_id=prefix + name) for i, name in stops.items()]
    _equal(sorted(before["stops"], key=lambda row: row["stop_index"]), expected_stops, "All five native stops")
    services = {0: active[0]["projected_service_id"], 1: active[2]["projected_service_id"]}
    _equal(sorted(before["services"], key=lambda row: row["service_code"]),
           [dict(service_code=i, service_id=name) for i, name in services.items()], "Native service dates")
    _equal(sorted(query["active_service_bits"]), [0, 1], "Active service inventory")
    expected = {ride["projected_trip_id"]: ride for ride in active}
    result, seen = {}, set()
    for row in before["schedules"]:
        trip = row["trip_id"]
        _require(trip in expected and trip not in seen, "Unexpected or duplicated native trip identity.")
        ride = expected[trip]
        pattern, index = row["pattern_index"], row["trip_index"]
        _require(type(pattern) is int and type(index) is int and min(pattern, index) >= 0
                 and (pattern, index) not in result, "Ambiguous native schedule index.")
        fixed = dict(pattern_index=pattern, trip_index=index, trip_id=trip, scoped_trip_id=prefix + trip,
            route_id=ride["original_route_id"], service_code=0 if ride in active[:2] else 1,
            stop_ids=ride["original_stop_ids"],
            stop_indices=[next(i for i, name in stops.items() if name == stop) for stop in ride["original_stop_ids"]],
            arrivals=ride["projected_arrivals"], departures=ride["projected_departures"], frequency_based=False)
        _equal(row, fixed, "Complete dated native schedule")
        result[pattern, index] = row
        seen.add(trip)
    _equal(seen, set(expected), "All original active service instances")
    _require(len({row["pattern_index"] for row in result.values()}) == 3,
             "Expected the feeder, D and C route patterns.")
    return stops, result


def _references(longitude):
    raw = frozen.REFERENCE_XML.read_bytes().replace(b"\r\n", b"\n")
    _equal(hashlib.sha256(raw).hexdigest(), frozen.REFERENCE_XML_SHA256, "Independent street XML")
    root = ET.fromstring(raw)
    nodes = {int(node.attrib["id"]): frozen.geometry._point((float(node.attrib["lon"]), float(node.attrib["lat"])))
             for node in root.findall("node")}
    destination = (longitude, 0.018)
    pairs = dict(access=(ORIGIN, STOPS["INTERSTOP_A"]),
                 egress_D=(STOPS["INTERSTOP_D"], destination), egress_C=(STOPS["INTERSTOP_C"], destination),
                 transfer=(STOPS["INTERSTOP_B_IN"], STOPS["INTERSTOP_B_OUT"]), direct=(ORIGIN, destination),
                 bus_AB=(STOPS["INTERSTOP_A"], STOPS["INTERSTOP_B_IN"]),
                 bus_BD=(STOPS["INTERSTOP_B_OUT"], STOPS["INTERSTOP_D"]),
                 bus_BC=(STOPS["INTERSTOP_B_OUT"], STOPS["INTERSTOP_C"]))
    result = {}
    for role, (start, end) in pairs.items():
        path = frozen.geometry._reference_path(root, nodes, start, end)
        distance = frozen.geometry._length(path)
        result[role] = dict(start=list(start), end=list(end), path=[list(point) for point in path],
                            distance_m=distance, length_tolerance_m=max(2.0, 0.002 * distance))
    for stop, point in STOPS.items():
        access = frozen.geometry._length(frozen.geometry._reference_path(root, nodes, ORIGIN, point))
        egress = frozen.geometry._length(frozen.geometry._reference_path(root, nodes, point, destination))
        _require((access < 300) == (stop == "INTERSTOP_A"), "Access bound no longer isolates A.")
        _require((egress < 420) == (stop in {"INTERSTOP_D", "INTERSTOP_C"}), "Egress bound no longer isolates C and D.")
    _require(result["direct"]["distance_m"] > 1200, "A forbidden direct walk became reachable.")
    return result


def _walks(query, label, references):
    walks = query["walks_before"]
    _equal(query["walks_after"], walks, "Unchanged endpoint walking paths")
    _fields(walks, ("costs", "paths"), "Endpoint walking evidence")
    lengths = {"INTERSTOP_A": 11100, "INTERSTOP_D": SPLITS[label], "INTERSTOP_C": 666799 - SPLITS[label]}
    expected_costs, expected_paths = {}, {}
    for role, names in (("access", ("INTERSTOP_A",)), ("egress", ("INTERSTOP_C", "INTERSTOP_D"))):
        _fields(walks["costs"], ("access", "egress"), "Endpoint cost inventory")
        _fields(walks["paths"], ("access", "egress"), "Endpoint geometry inventory")
        costs, paths = [], []
        for stop in names:
            identity = dict(mode="WALK", stop_id=stop, stop_index=list(STOPS).index(stop))
            seconds = math.ceil(lengths[stop] / 1000)
            reference = references["access" if role == "access" else "egress_" + stop[-1]]
            costs.append(dict(identity, seconds=seconds))
            paths.append(dict(identity, travel_time_seconds=float(seconds), distance_m=lengths[stop] / 1000,
                              geometry=dict(type="LineString", coordinates=reference["path"])))
        _equal(sorted(walks["costs"][role], key=lambda row: row["stop_index"]), costs, "Actual " + role + " costs")
        _equal(sorted(walks["paths"][role], key=lambda row: row["stop_index"]), paths, "Complete " + role + " geometry")
        expected_costs[role], expected_paths[role] = costs, paths
    return dict(costs=expected_costs, paths=expected_paths)


def _controls(query, references):
    controls = query["walking_controls"]
    _equal([control["id"] for control in controls], ["access", "egress_D", "egress_C", "transfer", "direct"],
           "Five independent walking controls")
    result = {}
    for control in controls:
        _fields(control, ("id", "origin", "destination", "departure", "departure_time_window_seconds",
                          "max_time_seconds", "max_time_walking_seconds", "transport_modes", "geometry_crs", "rows"),
                "Independent walking control")
        role, reference = control["id"], references[control["id"]]
        _expect(control, origin=reference["start"], destination=reference["end"], departure=CIVIL,
                departure_time_window_seconds=360, max_time_seconds=5400, max_time_walking_seconds=5400,
                transport_modes=["WALK"], geometry_crs="EPSG:4326")
        _require("error" not in control and len(control["rows"]) == 1, "Incomplete independent WALK control.")
        row, = control["rows"]
        _fields(row, chronology.ROW_FIELDS, "Walking control row")
        _expect(row, from_id="synthetic_origin", to_id="synthetic_destination", option=0, segment=0,
                mode="WALK", departure_time="NaT", wait_time_seconds=0.0, geometry_nonempty=True,
                agency_id=None, route_id=None, start_stop_id=None, end_stop_id=None,
                geometry=dict(type="LineString", coordinates=reference["path"]))
        frozen.reviewed._walk(row, reference, "Independent " + role)
        result[role] = row
    _equal(result["transfer"]["travel_time_seconds"], 667.0, "Physical interstop walk")
    return result


def _index(query):
    source = ROOT / "scripts/routing_transfer_final_walk_scopes.py"
    digest = hashlib.sha256(source.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    _equal(query["walking_index"], dict(name="homereach_five_stop_final_walk_spatial_index", version=1,
        source_sha256=digest, engine_sha256=frozen.ENGINE_SHA256,
        fixture_xml_sha256=frozen.REFERENCE_XML_SHA256, vertex_count=54, directed_edge_count=178,
        street_pairs=84, connector_pairs=5, linked_stop_vertices=dict(zip(STOPS, range(49, 54), strict=True)),
        graph_sha256_before=GRAPH_SHA256, graph_sha256_after=GRAPH_SHA256,
        coverage_before=dict(edge_points_checked=420, missing_edge_candidates=322),
        coverage_after=dict(edge_points_checked=420, missing_edge_candidates=0),
        applied=True, restored=True, network_unchanged=True), "Complete five-stop graph and index lifecycle")


def _transfers(query):
    before = query["street_transfers_before"]
    _equal(query["street_transfers_after"], before, "Unchanged native street transfers")
    adjacency = ((1,), (0, 2), (1, 4), (4,), (2, 3))
    _require(type(before) is list and len(before) == 5, "Incomplete native transfer inventory.")
    for row in before:
        index = row["stop_index"]
        _require(type(index) is int and 0 <= index < 5, "Invalid native transfer origin.")
        expected = dict(stop_index=index, stop_id=list(STOPS)[index], transfers=[
            dict(to_stop_index=other, to_stop_id=list(STOPS)[other], distance_mm=666799)
            for other in adjacency[index]])
        _equal(dict(row, transfers=sorted(row["transfers"], key=lambda edge: edge["to_stop_index"])),
               expected, "Native graph transfer lengths")
    _equal(sorted(row["stop_index"] for row in before), list(range(5)), "Unique native transfer origins")


def _clock(query, walks):
    request = _request(query["destination_lon"])
    before = dict(request, native_date="2026-10-14", from_time=3600, to_time=3960)
    _equal(query["clock_alignment"], dict(civil_departure=CIVIL, python_departure_before=CIVIL,
        python_departure_after=ANCHOR.isoformat(), request_before=before, request_after=request,
        nonclock_settings_unchanged=True, request_after_routing=request,
        python_departure_after_routing=ANCHOR.isoformat(), request_unchanged_after_routing=True),
        "Civil and native clock alignment")
    limits = dict(access_limit_seconds=300, egress_limit_seconds=420,
                  native_walking=dict(max_walk_minutes=20, street_time_minutes=40))
    _equal(query["walking_limits"], dict(scope="planner_instance", before=limits, after=limits),
           "Observed per-passenger walking bounds before and after routing")
    control = query["native_control"]
    _fields(control, ("request", "request_after", "costs_before", "costs_after", "active_services", "samples"),
            "Native observations")
    _expect(control, request=request, request_after=request, active_services=[0, 1])
    for phase in ("before", "after"):
        for role in ("access", "egress"):
            _equal(sorted(control["costs_" + phase][role], key=lambda row: row["stop_index"]),
                   walks["costs"][role], "Unchanged native " + role + " costs")


def _native_chain(chain, start, schedules, walks):
    """Match every field, including the unpadded native terminal state."""
    _require(type(chain) is list and len(chain) == 5, "Expected a complete five-state native chain.")
    first = schedules[chain[1]["pattern"], chain[1]["trip"]]
    second = schedules[chain[3]["pattern"], chain[3]["trip"]]
    _equal(first["stop_ids"], ["INTERSTOP_A", "INTERSTOP_B_IN"], "Native feeder corridor")
    _require(second["stop_ids"] in (["INTERSTOP_B_OUT", "INTERSTOP_D"], ["INTERSTOP_B_OUT", "INTERSTOP_C"]),
             "Native onward corridor changed.")
    end = second["stop_indices"][-1]
    egress = next(row["seconds"] for row in walks["costs"]["egress"] if row["stop_index"] == end)
    foot = dict(pattern=-1, trip=-1, board_time=-1, board_stop_position=-1, alight_stop_position=-1,
                access_mode="WALK", egress_mode=None)
    def bus(ride, round_number):
        return dict(time=ride["arrivals"][-1], board_time=ride["departures"][0],
            pattern=ride["pattern_index"], trip=ride["trip_index"], round=round_number,
            stop=ride["stop_indices"][-1], board_stop_position=0, alight_stop_position=1,
            access_mode="WALK", egress_mode=None)
    expected = [dict(foot, time=start + 12, round=0, stop=0), bus(first, 1),
        dict(foot, time=first["arrivals"][-1] + 666, round=1, stop=2), bus(second, 2),
        dict(foot, time=second["arrivals"][-1] + egress, stop=-1, round=0, board_time=0,
             board_stop_position=0, alight_stop_position=0, egress_mode="WALK")]
    _equal(chain, expected, "Every native chain state")
    _require(first["departures"][0] > start + 12 + 60
             and second["departures"][0] > first["arrivals"][-1] + 666 + 60,
             "Native boarding fails the strict minute boundary.")
    _require(12 + 666 + egress <= 1200 and 0 < expected[-1]["time"] - start <= 2400,
             "Native path exceeds its walking or journey limit.")
    return first["scoped_trip_id"], second["scoped_trip_id"]


def feasible_pairs(start, active, egress_seconds):
    """Enumerate from original dated service instances, independent of native choices."""
    result = []
    for first in active[:2]:
        if first["projected_departures"][0] <= start + 12 + 60:
            continue
        for second in active[2:]:
            walk = egress_seconds[second["original_stop_ids"][-1]]
            finish = second["projected_arrivals"][-1] + 60 + walk
            if (second["projected_departures"][0] > first["projected_arrivals"][-1] + 667 + 60
                    and 12 + 667 + walk <= 1200 and finish - start <= 2400):
                result.append((first, second))
    return sorted(result, key=lambda pair: (pair[0]["projected_departures"][0], pair[1]["projected_departures"][0],
                                           pair[0]["projected_trip_id"], pair[1]["projected_trip_id"]))


def _score(pair, egress):
    first, second = pair
    return (second["projected_arrivals"][-1] + 60 + egress[second["original_stop_ids"][-1]],
            first["projected_departures"][0], second["projected_departures"][0],
            first["projected_trip_id"], second["projected_trip_id"])


def _legs(group, option, start, pair, walks, controls, references):
    first, second = pair
    a, b = first["projected_departures"][0], first["projected_arrivals"][-1]
    c, d = second["projected_departures"][0], second["projected_arrivals"][-1]
    end = second["original_stop_ids"][-1]
    access = walks["paths"]["access"][0]
    egress = next(path for path in walks["paths"]["egress"] if path["stop_id"] == end)
    physical = controls["transfer"]
    timings = ((start, 12, 0), (a, b - a, a - start - 12), (b, 667, 0),
               (c, d - c, c - b - 667), (d + 60, egress["travel_time_seconds"], 0))
    for segment, (row, (departure, duration, wait)) in enumerate(zip(group, timings, strict=True)):
        fixed = dict(from_id="synthetic_origin", to_id="synthetic_destination", option=option, segment=segment,
                     departure_time=_stamp(departure), travel_time_seconds=float(duration),
                     wait_time_seconds=float(wait), geometry_nonempty=True)
        if segment % 2 == 0:
            path = {0: access, 2: physical, 4: egress}[segment]
            expected = dict(fixed, mode="WALK", agency_id=None, route_id=None, start_stop_id=None,
                            end_stop_id=None, distance_m=path["distance_m"], geometry=path["geometry"])
        else:
            ride = first if segment == 1 else second
            route = ride["original_route_id"].rsplit("_", 1)[-1]
            reference = references["bus_" + route]
            frozen.reviewed._bus_geometry(row, reference)
            _require(abs(row["distance_m"] - BUS_DISTANCE_M[route]) < 1e-6,
                     "BUS distance differs from its independently projected complete path.")
            expected = dict(fixed, mode="BUS", agency_id="INTERSTOP", route_id=ride["original_route_id"],
                start_stop_id=ride["original_stop_ids"][0], end_stop_id=ride["original_stop_ids"][-1],
                distance_m=row["distance_m"], geometry=dict(type="LineString", coordinates=reference["path"]))
        _equal(row, expected, "Complete candidate leg")
    _require(timings[1][2] > 60 and timings[3][2] > 60, "Candidate boarding is physically infeasible.")
    elapsed = d + 60 + egress["travel_time_seconds"] - start
    _equal(sum(row["travel_time_seconds"] + row["wait_time_seconds"] for row in group) + 60,
           float(elapsed), "Journey accounting with one explicit egress pad")


def _query(query, active):
    _fields(query, ("id", "projection_key", "departure", "destination_lon", "departure_time_window_seconds",
        "max_time_seconds", "max_time_walking_seconds", "max_public_transport_rides", "transport_modes",
        "network_timezone", "geometry_crs", "order_invariant", "native_catalog_before", "native_catalog_after",
        "active_service_bits", "walking_controls", "street_transfers_before", "street_transfers_after", "walking_index",
        "walking_limits", "clock_alignment", "walks_before", "walks_after", "native_control", "rows", "candidates", "decisions"),
        "Transfer final-walk query")
    name = query["id"]
    family, label = name.rsplit("_", 1)
    _expect(query, projection_key=family, departure=CIVIL, destination_lon=DESTINATIONS[label],
            departure_time_window_seconds=360, max_time_seconds=2400, max_time_walking_seconds=1200,
            max_public_transport_rides=2, transport_modes=["BUS"], network_timezone="Australia/Melbourne",
            geometry_crs="EPSG:4326", order_invariant=True)
    _, schedules = _catalog(query, active)
    references = _references(query["destination_lon"])
    walks = _walks(query, label, references)
    controls = _controls(query, references)
    _index(query)
    _transfers(query)
    _clock(query, walks)
    groups = chronology._groups(query["rows"], "Candidate")
    samples = query["native_control"]["samples"]
    _equal([sample["departure_seconds"] for sample in samples], [90000 + offset for offset in OFFSETS],
           "Complete native departure grid")
    egress = {row["stop_id"]: row["seconds"] for row in walks["costs"]["egress"]}
    prefix = "projected-" + family + ".gtfs:"
    candidates, decisions = [], []
    native_count = winners = mistakes = ties = saved = 0
    for sample in samples:
        start = sample["departure_seconds"]
        _fields(sample, ("departure_seconds", "derived_civil_departure", "chains"), "Native sample")
        _equal(sample["derived_civil_departure"], _stamp(start), "Sample original civil departure")
        _require(type(sample["chains"]) is list and len(sample["chains"]) <= 4, "Unbounded native paths.")
        native = {}
        for index, chain in enumerate(sample["chains"]):
            identity = _native_chain(chain, start, schedules, walks)
            _require(identity not in native, "Duplicated native journey identity.")
            native[identity] = index
        pairs = feasible_pairs(start, active, egress)
        first = min((pair[0] for pair in pairs), key=lambda ride: ride["projected_departures"][0], default=None)
        expected_native = {(prefix + first["projected_trip_id"], prefix + second["projected_trip_id"])
                           for second in active[2:]} if first else set()
        _equal(set(native), expected_native, "Complete native paths to both terminal stops")
        native_count += len(native)
        by_pair = {}
        for pair in pairs:
            option = len(candidates)
            _require(option < len(groups), "Missing feasible five-leg candidate.")
            _legs(groups[option], option, start, pair, walks, controls, references)
            ids = tuple(prefix + ride["projected_trip_id"] for ride in pair)
            end = pair[1]["original_stop_ids"][-1]
            candidate = dict(option=option, departure_seconds=start, scoped_trip_ids=list(ids),
                arrival_with_pad=_score(pair, egress)[0], origin="native" if ids in native else "timetable",
                native_path_index=native.get(ids), end_stop_id=end, egress_seconds=egress[end])
            candidates.append(candidate)
            by_pair[ids] = candidate
        if not pairs:
            decisions.append(dict(option=None, departure_seconds=start, scoped_trip_ids=[], arrival_with_pad=None,
                                  origin=None, native_path_index=None, end_stop_id=None, egress_seconds=None))
            continue
        winner = min(pairs, key=lambda pair: _score(pair, egress))
        winner_ids = tuple(prefix + ride["projected_trip_id"] for ride in winner)
        decisions.append(by_pair[winner_ids])
        stop_choice = min(pairs, key=lambda pair: (pair[1]["projected_arrivals"][-1], *_score(pair, egress)[1:]))
        difference = _score(stop_choice, egress)[0] - _score(winner, egress)[0]
        mistakes += int(difference > 0)
        saved += int(difference == 1)
        ends = {pair[1]["original_stop_ids"][-1]: _score(pair, egress)[0] for pair in pairs}
        ties += int(len(ends) > 1 and len(set(ends.values())) == 1)
        winners += 1
    _equal(query["candidates"], candidates, "All ordered candidates and actual native provenance indexes")
    _equal(query["decisions"], decisions, "Destination arrival and deterministic boarding tie breaks")
    _equal(len(groups), len(candidates), "Exactly five legs for every feasible candidate")
    return dict(id=name, native_samples=len(samples), native_options=native_count,
        candidate_options=len(candidates), candidate_legs=5 * len(candidates),
        added_options=len(candidates) - native_count, final_options=winners,
        no_path_samples=len(samples) - winners, stop_only_mistakes=mistakes, destination_ties=ties,
        saved_1_second=saved, d_walk_seconds=egress["INTERSTOP_D"], c_walk_seconds=egress["INTERSTOP_C"],
        d_arrival_with_pad=active[2]["projected_arrivals"][-1] + 60 + egress["INTERSTOP_D"],
        c_arrival_with_pad=active[3]["projected_arrivals"][-1] + 60 + egress["INTERSTOP_C"])


def _scope(report):
    _require(report["status"] in ("completed", "passed") and "error" not in report,
             "Transfer final-walk worker did not complete cleanly.")
    _equal(report.get("problems", []), [], "Worker problems")
    _expect(report, native_queries_attempted=6, networks_attempted=2, walking_queries_attempted=30,
        scenario_copies_attempted=0, controls_read=0, fallback_queries_attempted=0,
        native_transit_router_modified=False, fixed_artificial_access_egress_costs=False,
        explicit_egress_pad_seconds=60, interstop_transfer_model="unchanged_native_street_transfers",
        physical_transfer_model="interstop_B_IN_to_B_OUT_native_street_walk",
        request_source_sha256=frozen.reviewed.REQUEST_SOURCE_SHA256,
        transfer_source_sha256=frozen.TRANSFER_SOURCE_SHA256,
        serializer_source_sha256=chronology.UPSTREAM_SOURCE_SHA256,
        warnings=["The currently loaded GTFS data sets do not define any services on 2026-10-14."])
    if report["status"] == "passed" or "stage" in report:
        _expect(report, status="passed", stage="synthetic_transfer_final_walk", schema_version=1,
            synthetic_fixture_only=True, real_project_datasets_read=0, melbourne_journeys_computed=0,
            routing_ready=False, production_correction=False, date_service_projection_used=True,
            fixed_fixture_walking_correction=True, protected_inputs_unchanged=True,
            temporary_workspace_created=True, temporary_workspace_removed=True,
            input_fingerprints_verified=True, source_fingerprints_verified=True)
    _equal(set(report["projections"]), set(FAMILIES), "Both original service-date ledgers")
    _equal([query["id"] for query in report["queries"]], list(CASE_IDS), "Complete six-query inventory")
    engine = report["engine"]
    _expect(engine, r5py="1.1.7", sha256=frozen.ENGINE_SHA256, jvm_started=True,
            classpath_verified=True, temporary_directory_verified=True, python_routing_jobs=1,
            default_configuration_files=[],
            python_guard_scope="Python file mutations and socket operations; not a Java/native sandbox")
    _require(type(engine["java_version"]) is str and engine["java_version"].startswith("21.")
             and type(engine["max_heap_bytes"]) is int and 0 < engine["max_heap_bytes"] <= 1024 ** 3
             and type(engine["rasterio_imported"]) is str and engine["rasterio_imported"],
             "Invalid JVM, heap or rasterio evidence.")
    frozen.reviewed._global_corrections(report, engine)
    _expect(report["itinerary_adapter"], legs_snapshotted=3900)
    _expect(report["walking_correction"]["origin"], routers_created=48, origins_initialized=48,
            states_registered=54, reverse_states_rebuilt=12)
    _expect(report["walking_correction"]["geometry"], segments_constructed=54)


def validate_transfer_final_walk(report):
    """Recompute diagnostics; neither previous verdicts nor summary counts are trusted."""
    if type(report) is not dict:
        return ["Expected a transfer final-walk report object."]
    diagnostics, problems = [], []
    try:
        _scope(report)
        active = {family: _projection(family, report["projections"][family]) for family in FAMILIES}
        for query in report["queries"]:
            diagnostics.append(_query(query, active[query["projection_key"]]))
    except ERRORS as error:
        problems.append("Transfer final-walk validation failed. " + str(error))
    report.update(transfer_final_walk_verified=not problems, cases_passed=len(diagnostics),
                  case_diagnostics=diagnostics)
    for field in TOTALS:
        report[field] = sum(case[field] for case in diagnostics)
    return problems
