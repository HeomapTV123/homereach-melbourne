"""Replay the three destinations and challenge the native and serialized observations."""
from copy import deepcopy
import importlib
import json
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def evidence():
    return json.loads((ROOT / "docs/evidence/routing_final_walk_linux_2026-12-12.json").read_bytes())


@pytest.fixture
def worker(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    return importlib.import_module("_routing_final_walk_worker")


@pytest.fixture
def oracle(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    return importlib.import_module("routing_final_walk_oracle")


def test_recompute_summary_without_worker_or_jvm(evidence, oracle, worker, monkeypatch):
    def unexpected(*args):
        pytest.fail("Offline validation must be independent of the worker.")

    monkeypatch.setattr(worker, "_rank", unexpected)
    monkeypatch.setattr(worker.native, "initialize_engine", unexpected)
    data = deepcopy(evidence)
    expected = dict(cases_passed=3, both_reachable_samples=81, stop_only_mistakes=27,
                    destination_ties=27, no_path_samples=66, final_options=114, python_slower_options=27)
    for field in (*expected, "final_walk_verified"):
        data.pop(field)
    assert oracle.validate_final_walk(data) == []
    assert data["final_walk_verified"] is True
    assert {key: data[key] for key in expected} == expected
    assert data == evidence


@pytest.mark.parametrize("index,extra_walk,winner,end", [
    (0, 59, "EXPRESS", 29763), (1, 60, "LOCAL", 29764), (2, 61, "LOCAL", 29763),
])
def test_arrival_includes_final_walk_and_one_pad_in_either_chain_order(
        worker, evidence, index, extra_walk, winner, end):
    network = evidence["networks"][0]
    query = network["queries"][index]
    walks = query["walks_before"]["costs"]["egress"]
    assert walks[0]["seconds"] - walks[1]["seconds"] == extra_walk
    samples = deepcopy(query["native_control"]["samples"])
    for sample in samples:
        sample["chains"].reverse()
    decisions = worker._rank(samples, network["native_catalog_before"])
    assert decisions == query["decisions"]
    assert [row["by_stop"] for row in decisions] == ["both.gtfs:EXPRESS"] * 38 + [None] * 22
    assert [row["by_destination"] for row in decisions] == (
        ["both.gtfs:" + winner] * 27 + ["both.gtfs:EXPRESS"] * 11 + [None] * 22)
    assert [row["arrival_with_pad"] for row in decisions[:27]] == [end] * 27
    assert all(row["arrival_with_pad"] is None for row in decisions[38:])


@pytest.mark.parametrize("invalid", ["slack", "walk"])
def test_worker_refuses_boarding_at_equality_or_missing_walk(worker, evidence, invalid):
    network = evidence["networks"][0]
    sample = deepcopy(network["queries"][0]["native_control"]["samples"][0])
    access, bus, egress = sample["chains"][0]
    if invalid == "slack":
        access["time"] = bus["board_time"] - 60
    else:
        egress["time"] = bus["time"]
    with pytest.raises(ValueError):
        worker._rank([sample], network["native_catalog_before"])


@pytest.mark.parametrize("alter", [
    lambda d: d["networks"].pop(),
    lambda d: d["networks"][1]["queries"].pop(),
    lambda d: d["networks"][2].update(active_service_bits=[0, 1]),
    lambda d: d["networks"][0]["native_catalog_after"]["schedules"][0].update(trip_index=1),
    lambda d: d["networks"][0]["walking_index"].update(restored=False),
    lambda d: d["networks"][0]["street_transfers_before"][0]["transfers"].clear(),
    lambda d: d["walking_correction"]["geometry"].update(restored=False),
    lambda d: d.update(explicit_egress_pad_seconds=0),
    lambda d: d.update(native_transit_router_modified=True),
    lambda d: d.update(temporary_workspace_removed=False),
    lambda d: d.update(protected_inputs_unchanged=False),
    lambda d: d.update(routing_ready=True),
    lambda d: d.update(production_correction=True),
    lambda d: d.update(real_project_datasets_read=1),
    lambda d: d.update(melbourne_journeys_computed=1),
])
def test_incomplete_controls_or_changed_scope_are_rejected(evidence, oracle, alter):
    data = deepcopy(evidence)
    alter(data)
    assert oracle.validate_final_walk(data)
    assert data["final_walk_verified"] is False


@pytest.mark.parametrize("alter", [
    lambda q, s: s.pop(),
    lambda q, s: s.__setitem__(1, deepcopy(s[0])),
    lambda q, s: s[-1].update(departure_seconds=29158),
    lambda q, s: s[0].update(derived_civil_departure="2026-10-14T08:00:04"),
    lambda q, s: s[0]["chains"].pop(),
    lambda q, s: s[0]["chains"][0][1].update(trip=1),
    lambda q, s: s[0]["chains"][0][2].update(time=29705),
    lambda q, s: q["native_control"]["request"].update(native_date="2026-10-14"),
    lambda q, s: q["walks_before"]["paths"]["egress"][0]["geometry"]["coordinates"].reverse(),
    lambda q, s: q["walks_after"]["costs"]["egress"][1].update(seconds=303),
    lambda q, s: q["decisions"][0].update(by_destination="both.gtfs:EXPRESS"),
    lambda q, s: q["decisions"][0].update(arrival_with_pad=29704),
    lambda q, s: q["decisions"][-1].update(by_stop="both.gtfs:LOCAL"),
    lambda q, s: q["rows"].pop(),
    lambda q, s: q["rows"][0].update(departure_time="2026-10-13T08:06:00"),
    lambda q, s: q["rows"][1].update(end_stop_id="INTERSTOP_B_IN"),
    lambda q, s: q["rows"][2].update(wait_time_seconds=60.0),
    lambda q, s: q["rows"][2].update(travel_time_seconds=304.0),
])
def test_changed_tie_case_observations_are_rejected(evidence, oracle, alter):
    data = deepcopy(evidence)
    query = data["networks"][0]["queries"][1]
    alter(query, query["native_control"]["samples"])
    assert oracle.validate_final_walk(data)
    assert data["final_walk_verified"] is False
