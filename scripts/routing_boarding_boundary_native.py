"""Validate six fixed boarding boundaries independently of fixture generation.

The earlier four-stop validator owns the street graph, clock, endpoint and
state-chain rules. Here both services are active in every case. The second
bus has its own three new schedules. A missing chain is valid only when the
actual native gap or the access time rules out boarding.
"""
from __future__ import annotations

from datetime import datetime, timedelta
import hashlib
import json

from routing_interstop_chronology_oracle import ROW_FIELDS
import routing_interstop_transfer_oracle as four_stop


# Original seconds from Wednesday midnight at B_OUT and C. In particular,
# derive neither bus time from the observed walking cost nor from the case name.
_SECOND_BUS = {59: (4926, 5226), 60: (4927, 5227), 61: (4928, 5228)}
CASES = tuple({"id": f"{family}_gap_{gap}", "gap": gap, "mixed": mixed}
              for family, mixed in (("mixed", True), ("same_day", False))
              for gap in _SECOND_BUS)

# Independently reconstructed from the two literal CSV timetables per case.
# Each digest binds both archive hashes and every member hash in the four
# fields below, encoded as compact, sorted JSON. A valid-looking digest from
# a different case or an unreviewed projected table must never substitute.
_MANIFEST_FIELDS = ("source_sha256", "source_table_sha256", "projected_sha256", "projected_table_sha256")
_MANIFEST_SHA256 = {
    "mixed_gap_59": "b7205a9e35bcce3943efc3b70fa8866cb7794abe593e05badf307c960b566708",
    "mixed_gap_60": "6b2fca6c050eeb6578fcec4da9c74887dc1745f2940d40044e917bb84ea2e9ec",
    "mixed_gap_61": "3e96e8b6d3d10bc7585af5c7dd85f01b43263ade7299e36e505b5c0c55ec58df",
    "same_day_gap_59": "20535641cac43556c8f3ac11af05586d206433dccb2a1228d6f397e5d1edfeaa",
    "same_day_gap_60": "abecb80c376121faee6cfe240302526d04b75b3a40bfbcdaa6555a692c17f3df",
    "same_day_gap_61": "a5faf7196c3d38851a6c8d902ef16db5d93645d100fbc313db13392620408f0f",
}
_GRAPH_SHA256 = "4d88bd70279ddc775dad1081d5f9e7c05ab2928d092438e4ad4b0aadc78b04df"
_GRAPH_SOURCE_SHA256 = "4664edc0955a0f7fe0826a743e78c4658774ac703912e29ae9f11e78ad63a920"
_equal = four_stop._equal
_require = four_stop._require


def service_case(case):
    """Select only the existing two-service calendar and transfer topology."""
    _require(any(four_stop.strict._equal(case, expected) for expected in CASES),
             "Unknown or altered boarding boundary case.")
    return {"id": "mixed_day_transfer" if case["mixed"] else "same_day_transfer"}


def _instances(calendar, times):
    # Reuse the fixed first ride and date decisions. Replace *every* second
    # ride clock, including those for inactive dates in the complete ledger.
    rows = four_stop.expected_instances(calendar)
    for row in rows:
        if row["original_trip_id"] == "INTERSTOP_BC":
            day = datetime.fromisoformat(row["original_service_date"])
            for field in ("arrivals", "departures"):
                row["original_" + field] = list(times)
                row["civil_" + field] = [(day + timedelta(seconds=t)).isoformat() for t in times]
                row["projected_" + field] = [86400 + t for t in times] if row["active"] else None
    return rows


def _projection(projection, case, calendar):
    _require(type(projection) is dict, "Missing boarding boundary projection.")
    hashes = {field: projection.get(field) for field in _MANIFEST_FIELDS}
    canonical = json.dumps(hashes, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    _equal(hashlib.sha256(canonical).hexdigest(), _MANIFEST_SHA256[case["id"]],
           "Source and projected timetable archive/table fingerprints")
    times = _SECOND_BUS[case["gap"]]
    instances = _instances(calendar, times)
    coverage = {
        "max_source_seconds_cap": 90600, "lookback_days": 1, "query_window_seconds": 360,
        "max_trip_duration_minutes": 30, "scope": "fixed_non_dst_fixture_dates",
        "all_required_dates_covered": True,
        "queries": [{"id": case["id"], "civil_departure": four_stop.CIVIL,
                     "latest_arrival": "2026-10-14T01:36:00", "earliest_service_date": "2026-10-13",
                     "latest_service_date": "2026-10-14", "required_service_dates": ["2026-10-13", "2026-10-14"],
                     "covered": True}],
    }
    _equal(projection, {
        **hashes, "schema_version": 1, "projection_id": "homereach_boarding_boundary_projection_v1",
        "fixture_kind": "boarding_boundary", "case_id": case["id"], "anchor_date": "2026-10-13",
        "timezone": "Australia/Melbourne", "source_dates": list(four_stop.SOURCE_DATES),
        "max_source_seconds": 90600 if case["mixed"] else times[1],
        "calendar_decisions": four_stop.expected_decisions(calendar), "instances": instances,
        "coverage": coverage, "original_source_unchanged": True, "production_ready": False,
    }, "Complete boarding boundary projection and service ledger")
    return {row["projected_trip_id"]: row for row in instances if row["active"]}


def _fields(record, names, label):
    _require(type(record) is dict and set(record) == set(names), "Missing or unexpected " + label + " fields.")


def _catalog(observed, instances, case):
    services, stops, schedules = four_stop._catalog(observed, instances)
    catalog = observed["native_catalog_before"]
    prefix = "projected-" + case["id"] + ".gtfs:"
    for row in catalog["services"]:
        _fields(row, ("service_code", "service_id"), "native service")
    for row in catalog["stops"]:
        _fields(row, ("stop_index", "stop_id", "scoped_stop_id"), "native stop")
        _equal(row["scoped_stop_id"], prefix + row["stop_id"], "Native stop feed")
    for row in schedules.values():
        _fields(row, ("pattern_index", "trip_index", "route_id", "trip_id", "scoped_trip_id",
                      "service_code", "stop_indices", "stop_ids", "arrivals", "departures",
                      "frequency_based"), "native schedule")
        _equal(row["scoped_trip_id"], prefix + row["trip_id"], "Native trip feed")
    return services, stops, schedules


def _walking_schema(observed):
    """Reject extra or omitted fields in the otherwise reusable walking audits."""
    common = ("name", "version", "source_sha256", "applied", "restored")
    _fields(observed["walking_index"], (*common, "engine_sha256", "fixture_xml_sha256", "vertex_count",
            "directed_edge_count", "street_pairs", "connector_pairs", "linked_stop_vertices", "graph_sha256_before",
            "graph_sha256_after", "coverage_before", "coverage_after", "network_unchanged"), "walking index")
    _fields(observed["walking_limits"], (*common, "r5py", "original_access_seconds", "original_egress_seconds",
            "scoped_access_seconds", "scoped_egress_seconds", "after_access_seconds", "after_egress_seconds",
            "scoped_settings_unchanged"), "walking limits")
    clock = observed["clock_alignment"]
    _fields(clock, (*common, "r5py", "civil_departure", "anchor_datetime", "requests_attempted",
                    "native_observations", "requests"), "clock alignment")
    _fields(clock["requests"][0], ("civil_departure", "python_departure_before", "python_departure_after",
            "python_departure_after_routing", "request_before", "request_after", "request_after_routing",
            "nonclock_settings_unchanged", "request_unchanged_after_routing", "native_walking_before",
            "native_walking_after", "native_walking_after_routing", "endpoint_walks_before",
            "endpoint_walks_after_routing", "endpoint_walks_unchanged_after_routing"), "clock request")


def _walking(observed, stops, calendar, references):
    transfers = four_stop._transfers(observed, calendar, stops, references)
    for row in observed["street_transfers_before"]:
        _fields(row, ("stop_index", "stop_id", "transfers"), "native transfer")
        for edge in row["transfers"]:
            _fields(edge, ("to_stop_index", "to_stop_id", "distance_mm"), "native transfer edge")
            _equal(edge["distance_mm"], 666799, "Fixed native street distance in millimetres")
    four_stop._index_and_bounds(observed)
    index = observed["walking_index"]
    _equal(index["source_sha256"], _GRAPH_SOURCE_SHA256, "Frozen walking index source")
    _equal(index["graph_sha256_before"], _GRAPH_SHA256, "Frozen four-stop graph")
    _equal(index["linked_stop_vertices"], {name: 49 + i for i, name in enumerate(four_stop.STOPS)},
           "Frozen four-stop connectors")
    _equal(index.get("coverage_before"), {"edge_points_checked": 420, "missing_edge_candidates": 322},
           "Original spatial index coverage")
    checks, walks = four_stop._clock(observed, stops, references)
    _walking_schema(observed)
    checks.extend(four_stop._controls(observed, references))
    for control in observed["walking_controls"]:
        _fields(control, ("id", "origin", "destination", "departure", "departure_time_window_seconds",
                          "max_time_seconds", "max_time_walking_seconds", "transport_modes", "rows",
                          "geometry_crs"), "WALK control")
        leg = control["rows"][0]
        _fields(leg, ROW_FIELDS, "WALK control leg")
        for field in ("agency_id", "route_id", "start_stop_id", "end_stop_id"):
            _require(field in leg and leg[field] is None, "WALK control carries invalid transit identity.")
        _equal(leg["geometry"], {"type": "LineString", "coordinates": references[control["id"]]["path"]},
               "Independent street geometry")
    for role in ("access", "egress"):
        cost, path = walks["costs"][role][0], walks["paths"][role][0]
        identity = ("mode", "stop_index", "stop_id")
        _fields(cost, (*identity, "seconds"), "cached endpoint cost")
        _fields(path, (*identity, "travel_time_seconds", "distance_m", "geometry"), "cached endpoint path")
        _equal(cost["seconds"], 12, "Cached endpoint seconds")
        _equal(path["travel_time_seconds"], 12.0, "Cached endpoint duration")
        _equal(path["geometry"], {"type": "LineString", "coordinates": references[role]["path"]},
               "Cached endpoint geometry")
    transfer = observed["walking_controls"][2]["rows"][0]
    _equal(transfer["travel_time_seconds"], 667.0, "Independent B_IN to B_OUT duration")
    _equal(transfer["distance_m"], 667.059, "Independent B_IN to B_OUT distance")
    return transfers, walks, checks, int(transfer["travel_time_seconds"])


def _native_schema(native):
    _fields(native, ("request", "request_after", "costs_before", "costs_after", "active_services", "samples"),
            "native observation")
    for sample in native["samples"]:
        _fields(sample, ("departure_seconds", "derived_civil_departure", "chains"), "native sample")
        for chain in sample["chains"]:
            for state in chain:
                _fields(state, (*four_stop.strict.STATE_INTS, "access_mode", "egress_mode"), "native state")


def inspect_case(observed, projection, case, references):
    """Prove the timetable, walking and native decisions before Python acceptance."""
    calendar = service_case(case)
    _require(type(observed) is dict and "error" not in observed, "Missing or failed boarding boundary query.")
    expected = {
        "id": case["id"], "departure": four_stop.CIVIL, "departure_time_window_seconds": 360,
        "max_time_seconds": 1800, "max_time_walking_seconds": 900, "max_public_transport_rides": 2,
        "transport_modes": ["BUS"], "network_timezone": "Australia/Melbourne", "geometry_crs": "EPSG:4326",
    }
    for field, value in expected.items():
        _equal(observed.get(field), value, "Boarding boundary query " + field)
    fields = set(expected) | {"walking_controls", "native_catalog_before", "native_catalog_after",
        "street_transfers_before", "street_transfers_after", "active_service_bits", "walking_index",
        "walking_limits", "clock_alignment", "native_control", "rows"}
    _fields(observed, fields | ({"boarding_assessment"} & observed.keys()), "boarding query")
    instances = _projection(projection, case, calendar)
    services, stops, schedules = _catalog(observed, instances, case)
    transfers, walks, checks, physical_seconds = _walking(observed, stops, calendar, references)

    # The projected catalog proves both schedule times. The independent WALK
    # control also exists in the no-path cases, where no Python leg can supply it.
    by_route = {s["route_id"]: s for s in schedules.values()}
    interval = (by_route["INTERSTOP_ROUTE_BC"]["departures"][0]
                - by_route["INTERSTOP_ROUTE_AB"]["arrivals"][1])
    native_gap = interval - transfers["INTERSTOP_B_IN", "INTERSTOP_B_OUT"] // 1000
    physical_gap = interval - physical_seconds
    _equal((native_gap, physical_gap), (case["gap"] + 1, case["gap"]), "Boarding gap pair")
    # The reused chain checker consults the earlier case ID only for the
    # original first service date. It checks the actual new catalog clocks.
    rides = ["INTERSTOP_AB", "INTERSTOP_BC"] if native_gap > 60 else []
    samples, departures = four_stop._native(
        observed, dict(calendar, expected_trip_ids=rides), stops, schedules, instances, services, walks, transfers)
    _native_schema(observed["native_control"])
    return {"instances": instances, "schedules": schedules, "walks": walks, "transfers": transfers,
            "walking_observations": checks, "native_departures": departures, "native_gap_seconds": native_gap,
            "physical_gap_seconds": physical_gap, "native_sample_count": samples}
