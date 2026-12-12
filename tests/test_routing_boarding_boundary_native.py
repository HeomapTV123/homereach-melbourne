"""Declared schedules and states for the six synthetic boarding boundaries.

No native runtime or committed report is needed. Only the generated timetable
archives and ledger are read from the fixture under test.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import routing_boarding_boundary_fixture as fixture
import routing_boarding_boundary_native as m
import test_routing_interstop_transfer_oracle as declared


GRAPH = "4d88bd70279ddc775dad1081d5f9e7c05ab2928d092438e4ad4b0aadc78b04df"
ANCHOR = datetime(2026, 10, 13)
SECOND_DEPARTURE = {59: 91326, 60: 91327, 61: 91328}


def declared_query(case):
    """Reuse declared four-stop observations with one early and 59 late draws."""
    query = declared._query("mixed_day_transfer" if case["mixed"] else "same_day_transfer")
    query["id"] = case["id"]
    query["walking_index"].update(
        source_sha256="4664edc0955a0f7fe0826a743e78c4658774ac703912e29ae9f11e78ad63a920",
        graph_sha256_before=GRAPH, graph_sha256_after=GRAPH,
        coverage_before={"edge_points_checked": 420, "missing_edge_candidates": 322})
    departure = SECOND_DEPARTURE[case["gap"]]
    prefix = "projected-" + case["id"] + ".gtfs:"
    for name in ("native_catalog_before", "native_catalog_after"):
        catalog = query[name]
        for stop in catalog["stops"]:
            stop["scoped_stop_id"] = prefix + stop["stop_id"]
        for ride in catalog["schedules"]:
            ride["scoped_trip_id"] = prefix + ride["trip_id"]
        catalog["schedules"][1].update(arrivals=[departure, departure + 300], departures=[departure, departure + 300])
    sample = query["native_control"]["samples"][0]
    if case["gap"] == 59:
        sample["chains"] = []
        query["rows"] = []
        return query
    chain = sample["chains"][0]
    chain[3].update(board_time=departure, time=departure + 300)
    chain[4]["time"] = departure + 312
    # Preserve the pinned serializer's original offset and waits in the raw
    # rows even in the equality case where the physical walk must be rejected.
    rows = query["rows"]
    rows[2].update(departure_time="2026-10-14T01:11:00", wait_time_seconds=59.0)
    rows[3].update(departure_time=(ANCHOR + timedelta(seconds=departure)).isoformat(),
                   wait_time_seconds=float(case["gap"] + 1))
    rows[4]["departure_time"] = (ANCHOR + timedelta(seconds=departure + 360)).isoformat()
    return query


def declarations(tmp_path):
    fixture.write_fixtures(tmp_path)
    return [declared_query(case) for case in m.CASES], fixture.read_sidecar(tmp_path)


@pytest.fixture(scope="module")
def ledgers(tmp_path_factory):
    return declarations(tmp_path_factory.mktemp("boarding-ledgers"))[1]


@pytest.fixture(scope="module")
def references():
    return m.four_stop.walking_references()


def _change(record, path, value):
    for key in path[:-1]:
        record = record[key]
    record[path[-1]] = value


def test_cases_are_independent_and_fixed():
    assert [(case["id"], case["gap"], case["mixed"]) for case in m.CASES] == [
        ("mixed_gap_59", 59, True), ("mixed_gap_60", 60, True), ("mixed_gap_61", 61, True),
        ("same_day_gap_59", 59, False), ("same_day_gap_60", 60, False), ("same_day_gap_61", 61, False)]
    for change in ({"id": "mixed_day_transfer"}, {"gap": 60.0}, {"mixed": 1}, {"gap": 59}, {"ok": True}):
        with pytest.raises(ValueError):
            m.service_case(dict(m.CASES[1], **change))


@pytest.mark.parametrize("case", m.CASES, ids=lambda case: case["id"])
def test_independent_native_and_physical_seconds(case, ledgers, references):
    query = declared_query(case)
    projection = ledgers[case["id"]]
    original = deepcopy((query, projection, m.four_stop.TIMES))
    info = m.inspect_case(query, projection, case, references)
    assert (query, projection, m.four_stop.TIMES) == original
    assert info["native_sample_count"] == 60
    assert info["native_departures"] == ([] if case["gap"] == 59 else [90027])
    assert info["native_gap_seconds"] == case["gap"] + 1
    assert info["physical_gap_seconds"] == case["gap"]
    assert len(info["walking_observations"]) == 6
    assert info["transfers"]["INTERSTOP_B_IN", "INTERSTOP_B_OUT"] == 666799
    assert info["walks"] == declared._walks()
    day = "20261013" if case["mixed"] else "20261014"
    assert set(info["instances"]) == {"HRP_" + day + "_INTERSTOP_AB", "HRP_20261014_INTERSTOP_BC"}
    second = info["instances"]["HRP_20261014_INTERSTOP_BC"]
    departure = SECOND_DEPARTURE[case["gap"]]
    assert second["original_departures"] == [departure - 86400, departure + 300 - 86400]
    assert second["projected_departures"] == [departure, departure + 300]
    assert info["schedules"][1, 0]["departures"] == second["projected_departures"]
    control = query["walking_controls"][2]["rows"][0]
    for row in [control, *query["rows"][2:3]]:
        assert row["travel_time_seconds"] == 667.0
        assert row["distance_m"] == 667.059
        assert row["geometry"] == {"type": "LineString", "coordinates": [[0.012, 0.018], [0.018, 0.018]]}


@pytest.mark.parametrize("path", [
    ("source_sha256",), ("source_table_sha256", "stop_times.txt"),
    ("projected_sha256",), ("projected_table_sha256", "stop_times.txt"),
])
def test_reject_valid_fingerprints_from_neighbouring_case(ledgers, references, path):
    projection = deepcopy(ledgers["mixed_gap_60"])
    replacement = ledgers["mixed_gap_61"]
    for field in path:
        replacement = replacement[field]
    _change(projection, path, replacement)
    with pytest.raises(ValueError, match="fingerprints"):
        m.inspect_case(declared_query(m.CASES[1]), projection, m.CASES[1], references)


@pytest.mark.parametrize("path,value", [
    (("schema_version",), True), (("projection_id",), "homereach_interstop_projection_v1"),
    (("anchor_date",), "2026-10-14"), (("timezone",), "UTC"), (("production_ready",), 0),
    (("coverage", "queries", 0, "required_service_dates"), ["2026-10-14"]),
    (("coverage", "lookback_days"), True), (("coverage", "all_required_dates_covered"), 1),
    (("calendar_decisions", 0, "active"), True),
    (("instances", 1, "original_arrivals", 1), 5226),  # Inactive date must still be proved.
    (("instances", 1, "projected_trip_id"), "HRP_20261012_INTERSTOP_BC"),
    (("instances", 2, "active"), 1), (("instances", 2, "original_service_date"), "2026-10-14"),
    (("instances", 5, "projected_departures", 0), 91328),
    (("instances", 5, "civil_arrivals", 1), "2026-10-14T01:27:08"),
    (("instances", 5, "original_stop_ids", 0), "INTERSTOP_B_IN"),
    (("extra",), False),
])
def test_reject_incomplete_or_altered_service_ledger(ledgers, references, path, value):
    projection = deepcopy(ledgers["mixed_gap_60"])
    _change(projection, path, value)
    with pytest.raises(ValueError, match="service ledger"):
        m.inspect_case(declared_query(m.CASES[1]), projection, m.CASES[1], references)


@pytest.mark.parametrize("path,value", [
    (("id",), "same_day_gap_59"), (("error",), ""), (("max_time_seconds",), 1800.0),
    (("departure_time_window_seconds",), 359), (("max_public_transport_rides",), 1),
    (("network_timezone",), "UTC"), (("geometry_crs",), None), (("transport_modes",), ["WALK"]),
    (("active_service_bits",), [False, True]), (("native_control", "active_services"), [0]),
    (("native_control", "request", "from_lon"), 0.006),
    (("native_control", "request_after", "walk_speed_mps"), 1),
    (("native_control", "costs_after", "access", 0, "seconds"), 11),
    (("clock_alignment", "requests", 0, "request_before", "from_time"), 90000),
    (("clock_alignment", "requests", 0, "request_after", "to_time"), 90359),
    (("clock_alignment", "requests", 0, "request_after_routing", "to_lat"), 0.017),
    (("clock_alignment", "requests", 0, "native_walking_after", "max_walk_minutes"), 30),
    (("clock_alignment", "restored"), 1),
    (("walking_limits", "scoped_access_seconds"), 301), (("walking_limits", "after_egress_seconds"), 300),
    (("walking_index", "coverage_before", "missing_edge_candidates"), 321),
    (("walking_index", "coverage_after", "missing_edge_candidates"), False),
    (("walking_index", "source_sha256"), "a" * 64), (("walking_index", "linked_stop_vertices", "INTERSTOP_C"), 48),
    (("walking_controls", 2, "origin"), [0.018, 0.018]),
    (("walking_controls", 2, "rows", 0, "travel_time_seconds"), 666.0),
    (("walking_controls", 2, "rows", 0, "travel_time_seconds"), 668.0),
    (("walking_controls", 2, "rows", 0, "distance_m"), 667.058),
    (("walking_controls", 2, "rows", 0, "geometry", "coordinates", 0, 0), 0.012000001),
    (("walking_controls", 2, "rows", 0, "agency_id"), "INTERSTOP"),
    (("walking_controls", 2, "rows", 0, "unexpected"), 1),
])
def test_no_path_still_requires_exact_requests_graph_and_controls(ledgers, references, path, value):
    case = m.CASES[0]
    query = declared_query(case)
    _change(query, path, value)
    with pytest.raises(ValueError):
        m.inspect_case(query, ledgers[case["id"]], case, references)


@pytest.mark.parametrize("section,path,value", [
    ("native_catalog", ("stops", 1, "scoped_stop_id"), "other:INTERSTOP_B_IN"),
    ("native_catalog", ("schedules", 1, "scoped_trip_id"), "other:HRP_20261014_INTERSTOP_BC"),
    ("native_catalog", ("schedules", 1, "departures", 0), 91380),
    ("native_catalog", ("schedules", 1, "service_code"), 0),
    ("native_catalog", ("schedules", 1, "trip_index"), False),
    ("native_catalog", ("schedules", 1, "unverified_override"), True),
    ("native_catalog", ("services", 1, "service_code"), True),
    ("street_transfers", (1, "transfers", 1, "distance_mm"), 666798),
    ("street_transfers", (1, "transfers", 1, "distance_mm"), 666800),
    ("street_transfers", (1, "transfers", 1, "to_stop_index"), 1),
    ("street_transfers", (2, "transfers"), []),
])
def test_matching_before_and_after_do_not_prove_identity(ledgers, references, section, path, value):
    case = m.CASES[4]
    query = declared_query(case)
    for phase in ("_before", "_after"):
        _change(query[section + phase], path, value)
    with pytest.raises(ValueError):
        m.inspect_case(query, ledgers[case["id"]], case, references)


@pytest.mark.parametrize("position,field,value", [
    (0, "round", False), (0, "time", 90038), (1, "stop", 2), (1, "pattern", False),
    (2, "time", 91267), (2, "stop", 1), (2, "trip", 0),
    (3, "board_time", 91327), (3, "pattern", 0), (3, "board_stop_position", False),
    (4, "egress_mode", None), (4, "time", 91641), (4, "extra", None),
])
def test_reject_corrupt_native_state(ledgers, references, position, field, value):
    case = m.CASES[5]
    query = declared_query(case)
    query["native_control"]["samples"][0]["chains"][0][position][field] = value
    with pytest.raises(ValueError):
        m.inspect_case(query, ledgers[case["id"]], case, references)


def test_first_bus_strict_threshold_and_bijection(ledgers, references):
    case = m.CASES[1]
    query = declared_query(case)
    samples = query["native_control"]["samples"]
    for index, tick in ((1, 90227), (2, 90228)):
        samples[index].update(departure_seconds=tick, derived_civil_departure=(ANCHOR + timedelta(seconds=tick)).isoformat())
    samples[1]["chains"] = deepcopy(samples[0]["chains"])
    samples[1]["chains"][0][0]["time"] = 90239
    assert m.inspect_case(query, ledgers[case["id"]], case, references)["native_departures"] == [90027, 90227]
    samples[2]["chains"] = deepcopy(samples[1]["chains"])
    samples[2]["chains"][0][0]["time"] = 90240  # Exactly 60 seconds before the first bus.
    with pytest.raises(ValueError, match="path count"):
        m.inspect_case(query, ledgers[case["id"]], case, references)
    samples[2]["chains"] = []
    samples[1]["chains"] = []
    with pytest.raises(ValueError, match="path count"):
        m.inspect_case(query, ledgers[case["id"]], case, references)


def test_second_bus_exactly_sixty_native_seconds_must_have_no_chain(ledgers, references):
    case = m.CASES[0]
    query = declared_query(case)
    chain = declared._chain()
    chain[3].update(board_time=91326, time=91626)
    chain[4]["time"] = 91638
    query["native_control"]["samples"][0]["chains"] = [chain]
    with pytest.raises(ValueError, match="path count"):
        m.inspect_case(query, ledgers[case["id"]], case, references)


@pytest.mark.parametrize("mutation", ["short", "duplicate", "reordered", "outside", "misaligned", "extra"])
def test_reject_bad_sample_inventory(ledgers, references, mutation):
    case = m.CASES[3]
    query = declared_query(case)
    samples = query["native_control"]["samples"]
    if mutation == "short":
        samples.pop()
    elif mutation == "duplicate":
        samples[1] = deepcopy(samples[0])
    elif mutation == "reordered":
        samples[1], samples[2] = samples[2], samples[1]
    elif mutation == "outside":
        samples[-1].update(departure_seconds=90360, derived_civil_departure="2026-10-14T01:06:00")
    elif mutation == "misaligned":
        samples[0]["derived_civil_departure"] = "2026-10-13T01:00:27"
    else:
        samples[0]["alternative"] = []
    with pytest.raises(ValueError):
        m.inspect_case(query, ledgers[case["id"]], case, references)
