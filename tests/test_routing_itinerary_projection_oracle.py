"""Declared serialized examples and mutations, not evidence of engine execution."""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta
from pathlib import Path
import sys

import pytest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import routing_itinerary_projection_oracle as m
import routing_service_day_fixture as source
import routing_service_day_projection as projector


# Independent native declarations; no production oracle/generator supplies them.
SCHEDULES = (
    ("SD_TRIP_DAY", "SD_TUESDAY", "20261013", "SD_DAY", 29100, 29400),
    ("SD_TRIP_CROSS", "SD_TUESDAY", "20261013", "SD_CROSS_MIDNIGHT", 86280, 86580),
    ("SD_TRIP_24", "SD_TUESDAY", "20261013", "SD_AFTER_24", 87300, 87600),
    ("SD_TRIP_25", "SD_TUESDAY", "20261013", "SD_AFTER_25", 90300, 90600),
    ("SD_TRIP_32", "SD_TUESDAY", "20261013", "SD_AFTER_32", 117720, 118020),
    ("SD_TRIP_ADDED_DAY", "SD_ADDED", "20261013", "SD_ADDED_DAY", 36300, 36600),
    ("SD_TRIP_ADDED", "SD_ADDED", "20261013", "SD_ADDED", 93900, 94200),
    ("SD_TRIP_WEDNESDAY", "SD_WEDNESDAY", "20261014", "SD_WEDNESDAY", 119100, 119400),
)
CASES = (
    ("daytime_control", "2026-10-13T08:00:00", "SD_DAY", "2026-10-13T08:05:00"),
    ("next_date_daytime_control", "2026-10-14T09:00:00", "SD_WEDNESDAY", "2026-10-14T09:05:00"),
    ("daytime_calendar_addition", "2026-10-13T10:00:00", "SD_ADDED_DAY", "2026-10-13T10:05:00"),
    ("daytime_calendar_removal", "2026-10-13T11:00:00", None, None),
    ("midnight_crossing", "2026-10-13T23:50:00", "SD_CROSS_MIDNIGHT", "2026-10-13T23:58:00"),
    ("previous_service_24h", "2026-10-14T00:10:00", "SD_AFTER_24", "2026-10-14T00:15:00"),
    ("previous_service_25h", "2026-10-14T01:00:00", "SD_AFTER_25", "2026-10-14T01:05:00"),
    ("previous_service_32h", "2026-10-14T08:37:00", "SD_AFTER_32", "2026-10-14T08:42:00"),
    ("calendar_addition", "2026-10-14T02:00:00", "SD_ADDED", "2026-10-14T02:05:00"),
    ("calendar_removal", "2026-10-14T03:00:00", None, None),
    ("same_date_must_not_wrap", "2026-10-13T01:00:00", None, None),
    ("inactive_date", "2026-10-15T01:00:00", None, None),
)
SOURCE_HASHES = {
    "r5/regional_task.py": "2cb5729eb461fc66d7e482f833373121e87e8b21cc68f81f46cc4d5ea8be6876",
    "r5/trip_planner.py": "541bcf3ec644bb717195518699ad540d1c448330539e26b1f36cd850ff7674a7",
    "r5/detailed_itineraries.py": "a8f56be6c13c2493ef8d967dd4716d71ca2725c1cd9cc94b64b2b31e4d3c00f0",
    "r5/trip.py": "ae7b1123d35d780cc5c10a407bc61dfb6017f919586259139b68f637422e96a9",
    "r5/trip_leg.py": "1270678a17061467609296084bcf283bd472728729d13680614f839d6a9a31ea",
}


def _catalog():
    services, schedules = [], []
    for index, (trip, service, day, route, start, end) in enumerate(SCHEDULES):
        projected_service = "HRP_" + day + "_" + service
        if projected_service not in [item["service_id"] for item in services]:
            services.append({"service_code": len(services), "service_id": projected_service})
        code = next(item["service_code"] for item in services if item["service_id"] == projected_service)
        projected_trip = "HRP_" + day + "_" + trip
        schedules.append({"pattern_index": index, "trip_index": 0, "service_code": code,
                          "route_id": route, "trip_id": projected_trip,
                          "scoped_trip_id": "test:" + projected_trip,
                          "stop_indices": [0, 1], "stop_ids": ["SMOKE_WEST", "SMOKE_EAST"],
                          "arrivals": [start, end], "departures": [start, end], "frequency_based": False})
    return {"services": services, "schedules": schedules,
            "stops": [{"stop_index": i, "stop_id": stop, "scoped_stop_id": "test:" + stop}
                      for i, stop in enumerate(("SMOKE_WEST", "SMOKE_EAST"))]}


def _clock(civil):
    instant = datetime.fromisoformat(civil)
    offset = int((instant - datetime(2026, 10, 13)).total_seconds())
    request = {"native_date": "2026-10-13", "from_time": offset, "to_time": offset + 360,
               "from_lon": 0.0061, "from_lat": 0.018, "to_lon": 0.0299, "to_lat": 0.018,
               "monte_carlo_draws": 60, "max_trip_duration_minutes": 20,
               "max_rides": 1, "suboptimal_minutes": 5, "walk_speed_mps": 1.0,
               "reverse_search": False, "transit_modes": ["BUS"],
               "access_modes": ["WALK"], "egress_modes": ["WALK"]}
    clock = instant.hour * 3600 + instant.minute * 60
    before = dict(request, native_date=instant.date().isoformat(), from_time=clock, to_time=clock + 360)
    return {"name": "r5py-projected-itinerary-clock", "version": 1, "r5py": "1.1.7",
            "source_sha256": deepcopy(SOURCE_HASHES), "civil_departure": civil,
            "anchor_datetime": "2026-10-13T00:00:00", "applied": True, "restored": True,
            "requests_attempted": 1,
            "requests": [{"civil_departure": civil, "python_departure_before": civil,
                          "python_departure_after": "2026-10-13T00:00:00",
                          "python_departure_after_routing": "2026-10-13T00:00:00",
                          "request_before": before, "request_after": deepcopy(request),
                          "request_after_routing": deepcopy(request),
                          "nonclock_settings_unchanged": True, "request_unchanged_after_routing": True}]}


def _rows(civil, route, bus_departure):
    if route is None:
        return []
    query, bus = datetime.fromisoformat(civil), datetime.fromisoformat(bus_departure)
    rows = []
    for segment, mode, departure, travel, wait, distance in (
        (0, "WALK", query, 12.0, 0.0, 11.1),
        (1, "BUS", bus, 300.0, (bus - query).total_seconds() - 12, 2674.24),
        (2, "WALK", bus + timedelta(seconds=360), 12.0, 0.0, 11.254),
    ):
        rows.append({"from_id": "synthetic_origin", "to_id": "synthetic_destination",
                     "option": 0, "segment": segment, "mode": mode,
                     "departure_time": departure.isoformat(), "travel_time_seconds": travel,
                     "wait_time_seconds": wait, "distance_m": distance, "geometry_nonempty": True,
                     "agency_id": "SMOKE" if mode == "BUS" else None,
                     "route_id": route if mode == "BUS" else None,
                     "start_stop_id": "SMOKE_WEST" if mode == "BUS" else None,
                     "end_stop_id": "SMOKE_EAST" if mode == "BUS" else None})
    return rows


def make_report(tmp_path):
    original = tmp_path / "source.zip"
    source.write_gtfs(original)
    _, audit = projector.prepare_projection(original, fixture_kind="service_day")
    catalog = _catalog()
    return {"transit_itinerary_serialization_used": True, "native_transit_router_modified": False,
            "fixed_artificial_access_egress_costs": False, "production_correction": False,
            "request_source_sha256": {name: SOURCE_HASHES[name]
                                      for name in ("r5/regional_task.py", "r5/trip_planner.py")},
            "projection": audit, "native_catalog_before": deepcopy(catalog),
            "native_catalog_after": deepcopy(catalog), "active_service_bits": [0, 1, 2],
            "queries": [{"id": identifier, "departure": civil,
                         "rows": _rows(civil, route, bus), "clock_alignment": _clock(civil)}
                        for identifier, civil, route, bus in CASES]}


@pytest.fixture(scope="module")
def original_report(tmp_path_factory):
    return make_report(tmp_path_factory.mktemp("itinerary-oracle"))


@pytest.fixture
def report(original_report):
    return deepcopy(original_report)


def _query(report, identifier="previous_service_25h"):
    return next(item for item in report["queries"] if item["id"] == identifier)


def _failed(report, fragment=None):
    problems = m.validate_projection_itineraries(report)
    assert problems
    assert report["cases_passed"] < 12
    if fragment:
        assert any(fragment in problem for problem in problems), problems


def test_all_twelve_declared_cases_and_original_date_bindings_pass(report):
    original_rows = deepcopy(report["queries"])
    assert m.validate_projection_itineraries(report) == []
    assert report["cases_passed"] == 12
    assert report["projection_catalog_verified"] is True
    assert report["queries"] == original_rows
    diagnostics = {row["id"]: row for row in report["itinerary_projection_diagnostics"]}
    assert sum(len(row["identity_bindings"]) for row in diagnostics.values()) == 8
    earlier = diagnostics["previous_service_25h"]["identity_bindings"][0]
    assert earlier["original_trip_id"] == "SD_TRIP_25"
    assert earlier["original_service_date"] == "2026-10-13"
    assert earlier["identity_basis"] == "inferred_unique_match_to_independently_validated_native_schedule"
    current = diagnostics["next_date_daytime_control"]["identity_bindings"][0]
    assert current["original_service_date"] == "2026-10-14"
    assert diagnostics["previous_service_25h"]["duration_accounting"] == [
        {"option": 0, "elapsed_seconds": 672.0, "travel_seconds": 324.0,
         "waiting_seconds": 288.0, "egress_pad_seconds": 60.0, "accounted_seconds": 672.0}]


def test_premerge_child_report_need_not_repeat_parent_only_scope_field(report):
    report.pop("production_correction")
    assert m.validate_projection_itineraries(report) == []


@pytest.mark.parametrize("identifier", [row[0] for row in CASES if row[2]])
def test_missing_positive_cannot_pass(report, identifier):
    _query(report, identifier)["rows"] = []
    _failed(report, "expected active bus itinerary is missing")


@pytest.mark.parametrize("identifier", [row[0] for row in CASES if not row[2]])
def test_negative_case_cannot_accept_a_plausible_itinerary(report, identifier):
    _query(report, identifier)["rows"] = deepcopy(_query(report)["rows"])
    _failed(report, "inactive/removed-service control returned an itinerary")


@pytest.mark.parametrize("field", ["python_departure_after", "python_departure_after_routing"])
def test_native_only_alignment_cannot_hide_the_python_one_day_error(report, field):
    _query(report)["clock_alignment"]["requests"][0][field] = "2026-10-14T00:00:00"
    _failed(report, "alignment differs")


@pytest.mark.parametrize("snapshot", ["request_after", "request_after_routing"])
@pytest.mark.parametrize("field,value", [("native_date", "2026-10-14"), ("from_time", 3600),
                                          ("to_time", 3960), ("max_rides", 2),
                                          ("walk_speed_mps", 1)])
def test_request_axis_and_unchanged_nonclock_fields_are_independent(report, snapshot, field, value):
    _query(report)["clock_alignment"]["requests"][0][snapshot][field] = value
    _failed(report, "alignment differs")


@pytest.mark.parametrize("change", ["missing", "duplicate_request", "not_restored", "wrong_source", "changed_after"])
def test_clock_scope_and_pinned_serializer_use_are_required(report, change):
    query = _query(report)
    audit = query["clock_alignment"]
    if change == "missing": query.pop("clock_alignment")
    elif change == "duplicate_request": audit["requests"].append(deepcopy(audit["requests"][0]))
    elif change == "not_restored": audit["restored"] = False
    elif change == "wrong_source": audit["source_sha256"]["r5/trip_planner.py"] = "0" * 64
    else: audit["requests"][0]["request_unchanged_after_routing"] = False
    _failed(report)


@pytest.mark.parametrize("field,value", [("transit_itinerary_serialization_used", False),
                                          ("native_transit_router_modified", True),
                                          ("fixed_artificial_access_egress_costs", True),
                                          ("production_correction", True)])
def test_native_only_or_production_scope_cannot_be_accepted(report, field, value):
    report[field] = value
    _failed(report, "scope differs")
    assert report["cases_passed"] == 0


@pytest.mark.parametrize("change", ["missing_before", "changed_after", "wrong_original_date", "shifted_schedule",
                                     "duplicate_schedule", "missing_schedule", "wrong_active", "bool_active"])
def test_complete_native_catalog_and_anchor_calendar_are_required(report, change):
    if change == "missing_before": report.pop("native_catalog_before")
    elif change == "changed_after": report["native_catalog_after"]["schedules"].pop()
    elif change in {"wrong_active", "bool_active"}:
        report["active_service_bits"] = [0, 2] if change == "wrong_active" else [False, True, 2]
    else:
        for name in ("native_catalog_before", "native_catalog_after"):
            rows = report[name]["schedules"]
            if change == "wrong_original_date": rows[3]["trip_id"] = "HRP_20261014_SD_TRIP_25"
            elif change == "shifted_schedule": rows[3]["departures"][0] -= 86400
            elif change == "duplicate_schedule": rows[-1] = deepcopy(rows[0])
            else: rows.pop()
    _failed(report)
    assert report["projection_catalog_verified"] is False


@pytest.mark.parametrize("change", ["calendar", "original_identity", "source_digest", "projected_calendar"])
def test_projection_ledger_cannot_supply_its_own_expectations(report, change):
    audit = report["projection"]
    if change == "calendar": audit["calendar_decisions"][0]["active"] = True
    elif change == "original_identity": audit["instances"][0]["original_trip_id"] = "changed"
    elif change == "source_digest": audit["source_sha256"] = "0" * 64
    else: audit["projected_table_sha256"]["calendar.txt"] = "0" * 64
    _failed(report, "Projection/catalog")


@pytest.mark.parametrize("change", ["day_late", "wrong_route", "wrong_wait", "negative_wait", "missing_pad",
                                     "duplicate_segment", "extra_bus", "malformed_duration", "total_rounding"])
def test_raw_itinerary_chronology_identity_and_accounting_are_checked(report, change):
    rows = _query(report)["rows"]
    if change == "day_late":
        for row in rows:
            row["departure_time"] = (datetime.fromisoformat(row["departure_time"]) + timedelta(days=1)).isoformat()
    elif change == "wrong_route": rows[1]["route_id"] = "SD_WEDNESDAY"
    elif change == "wrong_wait": rows[1]["wait_time_seconds"] += 10
    elif change == "negative_wait": rows[1]["wait_time_seconds"] = -1
    elif change == "missing_pad": rows[2]["departure_time"] = "2026-10-14T01:10:00"
    elif change == "duplicate_segment": rows[2]["segment"] = 1
    elif change == "extra_bus": rows.append(deepcopy(rows[1]))
    elif change == "malformed_duration": rows[0]["travel_time_seconds"] = float("nan")
    else: rows[1]["wait_time_seconds"] += 0.5  # Existing gap tolerance permits this; total accounting must not.
    _failed(report)


def test_diagnostics_are_recomputed_instead_of_trusting_stored_success(report):
    assert m.validate_projection_itineraries(report) == []
    _query(report)["rows"] = []
    _failed(report)
    assert report["cases_passed"] == 11
    failed = next(row for row in report["itinerary_projection_diagnostics"] if row["id"] == "previous_service_25h")
    assert failed["identity_bindings"] == []


@pytest.mark.parametrize("change", ["missing", "extra", "wrong_order", "malformed"])
def test_case_inventory_is_complete_and_fixed(report, change):
    if change == "missing": report["queries"].pop()
    elif change == "extra": report["queries"].append(deepcopy(report["queries"][0]))
    elif change == "wrong_order": report["queries"].reverse()
    else: report["queries"] = None
    _failed(report)


def test_unexpected_top_level_type_returns_a_failure():
    assert m.validate_projection_itineraries([]) == ["The serialized projection report must be a dictionary."]
