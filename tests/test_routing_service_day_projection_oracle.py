"""Independent declared native examples and adversarial projection-report checks.

Hand-built paths are test data, never evidence of an engine execution. Actual
temporary fixture projections supply audits; native schedules and paths below
are declared separately from both the projection and the oracle implementation.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta
from pathlib import Path
import sys

import pytest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import routing_service_day_fixture as source_boundary
import routing_service_day_transfer as source_transfer
import routing_service_day_projection as projector
import routing_service_day_projection_oracle as m

TRANSFER_IDS = (
    "mixed_day_transfer", "same_day_transfer", "mixed_remove_first", "mixed_remove_second",
    "mixed_impossible_connection", "same_day_remove_first", "same_day_remove_second",
    "same_day_impossible_connection",
)
BOUNDARIES = (
    ("daytime_control", "2026-10-13T08:00:00", "SD_TRIP_DAY"),
    ("next_date_daytime_control", "2026-10-14T09:00:00", "SD_TRIP_WEDNESDAY"),
    ("daytime_calendar_addition", "2026-10-13T10:00:00", "SD_TRIP_ADDED_DAY"),
    ("daytime_calendar_removal", "2026-10-13T11:00:00", None),
    ("midnight_crossing", "2026-10-13T23:50:00", "SD_TRIP_CROSS"),
    ("previous_service_24h", "2026-10-14T00:10:00", "SD_TRIP_24"),
    ("previous_service_25h", "2026-10-14T01:00:00", "SD_TRIP_25"),
    ("previous_service_32h", "2026-10-14T08:37:00", "SD_TRIP_32"),
    ("calendar_addition", "2026-10-14T02:00:00", "SD_TRIP_ADDED"),
    ("calendar_removal", "2026-10-14T03:00:00", None),
    ("same_date_must_not_wrap", "2026-10-13T01:00:00", None),
    ("inactive_date", "2026-10-15T01:00:00", None),
)
# Original trip, original service, original date, route, projected clocks.
BOUNDARY_NATIVE = (
    ("SD_TRIP_DAY", "SD_TUESDAY", "20261013", "SD_DAY", 29100, 29400),
    ("SD_TRIP_CROSS", "SD_TUESDAY", "20261013", "SD_CROSS_MIDNIGHT", 86280, 86580),
    ("SD_TRIP_24", "SD_TUESDAY", "20261013", "SD_AFTER_24", 87300, 87600),
    ("SD_TRIP_25", "SD_TUESDAY", "20261013", "SD_AFTER_25", 90300, 90600),
    ("SD_TRIP_32", "SD_TUESDAY", "20261013", "SD_AFTER_32", 117720, 118020),
    ("SD_TRIP_ADDED_DAY", "SD_ADDED", "20261013", "SD_ADDED_DAY", 36300, 36600),
    ("SD_TRIP_ADDED", "SD_ADDED", "20261013", "SD_ADDED", 93900, 94200),
    ("SD_TRIP_WEDNESDAY", "SD_WEDNESDAY", "20261014", "SD_WEDNESDAY", 119100, 119400),
)


def _transfer_schedules(identifier):
    first_date = "20261013" if identifier.startswith("mixed_") else "20261014"
    result = []
    if not identifier.endswith("remove_first"):
        result.append(("TRANSFER_AB", "TRANSFER_FIRST", first_date, "TRANSFER_ROUTE_AB", 90300, 90600))
    if not identifier.endswith("remove_second"):
        times = (90540, 90840) if identifier.endswith("impossible_connection") else (90900, 91200)
        result.append(("TRANSFER_BC", "TRANSFER_SECOND", "20261014", "TRANSFER_ROUTE_BC", *times))
    return result


def _state(time, *, stop=-1, pattern=-1, trip=-1, round=0, board_time=-1, position=-1, egress=None):
    return {"time": time, "board_time": board_time, "pattern": pattern, "trip": trip,
            "round": round, "stop": stop, "board_stop_position": position,
            "alight_stop_position": 0 if egress else 1 if position == 0 else -1,
            "access_mode": "WALK", "egress_mode": egress}


def _observation(identifier, civil, positive_trip_ids, transfer):
    names = ["TRANSFER_A", "TRANSFER_B", "TRANSFER_C"] if transfer else ["SMOKE_WEST", "SMOKE_EAST"]
    stops = [{"stop_index": i, "stop_id": name, "scoped_stop_id": "test:" + name} for i, name in enumerate(names)]
    specs = _transfer_schedules(identifier) if transfer else BOUNDARY_NATIVE
    services, schedules, identities = [], [], {}
    for index, (original_trip, original_service, day, route, start, end) in enumerate(specs):
        trip, service = "HRP_" + day + "_" + original_trip, "HRP_" + day + "_" + original_service
        if service not in [s["service_id"] for s in services]:
            services.append({"service_code": len(services), "service_id": service})
        code = next(s["service_code"] for s in services if s["service_id"] == service)
        indices = ([0, 1] if original_trip == "TRANSFER_AB" else [1, 2]) if transfer else [0, 1]
        schedules.append({"pattern_index": index, "trip_index": 0, "route_id": route,
                          "scoped_trip_id": "test:" + trip, "trip_id": trip, "service_code": code,
                          "stop_indices": indices, "stop_ids": [names[i] for i in indices],
                          "arrivals": [start, end], "departures": [start, end], "frequency_based": False})
        identities[original_trip] = index
    start = int((datetime.fromisoformat(civil) - datetime(2026, 10, 13)).total_seconds())
    request = {"native_date": "2026-10-13", "from_time": start, "to_time": start + 360,
               "from_lon": 0.0061, "from_lat": 0.018, "to_lon": 0.0299, "to_lat": 0.018,
               "monte_carlo_draws": 60, "max_trip_duration_minutes": 30 if transfer else 20,
               "max_rides": 2 if transfer else 1, "suboptimal_minutes": 5, "walk_speed_mps": 1.0,
               "reverse_search": False, "transit_modes": ["BUS"], "access_modes": ["WALK"], "egress_modes": ["WALK"]}
    samples = []
    for key in range(start, start + 360, 6):
        chains = []
        if positive_trip_ids and key == start:
            chain = [_state(key + 12, stop=0)]
            for number, original_trip in enumerate(positive_trip_ids, 1):
                index = identities[original_trip]
                schedule = schedules[index]
                chain.append(_state(schedule["arrivals"][1], stop=schedule["stop_indices"][1],
                                    pattern=index, trip=0, round=number, board_time=schedule["departures"][0], position=0))
            chain.append(_state(chain[-1]["time"] + 12, board_time=0, position=0, egress="WALK"))
            chains.append(chain)
        samples.append({"departure_seconds": key,
                        "derived_civil_departure": (datetime(2026, 10, 13) + timedelta(seconds=key)).isoformat(), "chains": chains})
    costs = {"access": [{"mode": "WALK", "stop_index": 0, "stop_id": names[0], "seconds": 12}],
             "egress": [{"mode": "WALK", "stop_index": len(names) - 1, "stop_id": names[-1], "seconds": 12}]}
    scoped = [{"stop_index": i, "stop_id": name, "transfers": []} for i, name in enumerate(names)]
    original = deepcopy(scoped)
    original[0]["transfers"] = [{"to_stop_index": 1, "to_stop_id": names[1], "distance_mm": 1325000}]
    result = {"id": identifier, "family": "transfer" if transfer else "service_day",
              "projection_key": identifier if transfer else "service_day", "civil_departure": civil,
              "network_timezone": "Australia/Melbourne", "active_services": list(range(len(services))),
              "samples": samples, "transfer_model": {"name": "fictional_same_stop_transfers_only", "applied": True,
              "original": deepcopy(original), "after": deepcopy(original), "scoped": deepcopy(scoped),
              "scoped_after": deepcopy(scoped), "restored": True}}
    for name, value in (("request", request), ("stops", stops), ("services", services), ("schedules", schedules)):
        result[name], result[name + "_after"] = deepcopy(value), deepcopy(value)
    result["costs_before"], result["costs_after"] = deepcopy(costs), deepcopy(costs)
    return result


def make_projection_report(tmp_path):
    """Actual transformed fixture evidence plus independent mocked native states."""
    projections = {}
    for key in ("service_day", *TRANSFER_IDS):
        source, target = tmp_path / (key + ".source.zip"), tmp_path / (key + ".projected.zip")
        if key == "service_day":
            source_boundary.write_gtfs(source)
        else:
            source_transfer.write_gtfs(source, next(c for c in source_transfer.CASES if c["id"] == key))
        projections[key] = projector.project_fixture(source, target, fixture_kind="service_day" if key == "service_day" else "transfer",
                                                    case_id=None if key == "service_day" else key)
    cases = [_observation(key, "2026-10-14T01:00:00",
                          ["TRANSFER_AB", "TRANSFER_BC"] if key in {"mixed_day_transfer", "same_day_transfer"} else [], True)
             for key in TRANSFER_IDS]
    cases.extend(_observation(key, civil, [trip] if trip else [], False) for key, civil, trip in BOUNDARIES)
    return {"projections": projections, "cases": cases}


@pytest.fixture(scope="module")
def original_report(tmp_path_factory):
    return make_projection_report(tmp_path_factory.mktemp("projection-oracle"))


@pytest.fixture
def report(original_report):
    return deepcopy(original_report)


def _case(report, identifier="mixed_day_transfer"):
    return next(c for c in report["cases"] if c["id"] == identifier)


def _chain(report, identifier="mixed_day_transfer"):
    return _case(report, identifier)["samples"][0]["chains"][0]


def _failed(report, message):
    problems = m.validate_cases(report)
    assert problems and any(message in p for p in problems), problems


def test_all_twenty_independently_declared_native_cases_pass(report):
    assert [c["id"] for c in m.CASES] == [*TRANSFER_IDS, *(r[0] for r in BOUNDARIES)]
    assert m.validate_cases(report) == []
    assert (report["cases_passed"], report["transfer_cases_passed"], report["service_day_cases_passed"]) == (20, 8, 12)
    assert sum(c["native_samples_checked"] for c in report["case_diagnostics"]) == 1200
    assert sum(c["native_paths_checked"] for c in report["case_diagnostics"]) == 10
    # One valid observed path satisfies existence, without claiming all
    # mathematically feasible departure samples have been recovered.
    assert report["case_diagnostics"][0]["native_paths_checked"] == 1


@pytest.mark.parametrize("identifier", ["mixed_day_transfer", "same_day_transfer", *(r[0] for r in BOUNDARIES if r[2])])
def test_empty_positive_cannot_succeed(report, identifier):
    _case(report, identifier)["samples"][0]["chains"] = []
    _failed(report, "required projected native itinerary is missing")


@pytest.mark.parametrize("identifier", [*TRANSFER_IDS[2:], *(r[0] for r in BOUNDARIES if not r[2])])
def test_negative_control_rejects_even_plausible_positive_chain(report, identifier):
    source = "mixed_day_transfer" if identifier in TRANSFER_IDS else "previous_service_25h"
    _case(report, identifier)["samples"][0]["chains"] = [deepcopy(_chain(report, source))]
    assert m.validate_cases(report)
    assert next(r for r in report["case_diagnostics"] if r["id"] == identifier)["status"] == "failed"


@pytest.mark.parametrize("mutation", ["missing", "extra", "duplicate", "reorder", "out_of_window", "bool", "float", "wrong_civil", "malformed_chains"])
def test_sample_inventory_is_exhaustive_and_strictly_typed(report, mutation):
    samples = _case(report)["samples"]
    if mutation == "missing": samples.pop()
    elif mutation == "extra": samples.append(deepcopy(samples[-1]))
    elif mutation == "duplicate": samples[-1] = deepcopy(samples[-2])
    elif mutation == "reorder": samples[-1], samples[-2] = samples[-2], samples[-1]
    elif mutation == "out_of_window": samples[-1]["departure_seconds"] = 90360
    elif mutation == "bool": samples[-1]["departure_seconds"] = True
    elif mutation == "float": samples[-1]["departure_seconds"] = float(samples[-1]["departure_seconds"])
    elif mutation == "wrong_civil": samples[-1]["derived_civil_departure"] = "2026-10-13T01:05:54"
    else: samples[-1]["chains"] = {}
    _failed(report, "sample")


@pytest.mark.parametrize("field,value", [("from_time", 3600), ("to_time", 3960), ("native_date", "2026-10-14"),
                                          ("max_rides", 1), ("max_trip_duration_minutes", 31),
                                          ("monte_carlo_draws", 1), ("reverse_search", 0), ("walk_speed_mps", 1),
                                          ("from_lon", 0), ("suboptimal_minutes", True)])
def test_anchored_request_cannot_be_relaxed_or_retyped(report, field, value):
    for name in ("request", "request_after"):
        _case(report)[name][field] = value
    _failed(report, "request")


@pytest.mark.parametrize("which", ["request", "stops", "services", "schedules", "costs"])
def test_mutation_after_query_is_rejected(report, which):
    case = _case(report)
    if which == "costs": case["costs_after"]["access"][0]["seconds"] = 0
    elif which == "request": case["request_after"]["from_time"] += 1
    else: case[which + "_after"].pop()
    assert m.validate_cases(report)


@pytest.mark.parametrize("mutation", ["bool_active", "inactive", "extra_active", "wrong_source", "collapsed_id", "shifted_clock", "wrong_stops", "float_clock", "stale_service", "duplicate_trip", "invalid_pattern"])
def test_native_catalog_and_active_services_are_independently_checked(report, mutation):
    case = _case(report)
    if mutation == "bool_active": case["active_services"] = [False, True]
    elif mutation == "inactive": case["active_services"] = [1]
    elif mutation == "extra_active": case["active_services"].append(2)
    else:
        row = case["schedules"][0]
        if mutation == "wrong_source": row["trip_id"] = row["trip_id"].replace("20261013", "20261014")
        elif mutation == "collapsed_id": row["trip_id"] = "TRANSFER_AB"
        elif mutation == "shifted_clock": row["arrivals"][0] -= 86400
        elif mutation == "wrong_stops": row["stop_ids"].reverse()
        elif mutation == "float_clock": row["departures"][0] = float(row["departures"][0])
        elif mutation == "stale_service": row["service_code"] = 1
        elif mutation == "invalid_pattern": row["pattern_index"] = 999
        else: case["schedules"][1] = deepcopy(row)
        case["schedules_after"] = deepcopy(case["schedules"])
    assert m.validate_cases(report)


@pytest.mark.parametrize("position,field,value", [
    (0, "time", 90000), (0, "time", 90012.0), (0, "stop", 1), (0, "access_mode", "CAR"),
    (0, "board_time", 0), (0, "board_stop_position", 0),
    (1, "time", 4200), (1, "time", True), (1, "board_time", 3900), (1, "board_stop_position", 1),
    (1, "round", 2), (1, "pattern", 1), (1, "trip", 1), (1, "stop", 2),
    (2, "board_time", 90600), (2, "time", 90600), (2, "round", 1), (2, "stop", 1),
    (3, "time", 91200), (3, "round", 2), (3, "egress_mode", "BUS"), (3, "board_time", -1),
])
def test_every_native_state_is_validated(report, position, field, value):
    _chain(report)[position][field] = value
    assert m.validate_cases(report)


def test_boarding_equality_fails_and_one_second_more_than_slack_passes(report):
    case = _case(report)
    chain = deepcopy(_chain(report))
    case["samples"][0]["chains"] = []
    # 25:03:48 plus 12-second access and 60-second slack equals departure.
    target = next(r for r in case["samples"] if r["departure_seconds"] == 90228)
    chain[0]["time"] = 90240
    target["chains"] = [chain]
    _failed(report, "strict boarding slack")
    target["departure_seconds"] = 90227
    target["derived_civil_departure"] = "2026-10-14T01:03:47"
    chain[0]["time"] = 90239
    assert m.validate_cases(report) == []


def test_copying_complete_states_between_samples_is_rejected(report):
    case = _case(report)
    case["samples"][1]["chains"] = deepcopy(case["samples"][0]["chains"])
    _failed(report, "sampled query")


@pytest.mark.parametrize("mutation", ["short_chain", "duplicate_bus", "empty_chain", "non_dict", "too_many"])
def test_malformed_or_partial_chains_fail(report, mutation):
    chains = _case(report)["samples"][0]["chains"]
    if mutation == "short_chain": chains[0].pop(1)
    elif mutation == "duplicate_bus": chains[0][2] = deepcopy(chains[0][1])
    elif mutation == "empty_chain": chains[0] = []
    elif mutation == "non_dict": chains[0][1] = 1
    else: chains.extend(deepcopy(chains[0]) for _ in range(10))
    assert m.validate_cases(report)


@pytest.mark.parametrize("mutation", ["applied", "restored", "unrestored", "shortcut", "changed_scoped", "bool_distance", "extra_cost", "changed_cost"])
def test_transfer_model_and_artificial_cost_restoration(report, mutation):
    case = _case(report)
    model = case["transfer_model"]
    if mutation in {"applied", "restored"}: model[mutation] = False
    elif mutation == "unrestored": model["after"][0]["transfers"] = []
    elif mutation == "shortcut": model["scoped"][0]["transfers"] = deepcopy(model["original"][0]["transfers"])
    elif mutation == "changed_scoped": model["scoped_after"].pop()
    elif mutation == "bool_distance": model["original"][0]["transfers"][0]["distance_mm"] = True
    elif mutation == "extra_cost": case["costs_before"]["egress"].append({"mode": "WALK", "stop_index": 1, "stop_id": "TRANSFER_B", "seconds": 12})
    else: case["costs_before"]["access"][0]["seconds"] = 0
    assert m.validate_cases(report)


@pytest.mark.parametrize("field,value", [("anchor_date", "2026-10-14"), ("timezone", "UTC"), ("production_ready", True),
                                          ("original_source_unchanged", 1), ("max_source_seconds", 86400),
                                          ("schema_version", True), ("source_sha256", "0" * 64)])
def test_source_metadata_and_bounded_projection_cannot_be_changed(report, field, value):
    report["projections"]["mixed_day_transfer"][field] = value
    assert m.validate_cases(report)


@pytest.mark.parametrize("mutation", ["resurrect_removed", "wrong_exception_date", "drop_inactive", "duplicate", "same_date_collapse", "raw_wrap", "projected_wrap", "civil_wrap", "active_bool", "source_hours_out_of_bound"])
def test_complete_original_date_decision_and_instance_ledger(report, mutation):
    audit = report["projections"]["service_day"]
    if mutation == "resurrect_removed":
        row = next(r for r in audit["calendar_decisions"] if r["original_service_id"] == "SD_REMOVED" and r["original_service_date"] == "2026-10-13")
        row["active"] = True
    elif mutation == "wrong_exception_date":
        row = next(r for r in audit["calendar_decisions"] if r["calendar_exception_type"] == 1)
        row["original_service_date"] = "2026-10-14"
    elif mutation == "drop_inactive": audit["instances"].pop(0)
    elif mutation == "duplicate": audit["instances"][-1] = deepcopy(audit["instances"][-2])
    else:
        row = next(r for r in audit["instances"] if r["original_trip_id"] == "SD_TRIP_25" and r["active"])
        if mutation == "same_date_collapse": row["original_service_date"] = "2026-10-14"
        elif mutation == "raw_wrap": row["original_departures"][0] = 3900
        elif mutation == "projected_wrap": row["projected_departures"][0] = 3900
        elif mutation == "civil_wrap": row["civil_departures"][0] = "2026-10-13T01:05:00"
        elif mutation == "active_bool": row["active"] = 1
        else: row["original_arrivals"][1] = 172800
    assert m.validate_cases(report)


@pytest.mark.parametrize("mutation", ["projection_missing", "projection_extra", "case_missing", "case_extra", "case_duplicate", "case_reordered", "wrong_projection_key", "wrong_family"])
def test_report_inventory_has_no_silent_missing_or_relabelled_cases(report, mutation):
    if mutation == "projection_missing": report["projections"].pop("service_day")
    elif mutation == "projection_extra": report["projections"]["unreviewed"] = {}
    elif mutation == "case_missing": report["cases"].pop()
    elif mutation == "case_extra": report["cases"].append(deepcopy(report["cases"][-1]))
    elif mutation == "case_duplicate": report["cases"][-1] = deepcopy(report["cases"][-2])
    elif mutation == "case_reordered": report["cases"][0], report["cases"][1] = report["cases"][1], report["cases"][0]
    elif mutation == "wrong_projection_key": report["cases"][0]["projection_key"] = "same_day_transfer"
    else: report["cases"][0]["family"] = "service_day"
    assert m.validate_cases(report)


def test_equal_projected_clocks_do_not_erase_different_original_service_dates(report):
    mixed, same = (_case(report, key) for key in ("mixed_day_transfer", "same_day_transfer"))
    assert mixed["schedules"][0]["arrivals"] == same["schedules"][0]["arrivals"] == [90300, 90600]
    for name in ("schedules", "schedules_after", "services", "services_after"):
        mixed[name] = deepcopy(same[name])
    _failed(report, "identity")


@pytest.mark.parametrize("mutation", ["no_lookback", "missing_required", "fake_coverage", "dst_date", "calendar_changed", "shape_changed"])
def test_coverage_and_transformed_table_claims_are_checked(report, mutation):
    audit = report["projections"]["service_day"]
    if mutation == "no_lookback": audit["source_dates"].pop(0)
    elif mutation == "missing_required": audit["coverage"]["queries"][0]["required_service_dates"].pop(0)
    elif mutation == "fake_coverage": audit["coverage"]["all_required_dates_covered"] = 1
    elif mutation == "dst_date": audit["source_dates"][0] = "2026-10-04"
    elif mutation == "calendar_changed": audit["projected_table_sha256"]["calendar.txt"] = "0" * 64
    else: audit["projected_table_sha256"]["shapes.txt"] = "0" * 64
    assert m.validate_cases(report)


def test_highest_source_time_and_midnight_civil_clock_are_explicit(report):
    audit = report["projections"]["service_day"]
    maximum = next(r for r in audit["instances"] if r["active"] and r["original_trip_id"] == "SD_TRIP_32")
    assert maximum["original_arrivals"] == [117720, 118020]
    assert maximum["civil_arrivals"] == ["2026-10-14T08:42:00", "2026-10-14T08:47:00"]
    crossing = next(r for r in audit["instances"] if r["active"] and r["original_trip_id"] == "SD_TRIP_CROSS")
    assert crossing["civil_arrivals"] == ["2026-10-13T23:58:00", "2026-10-14T00:03:00"]
    assert m.validate_cases(report) == []
