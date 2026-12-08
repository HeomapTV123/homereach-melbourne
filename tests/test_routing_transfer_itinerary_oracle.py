"""Declared examples and tampering tests; never evidence of a native R5 run.

The frozen fixture projection produces genuine ledger bytes for these tests.
Native schedules, serialized legs, runtime audits and cache snapshots are
separately declared test data. Import and socket guards keep every test local.
"""
from __future__ import annotations

import builtins
from copy import deepcopy
from datetime import datetime, timedelta
from pathlib import Path
import socket
import sys

import pytest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import routing_service_day_projection as projector
import routing_service_day_transfer as source
import routing_transfer_itinerary_oracle as m


CASE_IDS = (
    "mixed_day_transfer", "same_day_transfer", "mixed_remove_first", "mixed_remove_second",
    "mixed_impossible_connection", "same_day_remove_first", "same_day_remove_second",
    "same_day_impossible_connection",
)
CIVIL = "2026-10-14T01:00:00"
ANCHOR = "2026-10-13T00:00:00"
ENGINE_HASH = "d50be106cadd7b636cfc0e209052767d7df570629f79fdf98ecd5cf5d2d89be7"
XML_HASH = "d6244955cb3a5e85fce78833749350bce47cf657b963374c74eb23ab78c64f3c"
SOURCE_HASHES = {
    "r5/regional_task.py": "2cb5729eb461fc66d7e482f833373121e87e8b21cc68f81f46cc4d5ea8be6876",
    "r5/trip_planner.py": "541bcf3ec644bb717195518699ad540d1c448330539e26b1f36cd850ff7674a7",
    "r5/detailed_itineraries.py": "a8f56be6c13c2493ef8d967dd4716d71ca2725c1cd9cc94b64b2b31e4d3c00f0",
    "r5/trip.py": "ae7b1123d35d780cc5c10a407bc61dfb6017f919586259139b68f637422e96a9",
    "r5/trip_leg.py": "1270678a17061467609296084bcf283bd472728729d13680614f839d6a9a31ea",
}
POINTS = {"direct": [[0.0061, 0.018], [0.012, 0.018], [0.018, 0.018], [0.024, 0.018], [0.0299, 0.018]],
          "access": [[0.0061, 0.018], [0.006, 0.018]],
          "transfer_stop": [[0.0179, 0.018], [0.018, 0.018], [0.0181, 0.018]],
          "egress": [[0.03, 0.018], [0.0299, 0.018]],
          "bus_ab": [[0.006, 0.018], [0.012, 0.018], [0.018, 0.018]],
          "bus_bc": [[0.018, 0.018], [0.024, 0.018], [0.03, 0.018]]}


@pytest.fixture(autouse=True)
def prohibit_engine_and_network(monkeypatch):
    original_import = builtins.__import__

    def guarded_import(name, *args, **kwargs):
        if name.split(".")[0] in {"r5py", "jpype", "java", "geopandas", "rasterio"}:
            raise AssertionError("Oracle tests must not import a native routing runtime")
        return original_import(name, *args, **kwargs)

    def guarded_network(*args, **kwargs):
        raise AssertionError("Oracle tests must not open network connections")

    monkeypatch.setattr(builtins, "__import__", guarded_import)
    monkeypatch.setattr(socket, "create_connection", guarded_network)
    monkeypatch.setattr(socket.socket, "connect", guarded_network)


def _line(role):
    return {"type": "LineString", "coordinates": deepcopy(POINTS[role])}


def _catalog(identifier):
    first_date = "20261013" if identifier.startswith("mixed_") else "20261014"
    specs = []
    if not identifier.endswith("remove_first"):
        specs.append(("TRANSFER_AB", "TRANSFER_FIRST", first_date, "TRANSFER_ROUTE_AB", [0, 1], 90300, 90600))
    if not identifier.endswith("remove_second"):
        start, end = (90540, 90840) if identifier.endswith("impossible_connection") else (90900, 91200)
        specs.append(("TRANSFER_BC", "TRANSFER_SECOND", "20261014", "TRANSFER_ROUTE_BC", [1, 2], start, end))
    names = ["TRANSFER_A", "TRANSFER_B", "TRANSFER_C"]
    services, schedules = [], []
    for index, (trip, service, date, route, positions, start, end) in enumerate(specs):
        projected_trip, projected_service = "HRP_" + date + "_" + trip, "HRP_" + date + "_" + service
        services.append({"service_code": index, "service_id": projected_service})
        schedules.append({"pattern_index": index, "trip_index": 0, "service_code": index,
                          "route_id": route, "trip_id": projected_trip, "scoped_trip_id": "test:" + projected_trip,
                          "stop_indices": positions, "stop_ids": [names[i] for i in positions],
                          "arrivals": [start, end], "departures": [start, end], "frequency_based": False})
    return {"services": services, "schedules": schedules,
            "stops": [{"stop_index": i, "stop_id": name, "scoped_stop_id": "test:" + name} for i, name in enumerate(names)]}


def _endpoint_walks():
    return {"costs": {
        "access": [{"mode": "WALK", "stop_index": 0, "stop_id": "TRANSFER_A", "seconds": 12}],
        "egress": [{"mode": "WALK", "stop_index": 2, "stop_id": "TRANSFER_C", "seconds": 12}]},
        "paths": {
        "access": [{"mode": "WALK", "stop_index": 0, "stop_id": "TRANSFER_A", "travel_time_seconds": 12.0,
                    "distance_m": 11.1, "geometry": _line("access")}],
        "egress": [{"mode": "WALK", "stop_index": 2, "stop_id": "TRANSFER_C", "travel_time_seconds": 12.0,
                    "distance_m": 11.254, "geometry": _line("egress")}]}}


def _clock():
    after = {"native_date": "2026-10-13", "from_time": 90000, "to_time": 90360,
             "from_lon": 0.0061, "from_lat": 0.018, "to_lon": 0.0299, "to_lat": 0.018,
             "monte_carlo_draws": 60, "max_trip_duration_minutes": 30, "max_rides": 2,
             "suboptimal_minutes": 5, "walk_speed_mps": 1.0, "reverse_search": False,
             "transit_modes": ["BUS"], "access_modes": ["WALK"], "egress_modes": ["WALK"]}
    before = dict(after, native_date="2026-10-14", from_time=3600, to_time=3960)
    return {"name": "r5py-three-stop-projected-itinerary-clock", "version": 1, "r5py": "1.1.7",
            "source_sha256": deepcopy(SOURCE_HASHES), "civil_departure": CIVIL, "anchor_datetime": ANCHOR,
            "applied": True, "restored": True, "requests_attempted": 1,
            "requests": [{"civil_departure": CIVIL, "python_departure_before": CIVIL,
                          "python_departure_after": ANCHOR, "python_departure_after_routing": ANCHOR,
                          "request_before": before, "request_after": deepcopy(after), "request_after_routing": deepcopy(after),
                          "nonclock_settings_unchanged": True, "request_unchanged_after_routing": True,
                          "native_walking_before": {"max_walk_minutes": 5, "street_time_minutes": 30},
                          "native_walking_after": {"max_walk_minutes": 5, "street_time_minutes": 30},
                          "native_walking_after_routing": {"max_walk_minutes": 5, "street_time_minutes": 30},
                          "endpoint_walks_before": _endpoint_walks(), "endpoint_walks_after_routing": _endpoint_walks(),
                          "endpoint_walks_unchanged_after_routing": True}]}


def _row(segment, mode, departure, travel, wait, distance, role):
    return {"from_id": "synthetic_origin", "to_id": "synthetic_destination", "option": 0,
            "segment": segment, "mode": mode, "departure_time": departure,
            "travel_time_seconds": travel, "wait_time_seconds": wait, "distance_m": distance,
            "geometry_nonempty": True, "geometry": _line(role),
            "agency_id": "TRANSFER" if mode == "BUS" else None,
            "route_id": "TRANSFER_ROUTE_" + ("AB" if segment == 1 else "BC") if mode == "BUS" else None,
            "start_stop_id": "TRANSFER_" + ("A" if segment == 1 else "B") if mode == "BUS" else None,
            "end_stop_id": "TRANSFER_" + ("B" if segment == 1 else "C") if mode == "BUS" else None}


def _rows():
    return [_row(0, "WALK", "2026-10-14T01:00:27", 12.0, 0.0, 11.1, "access"),
            _row(1, "BUS", "2026-10-14T01:05:00", 300.0, 261.0, 1337.1296151324498, "bus_ab"),
            _row(2, "BUS", "2026-10-14T01:15:00", 300.0, 300.0, 1337.1149281634666, "bus_bc"),
            _row(3, "WALK", "2026-10-14T01:21:00", 12.0, 0.0, 11.254, "egress")]


def _controls():
    result = []
    for role, duration, distance in (("direct", 2645.0, 2644.836), ("access", 11.0, 11.23),
                                     ("transfer_stop", 22.0, 22.352), ("egress", 11.0, 11.384)):
        result.append({"id": role, "origin": deepcopy(POINTS[role][0]), "destination": deepcopy(POINTS[role][-1]),
                       "departure": CIVIL, "departure_time_window_seconds": 360, "max_time_seconds": 5400,
                       "max_time_walking_seconds": 5400, "transport_modes": ["WALK"], "geometry_crs": "EPSG:4326",
                       "rows": [_row(0, "WALK", "NaT", duration, 0.0, distance, role)]})
    return result


def _query(identifier):
    catalog = _catalog(identifier)
    transfers = [{"stop_index": i, "stop_id": stop, "transfers": []}
                 for i, stop in enumerate(("TRANSFER_A", "TRANSFER_B", "TRANSFER_C"))]
    return {"id": identifier, "departure": CIVIL, "departure_time_window_seconds": 360,
            "max_time_seconds": 1800, "max_time_walking_seconds": 300, "max_public_transport_rides": 2,
            "transport_modes": ["BUS"], "network_timezone": "Australia/Melbourne", "geometry_crs": "EPSG:4326",
            "rows": _rows() if identifier in CASE_IDS[:2] else [],
            "native_catalog_before": deepcopy(catalog), "native_catalog_after": deepcopy(catalog),
            "active_service_bits": list(range(len(catalog["services"]))),
            "street_transfers_before": deepcopy(transfers), "street_transfers_after": deepcopy(transfers),
            "walking_index": {"name": "homereach_three_stop_transfer_spatial_index", "version": 1,
                "source_sha256": "a" * 64, "engine_sha256": ENGINE_HASH, "fixture_xml_sha256": XML_HASH,
                "vertex_count": 52, "directed_edge_count": 174, "street_pairs": 84, "connector_pairs": 3,
                "graph_sha256_before": "b" * 64, "graph_sha256_after": "b" * 64,
                "linked_stop_vertices": {"TRANSFER_A": 49, "TRANSFER_B": 50, "TRANSFER_C": 51},
                "coverage_before": {"edge_points_checked": 420, "missing_edge_candidates": 3},
                "coverage_after": {"edge_points_checked": 420, "missing_edge_candidates": 0},
                "applied": True, "restored": True, "network_unchanged": True},
            "walking_limits": {"name": "r5py-three-stop-endpoint-walk-bounds", "version": 1, "r5py": "1.1.7",
                "source_sha256": deepcopy(SOURCE_HASHES), "original_access_seconds": 3600, "original_egress_seconds": 3600,
                "scoped_access_seconds": 300, "scoped_egress_seconds": 300, "after_access_seconds": 3600,
                "after_egress_seconds": 3600, "applied": True, "restored": True, "scoped_settings_unchanged": True},
            "clock_alignment": _clock(), "walking_controls": _controls()}


def make_report(tmp_path):
    projections = {}
    for identifier in CASE_IDS:
        original = tmp_path / (identifier + ".zip")
        source.write_gtfs(original, next(case for case in source.CASES if case["id"] == identifier))
        _, audit = projector.prepare_projection(original, fixture_kind="transfer", case_id=identifier)
        projections[identifier] = audit
    planner_hash = {"r5/trip_planner.py": SOURCE_HASHES["r5/trip_planner.py"]}
    return {"status": "completed", "networks_attempted": 8, "queries_attempted": 8, "walking_queries_attempted": 32,
            "itinerary_mode": "isolated_legs", "transit_itinerary_serialization_used": True,
            "native_transit_router_modified": False, "fixed_artificial_access_egress_costs": False,
            "interstop_transfer_model": "unchanged_native_street_transfers", "physical_transfer_model": "same_stop_B_zero_distance",
            "request_source_sha256": {name: SOURCE_HASHES[name] for name in ("r5/regional_task.py", "r5/trip_planner.py")},
            "engine": {"r5py": "1.1.7", "sha256": ENGINE_HASH, "jvm_started": True, "java_version": "21.0.13.1",
                "max_heap_bytes": 1073741824, "classpath_verified": True, "temporary_directory_verified": True,
                "python_routing_jobs": 1, "rasterio_imported": "1.5.2", "default_configuration_files": [],
                "python_guard_scope": "Python file mutations and socket operations; not a Java/native sandbox"},
            "itinerary_adapter": {"name": "r5py-cached-leg-isolation", "version": 1, "r5py": "1.1.7",
                "source_sha256": {name: SOURCE_HASHES[name] for name in ("r5/trip_leg.py", "r5/trip_planner.py", "r5/trip.py")},
                "applied": True, "restored": True, "legs_snapshotted": 8},
            "walking_correction": {
                "origin": {"name": "r5-walk-origin-correction", "version": 1, "r5py": "1.1.7",
                    "source_sha256": deepcopy(planner_hash), "applied": True, "restored": True,
                    "routers_created": 48, "origins_initialized": 48, "reverse_states_rebuilt": 16, "states_registered": 48,
                    "helper_loader_closed": True, "scope": "fresh WALK searches; reverse point-to-point refused",
                    "helper": {"java_source_sha256": "f35f65457ba7dfeb976c50d874ffcbf0be4b4187f8bc55e88e62f31a72a6d5f5",
                        "class_sha256": "093ddfa98e0e22484bdc8fdb533e494b22350784b948109b94dde13742811755",
                        "compiler_java_version": "21.0.13.1", "compiled_in_temporary_workspace": True,
                        "original_jar_sha256": ENGINE_HASH}},
                "geometry": {"name": "r5py-native-split-walking-geometry", "version": 1, "r5py": "1.1.7",
                    "source_sha256": deepcopy(planner_hash), "applied": True, "restored": True,
                    "segments_constructed": 48, "native_costs_preserved": True}},
            "projections": projections, "queries": [_query(identifier) for identifier in CASE_IDS]}


@pytest.fixture(scope="module")
def original_report(tmp_path_factory):
    return make_report(tmp_path_factory.mktemp("transfer-itinerary-oracle"))


@pytest.fixture
def report(original_report):
    return deepcopy(original_report)


def _observed(report, identifier="mixed_day_transfer"):
    return next(row for row in report["queries"] if row["id"] == identifier)


def _entry(report):
    return _observed(report)["clock_alignment"]["requests"][0]


def _failed(report, fragment=None):
    problems = m.validate_transfer_itineraries(report)
    assert problems and report["cases_passed"] < 8, problems
    if fragment:
        assert any(fragment in problem for problem in problems), problems


def test_eight_declared_cases_and_inferred_original_dates_pass_without_mutating_raw_data(report):
    before = deepcopy(report)
    assert m.validate_transfer_itineraries(report) == []
    assert (report["cases_passed"], report["positive_cases_passed"], report["negative_cases_passed"]) == (8, 2, 6)
    assert report["queries"] == before["queries"] and report["projections"] == before["projections"]
    first, second = report["case_diagnostics"][:2]
    assert first["options_checked"] == second["options_checked"] == 1
    assert first["bus_legs_checked"] == second["bus_legs_checked"] == 2
    assert [row["original_service_date"] for row in first["identity_bindings"]] == ["2026-10-13", "2026-10-14"]
    assert [row["original_service_date"] for row in second["identity_bindings"]] == ["2026-10-14", "2026-10-14"]
    assert all(row["identity_basis"] == "inferred_unique_match_to_independently_validated_native_schedule"
               for row in first["identity_bindings"])
    assert first["duration_accounting"][0] == {
        "option": 0, "elapsed_seconds": 1245.0, "travel_seconds": 624.0, "waiting_seconds": 561.0,
        "transfer_wait_seconds": 300.0, "physical_transfer_walk_seconds": 0.0,
        "egress_pad_seconds": 60.0, "accounted_seconds": 1245.0}
    assert len(first["walking_observations"]) == 8
    assert all(len(row["walking_observations"]) == 6 for row in report["case_diagnostics"][2:])


def test_multiple_legitimately_returned_options_are_all_checked_without_fixed_count(report):
    query = _observed(report)
    extra = deepcopy(query["rows"])
    for row in extra:
        row["option"] = 7
    query["rows"].extend(extra)
    assert m.validate_transfer_itineraries(report) == []
    assert report["case_diagnostics"][0]["options_checked"] == 2


@pytest.mark.parametrize("identifier", CASE_IDS[:2])
def test_missing_positive_is_rejected(report, identifier):
    _observed(report, identifier)["rows"] = []
    _failed(report, "required serialized two-BUS itinerary is missing")


@pytest.mark.parametrize("identifier", CASE_IDS[2:])
def test_negative_control_cannot_accept_a_plausible_itinerary(report, identifier):
    _observed(report, identifier)["rows"] = _rows()
    _failed(report, "negative calendar/connection control")


@pytest.mark.parametrize("path,value", [
    (("networks_attempted",), 7), (("queries_attempted",), True), (("walking_queries_attempted",), 31),
    (("itinerary_mode",), "native"), (("transit_itinerary_serialization_used",), False),
    (("native_transit_router_modified",), True), (("fixed_artificial_access_egress_costs",), True),
    (("interstop_transfer_model",), "disabled"), (("physical_transfer_model",), "walking"),
    (("production_correction",), True), (("routing_ready",), True),
    (("engine", "r5py"), "1.1.8"), (("engine", "sha256"), "a" * 64),
    (("engine", "jvm_started"), 1), (("engine", "java_version"), "17.0.1"),
    (("engine", "max_heap_bytes"), 1073741825), (("engine", "classpath_verified"), False),
    (("engine", "temporary_directory_verified"), False), (("engine", "python_routing_jobs"), 2),
    (("engine", "default_configuration_files"), ["user.conf"]), (("engine", "rasterio_imported"), False),
    (("itinerary_adapter", "restored"), False), (("itinerary_adapter", "legs_snapshotted"), 0),
    (("walking_correction", "origin", "helper_loader_closed"), False),
    (("walking_correction", "origin", "helper", "compiled_in_temporary_workspace"), False),
    (("walking_correction", "origin", "helper", "java_source_sha256"), "a" * 64),
    (("walking_correction", "origin", "helper", "class_sha256"), "invalid"),
    (("walking_correction", "origin", "routers_created"), True),
    (("walking_correction", "origin", "restored"), False),
    (("walking_correction", "geometry", "native_costs_preserved"), False),
    (("walking_correction", "geometry", "restored"), False),
    (("walking_correction", "geometry", "segments_constructed"), 0),
])
def test_runtime_correction_and_restoration_gates_cannot_be_bypassed(report, path, value):
    item = report
    for name in path[:-1]:
        item = item[name]
    item[path[-1]] = value
    _failed(report)
    assert report["cases_passed"] == 0


@pytest.mark.parametrize("target", ["request", "isolation", "origin", "geometry", "clock", "bounds"])
def test_reviewed_source_fingerprints_are_required(report, target):
    audits = {"request": report, "isolation": report["itinerary_adapter"],
              "origin": report["walking_correction"]["origin"], "geometry": report["walking_correction"]["geometry"],
              "clock": _observed(report)["clock_alignment"], "bounds": _observed(report)["walking_limits"]}
    key = "request_source_sha256" if target == "request" else "source_sha256"
    audits[target][key]["r5/trip_planner.py"] = "a" * 64
    _failed(report)


@pytest.mark.parametrize("field,value", [("network_timezone", "UTC"), ("geometry_crs", "EPSG:3857"),
    ("max_time_walking_seconds", 3600), ("max_time_seconds", 5400), ("max_public_transport_rides", 1),
    ("departure", "2026-10-13T01:00:00"), ("departure_time_window_seconds", 360.0)])
def test_query_timezone_settings_and_original_civil_clock_are_fixed(report, field, value):
    _observed(report)[field] = value
    _failed(report, "Serialized transfer query")


@pytest.mark.parametrize("change", ["instance_date", "calendar", "missing_schedule", "changed_schedule", "active_bits", "transfers", "after"])
def test_projection_calendar_catalog_and_native_transfer_inventory_are_independent(report, change):
    query = _observed(report)
    if change == "instance_date":
        report["projections"][CASE_IDS[0]]["instances"][0]["original_service_date"] = "2026-10-14"
    elif change == "calendar":
        report["projections"][CASE_IDS[0]]["calendar_decisions"][0]["active"] = True
    elif change == "missing_schedule":
        query["native_catalog_before"]["schedules"].pop()
    elif change == "changed_schedule":
        query["native_catalog_before"]["schedules"][0]["arrivals"][1] += 1
        query["native_catalog_after"] = deepcopy(query["native_catalog_before"])
    elif change == "active_bits":
        query["active_service_bits"] = [False, True]
    elif change == "transfers":
        query["street_transfers_before"][0]["transfers"].append({"to_stop_index": 1, "to_stop_id": "TRANSFER_B", "distance_mm": 1})
    else:
        query["native_catalog_after"]["services"].pop()
    _failed(report)


@pytest.mark.parametrize("field,value", [("vertex_count", 51), ("directed_edge_count", 172), ("connector_pairs", 2),
    ("source_sha256", "INVALID"), ("graph_sha256_after", "c" * 64), ("restored", False), ("network_unchanged", False),
    ("linked_stop_vertices", {"TRANSFER_A": 49, "TRANSFER_B": 49, "TRANSFER_C": 51}),
    ("coverage_after", {"edge_points_checked": 420, "missing_edge_candidates": 1})])
def test_three_stop_graph_index_and_restoration_are_verified(report, field, value):
    _observed(report)["walking_index"][field] = value
    _failed(report, "index")


@pytest.mark.parametrize("field,value", [("r5py", "1.1.8"), ("original_access_seconds", 300),
    ("scoped_egress_seconds", 3600), ("after_access_seconds", 300), ("restored", False), ("scoped_settings_unchanged", False)])
def test_scoped_actual_endpoint_walk_bounds_and_restoration_are_required(report, field, value):
    _observed(report)["walking_limits"][field] = value
    _failed(report, "Endpoint walking bounds")


@pytest.mark.parametrize("change", ["python", "python_after", "native", "native_after", "native_walking", "multiple", "restored", "cache_after"])
def test_clock_alignment_audits_both_time_axes_and_unchanged_cached_walks(report, change):
    audit, entry = _observed(report)["clock_alignment"], _entry(report)
    if change == "python": entry["python_departure_after"] = CIVIL
    elif change == "python_after": entry["python_departure_after_routing"] = CIVIL
    elif change == "native": entry["request_after"]["from_time"] = 3600
    elif change == "native_after": entry["request_after_routing"]["max_rides"] = 1
    elif change == "native_walking": entry["native_walking_after"]["max_walk_minutes"] = 60
    elif change == "multiple": audit["requests"].append(deepcopy(entry))
    elif change == "restored": audit["restored"] = False
    else: entry["endpoint_walks_after_routing"]["paths"]["access"][0]["distance_m"] += 0.01
    _failed(report)


@pytest.mark.parametrize("change", ["extra_stop", "wrong_stop", "bool_index", "cost", "duration", "geometry", "missing_path"])
def test_actual_endpoint_maps_are_checked_even_for_empty_negative_results(report, change):
    query = _observed(report, "mixed_remove_first")
    entry = query["clock_alignment"]["requests"][0]
    walks = entry["endpoint_walks_before"]
    if change == "extra_stop": walks["costs"]["access"].append({"mode": "WALK", "stop_index": 1, "stop_id": "TRANSFER_B", "seconds": 1})
    elif change == "wrong_stop": walks["paths"]["egress"][0]["stop_id"] = "TRANSFER_B"
    elif change == "bool_index": walks["costs"]["access"][0]["stop_index"] = False
    elif change == "cost": walks["costs"]["access"][0]["seconds"] = 301
    elif change == "duration": walks["paths"]["access"][0]["travel_time_seconds"] = 1
    elif change == "geometry": walks["paths"]["access"][0]["geometry"]["coordinates"].reverse()
    else: walks["paths"]["egress"] = []
    entry["endpoint_walks_after_routing"] = deepcopy(walks)
    _failed(report)
    assert report["case_diagnostics"][2]["status"] == "failed"


@pytest.mark.parametrize("change", ["missing", "endpoint", "distance", "duration", "reversed", "off_path", "date", "wait", "mode"])
def test_independent_walking_controls_validate_raw_geometry_and_costs(report, change):
    control = _observed(report)["walking_controls"][1]
    row = control["rows"][0]
    if change == "missing": control["rows"] = []
    elif change == "endpoint": control["destination"] = [0.018, 0.018]
    elif change == "distance": row["distance_m"] = 0.0
    elif change == "duration": row["travel_time_seconds"] = 1.0
    elif change == "reversed": row["geometry"]["coordinates"].reverse()
    elif change == "off_path": row["geometry"]["coordinates"].insert(1, [0.00605, 0.019])
    elif change == "date": row["departure_time"] = CIVIL
    elif change == "wait": row["wait_time_seconds"] = 1.0
    else: row["mode"] = "BUS"
    _failed(report)


@pytest.mark.parametrize("change", ["missing_leg", "duplicate_segment", "mode", "bool_option", "float_segment", "origin",
    "nan", "negative_wait", "wrong_date", "wrong_route", "wrong_stop", "wrong_agency", "wait", "slack", "egress_pad"])
def test_complete_raw_itinerary_identity_chronology_and_accounting_are_required(report, change):
    rows = _observed(report)["rows"]
    if change == "missing_leg": rows.pop(2)
    elif change == "duplicate_segment": rows[2]["segment"] = 1
    elif change == "mode": rows[2]["mode"] = "WALK"
    elif change == "bool_option": rows[0]["option"] = False
    elif change == "float_segment": rows[0]["segment"] = 0.0
    elif change == "origin": rows[0]["from_id"] = "elsewhere"
    elif change == "nan": rows[1]["distance_m"] = float("nan")
    elif change == "negative_wait": rows[1]["wait_time_seconds"] = -1
    elif change == "wrong_date": rows[1]["departure_time"] = "2026-10-13T01:05:00"
    elif change == "wrong_route": rows[1]["route_id"] = "TRANSFER_ROUTE_BC"
    elif change == "wrong_stop": rows[1]["end_stop_id"] = "TRANSFER_C"
    elif change == "wrong_agency": rows[1]["agency_id"] = "OTHER"
    elif change == "wait": rows[2]["wait_time_seconds"] -= 1
    elif change == "slack":
        rows[0]["departure_time"] = "2026-10-14T01:03:48"
        rows[1]["wait_time_seconds"] = 60.0
    else: rows[3]["departure_time"] = "2026-10-14T01:20:59"
    _failed(report)


@pytest.mark.parametrize("change", ["reverse", "endpoints", "off_path", "backtracking", "distance"])
def test_bus_distance_allowance_never_relaxes_forward_path_checks(report, change):
    row = _observed(report)["rows"][1]
    points = row["geometry"]["coordinates"]
    if change == "reverse": points.reverse()
    elif change == "endpoints": points[0] = [0.0061, 0.018]
    elif change == "off_path": points[1][1] = 0.0181
    elif change == "backtracking": points[1:1] = [[0.013, 0.018], [0.012, 0.018]]
    else: row["distance_m"] += 20
    _failed(report, "BUS")


@pytest.mark.parametrize("role,index,field", [("access", 0, "distance_m"), ("egress", 3, "distance_m"),
    ("access", 0, "travel_time_seconds"), ("egress", 3, "geometry")])
def test_serialized_walk_must_equal_cached_path_even_within_independent_tolerance(report, role, index, field):
    row = _observed(report)["rows"][index]
    if field == "geometry":
        row[field]["coordinates"].insert(1, [0.02995, 0.018])
    else:
        row[field] += 0.01
    _failed(report, "Serialized-to-cached " + role)


def test_cached_endpoint_paths_are_distinct_from_standalone_walk_control_costs(report):
    query = _observed(report)
    assert query["rows"][0]["travel_time_seconds"] == 12.0
    assert query["walking_controls"][1]["rows"][0]["travel_time_seconds"] == 11.0
    assert m.validate_transfer_itineraries(report) == []


@pytest.mark.parametrize("change", ["projection", "query", "duplicate", "order", "not_list"])
def test_complete_case_and_projection_inventory_is_required(report, change):
    if change == "projection": report["projections"].pop(CASE_IDS[-1])
    elif change == "query": report["queries"].pop()
    elif change == "duplicate": report["queries"][-1] = deepcopy(report["queries"][0])
    elif change == "order": report["queries"].reverse()
    else: report["queries"] = {}
    _failed(report)


def test_derived_success_diagnostics_are_recomputed_on_replay(report):
    assert m.validate_transfer_itineraries(report) == []
    report["case_diagnostics"][0]["identity_bindings"] = ["forged"]
    report["cases_passed"] = 999
    _observed(report)["rows"][2]["wait_time_seconds"] = 1.0
    _failed(report)
    assert report["case_diagnostics"][0]["identity_bindings"] == []


def test_reference_xml_bytes_are_pinned_independently_of_the_fixture_generator(report, monkeypatch, tmp_path):
    changed = tmp_path / "changed.osm"
    original = m.REFERENCE_XML.read_bytes()
    modified = original.replace(b'lat="0.0180000"', b'lat="0.0190000"', 1)
    assert modified != original
    changed.write_bytes(modified)
    monkeypatch.setattr(m, "REFERENCE_XML", changed)
    _failed(report, "independent street XML fingerprint")


def test_reference_xml_crlf_is_accepted_without_changing_frozen_input(report, monkeypatch, tmp_path):
    copied = tmp_path / "windows.osm"
    copied.write_bytes(m.REFERENCE_XML.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    monkeypatch.setattr(m, "REFERENCE_XML", copied)
    assert m.validate_transfer_itineraries(report) == []


def test_invalid_top_level_type_returns_a_failure():
    assert m.validate_transfer_itineraries([]) == ["The serialized transfer report must be a dictionary."]
