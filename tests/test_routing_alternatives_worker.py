"""Worker contracts for synthetic retries, with declared observations and no JVM."""
from __future__ import annotations

from contextlib import contextmanager
from copy import deepcopy
import hashlib
import importlib
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest


EXCLUDED = "HRP_20261014_INTERSTOP_BC_60"
FIRST_RUNS = ("mixed_tight", "mixed_none", "same_day_tight", "same_day_none")


@pytest.fixture
def worker(monkeypatch):
    # Some imported standalone workers set these process defaults on import.
    monkeypatch.setattr(sys, "dont_write_bytecode", True)
    monkeypatch.setattr(sys, "path", sys.path.copy())
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    module = importlib.import_module("_routing_alternatives_worker")
    monkeypatch.setattr(module.native, "initialize_engine", lambda *_: pytest.fail("Unexpected engine launch"))
    return module


@pytest.fixture
def staged(worker, tmp_path, monkeypatch):
    smoke = worker.native.smoke
    jar = b"offline test input"
    monkeypatch.setattr(smoke, "ENGINE_BYTES", len(jar))
    monkeypatch.setattr(smoke, "ENGINE_SHA256", hashlib.sha256(jar).hexdigest())
    (tmp_path / smoke.ENGINE_NAME).write_bytes(jar)
    (tmp_path / "streets.osm.pbf").write_bytes(smoke.STREET_FIXTURE.read_bytes())
    worker.fixture.write_fixtures(tmp_path)
    return tmp_path


def test_verify_every_archive_and_ledger_without_writing(worker, staged):
    before = {p: p.read_bytes() for p in staged.iterdir()}
    assert len(before) == 27
    ledgers = worker.verify_inputs(staged)
    assert ledgers == worker.fixture.read_sidecar(staged)
    assert list(ledgers) == [c["id"] for c in worker.fixture.CASES]
    assert {p: p.read_bytes() for p in staged.iterdir()} == before


@pytest.mark.parametrize("target", ["engine", "grid", "source", "projected", "sidecar", "swap", "reconstruction"])
def test_bad_staged_input_stops_before_engine(worker, staged, monkeypatch, target):
    item = worker.fixture.SOURCE_FIXTURES[-1]
    if target == "swap":
        (staged / item["projected_name"]).write_bytes((staged / "projected-same_day_none_retry.gtfs.zip").read_bytes())
    elif target == "reconstruction":
        altered = worker.fixture.read_sidecar(staged)
        altered[item["case_id"]]["instances"].pop()
        monkeypatch.setattr(worker.fixture, "read_sidecar", lambda work: altered)
    else:
        name = {"engine": worker.native.smoke.ENGINE_NAME, "grid": "streets.osm.pbf",
                "source": item["source_name"], "projected": item["projected_name"],
                "sidecar": worker.fixture.SIDECAR_NAME}[target]
        path = staged / name
        path.write_bytes(path.read_bytes() + b"!")
    with pytest.raises(ValueError):
        worker.execute(staged, {})


def refusal(worker, name="mixed_tight", count=2):
    """Minimal declared native index and refusal observations for the retry gate."""
    instances = worker.fixture.expected_ledger(name)["instances"]
    rides = [r for r in instances if r["active"] and r["original_route_id"] == "INTERSTOP_ROUTE_BC"]
    schedules = [{"pattern_index": 1, "trip_index": i, "trip_id": ride["projected_trip_id"]}
                 for i, ride in enumerate(rides)]
    index = next(s["trip_index"] for s in schedules if s["trip_id"] == EXCLUDED)
    samples = [{"chains": [[{}, {}, {}, {"pattern": 1, "trip": index}, {}]]} for _ in range(count)]
    samples.extend({"chains": []} for _ in range(60 - count))
    return {"id": name, "native_catalog_before": {"schedules": schedules},
            "native_control": {"samples": samples},
            "boarding_assessment": {
                "outcome": "rejected", "raw_options": count,
                "rejections": [{"option": i, "reason": worker.boundary.SLACK_ERROR} for i in range(count)],
                "corrected_rows": [], "corrected_leg_extras": [], "modifications": [],
            }}


def trigger(name):
    return {"first_id": name, "retry_id": name + "_retry", "excluded_projected_trip_id": EXCLUDED}


@pytest.mark.parametrize("name", FIRST_RUNS)
@pytest.mark.parametrize("count", [1, 60])
def test_exclusion_uses_the_actual_second_trip_index(worker, name, count):
    first = refusal(worker, name, count)
    original = deepcopy(first)
    assert worker._retry_trigger(first, name + "_retry") == trigger(name)
    assert first == original


@pytest.mark.parametrize("count", [0, -1, True, 2.0, "2", None, 61])
def test_requires_bounded_integer_option_count(worker, count):
    first = refusal(worker)
    first["boarding_assessment"]["raw_options"] = count
    with pytest.raises(ValueError):
        worker._retry_trigger(first, "mixed_tight_retry")


@pytest.mark.parametrize("fault", [
    "error", "wrong_pair", "accepted", "no_native_path", "partial", "duplicate", "reordered", "other_reason",
    "corrected", "missing_chain", "extra_chain", "mixed_trips", "unknown_trip",
])
def test_only_a_complete_single_trip_refusal_allows_retry(worker, fault):
    first = refusal(worker)
    retry_id = "mixed_tight_retry"
    audit = first["boarding_assessment"]
    samples = first["native_control"]["samples"]
    if fault == "error":
        first["error"] = "broken cache"
    elif fault == "wrong_pair":
        retry_id = "same_day_tight_retry"
    elif fault in ("accepted", "no_native_path"):
        audit["outcome"] = fault
    elif fault == "partial":
        audit["rejections"].pop()
    elif fault == "duplicate":
        audit["rejections"][1]["option"] = 0
    elif fault == "reordered":
        audit["rejections"].reverse()
    elif fault == "other_reason":
        audit["rejections"][1]["reason"] += " and an unexpected failure"
    elif fault == "corrected":
        audit["corrected_rows"] = [{"option": 0}]
    elif fault == "missing_chain":
        samples[0]["chains"].clear()
    elif fault == "extra_chain":
        samples[2] = deepcopy(samples[1])
    else:
        samples[1]["chains"][0][3]["trip"] = 1 if fault == "mixed_trips" else 99
    with pytest.raises((ValueError, KeyError)):
        worker._retry_trigger(first, retry_id)


@pytest.fixture
def run(worker, monkeypatch, tmp_path):
    ledgers = {c["id"]: worker.fixture.expected_ledger(c["id"]) for c in worker.fixture.CASES}
    report = {"projections": ledgers, "queries": [], "retry_triggers": [], "status": "failed"}
    state = SimpleNamespace(report=report, calls=[], fail_at=None, partial=False)

    def observe(engine, work, current, case, name):
        assert work == tmp_path and current is report
        key = case["id"]
        assert name == f"projected-{key}.gtfs.zip"
        if key.endswith("_retry"):
            assert report["retry_triggers"][-1] == trigger(key.removesuffix("_retry"))
        state.calls.append(key)
        if key == state.fail_at:
            return {"id": key, "error": "network failed"}
        if key in FIRST_RUNS:
            result = refusal(worker, key)
            if state.partial:
                result["boarding_assessment"]["rejections"].pop()
            return result
        return {"id": key}

    monkeypatch.setattr(worker.boundary, "_observe_case", observe)
    state.observe = lambda: worker.observe_networks(None, tmp_path, report)
    return state


def test_one_fresh_network_per_case_including_four_triggered_retries(worker, run):
    before = deepcopy(run.report["projections"])
    run.observe()
    assert run.calls == [c["id"] for c in worker.fixture.CASES]
    assert len(set(run.calls)) == 12
    assert [q["id"] for q in run.report["queries"]] == run.calls
    assert run.report["retry_triggers"] == [trigger(name) for name in FIRST_RUNS]
    assert run.report["projections"] == before


@pytest.mark.parametrize("fault", ["clock", "active", "extra", "wrong_exclusion", "partial"])
def test_cannot_change_a_survivor_or_retry_a_partial_refusal(worker, run, fault):
    instances = run.report["projections"]["mixed_tight_retry"]["instances"]
    survivor = next(r for r in instances if r["active"] and r["original_trip_id"] == "INTERSTOP_BC_120")
    if fault == "clock":
        survivor["projected_departures"][0] += 1
    elif fault == "active":
        survivor["active"] = False
    elif fault == "extra":
        instances.append(deepcopy(survivor))
    elif fault == "wrong_exclusion":
        survivor["projected_trip_id"] = EXCLUDED
    else:
        run.partial = True
    with pytest.raises(ValueError):
        run.observe()
    assert run.calls == ["mixed_tight"]
    assert not run.report["retry_triggers"] and len(run.report["queries"]) == 1


@pytest.mark.parametrize("name", ["mixed_tight", "mixed_tight_retry", "same_day_valid", "same_day_none_retry"])
def test_network_error_is_preserved_and_stops_all_later_queries(worker, run, name):
    run.fail_at = name
    with pytest.raises(ValueError, match="network failed"):
        run.observe()
    assert run.calls[-1] == name
    assert run.report["queries"][-1] == {"id": name, "error": "network failed"}
    assert len(run.calls) == len(run.report["queries"])


@pytest.mark.parametrize("failure", [False, True])
def test_runtime_guards_are_restored_even_when_retry_fails(worker, run, monkeypatch, tmp_path, failure):
    stack = []

    def scope(label):
        @contextmanager
        def guard(*args):
            stack.append(label)
            evidence = {"restored": False}
            try:
                yield evidence
            finally:
                assert stack.pop() == label
                evidence["restored"] = True
        return guard

    monkeypatch.setattr(worker, "verify_inputs", lambda work: run.report["projections"])
    monkeypatch.setattr(worker.native, "initialize_engine", lambda *_: SimpleNamespace(r5py=None))
    monkeypatch.setattr(worker.base, "verify_transfer_serializer", lambda _: {})
    monkeypatch.setattr(worker.base, "isolate_cached_legs", scope("legs"))
    monkeypatch.setattr(worker.base, "correct_street_origins", scope("origin"))
    monkeypatch.setattr(worker.base, "correct_street_geometries", scope("geometry"))
    if failure:
        run.fail_at = "mixed_tight_retry"
        with pytest.raises(ValueError, match="network failed"):
            worker.execute(tmp_path, run.report)
        assert run.report["status"] == "failed"
    else:
        worker.execute(tmp_path, run.report)
        assert run.report["status"] == "completed"
    assert not stack and run.report["itinerary_adapter"]["restored"]
    assert all(item["restored"] for item in run.report["walking_correction"].values())


def test_failed_main_retains_original_evidence_and_never_overwrites(worker, monkeypatch, tmp_path):
    work = tmp_path / "homereach-alternatives-test"
    work.mkdir()
    monkeypatch.chdir(work)

    def fail(path, report):
        assert path == work
        report["queries"].append({"id": "mixed_tight"})
        raise ValueError("incomplete retry")

    monkeypatch.setattr(worker, "execute", fail)
    assert worker.main() == 1
    result = work / "worker-result.json"
    original = result.read_bytes()
    report = json.loads(original)
    assert report["status"] == "failed" and report["error"] == "ValueError: incomplete retry"
    assert report["queries"] == [{"id": "mixed_tight"}] and report["retry_triggers"] == []
    assert report["native_transit_router_modified"] is False
    with pytest.raises(FileExistsError):
        worker.main()
    assert original == result.read_bytes()


@pytest.mark.parametrize("fault", ["boolean", "null", "modifications", "duplicate_index"])
def test_malformed_refusals_cannot_start_an_exclusion(worker, fault):
    first = refusal(worker)
    audit = first["boarding_assessment"]
    if fault == "boolean":
        audit["rejections"][0]["option"] = False
    elif fault == "null":
        audit["corrected_rows"] = None
    elif fault == "modifications":
        audit["modifications"] = [{}]
    else:
        schedules = first["native_catalog_before"]["schedules"]
        schedules.append(deepcopy(schedules[0]))
    with pytest.raises(ValueError):
        worker._retry_trigger(first, "mixed_tight_retry")
