"""Independent one-ride passenger samples, including both sides of each boarding edge."""
from copy import deepcopy
from datetime import datetime, timedelta

import pytest

import test_routing_alternatives_native as declared
import routing_query_isolation_oracle as oracle


def _state(t, stop, *, ride=None):
    result = {"time": t, "stop": stop, "pattern": -1, "trip": -1, "round": 0, "board_time": -1,
              "board_stop_position": -1, "alight_stop_position": -1, "access_mode": "WALK", "egress_mode": None}
    if ride is not None:
        result.update(pattern=1, trip=ride, board_time=t - 300, board_stop_position=0,
                      alight_stop_position=1, round=1)
    if stop == -1:
        result.update(board_time=0, board_stop_position=0, alight_stop_position=0, egress_mode="WALK")
    return result


def _declare(case_index=0):
    original = declared.declared_query(declared.native.CASES[case_index])
    keys = ("network_timezone", "native_catalog_before", "native_catalog_after", "street_transfers_before",
            "street_transfers_after", "active_service_bits", "walking_index", "walking_limits")
    control = deepcopy({key: original[key] for key in keys})
    walks = deepcopy(original["clock_alignment"]["requests"][0]["endpoint_walks_before"])
    walks["costs"]["access"] = [{"mode": "WALK", "stop_index": 2, "stop_id": "INTERSTOP_B_OUT", "seconds": 12}]
    walks["paths"]["access"] = [{
        "mode": "WALK", "stop_index": 2, "stop_id": "INTERSTOP_B_OUT", "travel_time_seconds": 12.0,
        "distance_m": 11.1, "geometry": {"type": "LineString", "coordinates": [[0.0181, 0.018], [0.018, 0.018]]}}]
    control.update(walks_before=walks, walks_after=deepcopy(walks))
    task = dict(original["native_control"]["request"], from_lon=0.0181, from_time=91250, to_time=91610, max_rides=1)
    # At each of 91255, 91315 and 91345 a bus becomes unboardable at equality.
    starts = [91254, 91255, 91314, 91315, 91344, *range(91345, 91400)]
    if case_index in (0, 6):
        choices = [(0, 91327), (1, 91387), (1, 91387), (2, 91417), (2, 91417)]
    else:
        choices = [(1, 91327)]
    samples = []
    for i, start in enumerate(starts):
        original["native_control"]["samples"][i]["departure_seconds"] = start - 1250
        civil = datetime(2026, 10, 13) + timedelta(seconds=start)
        chains = []
        if i < len(choices):
            index, dep = choices[i]
            chains = [[_state(start + 12, 2), _state(dep + 300, 3, ride=index), _state(dep + 312, -1)]]
        samples.append({"departure_seconds": start, "derived_civil_departure": civil.isoformat(), "chains": chains})
    control["native_control"] = {
        "request": task, "request_after": task.copy(), "samples": samples, "active_services": [0, 1],
        "costs_before": deepcopy(walks["costs"]), "costs_after": deepcopy(walks["costs"])}
    return control, original


@pytest.mark.parametrize("case_index", [0, 3, 6, 9])
def test_second_passenger_has_61_seconds_and_keeps_the_exact_trip(case_index):
    control, original = _declare(case_index)
    before = deepcopy((control, original))
    assert oracle._control(control, original) == 1
    assert (control, original) == before


@pytest.mark.parametrize("path,value", [
    (("native_catalog_after", "schedules", 1, "trip_id"), "replaced"),
    (("native_catalog_before", "schedules", 2, "trip_index"), 0),
    (("street_transfers_after",), []), (("active_service_bits",), [True, 1]),
    (("walking_index", "restored"), False), (("walking_limits", "after_access_seconds"), 300),
    (("walks_before", "paths", "access", 0, "distance_m"), 11.2),
    (("walks_after", "paths", "access", 0, "geometry", "coordinates", 0, 0), 0.0061),
    (("native_control", "request", "max_rides"), True), (("native_control", "request_after", "from_time"), 91251),
    (("native_control", "costs_before", "access", 0, "seconds"), 11),
    (("native_control", "costs_after", "egress", 0, "stop_index"), 2),
    (("native_control", "samples", 0, "chains"), []),
    (("native_control", "samples", 0, "chains", 0, 0, "time"), 91267),
    (("native_control", "samples", 0, "chains", 0, 1, "trip"), 1),
    (("native_control", "samples", 0, "chains", 0, 1, "pattern"), True),
    (("native_control", "samples", 0, "chains", 0, 2, "time"), 91699),
    (("native_control", "samples", 1, "chains", 0, 1, "board_time"), 91327),
    (("native_control", "samples", 3, "chains", 0, 1, "trip"), 1),
    (("native_control", "samples", 5, "chains"), [[]]),
    (("native_control", "samples", 59, "departure_seconds"), 91398),
    (("native_control", "samples", 59, "derived_civil_departure"), "2026-10-13T01:23:19"),
    (("unexpected",), "field"),
])
def test_every_passenger_state_including_no_path_samples_is_verified(path, value):
    control, original = _declare()
    declared.previous._change(control, path, value)
    with pytest.raises(ValueError):
        oracle._control(control, original)


def test_no_witness_is_a_failure_even_if_both_grids_agree():
    control, original = _declare(3)
    control["native_control"]["samples"].pop(0)
    original["native_control"]["samples"].pop(0)
    with pytest.raises(ValueError, match="did not catch"):
        oracle._control(control, original)
