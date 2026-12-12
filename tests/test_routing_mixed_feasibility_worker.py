"""Exercise real per-option checks and serial retry orchestration without a JVM."""
from contextlib import nullcontext
from copy import deepcopy
from datetime import timedelta
import importlib
import sys
from types import SimpleNamespace as Box

import pytest

from test_routing_boarding_boundary_worker import assess, boundary_trip, query, runtime, staged
from test_routing_mixed_feasibility_observations import declared_query


@pytest.fixture
def worker(monkeypatch):
    monkeypatch.setattr(sys, "dont_write_bytecode", True)
    monkeypatch.setattr(sys, "path", sys.path.copy())
    module = importlib.import_module("_routing_mixed_feasibility_worker")
    monkeypatch.setattr(module.native, "initialize_engine", lambda *_: pytest.fail("Unexpected engine launch"))
    return module


@pytest.mark.parametrize("name", ["source-same_day_valid.gtfs.zip", "projected-mixed_exhausted.gtfs.zip",
                                  "mixed-feasibility-projections.json", "streets.osm.pbf", "r5-v7.5.1-r5py-all.jar"])
def test_reject_changed_staged_files_before_loading_engine(worker, staged, name):
    path = staged / name
    path.write_bytes(path.read_bytes() + b"!")
    with pytest.raises(ValueError):
        worker.execute(staged, {})


def _trip(runtime, early, offset):
    """Both feeders reach the same bus, with 61 or 60 seconds of physical slack."""
    trip = boundary_trip(runtime, 60, offset)
    if early:
        first, walk, second = trip.legs[1:4]
        first.departure_time -= timedelta(minutes=1)
        first.wait_time -= timedelta(minutes=1)
        first.travel_time += timedelta(seconds=59)
        walk.departure_time -= timedelta(seconds=1)
        walk.arrival_time -= timedelta(seconds=1)
        second.wait_time += timedelta(seconds=1)
    return trip


@pytest.mark.parametrize("early_indices", [[0, 2], [1, 3], [0, 1], [2, 3], [], [0, 1, 2, 3]])
def test_mixed_cache_reindexes_only_accepted_copies(worker, runtime, query, early_indices):
    query.observed["id"] = "mixed_recover"
    trips = runtime.network.raw_trips = [
        _trip(runtime, i in early_indices, (150 if i in early_indices else 200) + i) for i in range(4)]
    rows, extras = worker.chronology._snapshot(trips)
    query.run()
    audit = query.observed["boarding_assessment"]
    assert runtime.network.calls == 1 and query.observed["rows"] == rows
    assert audit["case_id"] == "mixed_recover" and audit["raw_leg_extras"] == extras
    assert audit["accepted_indices"] == early_indices
    assert [item["option"] for item in audit["modifications"]] == early_indices
    assert audit["rejections"] == [{"option": i, "reason": worker.boundary.SLACK_ERROR}
                                   for i in range(4) if i not in early_indices]
    assert audit["outcome"] == {0: "rejected", 2: "mixed", 4: "accepted"}[len(early_indices)]
    for field in ("corrected_rows", "corrected_leg_extras"):
        assert [r["option"] for r in audit[field]] == [i for i in range(len(early_indices)) for _ in range(5)]
    for compact, raw in enumerate(early_indices):
        group = audit["corrected_rows"][compact * 5:compact * 5 + 5]
        assert group[0]["departure_time"] == rows[raw * 5]["departure_time"]
        assert group[2]["departure_time"] == "2026-10-14T01:09:59"
        assert group[3]["wait_time_seconds"] == 61
        assert audit["corrected_leg_extras"][compact * 5 + 2]["arrival_time"] == "2026-10-14T01:21:06"
    assert worker.chronology._snapshot(trips) == [rows, extras]


def test_empty_retry_has_no_accepted_or_rejected_options(worker, runtime):
    audit = assess(worker, runtime, [])
    assert audit["outcome"] == "no_native_path" and audit["raw_options"] == 0
    assert audit["accepted_indices"] == audit["rejections"] == audit["corrected_rows"] == []
    with pytest.raises(ValueError, match="distance"):
        assess(worker, runtime, [], transfers=[])


@pytest.mark.parametrize("fault", ["missing_cache", "different_rows", "duplicate", "native", "cache_swap"])
def test_failed_planner_is_never_a_partial_success(worker, runtime, query, monkeypatch, fault):
    runtime.network.raw_trips = [_trip(runtime, False, 200), _trip(runtime, True, 150)]
    query.fault = fault
    original = worker._assess

    def swap(*args):
        audit = original(*args)
        query.planner.transit_paths = list(args[0])
        return audit

    if fault == "cache_swap":
        monkeypatch.setattr(worker, "_assess", swap)
    with pytest.raises((RuntimeError, ValueError)):
        query.run()
    assert "boarding_assessment" not in query.observed
    assert query.events[-2:] == ["restore_clock", "restore_bounds"]


def test_non_slack_error_after_acceptance_and_refusal_propagates(worker, runtime):
    trips = [_trip(runtime, True, 150), _trip(runtime, False, 200), _trip(runtime, False, 201)]
    trips[2].legs[3].wait_time += timedelta(seconds=1)
    with pytest.raises(RuntimeError, match="upstream formula"):
        assess(worker, runtime, trips)


def test_later_option_cannot_change_previously_assessed_cache(worker, runtime, monkeypatch):
    trips = [_trip(runtime, True, 150), _trip(runtime, False, 200)]
    original = worker.boundary._assess

    def change_previous(current, *args):
        result = original(current, *args)
        if current and current[0] is trips[1]:
            trips[0].legs[3].feed = "changed"
        return result

    monkeypatch.setattr(worker.boundary, "_assess", change_previous)
    with pytest.raises(ValueError, match="planner cache"):
        assess(worker, runtime, trips)


@pytest.mark.parametrize("fault", [None, "alias", "late_alias", "base_changed", "catalog", "transfers"])
def test_only_mixed_queries_retry_and_only_their_refusals_change(worker, staged, monkeypatch, fault):
    """Dispatch real selection and merge over declared original and private searches."""
    names, private = [], []

    def network(name, retry):
        query = declared_query(name, retry=retry)
        layer = Box(query=query)
        return Box(_transport_network=Box(transitLayer=layer))

    def open_base(street, feeds, *, allow_errors):
        assert street == staged / "streets.osm.pbf" and not allow_errors
        name = worker.fixture.CASES[len(names)]["id"]
        assert feeds == [staged / f"projected-{name}.gtfs.zip"]
        names.append(name)
        return network(name, False)

    def scenario(engine, base, excluded):
        name = names[-1]
        assert excluded == f"projected-{name}.gtfs:HRP_20261014_INTERSTOP_BC_60"
        private.append(name)
        if fault == "base_changed":
            base._transport_network = network(name, False)._transport_network
        return network(name, True)

    def observe(engine, view, report, case):
        result = view._transport_network.transitLayer.query
        assert result["id"] == case["id"]
        return result

    checks = iter([True, False]) if fault == "late_alias" else None
    monkeypatch.setattr(worker.isolation, "_sharing", lambda *_: {
        "distinct_network": next(checks) if checks else fault != "alias"})
    monkeypatch.setattr(worker.isolation, "_same", lambda _, a, b: a is b)
    monkeypatch.setattr(worker.isolation, "_scenario", scenario)
    monkeypatch.setattr(worker.base, "native_catalog", lambda layer:
                        {} if fault == "catalog" else layer.query["native_catalog_before"])
    monkeypatch.setattr(worker.native, "transfer_inventory", lambda layer:
                        [] if fault == "transfers" else layer.query["street_transfers_before"])
    monkeypatch.setattr(worker, "_observe", observe)
    engine = Box(r5py=Box(TransportNetwork=open_base))
    monkeypatch.setattr(worker.native, "initialize_engine", lambda *_: engine)
    monkeypatch.setattr(worker.base, "verify_transfer_serializer", lambda *_: {})
    for guard in ("isolate_cached_legs", "correct_street_origins", "correct_street_geometries"):
        monkeypatch.setattr(worker.base, guard, lambda *_: nullcontext({}))
    report = dict(queries=[], merged=[], retries=[], networks_attempted=0, scenario_copies_attempted=0)
    if fault:
        with pytest.raises(ValueError):
            worker.execute(staged, report)
        assert private == ["mixed_recover"] and report["retries"] == report["merged"] == []
        return
    worker.execute(staged, report)
    assert report["status"] == "completed" and report["networks_attempted"] == len(names) == 6
    assert private == ["mixed_recover", "mixed_exhausted", "same_day_recover", "same_day_exhausted"]
    assert report["scenario_copies_attempted"] == len(report["retries"]) == 4
    for query, result in zip(report["queries"], report["merged"], strict=True):
        expected = {"recover": "recovered", "exhausted": "no_feasible_connection", "valid": "retained"}
        outcome = expected[query["id"].rsplit("_", 1)[1]]
        assert [s["outcome"] for s in result["samples"]] == ["retained", outcome] + ["no_native_path"] * 58
        assert result["samples"][0]["source"] == "original"
        assert len(result["rows"]) == (5 if outcome == "no_feasible_connection" else 10)
        before = deepcopy(query)
        result["rows"][0]["geometry"].clear()
        assert query == before
