"""Declare samples at both first-BUS cutoffs, independent of live JVM output."""
from copy import deepcopy
from datetime import datetime, timedelta
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import routing_mixed_feasibility_oracle as oracle
import test_routing_boarding_boundary_oracle as previous


_GAPS = {"recover": (60, 120, 150), "exhausted": (58, 60), "valid": (61, 120)}
_NAMES = tuple(f"{family}_{key}" for family in ("mixed", "same_day") for key in _GAPS)


def _clock(seconds):
    return (datetime(2026, 10, 13) + timedelta(seconds=seconds)).isoformat()


def _catalog(query, gaps):
    for phase in ("before", "after"):
        rows = query["native_catalog_" + phase]["schedules"]
        first, second = rows
        rows.clear()
        for template, suffixes, clocks in (
            (first, ("EARLY", "LATE"), [(90240, 90599), (90300, 90600)]),
            (second, gaps, [(91267 + gap, 91567 + gap) for gap in gaps]),
        ):
            for i, (suffix, times) in enumerate(zip(suffixes, clocks, strict=True)):
                trip = template["trip_id"] + "_" + str(suffix)
                rows.append(dict(deepcopy(template), trip_index=i, trip_id=trip,
                                 scoped_trip_id=f'projected-{query["id"]}.gtfs:{trip}',
                                 arrivals=list(times), departures=list(times)))


def declared_query(name, *, retry=False):
    """Two boardable first buses and 58 later samples with no path.

    Raw options deliberately run in reverse sample order. The mixed case
    keeps raw option 1 under compact index 0, while option 0 is refused.
    """
    scenario = name.rsplit("_", 1)[1]
    gaps = [g for g in _GAPS[scenario] if not (retry and g == 60)]
    query = previous.declared.declared_query({"id": name, "mixed": name.startswith("mixed_"), "gap": 60})
    _catalog(query, gaps)
    template = query["rows"]
    query["rows"] = []
    samples = query["native_control"]["samples"] = [
        {"departure_seconds": sec, "derived_civil_departure": _clock(sec), "chains": []}
        for sec in (90167, 90227, *range(90228, 90286))]
    audit = query["boarding_assessment"] = previous._assessment(query, 59)
    audit["accepted_indices"] = []
    if retry and scenario == "exhausted":
        return query
    gap = 120 if retry else 61 if scenario == "valid" else 60
    bc = 91267 + gap
    audit.update(raw_options=2, outcome="mixed" if gap == 60 else "accepted")
    for i, (sample, board, arrival, trip_index) in enumerate(((90227, 90300, 90600, 1), (90167, 90240, 90599, 0))):
        chain = previous.original._chain(sample)
        chain[1].update(trip=trip_index, board_time=board, time=arrival)
        chain[2]["time"] = arrival + 666
        chain[3].update(trip=gaps.index(gap), board_time=bc, time=bc+300)
        chain[4]["time"] = bc + 312
        samples[trip_index]["chains"].append(chain)
        group = [dict(deepcopy(row), option=i) for row in template]
        group[0]["departure_time"] = _clock(sample)
        group[1].update(departure_time=_clock(board), travel_time_seconds=float(arrival-board), wait_time_seconds=61.0)
        group[2]["departure_time"] = _clock(arrival + 60)
        group[3].update(departure_time=_clock(bc), wait_time_seconds=float(gap + i + 1))
        group[4]["departure_time"] = _clock(bc + 360)
        query["rows"].extend(group)
        if gap + i == 60:
            audit["rejections"].append({"option": i, "reason": previous.REASON})
            continue
        copied = [dict(deepcopy(row), option=len(audit["accepted_indices"])) for row in group]
        copied[2].update(departure_time=_clock(arrival), wait_time_seconds=0.0)
        copied[3]["wait_time_seconds"] = float(gap + i)
        audit["accepted_indices"].append(i)
        audit["corrected_rows"].extend(copied)
        audit["modifications"].append({
            "option": i, "raw_transfer_departure": _clock(arrival + 60),
            "corrected_transfer_departure": _clock(arrival), "raw_transfer_arrival": _clock(arrival + 727),
            "corrected_transfer_arrival": _clock(arrival + 667), "physical_transfer_seconds": 667.0,
            "native_transfer_seconds": 666, "raw_transfer_wait_seconds": 59.0,
            "corrected_transfer_wait_seconds": 0.0, "raw_bus_wait_seconds": float(gap + i + 1),
            "corrected_bus_wait_seconds": float(gap + i),
        })
    audit["raw_leg_extras"] = previous._attributes(query["rows"], name)
    audit["corrected_leg_extras"] = previous._attributes(audit["corrected_rows"], name)
    return query


@pytest.fixture(scope="module")
def references():
    return oracle.four_stop.walking_references()


@pytest.fixture(scope="module")
def ledgers():
    return {name: oracle.fixture.expected_ledger(name) for name in _NAMES}


def excluded(name):
    return f"projected-{name}.gtfs:HRP_20261014_INTERSTOP_BC_60"


@pytest.mark.parametrize("name", _NAMES)
def test_base_decisions_follow_native_samples_not_raw_order(name, references, ledgers):
    query = declared_query(name)
    ledger = ledgers[name]
    before = deepcopy((query, ledger))
    result = oracle.inspect_query(query, ledger, references)
    assert (query, ledger) == before
    assert list(result) == [90167, 90227, *range(90228, 90286)]
    assert all(value is None for sec, value in result.items() if sec >= 90228)
    valid = name.endswith("_valid")
    gap = 61 if valid else 60
    for i, (sec, first, compact) in enumerate(((90227, "LATE", 0 if valid else None),
                                                (90167, "EARLY", 1 if valid else 0))):
        assert result[sec] == {
            "raw_option": i, "corrected_option": compact, "first_trip_id": "INTERSTOP_AB_" + first,
            "second_trip_id": f"INTERSTOP_BC_{gap}", "physical_gap_seconds": gap+i,
            "scoped_trip_id": f"projected-{name}.gtfs:HRP_20261014_INTERSTOP_BC_{gap}",
        }


@pytest.mark.parametrize("name", [n for n in _NAMES if not n.endswith("_valid")])
def test_private_ledger_preserves_original_feed_and_first_bus_indexes(name, references, ledgers):
    query = declared_query(name, retry=True)
    result = oracle.inspect_query(query, ledgers[name], references, excluded=excluded(name))
    assert len(result) == 60
    if name.endswith("_exhausted"):
        assert set(result.values()) == {None}
    else:
        assert sum(value is not None for value in result.values()) == 2
        for i, sec in enumerate((90227, 90167)):
            assert result[sec]["raw_option"] == result[sec]["corrected_option"] == i
            assert result[sec]["second_trip_id"] == "INTERSTOP_BC_120"
            assert result[sec]["physical_gap_seconds"] == 120 + i
            assert result[sec]["scoped_trip_id"] == f"projected-{name}.gtfs:HRP_20261014_INTERSTOP_BC_120"


@pytest.mark.parametrize("suffix", [None, "INTERSTOP_BC_60", "other:HRP_20261014_INTERSTOP_BC_60",
    "projected-mixed_recover.gtfs:HRP_20261014_INTERSTOP_BC_120",
    "projected-mixed_recover.gtfs:HRP_20261013_INTERSTOP_AB_LATE",
    "projected-mixed_recover.gtfs:HRP_20261013_INTERSTOP_BC_60"])
def test_no_unscoped_or_unmatched_exclusion(references, ledgers, suffix):
    name = "mixed_recover"
    with pytest.raises(ValueError):
        oracle.inspect_query(declared_query(name, retry=True), ledgers[name], references, excluded=suffix)


@pytest.mark.parametrize("path,value", [
    (("calendar_decisions", 0, "active"), True),
    (("instances", 0, "original_trip_id"), "INTERSTOP_AB_LATE"),
    (("instances", 1, "original_departures", 0), 90301),
    (("instances", 5, "original_arrivals", 1), 90600),
    (("instances", 6, "active"), 1),
    (("instances", 12, "projected_service_id"), "OTHER"),
    (("instances", 13, "civil_departures", 1), "2026-10-14T01:28:08"),
    (("instances", 14, "projected_arrivals", 0), 91418),
    (("instances", 19, "original_stop_ids", 0), "INTERSTOP_B_IN"),
])
def test_calendar_and_trip_clocks_rebuilt_even_if_generator_is_wrong(
        path, value, references, ledgers, monkeypatch):
    name = "mixed_recover"
    ledger = deepcopy(ledgers[name])
    previous.declared._change(ledger, path, value)
    monkeypatch.setattr(oracle.fixture, "expected_ledger", lambda _name: ledger)
    with pytest.raises(ValueError):
        oracle.inspect_query(declared_query(name), ledger, references)


@pytest.mark.parametrize("path,value", [
    (("schedules", 0, "arrivals", 1), 90600),
    (("schedules", 1, "trip_index"), True),
    (("schedules", 1, "trip_id"), "HRP_20261013_INTERSTOP_AB_EARLY"),
    (("schedules", 2, "frequency_based"), 0),
    (("schedules", 3, "departures", 0), 91388),
    (("schedules", 4, "service_code"), 0),
    (("schedules", 4, "route_id"), "UNUSED"),
    (("schedules", 4, "scoped_trip_id"), "other:HRP_20261014_INTERSTOP_BC_150"),
    (("services", 1, "service_id"), "HRP_20261013_INTERSTOP_SECOND"),
    (("stops", 3, "stop_index"), 2),
])
def test_even_matching_before_after_catalogs_require_all_real_schedules(path, value, references, ledgers):
    name = "mixed_recover"
    query = declared_query(name)
    for stage in ("native_catalog_before", "native_catalog_after"):
        previous.declared._change(query[stage], path, value)
    with pytest.raises(ValueError, match="catalog"):
        oracle.inspect_query(query, ledgers[name], references)


@pytest.mark.parametrize("path,value", [
    (("request", "from_time"), 90001),
    (("request_after", "max_rides"), 1),
    (("costs_before", "access", 0, "seconds"), 13),
    (("costs_after", "egress", 0, "seconds"), 11),
    (("active_services", 1), True),
    (("samples", 0, "chains"), []),
    (("samples", 0, "chains", 0, 0, "time"), 90180),
    (("samples", 0, "chains", 0, 1, "board_time"), 90300),
    (("samples", 0, "chains", 0, 1, "time"), 90600),
    (("samples", 1, "chains", 0, 1, "trip"), 0),
    (("samples", 1, "chains", 0, 2, "time"), 91267),
    (("samples", 1, "chains", 0, 3, "trip"), True),
    (("samples", 1, "chains", 0, 3, "board_time"), 91387),
    (("samples", 1, "chains", 0, 4, "time"), 91640),
    (("samples", 2, "chains"), [[]]),
    (("samples", 59, "derived_civil_departure"), "2026-10-13T01:04:45"),
    (("samples", 59, "departure_seconds"), 90284),
])
def test_each_native_request_cost_clock_and_chain_is_checked(path, value, references, ledgers):
    query = declared_query("same_day_exhausted")
    previous.declared._change(query["native_control"], path, value)
    with pytest.raises(ValueError):
        oracle.inspect_query(query, ledgers[query["id"]], references)


@pytest.mark.parametrize("path,value", [
    (("raw_options",), 2.0),
    (("accepted_indices",), [0]),
    (("accepted_indices",), [True]),
    (("outcome",), "accepted"),
    (("rejections", 0, "reason"), "missed"),
    (("rejections", 0, "option"), 1),
    (("rejections", 0, "option"), False),
    (("modifications", 0, "option"), 0),
    (("modifications", 0, "raw_bus_wait_seconds"), 61.0),
    (("request_unchanged",), False),
    (("upstream_source_sha256", "r5/trip.py"), "0"*64),
    (("chronology_source_sha256",), "0"*64),
    (("raw_leg_extras", 1, "feed"), "wrong"),
    (("raw_leg_extras", 2, "arrival_time"), "2026-10-14T01:21:07"),
    (("corrected_leg_extras", 2, "option"), 1),
    (("corrected_leg_extras", 2, "arrival_time"), "2026-10-14T01:21:07"),
    (("corrected_leg_extras", 3, "feed"), "wrong"),
    (("corrected_rows", 0, "option"), 1),
    (("corrected_rows", 1, "travel_time_seconds"), 300.0),
    (("corrected_rows", 2, "wait_time_seconds"), 59.0),
    (("corrected_rows", 3, "wait_time_seconds"), 60.0),
    (("corrected_rows", 4, "departure_time"), "2026-10-14T01:28:08"),
    (("extra",), 1),
])
def test_all_refusals_and_compact_corrections_are_derived(path, value, references, ledgers):
    query = declared_query("mixed_recover")
    previous.declared._change(query["boarding_assessment"], path, value)
    with pytest.raises(ValueError):
        oracle.inspect_query(query, ledgers[query["id"]], references)


@pytest.mark.parametrize("path,value", [
    (("rows", 0, "departure_time"), "2026-10-14T01:03:47.500"),
    (("rows", 0, "travel_time_seconds"), 12.5),
    (("rows", 1, "wait_time_seconds"), 60.0),
    (("rows", 2, "wait_time_seconds"), 60.0),
    (("rows", 2, "distance_m"), 666.0),
    (("rows", 3, "wait_time_seconds"), 60.0),
    (("rows", 4, "mode"), "BUS"),
    (("rows", 5, "departure_time"), "2026-10-14T01:03:47"),
    (("rows", 6, "start_stop_id"), "INTERSTOP_C"),
    (("street_transfers_before", 1, "transfers", 1, "distance_mm"), 667000),
    (("walking_controls", 2, "rows", 0, "travel_time_seconds"), 666.0),
    (("active_service_bits",), [1]),
    (("geometry_crs",), "EPSG:3857"),
    (("transport_modes",), ["BUS", "WALK"]),
])
def test_preserve_even_refused_raw_options_and_fixed_walks(path, value, references, ledgers):
    query = declared_query("mixed_recover")
    previous.declared._change(query, path, value)
    with pytest.raises(ValueError):
        oracle.inspect_query(query, ledgers[query["id"]], references)


@pytest.mark.parametrize("fault", ["extra_chain", "missing_sample", "scrambled", "missing_option",
                                   "extra_copy", "missing_copy", "extra_leg", "duplicate_options"])
def test_inventory_cannot_drop_duplicate_or_invent_work(fault, references, ledgers):
    query = declared_query("mixed_recover")
    samples = query["native_control"]["samples"]
    audit = query["boarding_assessment"]
    if fault == "extra_chain":
        samples[0]["chains"] *= 2
    elif fault == "missing_sample":
        samples.pop()
    elif fault == "scrambled":
        samples[-1], samples[-2] = samples[-2], samples[-1]
    elif fault == "missing_option":
        del query["rows"][5:]
    elif fault == "extra_copy":
        audit["corrected_rows"].extend(dict(row, option=1) for row in audit["corrected_rows"][:5])
    elif fault == "missing_copy":
        audit["corrected_rows"] = []
        audit["corrected_leg_extras"] = []
    elif fault == "extra_leg":
        audit["raw_leg_extras"].append(audit["raw_leg_extras"][0])
    else:
        query["rows"][5:] = [dict(row, option=1) for row in query["rows"][:5]]
    with pytest.raises(ValueError):
        oracle.inspect_query(query, ledgers[query["id"]], references)
