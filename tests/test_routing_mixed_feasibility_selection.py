"""Pair declared mixed search results by departure, independent of serialization order."""
from copy import deepcopy
from datetime import datetime, timedelta
import importlib
from pathlib import Path
import sys

import pytest


SLACK = ("Physical transfer violates strict 60-second boarding slack"
         "; no itinerary is filtered or rescheduled.")
GRID = (90004, 90010, 90172, 90178, *range(90240, 90296))
ORIGINAL = (3, 1, 2, 0)
PRIVATE = (1, 2, 0, 3)


@pytest.fixture
def selection(monkeypatch):
    monkeypatch.setattr(sys, "path", sys.path.copy())
    monkeypatch.setattr(sys, "dont_write_bytecode", True)
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    return importlib.import_module("routing_mixed_feasibility_selection")


def _civil(seconds):
    return (datetime(2026, 10, 13) + timedelta(seconds=seconds)).isoformat()


def _query(order=ORIGINAL, *, case="mixed_recover", onward=60, reject=(2, 3), wrong_feeder=False):
    """Declare two feeders, an onward schedule and at most four native paths.

    The raw options arrive in the requested order. Native samples always
    follow the clock. The two searches each have their own local indexes.
    """
    prefix = f"projected-{case}.gtfs:"
    ab_day = "20261013" if case.startswith("mixed_") else "20261014"
    routes = ("INTERSTOP_ROUTE_AB", "INTERSTOP_ROUTE_BC")
    schedules = []
    for i, (label, start, end) in enumerate((("EARLY", 90240, 90599), ("LATE", 90300, 90600))):
        schedules.append({"pattern_index": 0, "trip_index": i, "frequency_based": False,
                          "departures": [start, end], "arrivals": [start, end], "route_id": routes[0],
                          "scoped_trip_id": prefix + f"HRP_{ab_day}_INTERSTOP_AB_{label}"})
    bc = {58: (91325, 91625), 60: (91327, 91627), 61: (91328, 91628), 120: (91387, 91687)}
    if case.endswith("exhausted"):
        gaps = (58, 60) if order else (58,)
    else:
        gaps = (onward, 120) if onward != 120 else (120,)
    for i, gap in enumerate(gaps):
        start, end = bc[gap]
        schedules.append({"pattern_index": 1, "trip_index": i, "frequency_based": False,
                          "departures": [start, end], "arrivals": [start, end], "route_id": routes[1],
                          "scoped_trip_id": prefix + f"HRP_20261014_INTERSTOP_BC_{gap}"})

    samples = [{"departure_seconds": t, "derived_civil_departure": _civil(t), "chains": []} for t in GRID]
    rows, accepted, rejections, corrected = [], [], [], []
    for raw, position in enumerate(order):
        feeder = 0 if position < 2 or wrong_feeder else 1
        first = schedules[feeder]
        second = schedules[2 + gaps.index(onward)]
        group = [{"option": raw, "segment": segment, "geometry": {"coordinates": [[position, segment]]}}
                 for segment in range(5)]
        group[0]["departure_time"] = _civil(GRID[position])
        chain = [{} for _ in range(5)]
        for segment, ride in ((1, first), (3, second)):
            chain[segment] = {"pattern": ride["pattern_index"], "trip": ride["trip_index"],
                              "board_time": ride["departures"][0], "time": ride["arrivals"][1]}
            group[segment].update(route_id=ride["route_id"], departure_time=_civil(ride["departures"][0]))
        samples[position]["chains"] = [chain]
        rows.extend(group)
        if position in reject:
            rejections.append({"option": raw, "reason": SLACK})
        else:
            corrected.extend(dict(deepcopy(row), option=len(accepted), corrected=True) for row in group)
            accepted.append(raw)
    return {"id": case, "native_catalog_before": {"schedules": schedules}, "native_control": {"samples": samples},
            "rows": rows, "boarding_assessment": {"raw_options": len(order), "accepted_indices": accepted,
            "corrected_rows": corrected, "rejections": rejections}}


def _retry(**kwargs):
    return _query(PRIVATE, onward=120, reject=(), **kwargs)


@pytest.mark.parametrize("family,day", [("mixed", "20261013"), ("same_day", "20261014")])
def test_reordered_options_retain_the_earlier_bus_even_when_retry_returns_later_paths(selection, family, day):
    case = family + "_recover"
    original, retry = _query(case=case), _retry(case=case)
    before = deepcopy((original, retry))
    prefix = f"projected-{case}.gtfs:HRP_"
    excluded = prefix + "20261014_INTERSTOP_BC_60"
    assert selection.exclusion(original) == excluded
    assert selection.exclusion(retry) is None
    result = selection.merge(original, retry)
    assert result["id"] == case
    assert len(result["rows"]) == 20
    assert [r["departure_seconds"] for r in result["samples"]] == list(GRID)
    # Original raw indices [1,3] survive as compact [0,1] in reverse
    # departure order. Retry indices [1,3] fill only the rejected departures.
    for i, compact in enumerate((1, 0, 1, 3)):
        early = i < 2
        feeder = "EARLY" if early else "LATE"
        expected_ids = [prefix + day + "_INTERSTOP_AB_" + feeder,
                        excluded if early else prefix + "20261014_INTERSTOP_BC_120"]
        assert result["samples"][i] == {
            "departure_seconds": GRID[i], "outcome": "retained" if early else "recovered",
            "source": "original" if early else "retry", "source_option": compact,
            "final_option": i, "scoped_trip_ids": expected_ids}
        source = original if early else retry
        rows = source["boarding_assessment"]["corrected_rows"][compact*5:compact*5+5]
        assert result["rows"][i*5:i*5+5] == [dict(row, option=i) for row in rows]
    for record in result["samples"][4:]:
        assert record == {"departure_seconds": record["departure_seconds"], "outcome": "no_native_path",
                          "source": None, "source_option": None, "final_option": None, "scoped_trip_ids": []}
    assert (original, retry) == before
    for row in result["rows"]:
        row["geometry"]["coordinates"][0][0] = -1
    result["samples"][0]["scoped_trip_ids"].clear()
    assert (original, retry) == before
    assert selection.merge(original, retry)["rows"][0]["geometry"]["coordinates"] == [[0, 0]]


@pytest.mark.parametrize("order", [(), ORIGINAL])
def test_no_paths_or_all_valid_never_requests_retry(selection, order):
    query = _query(order, case="mixed_valid", onward=61, reject=())
    assert selection.exclusion(query) is None
    result = selection.merge(query)
    assert [row["outcome"] for row in result["samples"]] == (
        ["retained"] * len(order) + ["no_native_path"] * (60 - len(order)))
    assert [row["departure_time"] for row in result["rows"][::5]] == [_civil(t) for t in GRID[:len(order)]]
    with pytest.raises(ValueError, match="unnecessary"):
        selection.merge(query, _retry(case="mixed_valid"))


def test_exhausted_retry_keeps_the_accepted_options_and_distinguishes_empty_samples(selection):
    first = _query(case="mixed_exhausted")
    retry = _query((), case="mixed_exhausted", reject=())
    assert selection.exclusion(first) == "projected-mixed_exhausted.gtfs:HRP_20261014_INTERSTOP_BC_60"
    result = selection.merge(first, retry)
    assert len(result["rows"]) == 10
    assert [r["outcome"] for r in result["samples"]] == (
        ["retained"] * 2 + ["no_feasible_connection"] * 2 + ["no_native_path"] * 56)
    assert all(r["final_option"] is None and r["source"] is None and r["source_option"] is None
               and r["scoped_trip_ids"] == [] for r in result["samples"][2:])


def test_missing_retry_and_unrelated_fallback_are_errors(selection):
    original = _query()
    with pytest.raises(ValueError, match="Missing"):
        selection.merge(original)
    with pytest.raises(ValueError, match="Wrong retry"):
        selection.merge(original, _retry(case="same_day_recover"))
    with pytest.raises(ValueError, match="further refusal"):
        selection.merge(original, _query())
    with pytest.raises(ValueError, match="feeder"):
        selection.merge(original, _retry(wrong_feeder=True))
    with pytest.raises(ValueError, match="excluded"):
        selection.merge(original, _query(reject=()))


@pytest.mark.parametrize("fault", ["dropped_sample", "changed_sample", "missing_chain", "dropped_row",
                                   "duplicate_departure", "compact_departure", "clock"])
def test_shifted_grid_and_unpaired_departures_fail_closed(selection, fault):
    retry = _retry()
    samples = retry["native_control"]["samples"]
    if fault == "dropped_sample":
        samples.pop()
    elif fault == "changed_sample":
        samples[-1].update(departure_seconds=90300, derived_civil_departure=_civil(90300))
    elif fault == "missing_chain":
        samples[2]["chains"].clear()
    elif fault == "dropped_row":
        retry["rows"].pop()
    elif fault == "duplicate_departure":
        retry["rows"][0]["departure_time"] = retry["rows"][5]["departure_time"]
    elif fault == "compact_departure":
        retry["boarding_assessment"]["corrected_rows"][0]["departure_time"] = _civil(90022)
    else:
        samples[3]["derived_civil_departure"] = _civil(90179)
    with pytest.raises(ValueError):
        selection.merge(_query(), retry)


@pytest.mark.parametrize("fault", ["wrong_feed", "ambiguous", "all_refused", "distinct_buses", "unshared",
                                   "frequency", "route", "boarding", "arrival", "duplicate", "missing_state"])
def test_trigger_binds_one_refused_and_retained_service_instance(selection, fault):
    query = _query(reject=(0, 1, 2, 3) if fault == "all_refused" else (2, 3))
    schedules = query["native_catalog_before"]["schedules"]
    samples = query["native_control"]["samples"]
    if fault == "wrong_feed":
        schedules[2]["scoped_trip_id"] = "other.gtfs:HRP_20261014_INTERSTOP_BC_60"
    elif fault == "ambiguous":
        schedules[3]["scoped_trip_id"] = schedules[2]["scoped_trip_id"]
    elif fault in ("distinct_buses", "unshared"):
        for i in ((2,) if fault == "distinct_buses" else (2, 3)):
            samples[i]["chains"][0][3].update(trip=1, board_time=91387, time=91687)
            query["rows"][ORIGINAL.index(i)*5+3]["departure_time"] = _civil(91387)
    elif fault == "frequency":
        schedules[2]["frequency_based"] = True
    elif fault == "route":
        query["rows"][3]["route_id"] = "different_route"
    elif fault == "boarding":
        samples[0]["chains"][0][3]["board_time"] += 1
    elif fault == "arrival":
        samples[1]["chains"][0][1]["time"] -= 1
    elif fault == "duplicate":
        schedules.append(deepcopy(schedules[2]))
    elif fault == "missing_state":
        samples[2]["chains"][0].pop()
    with pytest.raises(ValueError):
        selection.exclusion(query)


@pytest.mark.parametrize("fault", ["reason", "missing_refusal", "bool_index", "repeat", "unsorted",
                                   "count", "interleaved", "compact_index", "missing_leg"])
def test_trigger_requires_exact_partition_and_compact_mapping(selection, fault):
    query = _query()
    audit = query["boarding_assessment"]
    if fault == "reason":
        audit["rejections"][0]["reason"] = "unrelated failure"
    elif fault == "missing_refusal":
        audit["rejections"].pop()
    elif fault == "bool_index":
        audit["rejections"][0]["option"] = False
    elif fault == "repeat":
        audit["accepted_indices"] = [1, 1]
    elif fault == "unsorted":
        audit["accepted_indices"].reverse()
    elif fault == "count":
        audit["raw_options"] = 4.0
    elif fault == "interleaved":
        query["rows"][3]["option"] = 2
    elif fault == "compact_index":
        audit["corrected_rows"][3]["option"] = 1
    else:
        audit["corrected_rows"].pop()
    with pytest.raises(ValueError):
        selection.exclusion(query)


@pytest.mark.parametrize("path,value", [
    (("rows", 0, "option"), False),
    (("boarding_assessment", "corrected_rows", 0, "option"), 0.0),
    (("native_catalog_before", "schedules", 0, "pattern_index"), False),
    (("native_control", "samples", 0, "chains", 0, 1, "trip"), False),
])
def test_identity_fields_must_be_exact_integers(selection, path, value):
    first = _query()
    node = first
    for key in path[:-1]:
        node = node[key]
    node[path[-1]] = value
    with pytest.raises(ValueError):
        selection.exclusion(first)
