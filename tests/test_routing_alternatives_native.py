"""Check complete native choice inventories using declared paths and schedules."""
from copy import deepcopy
from datetime import timedelta
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import routing_alternatives_fixture as fixture
import routing_alternatives_native as native
import test_routing_boarding_boundary_native as previous


# Explicit projected clocks and trip choices for the declared examples.
TIMES = {59: 91326, 60: 91327, 61: 91328, 120: 91387, 150: 91417}
CHOICES = (60, 120, 61, 60, None, 120) * 2


def declared_query(case):
    chosen = CHOICES[native.CASES.index(case)]
    name = case["id"]
    query = previous.declared_query({"id": name, "mixed": name.startswith("mixed_"),
                                     "gap": 59 if chosen is None else 61})
    for phase in ("before", "after"):
        schedules = query["native_catalog_" + phase]["schedules"]
        bc = schedules.pop()
        for index, gap in enumerate(case["gaps"]):
            departure = TIMES[gap]
            trip = f"HRP_20261014_INTERSTOP_BC_{gap}"
            schedules.append(dict(deepcopy(bc), trip_index=index, trip_id=trip,
                                  scoped_trip_id=f"projected-{name}.gtfs:{trip}",
                                  arrivals=[departure, departure + 300], departures=[departure, departure + 300]))
    if chosen is not None:
        departure = TIMES[chosen]
        chain = query["native_control"]["samples"][0]["chains"][0]
        chain[3].update(board_time=departure, time=departure + 300, trip=case["gaps"].index(chosen))
        chain[4]["time"] = departure + 312
        rows = query["rows"]
        rows[3].update(departure_time=(previous.ANCHOR + timedelta(seconds=departure)).isoformat(),
                       wait_time_seconds=float(chosen + 1))
        rows[4]["departure_time"] = (previous.ANCHOR + timedelta(seconds=departure + 360)).isoformat()
    return query


@pytest.fixture(scope="module")
def references():
    return native.four_stop.walking_references()


@pytest.fixture(scope="module")
def ledgers(tmp_path_factory):
    work = tmp_path_factory.mktemp("alternatives")
    fixture.write_fixtures(work)
    return fixture.read_sidecar(work)


@pytest.mark.parametrize("case,chosen", tuple(zip(native.CASES, CHOICES, strict=True)),
                         ids=[c["id"] for c in native.CASES])
def test_earliest_native_departure_and_isolated_view(case, chosen, ledgers, references):
    query = declared_query(case)
    ledger = ledgers[case["id"]]
    before = deepcopy((query, ledger))
    info = native.inspect_case(query, ledger, case, references)
    assert info["selected_gap"] == chosen
    assert info["native_sample_count"] == 60
    assert info["physical_gap_seconds"] == (chosen or 59)
    assert info["native_gap_seconds"] == (chosen or 59) + 1
    assert info["native_departures"] == ([90027] if chosen else [])
    assert info["selected_trip_id"] == (f"INTERSTOP_BC_{chosen}" if chosen else None)
    assert len(info["schedules"]) == len(info["instances"]) == 1 + int(bool(chosen))
    if chosen:
        real_trip = f"HRP_20261014_INTERSTOP_BC_{chosen}"
        assert info["schedules"][1, case["gaps"].index(chosen)]["trip_id"] == real_trip
        assert info["instances"][real_trip]["original_trip_id"] == "INTERSTOP_BC"
    assert before == (query, ledger)


@pytest.mark.parametrize("change", [{"gaps": (60, 150)}, {"gaps": (60.0, 120, 150)}, {"gaps": [60, 120, 150]},
                                    {"template": "same_day_transfer"}, {"id": "mixed_other"}, {"extra": 0}])
def test_reject_changed_case(change):
    with pytest.raises(ValueError, match="scenario"):
        native.service_case(dict(native.CASES[0], **change))


@pytest.mark.parametrize("path,value", [
    (("source_sha256",), "d" * 64), (("projected_table_sha256", "stop_times.txt"), "b" * 64),
    (("instances", 2, "original_arrivals", 1), 5290), (("instances", 3, "active"), True),
    (("instances", 10, "original_trip_id"), "INTERSTOP_BC_60"), (("instances", 10, "active"), 1),
    (("instances", 11, "projected_departures", 0), 91418), (("production_ready",), True),
])
def test_projection_binds_selected_unselected_and_inactive(path, value, ledgers, references):
    case = native.CASES[0]
    ledger = deepcopy(ledgers[case["id"]])
    previous._change(ledger, path, value)
    with pytest.raises(ValueError, match="ledger"):
        native.inspect_case(declared_query(case), ledger, case, references)


@pytest.mark.parametrize("path,value", [
    (("schedules", 2, "departures", 0), 91388), (("schedules", 2, "trip_index"), 0),
    (("schedules", 3, "pattern_index"), 2), (("schedules", 3, "service_code"), 0),
    (("schedules", 3, "service_code"), True), (("schedules", 3, "trip_id"), "HRP_20261014_INTERSTOP_BC_120"),
    (("schedules", 3, "scoped_trip_id"), "other:HRP_20261014_INTERSTOP_BC_150"),
    (("schedules", 3, "frequency_based"), True), (("schedules", 3, "stop_indices"), [1, 3]),
    (("schedules", 3, "extra"), 1), (("stops", 1, "stop_index"), True),
    (("services", 1, "service_id"), "HRP_20261013_INTERSTOP_SECOND"),
])
def test_full_catalog_required_even_when_only_first_departure_used(path, value, ledgers, references):
    case = native.CASES[0]
    query = declared_query(case)
    for phase in ("before", "after"):
        previous._change(query["native_catalog_" + phase], path, value)
    with pytest.raises(ValueError, match="catalog"):
        native.inspect_case(query, ledgers[case["id"]], case, references)


@pytest.mark.parametrize("index,alternative", [(0, 120), (1, 150), (2, 120), (3, 59), (5, 59)])
def test_correct_clocks_for_wrong_choice_do_not_suffice(index, alternative, ledgers, references):
    case = native.CASES[index]
    query = declared_query(case)
    chain = query["native_control"]["samples"][0]["chains"][0]
    tick = TIMES[alternative]
    chain[3].update(trip=case["gaps"].index(alternative), board_time=tick, time=tick + 300)
    chain[4]["time"] = tick + 312
    with pytest.raises(ValueError, match="unknown or inactive"):
        native.inspect_case(query, ledgers[case["id"]], case, references)


@pytest.mark.parametrize("index", [0, 1, 3, 4, 5])
@pytest.mark.parametrize("path,value", [
    (("native_control", "samples", 0, "departure_seconds"), 90028),
    (("native_control", "samples", 1, "extra"), False),
    (("native_control", "request", "max_rides"), 1), (("native_control", "active_services"), [0]),
    (("active_service_bits",), [0, True]), (("max_time_seconds",), 1800.0),
    (("walking_index", "graph_sha256_before"), "6" * 64),
    (("walking_controls", 2, "rows", 0, "travel_time_seconds"), 666.0),
    (("clock_alignment", "restored"), False),
])
def test_controls_apply_to_every_outcome(index, path, value, ledgers, references):
    case = native.CASES[index]
    query = declared_query(case)
    previous._change(query, path, value)
    with pytest.raises(ValueError):
        native.inspect_case(query, ledgers[case["id"]], case, references)


@pytest.mark.parametrize("index", [0, 4, 5])
def test_missing_or_spurious_native_paths(index, ledgers, references):
    case = native.CASES[index]
    query = declared_query(case)
    sample = query["native_control"]["samples"][0]
    sample["chains"] = [] if sample["chains"] else [previous.declared._chain()]
    with pytest.raises(ValueError, match="path count"):
        native.inspect_case(query, ledgers[case["id"]], case, references)
