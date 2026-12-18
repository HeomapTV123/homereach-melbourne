"""Declared observations and adversarial oracle tests, never native evidence.

Original fixture/projection bytes are generated locally. All native schedules,
state chains, cached paths and Python rows are separate synthetic declarations.
The coherent example is hypothetical; the pinned serializer example must fail.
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
import routing_interstop_transfer_fixture as fixture
import routing_interstop_transfer_oracle as m


CASE_IDS = ("mixed_day_transfer", "same_day_transfer", "mixed_remove_first", "mixed_remove_second",
            "mixed_too_short_walk", "same_day_remove_first", "same_day_remove_second", "same_day_too_short_walk")
STOP_IDS = ("INTERSTOP_A", "INTERSTOP_B_IN", "INTERSTOP_B_OUT", "INTERSTOP_C")
CIVIL, ANCHOR = "2026-10-14T01:00:00", "2026-10-13T00:00:00"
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
          "access": [[0.0061, 0.018], [0.006, 0.018]], "transfer": [[0.012, 0.018], [0.018, 0.018]],
          "egress": [[0.03, 0.018], [0.0299, 0.018]], "bus_ab": [[0.006, 0.018], [0.012, 0.018]],
          "bus_bc": [[0.018, 0.018], [0.024, 0.018], [0.03, 0.018]]}


@pytest.fixture(autouse=True)
def prohibit_native_and_network(monkeypatch):
    original_import = builtins.__import__

    def guarded_import(name, *args, **kwargs):
        if name.split(".")[0] in {"r5py", "jpype", "java", "geopandas", "rasterio"}:
            raise AssertionError("Oracle tests must not import a native runtime")
        return original_import(name, *args, **kwargs)

    def guarded_network(*args, **kwargs):
        raise AssertionError("Oracle tests must not use network connections")

    monkeypatch.setattr(builtins, "__import__", guarded_import)
    monkeypatch.setattr(socket, "create_connection", guarded_network)
    monkeypatch.setattr(socket.socket, "connect", guarded_network)


def _line(role):
    return {"type": "LineString", "coordinates": deepcopy(POINTS[role])}


def _request():
    return {"native_date": "2026-10-13", "from_time": 90000, "to_time": 90360,
            "from_lon": 0.0061, "from_lat": 0.018, "to_lon": 0.0299, "to_lat": 0.018,
            "monte_carlo_draws": 60, "max_trip_duration_minutes": 30, "max_rides": 2,
            "suboptimal_minutes": 5, "walk_speed_mps": 1.0, "reverse_search": False,
            "transit_modes": ["BUS"], "access_modes": ["WALK"], "egress_modes": ["WALK"]}


def _catalog(identifier):
    first_day = "20261013" if identifier.startswith("mixed_") else "20261014"
    specs = []
    if not identifier.endswith("remove_first"):
        specs.append(("AB", "FIRST", first_day, [0, 1], 90300, 90600))
    if not identifier.endswith("remove_second"):
        begin, end = (90720, 91020) if identifier.endswith("too_short_walk") else (91380, 91680)
        specs.append(("BC", "SECOND", "20261014", [2, 3], begin, end))
    services, schedules = [], []
    for index, (suffix, service, day, indices, start, end) in enumerate(specs):
        trip, service_id = "HRP_" + day + "_INTERSTOP_" + suffix, "HRP_" + day + "_INTERSTOP_" + service
        services.append({"service_code": index, "service_id": service_id})
        schedules.append({"pattern_index": index, "trip_index": 0, "service_code": index,
            "route_id": "INTERSTOP_ROUTE_" + suffix, "trip_id": trip, "scoped_trip_id": "declared:" + trip,
            "stop_indices": indices, "stop_ids": [STOP_IDS[i] for i in indices],
            "arrivals": [start, end], "departures": [start, end], "frequency_based": False})
    return {"services": services, "schedules": schedules,
            "stops": [{"stop_index": i, "stop_id": stop, "scoped_stop_id": "declared:" + stop} for i, stop in enumerate(STOP_IDS)]}


def _walks():
    result = {"costs": {}, "paths": {}}
    for role, index, distance in (("access", 0, 11.1), ("egress", 3, 11.254)):
        base = {"mode": "WALK", "stop_index": index, "stop_id": STOP_IDS[index]}
        result["costs"][role] = [{**base, "seconds": 12}]
        result["paths"][role] = [{**base, "travel_time_seconds": 12.0, "distance_m": distance, "geometry": _line(role)}]
    return result


def _clock():
    after, before = _request(), dict(_request(), native_date="2026-10-14", from_time=3600, to_time=3960)
    entry = {"civil_departure": CIVIL, "python_departure_before": CIVIL, "python_departure_after": ANCHOR,
             "python_departure_after_routing": ANCHOR, "request_before": before, "request_after": deepcopy(after),
             "request_after_routing": deepcopy(after), "nonclock_settings_unchanged": True,
             "request_unchanged_after_routing": True, "endpoint_walks_unchanged_after_routing": True,
             "endpoint_walks_before": _walks(), "endpoint_walks_after_routing": _walks()}
    for key in ("native_walking_before", "native_walking_after", "native_walking_after_routing"):
        entry[key] = {"max_walk_minutes": 15, "street_time_minutes": 30}
    return {"name": "r5py-four-stop-interstop-projected-itinerary-clock", "version": 1, "r5py": "1.1.7",
            "source_sha256": deepcopy(SOURCE_HASHES), "civil_departure": CIVIL, "anchor_datetime": ANCHOR,
            "applied": True, "restored": True, "requests_attempted": 1, "native_observations": 1, "requests": [entry]}


def _row(segment, mode, departure, travel, wait, distance, role):
    bus = {1: ("AB", "INTERSTOP_A", "INTERSTOP_B_IN"), 3: ("BC", "INTERSTOP_B_OUT", "INTERSTOP_C")}.get(segment)
    return {"from_id": "synthetic_origin", "to_id": "synthetic_destination", "option": 0,
            "segment": segment, "mode": mode, "departure_time": departure, "travel_time_seconds": travel,
            "wait_time_seconds": wait, "distance_m": distance, "geometry_nonempty": True, "geometry": _line(role),
            "agency_id": "INTERSTOP" if mode == "BUS" else None,
            "route_id": "INTERSTOP_ROUTE_" + bus[0] if mode == "BUS" else None,
            "start_stop_id": bus[1] if mode == "BUS" else None, "end_stop_id": bus[2] if mode == "BUS" else None}


def _rows():
    # Hypothetical coherent serialization: transfer starts immediately after AB.
    return [_row(0, "WALK", "2026-10-14T01:00:27", 12.0, 0.0, 11.1, "access"),
            _row(1, "BUS", "2026-10-14T01:05:00", 300.0, 261.0, 668.56, "bus_ab"),
            _row(2, "WALK", "2026-10-14T01:10:00", 667.0, 0.0, 667.059, "transfer"),
            _row(3, "BUS", "2026-10-14T01:23:00", 300.0, 113.0, 1337.114, "bus_bc"),
            _row(4, "WALK", "2026-10-14T01:29:00", 12.0, 0.0, 11.254, "egress")]


def _controls():
    result = []
    for role, duration, distance in (("direct", 2645.0, 2644.836), ("access", 11.0, 11.23),
                                     ("transfer", 667.0, 667.059), ("egress", 11.0, 11.384)):
        result.append({"id": role, "origin": deepcopy(POINTS[role][0]), "destination": deepcopy(POINTS[role][-1]),
                       "departure": CIVIL, "departure_time_window_seconds": 360, "max_time_seconds": 5400,
                       "max_time_walking_seconds": 5400, "transport_modes": ["WALK"], "geometry_crs": "EPSG:4326",
                       "rows": [_row(0, "WALK", "NaT", duration, 0.0, distance, role)]})
    return result


def _transfers(identifier):
    first, second = not identifier.endswith("remove_first"), not identifier.endswith("remove_second")
    targets = [[1] if first else [], ([0] if first else []) + ([2] if second else []), [1] if first else [], []]
    return [{"stop_index": i, "stop_id": STOP_IDS[i], "transfers": [
                {"to_stop_index": j, "to_stop_id": STOP_IDS[j], "distance_mm": 666799} for j in adjacent]}
            for i, adjacent in enumerate(targets)]


def _state(time, stop, *, board=-1, pattern=-1, trip=-1, round_number=0, board_pos=-1, alight_pos=-1, egress=None):
    return {"time": time, "stop": stop, "board_time": board, "pattern": pattern, "trip": trip,
            "round": round_number, "board_stop_position": board_pos, "alight_stop_position": alight_pos,
            "access_mode": "WALK", "egress_mode": egress}


def _chain(sample=90027):
    return [_state(sample + 12, 0),
            _state(90600, 1, board=90300, pattern=0, trip=0, round_number=1, board_pos=0, alight_pos=1),
            _state(91266, 2, round_number=1),
            _state(91680, 3, board=91380, pattern=1, trip=0, round_number=2, board_pos=0, alight_pos=1),
            _state(91692, -1, board=0, board_pos=0, alight_pos=0, egress="WALK")]


def _native(identifier, catalog):
    keys = [90027, *range(90230, 90289)]  # Sixty samples, exactly one feasible departure.
    positive = identifier in CASE_IDS[:2]
    samples = [{"departure_seconds": key, "derived_civil_departure": (datetime(2026, 10, 13) + timedelta(seconds=key)).isoformat(),
                "chains": [_chain(key)] if positive and key == 90027 else []} for key in keys]
    return {"request": _request(), "request_after": _request(), "costs_before": _walks()["costs"],
            "costs_after": _walks()["costs"], "active_services": list(range(len(catalog["services"]))), "samples": samples}


def _query(identifier):
    catalog, transfers = _catalog(identifier), _transfers(identifier)
    return {"id": identifier, "departure": CIVIL, "departure_time_window_seconds": 360,
            "max_time_seconds": 1800, "max_time_walking_seconds": 900, "max_public_transport_rides": 2,
            "transport_modes": ["BUS"], "network_timezone": "Australia/Melbourne", "geometry_crs": "EPSG:4326",
            "rows": _rows() if identifier in CASE_IDS[:2] else [], "walking_controls": _controls(),
            "native_catalog_before": deepcopy(catalog), "native_catalog_after": deepcopy(catalog),
            "active_service_bits": list(range(len(catalog["services"]))),
            "street_transfers_before": deepcopy(transfers), "street_transfers_after": deepcopy(transfers),
            "native_control": _native(identifier, catalog), "clock_alignment": _clock(),
            "walking_index": {"name": "homereach_four_stop_interstop_spatial_index", "version": 1,
                "source_sha256": "a" * 64, "engine_sha256": ENGINE_HASH, "fixture_xml_sha256": XML_HASH,
                "vertex_count": 53, "directed_edge_count": 176, "street_pairs": 84, "connector_pairs": 4,
                "graph_sha256_before": "b" * 64, "graph_sha256_after": "b" * 64,
                "linked_stop_vertices": {name: 49 + i for i, name in enumerate(STOP_IDS)},
                "coverage_before": {"edge_points_checked": 420, "missing_edge_candidates": 3},
                "coverage_after": {"edge_points_checked": 420, "missing_edge_candidates": 0},
                "applied": True, "restored": True, "network_unchanged": True},
            "walking_limits": {"name": "r5py-three-stop-endpoint-walk-bounds", "version": 1, "r5py": "1.1.7",
                "source_sha256": deepcopy(SOURCE_HASHES), "original_access_seconds": 3600, "original_egress_seconds": 3600,
                "scoped_access_seconds": 300, "scoped_egress_seconds": 300, "after_access_seconds": 3600,
                "after_egress_seconds": 3600, "applied": True, "restored": True, "scoped_settings_unchanged": True}}


def make_report(tmp_path):
    projections = {}
    for case in fixture.CASES:
        source = tmp_path / (case["id"] + ".zip")
        fixture.write_gtfs(source, case)
        _, projections[case["id"]] = fixture.prepare_projection(source, case_id=case["id"])
    planner_hash = {"r5/trip_planner.py": SOURCE_HASHES["r5/trip_planner.py"]}
    return {"status": "completed", "networks_attempted": 8, "queries_attempted": 8, "native_queries_attempted": 8,
            "walking_queries_attempted": 32, "itinerary_mode": "isolated_legs", "transit_itinerary_serialization_used": True,
            "native_transit_router_modified": False, "fixed_artificial_access_egress_costs": False,
            "interstop_transfer_model": "unchanged_native_street_transfers",
            "physical_transfer_model": "interstop_B_IN_to_B_OUT_native_street_walk",
            "request_source_sha256": {k: SOURCE_HASHES[k] for k in ("r5/regional_task.py", "r5/trip_planner.py")},
            "transfer_source_sha256": {
                "r5/transfer_leg.py": "36516659d0defcce9f4e59716efa2214e770d75438a020dfc751113432d16ee1",
                "r5/direct_leg.py": "8b25383a67eec7434d37931a2ef5055a03cc21aa6b9d191ffdadaeb6950bad1e",
                "r5/transport_network.py": "bf830fcbec6325e61421449337d2a7d581bb13641bfbf92e841b4f481b2069a1"},
            "engine": {"r5py": "1.1.7", "sha256": ENGINE_HASH, "jvm_started": True, "java_version": "21.0.13.1",
                "max_heap_bytes": 1073741824, "classpath_verified": True, "temporary_directory_verified": True,
                "python_routing_jobs": 1, "rasterio_imported": "1.5.2", "default_configuration_files": [],
                "python_guard_scope": "Python file mutations and socket operations; not a Java/native sandbox"},
            "itinerary_adapter": {"name": "r5py-cached-leg-isolation", "version": 1, "r5py": "1.1.7",
                "source_sha256": {k: SOURCE_HASHES[k] for k in ("r5/trip_leg.py", "r5/trip_planner.py", "r5/trip.py")},
                "applied": True, "restored": True, "legs_snapshotted": 10},
            "walking_correction": {
                "origin": {"name": "r5-walk-origin-correction", "version": 1, "r5py": "1.1.7",
                    "source_sha256": deepcopy(planner_hash), "applied": True, "restored": True,
                    "routers_created": 48, "origins_initialized": 48, "reverse_states_rebuilt": 16, "states_registered": 48,
                    "helper_loader_closed": True, "scope": "fresh WALK searches; reverse point-to-point refused",
                    "helper": {"java_source_sha256": "f35f65457ba7dfeb976c50d874ffcbf0be4b4187f8bc55e88e62f31a72a6d5f5",
                        "class_sha256": "c" * 64, "compiler_java_version": "21.0.13.1", "compiled_in_temporary_workspace": True,
                        "original_jar_sha256": ENGINE_HASH}},
                "geometry": {"name": "r5py-native-split-walking-geometry", "version": 1, "r5py": "1.1.7",
                    "source_sha256": deepcopy(planner_hash), "applied": True, "restored": True,
                    "segments_constructed": 48, "native_costs_preserved": True}},
            "projections": projections, "queries": [_query(identifier) for identifier in CASE_IDS]}


@pytest.fixture(scope="module")
def original_report(tmp_path_factory):
    return make_report(tmp_path_factory.mktemp("interstop-oracle"))


@pytest.fixture
def report(original_report):
    return deepcopy(original_report)


def _observed(report, identifier="mixed_day_transfer"):
    return next(row for row in report["queries"] if row["id"] == identifier)


def _fail(report, fragment=None):
    problems = m.validate_interstop_transfer(report)
    assert problems and report["cases_passed"] < 8
    if fragment:
        assert any(fragment.casefold() in p.casefold() for p in problems), problems


def test_hypothetical_coherent_five_leg_example_passes_without_mutating_raw_evidence(report):
    raw = deepcopy(report)
    assert m.validate_interstop_transfer(report) == []
    assert (report["cases_passed"], report["positive_cases_passed"], report["negative_cases_passed"]) == (8, 2, 6)
    assert report["native_cases_passed"] == report["python_cases_passed"] == 8
    assert report["queries"] == raw["queries"] and report["projections"] == raw["projections"]
    mixed, same = report["case_diagnostics"][:2]
    assert [r["original_service_date"] for r in mixed["identity_bindings"]] == ["2026-10-13", "2026-10-14"]
    assert [r["original_service_date"] for r in same["identity_bindings"]] == ["2026-10-14", "2026-10-14"]
    assert mixed["native_sample_count"] == 60 and mixed["native_path_count"] == mixed["options_checked"] == 1
    assert all(r["native_python_departures_match"] is True for r in report["case_diagnostics"])
    account = mixed["duration_accounting"][0]
    assert account["elapsed_seconds"] == account["accounted_seconds"] == 1725.0
    assert account["native_transfer_seconds"] == 666 and account["physical_transfer_walk_seconds"] == 667.0
    assert account["second_bus_chronological_wait_seconds"] == 113.0
    assert account["egress_pad_seconds"] == 60.0 and account["problems"] == []


def test_pinned_serializer_contradictions_fail_while_native_feasibility_and_raw_totals_remain_visible(report):
    for identifier in CASE_IDS[:2]:
        rows = _observed(report, identifier)["rows"]
        rows[2]["departure_time"], rows[2]["wait_time_seconds"] = "2026-10-14T01:11:00", 59.0
        rows[3]["wait_time_seconds"] = 114.0
    raw = deepcopy(report)
    _fail(report, "strict 60-second boarding slack")
    assert (report["native_cases_passed"], report["python_cases_passed"], report["cases_passed"]) == (8, 6, 6)
    assert report["queries"] == raw["queries"]
    first = report["case_diagnostics"][0]
    assert first["native_status"] == "passed" and first["python_status"] == "failed"
    assert first["options_checked"] == 1 and first["bus_legs_checked"] == 2
    account = first["duration_accounting"][0]
    assert account["raw_sum_matches_elapsed"] is True and account["accounted_minus_elapsed_seconds"] == 60.0
    assert account["reported_minus_chronological_wait_seconds"] == 60.0
    assert [r["wait_minus_gap_seconds"] for r in account["leg_timing"]] == [0.0, -1.0, 61.0]
    assert account["second_bus_chronological_wait_seconds"] == 53.0
    assert len(account["problems"]) == 4


@pytest.mark.parametrize("identifier", CASE_IDS[2:])
def test_each_negative_control_rejects_a_native_path_and_a_python_option(report, identifier):
    observed = _observed(report, identifier)
    observed["native_control"]["samples"][0]["chains"] = [_chain()]
    observed["rows"] = _rows()
    _fail(report)
    diagnostic = next(row for row in report["case_diagnostics"] if row["id"] == identifier)
    assert diagnostic["native_status"] == diagnostic["python_status"] == "failed"


@pytest.mark.parametrize("path,value", [
    (("error",), "post-execution failure"),
    (("native_queries_attempted",), 7), (("queries_attempted",), True), (("walking_queries_attempted",), 31),
    (("physical_transfer_model",), "same_stop_B_zero_distance"), (("fixed_artificial_access_egress_costs",), True),
    (("native_transit_router_modified",), True), (("production_correction",), True), (("routing_ready",), True),
    (("engine", "sha256"), "a" * 64), (("engine", "max_heap_bytes"), 1073741825),
    (("engine", "jvm_started"), 1), (("engine", "java_version"), "17.0.1"),
    (("itinerary_adapter", "restored"), False), (("itinerary_adapter", "legs_snapshotted"), 0),
    (("walking_correction", "origin", "helper_loader_closed"), False),
    (("walking_correction", "geometry", "native_costs_preserved"), False),
    (("transfer_source_sha256", "r5/transfer_leg.py"), "f" * 64),
    (("request_source_sha256", "r5/trip_planner.py"), "f" * 64),
])
def test_runtime_source_and_scope_gates_are_required(report, path, value):
    row = report
    for name in path[:-1]:
        row = row[name]
    row[path[-1]] = value
    _fail(report)
    assert report["native_cases_passed"] == report["python_cases_passed"] == 0


@pytest.mark.parametrize("change", ["source", "source_table", "calendar", "active", "original_date", "projected_clock", "coverage", "missing"])
def test_projection_expectations_are_independent(report, change):
    audit = report["projections"][CASE_IDS[0]]
    if change == "source": audit["source_sha256"] = "a" * 64
    elif change == "source_table": audit["source_table_sha256"]["stops.txt"] = "a" * 64
    elif change == "calendar": audit["projected_table_sha256"]["calendar.txt"] = "a" * 64
    elif change == "active": audit["calendar_decisions"][0]["active"] = True
    elif change == "original_date": audit["instances"][2]["original_service_date"] = "2026-10-14"
    elif change == "projected_clock": audit["instances"][2]["projected_arrivals"][0] += 86400
    elif change == "coverage": audit["coverage"]["max_source_seconds_cap"] = 118020
    else: audit["instances"].pop()
    _fail(report)


@pytest.mark.parametrize("change", ["missing_schedule", "changed_time", "wrong_route", "collapsed_stop", "active_bits", "after"])
def test_complete_native_catalog_cannot_be_forged(report, change):
    observed = _observed(report)
    catalog = observed["native_catalog_before"]
    if change == "missing_schedule": catalog["schedules"].pop()
    elif change == "changed_time": catalog["schedules"][0]["arrivals"][1] += 1
    elif change == "wrong_route": catalog["schedules"][0]["route_id"] = "INTERSTOP_ROUTE_BC"
    elif change == "collapsed_stop": catalog["stops"][2]["stop_id"] = "INTERSTOP_B_IN"
    elif change == "active_bits": observed["active_service_bits"] = [False, True]
    else: observed["native_catalog_after"]["stops"].pop()
    if change != "after": observed["native_catalog_after"] = deepcopy(catalog)
    _fail(report)


@pytest.mark.parametrize("change", ["missing", "zero", "wrong_distance", "wrong_target", "bool_index", "duplicate", "after"])
def test_unchanged_native_transfer_graph_and_distances_are_required(report, change):
    observed = _observed(report)
    edge = observed["street_transfers_before"][1]["transfers"][1]
    if change == "missing": observed["street_transfers_before"][1]["transfers"].pop()
    elif change == "zero": edge["distance_mm"] = 0
    elif change == "wrong_distance": edge["distance_mm"] = 10
    elif change == "wrong_target": edge["to_stop_index"], edge["to_stop_id"] = 3, "INTERSTOP_C"
    elif change == "bool_index": edge["to_stop_index"] = True
    elif change == "duplicate": observed["street_transfers_before"][1]["transfers"].append(deepcopy(edge))
    else: observed["street_transfers_after"][1]["transfers"][1]["distance_mm"] += 1
    if change != "after": observed["street_transfers_after"] = deepcopy(observed["street_transfers_before"])
    _fail(report, "transfer")


@pytest.mark.parametrize("change", ["empty", "short", "duplicate_key", "order", "date", "out_of_window", "missing_feasible", "extra_late", "cost", "request", "active"])
def test_all_native_samples_real_costs_and_requests_are_checked(report, change):
    control = _observed(report)["native_control"]
    if change == "empty": control["samples"] = []
    elif change == "short": control["samples"].pop()
    elif change == "duplicate_key": control["samples"][-1] = deepcopy(control["samples"][-2])
    elif change == "order": control["samples"].reverse()
    elif change == "date": control["samples"][0]["derived_civil_departure"] = "2026-10-13T01:00:27"
    elif change == "out_of_window": control["samples"][0]["departure_seconds"] = 90360
    elif change == "missing_feasible": control["samples"][0]["chains"] = []
    elif change == "extra_late": control["samples"][1]["chains"] = [_chain(90230)]
    elif change == "cost": control["costs_before"]["access"][0]["seconds"] = 11
    elif change == "request": control["request_after"]["walk_speed_mps"] = 2.0
    else: control["active_services"] = [0]
    _fail(report)
    assert report["case_diagnostics"][0]["native_status"] == "failed"
    assert report["case_diagnostics"][0]["python_status"] == "passed"


@pytest.mark.parametrize("state,field,value", [
    (0, "time", 90038), (0, "stop", 1), (0, "round", False),
    (1, "pattern", 1), (1, "board_time", 90301), (1, "time", 90599), (1, "alight_stop_position", 0),
    (2, "time", 91267), (2, "stop", 1), (2, "round", 2), (2, "board_time", 0), (2, "pattern", 0),
    (3, "time", 91679), (3, "round", 1), (3, "access_mode", "CAR"),
    (4, "time", 91752), (4, "egress_mode", None), (4, "round", 2),
])
def test_every_raw_native_state_has_correct_identity_cost_and_chronology(report, state, field, value):
    _observed(report)["native_control"]["samples"][0]["chains"][0][state][field] = value
    _fail(report, "Native")


@pytest.mark.parametrize("target,field,value", [
    ("walking_index", "vertex_count", 52), ("walking_index", "directed_edge_count", 174),
    ("walking_index", "connector_pairs", 3), ("walking_index", "restored", False),
    ("walking_index", "graph_sha256_after", "c" * 64),
    ("walking_limits", "scoped_access_seconds", 900), ("walking_limits", "after_egress_seconds", 300),
    ("clock_alignment", "native_observations", 0), ("clock_alignment", "requests_attempted", 2),
    ("clock_alignment", "restored", False),
])
def test_new_index_reused_endpoint_bounds_and_clock_restoration_are_required(report, target, field, value):
    _observed(report)[target][field] = value
    _fail(report)


@pytest.mark.parametrize("change", ["extra_stop", "wrong_stop", "geometry", "duration", "cost", "after", "native_walk", "python_clock"])
def test_actual_endpoint_caches_are_bounded_and_restored_even_for_negatives(report, change):
    entry = _observed(report, "mixed_remove_first")["clock_alignment"]["requests"][0]
    walks = entry["endpoint_walks_before"]
    if change == "extra_stop": walks["costs"]["access"].append({"mode": "WALK", "stop_index": 1, "stop_id": "INTERSTOP_B_IN", "seconds": 700})
    elif change == "wrong_stop": walks["paths"]["access"][0]["stop_id"] = "INTERSTOP_B_IN"
    elif change == "geometry": walks["paths"]["access"][0]["geometry"]["coordinates"].reverse()
    elif change == "duration": walks["paths"]["egress"][0]["travel_time_seconds"] = 1.0
    elif change == "cost": walks["costs"]["access"][0]["seconds"] = True
    elif change == "after": entry["endpoint_walks_after_routing"]["paths"]["access"][0]["distance_m"] += 0.01
    elif change == "native_walk": entry["native_walking_after_routing"]["max_walk_minutes"] = 5
    else: entry["python_departure_after_routing"] = CIVIL
    if change != "after": entry["endpoint_walks_after_routing"] = deepcopy(walks)
    _fail(report)


@pytest.mark.parametrize("change", ["missing_leg", "same_stop", "no_walk", "bool_option", "duplicate_segment", "nan", "negative_wait", "wrong_date", "wrong_route", "wrong_stop"])
def test_python_complete_leg_structure_identity_and_values_are_required(report, change):
    rows = _observed(report)["rows"]
    if change == "missing_leg": rows.pop(2)
    elif change == "same_stop": rows[3]["start_stop_id"] = "INTERSTOP_B_IN"
    elif change == "no_walk": rows[2]["travel_time_seconds"] = 0.0
    elif change == "bool_option": rows[0]["option"] = False
    elif change == "duplicate_segment": rows[2]["segment"] = 1
    elif change == "nan": rows[1]["distance_m"] = float("nan")
    elif change == "negative_wait": rows[2]["wait_time_seconds"] = -1.0
    elif change == "wrong_date": rows[1]["departure_time"] = "2026-10-13T01:05:00"
    elif change == "wrong_route": rows[3]["route_id"] = "INTERSTOP_ROUTE_AB"
    else: rows[1]["end_stop_id"] = "INTERSTOP_B_OUT"
    _fail(report)
    assert report["case_diagnostics"][0]["native_status"] == "passed"


@pytest.mark.parametrize("segment,change", [(2, "reverse"), (2, "off_path"), (2, "distance"), (2, "duration"),
                                         (1, "backtrack"), (3, "off_path"), (3, "distance")])
def test_transfer_and_bus_geometry_must_follow_independent_forward_paths(report, segment, change):
    row = _observed(report)["rows"][segment]
    points = row["geometry"]["coordinates"]
    if change == "reverse": points.reverse()
    elif change == "off_path": points.insert(1, [0.015, 0.019])
    elif change == "distance": row["distance_m"] += 20
    elif change == "duration": row["travel_time_seconds"] = 1.0
    else: points[1:1] = [[0.010, 0.018], [0.009, 0.018]]
    _fail(report)


@pytest.mark.parametrize("change", ["missing", "duplicate", "different_departure", "subsecond"])
def test_serialized_options_cover_exactly_the_native_feasible_departures(report, change):
    observed = _observed(report)
    if change == "missing": observed["rows"] = []
    elif change == "duplicate":
        extra = deepcopy(observed["rows"])
        for row in extra: row["option"] = 8
        observed["rows"].extend(extra)
    else:
        observed["rows"][0]["departure_time"] = "2026-10-14T01:00:28" if change == "different_departure" else "2026-10-14T01:00:27.500000"
        observed["rows"][1]["wait_time_seconds"] -= 1 if change == "different_departure" else 0.5
    _fail(report)
    assert report["case_diagnostics"][0]["native_status"] == "passed"


def test_two_legitimate_feasible_samples_pass_without_a_fixed_positive_option_count(report):
    observed = _observed(report)
    sample = observed["native_control"]["samples"][1]
    sample.update(departure_seconds=90028, derived_civil_departure="2026-10-14T01:00:28", chains=[_chain(90028)])
    extra = deepcopy(observed["rows"])
    for row in extra: row["option"] = 7
    extra[0]["departure_time"], extra[1]["wait_time_seconds"] = "2026-10-14T01:00:28", 260.0
    observed["rows"].extend(extra)
    assert m.validate_interstop_transfer(report) == []
    diagnostic = report["case_diagnostics"][0]
    assert diagnostic["native_path_count"] == diagnostic["options_checked"] == 2


def test_diagnostics_are_recomputed_and_a_later_option_cannot_escape_validation(report):
    assert m.validate_interstop_transfer(report) == []
    report["case_diagnostics"][0]["native_status"] = "forged"
    report["native_cases_passed"] = 999
    extra = deepcopy(_observed(report)["rows"])
    for row in extra: row["option"] = 9
    extra[2]["wait_time_seconds"] = 50.0
    _observed(report)["rows"].extend(extra)
    _fail(report, "Option 9")
    diagnostic = report["case_diagnostics"][0]
    assert report["native_cases_passed"] == 8 and diagnostic["native_status"] == "passed"
    assert diagnostic["options_checked"] == 2 and len(diagnostic["duration_accounting"]) == 2


@pytest.mark.parametrize("change", ["query", "duplicate", "order", "projection", "not_list"])
def test_complete_case_inventory_is_required(report, change):
    if change == "query": report["queries"].pop()
    elif change == "duplicate": report["queries"][-1] = deepcopy(report["queries"][0])
    elif change == "order": report["queries"].reverse()
    elif change == "projection": report["projections"].pop(CASE_IDS[-1])
    else: report["queries"] = {}
    _fail(report)


def test_reference_xml_is_independent_and_accepts_only_line_ending_normalization(report, monkeypatch, tmp_path):
    path = tmp_path / "reference.osm"
    data = m.REFERENCE_XML.read_bytes().replace(b"\r\n", b"\n")
    path.write_bytes(data.replace(b"\n", b"\r\n"))
    monkeypatch.setattr(m, "REFERENCE_XML", path)
    assert m.validate_interstop_transfer(report) == []
    path.write_bytes(data.replace(b'lat="0.0180000"', b'lat="0.0190000"', 1))
    _fail(report, "independent street XML fingerprint")


def test_oracle_does_not_import_candidate_fixture_or_adapter():
    import ast
    tree = ast.parse(Path(m.__file__).read_text())
    imports = [node for node in ast.walk(tree) if isinstance(node, (ast.Import, ast.ImportFrom))]
    names = [alias.name for node in imports if isinstance(node, ast.Import) for alias in node.names]
    names += [node.module for node in imports if isinstance(node, ast.ImportFrom)]
    assert "routing_interstop_transfer_fixture" not in names
    assert "routing_interstop_transfer_adapter" not in names


def test_invalid_top_level_is_a_failure():
    assert m.validate_interstop_transfer([]) == ["The interstop transfer report must be a dictionary."]
