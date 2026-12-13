"""Replay the combined search against the earlier isolated-service journeys."""
from copy import deepcopy
from datetime import datetime
import importlib
from itertools import batched
import json
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/evidence"


@pytest.fixture(scope="module")
def evidence():
    return json.loads((EVIDENCE / "routing_all_paths_linux_2026-12-13.json").read_bytes())


@pytest.fixture
def validate(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    return importlib.import_module("routing_all_paths_oracle").validate_all_paths


def test_rebuild_totals_and_ignore_native_chain_order(evidence, validate):
    data = deepcopy(evidence)
    totals = dict(cases_passed=3, native_samples=180, candidate_options=195, candidate_legs=585,
                  dual_samples=81, no_path_samples=66, final_options=114, local_selected=54,
                  express_selected=60, time_improvements=27, ties=27)
    for field in (*totals, "case_diagnostics", "all_paths_verified"):
        del data[field]
    assert validate(data) == []
    assert data["all_paths_verified"] is True
    assert {key: data[key] for key in totals} == totals
    assert data == evidence
    for query in data["networks"][0]["queries"]:
        for sample in query["native_control"]["samples"]:
            sample["chains"].reverse()
    assert validate(data) == []
    assert data["case_diagnostics"] == evidence["case_diagnostics"]


def _seconds(stamp):
    return (datetime.fromisoformat(stamp) - datetime(2026, 10, 13)).total_seconds()


@pytest.mark.parametrize("platform", ["linux", "windows"])
def test_every_candidate_and_selection_matches_prior_controls(evidence, platform):
    prior = json.loads((EVIDENCE / f"routing_final_walk_{platform}_2026-12-12.json").read_bytes())
    both, local, express = prior["networks"]
    queries = evidence["networks"][0]["queries"]
    for i, (query, case) in enumerate(zip(queries, prior["case_diagnostics"], strict=True)):
        assert query["destination_lon"] == case["destination_lon"]
        # Each earlier calendar assigned its own option numbers, in a different order.
        controls = {}
        for network in (local, express):
            for legs in batched(network["queries"][i]["rows"], 3):
                access, bus, _ = legs
                controls[access["departure_time"], bus["route_id"]] = (network["id"], legs)
        assert len(controls) == len(query["candidates"]) == 65
        references = {}
        groups = zip(query["candidates"], batched(query["rows"], 3), strict=True)
        for option, (candidate, rows) in enumerate(groups):
            name, legs = controls.pop((rows[0]["departure_time"], rows[1]["route_id"]))
            access, bus, walk = legs
            expected = [dict(leg, option=option) for leg in legs]
            if platform == "windows":
                expected[1]["distance_m"] = pytest.approx(bus["distance_m"], rel=0, abs=2e-10)
            assert list(rows) == expected
            arrival = _seconds(walk["departure_time"]) + walk["travel_time_seconds"]
            assert candidate == dict(option=option, departure_seconds=_seconds(access["departure_time"]),
                                     scoped_trip_id="both.gtfs:" + bus["route_id"], arrival_with_pad=arrival)
            references[name, bus["option"]] = candidate
        assert not controls

        winners = {ref["departure_seconds"]: ref for ref in case["selected_controls"]}
        assert len(winners) == 38
        for choice, old in zip(query["decisions"], both["queries"][i]["decisions"], strict=True):
            start = old["departure_seconds"]
            if old["by_destination"] is None:
                assert choice == dict(departure_seconds=start, option=None,
                                      scoped_trip_id=None, arrival_with_pad=None)
            else:
                ref = winners.pop(start)
                assert choice == references[ref["control"], ref["option"]]
                assert choice["departure_seconds"] == start
                assert choice["arrival_with_pad"] == _seconds(ref["destination_arrival"])
        assert not winners


@pytest.mark.parametrize("alter", [
    pytest.param(lambda d, q: d.update(single_service_searches=1), id="fallback-search"),
    pytest.param(lambda d, q: d.update(native_queries_attempted=9), id="extra-queries"),
    pytest.param(lambda d, q: d.update(serializer_source_sha256="0" * 64), id="unverified-serializer"),
    pytest.param(lambda d, q: d.update(routing_ready=True), id="production-claim"),
    pytest.param(lambda d, q: q.update(order_invariant=False), id="order-dependent"),
    pytest.param(lambda d, q: q["native_control"]["samples"][0]["chains"].pop(), id="missing-chain"),
    pytest.param(lambda d, q: q["candidates"].pop(1), id="missing-unselected-option"),
    pytest.param(lambda d, q: q["candidates"][1].update(option=0), id="duplicate-option"),
    pytest.param(lambda d, q: q["candidates"][1].update(arrival_with_pad=29704), id="missing-pad"),
    pytest.param(lambda d, q: q["candidates"][1].update(scoped_trip_id="local_only.gtfs:LOCAL"), id="wrong-trip"),
    pytest.param(lambda d, q: q["rows"].extend(q["rows"][:3]), id="extra-legs"),
    pytest.param(lambda d, q: q["rows"].pop(), id="incomplete-journey"),
    pytest.param(lambda d, q: q["rows"][4].update(route_id="LOCAL"), id="swapped-bus"),
    pytest.param(lambda d, q: q["rows"][5].update(travel_time_seconds=304.0), id="wrong-final-walk"),
    pytest.param(lambda d, q: q["decisions"][0].update(q["candidates"][1]), id="later-boarder-wins-tie"),
    pytest.param(lambda d, q: q["decisions"][0].update(option=2), id="wrong-departure-reference"),
    pytest.param(lambda d, q: q["decisions"][-1].update(option=0), id="phantom-journey"),
])
def test_reject_changed_search_or_tie_case(evidence, validate, alter):
    data = deepcopy(evidence)
    alter(data, data["networks"][0]["queries"][1])
    assert validate(data)
    assert data["all_paths_verified"] is False
