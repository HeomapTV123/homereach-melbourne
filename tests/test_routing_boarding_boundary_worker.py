"""Boarding experiment worker contract without Java, r5py or a network.

The existing source-backed fake planner supplies complete upstream Trip objects.
These are declared observations. The real boundary experiment determines which
connections R5 returns.
"""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timedelta
import hashlib
import importlib
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import warnings

import pytest

from test_routing_interstop_chronology_adapter import make_trip, runtime


@pytest.fixture
def worker(monkeypatch):
    # Imported legacy workers set interpreter defaults for their standalone mode.
    monkeypatch.setattr(sys, "dont_write_bytecode", True)
    monkeypatch.setattr(sys, "path", sys.path.copy())
    module = importlib.import_module("_routing_boarding_boundary_worker")
    monkeypatch.setattr(module.native, "initialize_engine", lambda *_: pytest.fail("Unexpected engine launch"))
    return module


@pytest.fixture
def staged(worker, tmp_path, monkeypatch):
    smoke = worker.native.smoke
    jar = b"declared offline test bytes"
    monkeypatch.setattr(smoke, "ENGINE_BYTES", len(jar))
    monkeypatch.setattr(smoke, "ENGINE_SHA256", hashlib.sha256(jar).hexdigest())
    (tmp_path / smoke.ENGINE_NAME).write_bytes(jar)
    (tmp_path / "streets.osm.pbf").write_bytes(smoke.STREET_FIXTURE.read_bytes())
    worker.fixture.write_fixtures(tmp_path)
    return tmp_path


def test_worker_rebuilds_all_six_ledgers_before_engine_start(worker, staged):
    before = {path: path.read_bytes() for path in staged.iterdir()}
    assert len(before) == 15
    ledgers = worker.verify_inputs(staged)
    assert ledgers == worker.fixture.read_sidecar(staged)
    assert list(ledgers) == [case["id"] for case in worker.fixture.CASES]
    assert {path: path.read_bytes() for path in staged.iterdir()} == before


@pytest.mark.parametrize("target", ["jar", "street", "source", "projected", "ledger", "whitespace"])
def test_worker_aborts_before_engine_on_altered_inputs(worker, staged, target):
    item = worker.fixture.SOURCE_FIXTURES[-1]
    if target in {"ledger", "whitespace"}:
        path = staged / worker.fixture.SIDECAR_NAME
        if target == "ledger":
            ledger = worker.fixture.read_sidecar(staged)
            ledger[item["case_id"]]["calendar_decisions"] = []
            path.write_bytes(worker.fixture.sidecar_bytes(ledger))
        else:
            path.write_bytes(path.read_bytes() + b" ")
    else:
        name = {"jar": worker.native.smoke.ENGINE_NAME, "street": "streets.osm.pbf",
                "source": item["source_name"], "projected": item["projected_name"]}[target]
        path = staged / name
        path.write_bytes(path.read_bytes() + b"!")
    with pytest.raises(ValueError):
        worker.execute(staged, {})


def boundary_trip(r, gap, offset=0):
    """Preserve the uncorrected serializer's waits and change only the timetable."""
    trip = make_trip(r, offset=offset)
    second, egress = trip.legs[3:]
    second.departure_time = datetime(2026, 10, 14, 1, 21, 7) + timedelta(seconds=gap)
    second.wait_time = timedelta(seconds=gap + 1)
    egress.departure_time = second.departure_time + timedelta(minutes=6)
    egress.arrival_time = egress.departure_time + egress.travel_time
    return trip


def assess(worker, r, trips, *, transfers=None, rows=None):
    classes = worker.chronology._verified_runtime(r.r5py)[2]
    if transfers is None:
        transfers = worker.native.transfer_inventory(r.network.transit_layer._transit_layer)
    if rows is None:
        rows = worker.chronology._snapshot(trips)[0]
    return worker._assess(trips, classes, transfers, rows)


@pytest.mark.parametrize("gap", [59, 60, 61])
def test_physical_rule_applies_to_every_copy_and_preserves_the_input(worker, runtime, gap):
    trips = [boundary_trip(runtime, gap, offset) for offset in (0, 10)]
    before = worker.chronology._snapshot(trips)
    result = assess(worker, runtime, trips)
    assert result["native_transfer_seconds"] == 666
    assert result["raw_options"] == 2
    assert result["raw_leg_extras"] == before[1]
    assert result["original_trips_unchanged"] and result["serialized_rows_match_cache"]
    assert worker.chronology._snapshot(trips) == before
    if gap <= 60:
        assert result["outcome"] == "rejected"
        assert result["rejections"] == [{"option": i, "reason": worker.SLACK_ERROR} for i in (0, 1)]
        assert result["modifications"] == result["corrected_rows"] == result["corrected_leg_extras"] == []
    else:
        assert result["outcome"] == "accepted" and result["rejections"] == []
        assert [item["option"] for item in result["modifications"]] == [0, 1]
        expected = json.loads(json.dumps(before))
        for i in (2, 7):
            expected[0][i].update(departure_time="2026-10-14T01:10:00", wait_time_seconds=0)
            expected[0][i + 1]["wait_time_seconds"] = 61
            expected[1][i]["arrival_time"] = "2026-10-14T01:21:07"
        assert [result["corrected_rows"], result["corrected_leg_extras"]] == expected


@pytest.mark.parametrize("gaps", [(60, 61), (61, 60)])
def test_whole_query_refuses_mixed_outcomes_in_either_order(worker, runtime, gaps):
    trips = [boundary_trip(runtime, gap, i * 10) for i, gap in enumerate(gaps)]
    before = worker.chronology._snapshot(trips)
    with pytest.raises(ValueError, match="Mixed physical outcomes"):
        assess(worker, runtime, trips)
    assert worker.chronology._snapshot(trips) == before


@pytest.mark.parametrize("cache", [None, (), {}, [None] * 61], ids=["absent", "tuple", "dict", "unbounded"])
def test_missing_or_unbounded_cache_is_never_a_no_path_result(worker, runtime, cache):
    with pytest.raises(ValueError, match="transit cache"):
        assess(worker, runtime, cache, rows=[])


@pytest.mark.parametrize("values", [[], [0], [-1], [True], [666799.0], ["666799"], [666799, 666799]])
def test_even_an_empty_cache_requires_a_unique_native_edge(worker, runtime, values):
    transfers = [{"stop_id": "INTERSTOP_B_IN", "transfers": [
        {"to_stop_id": "INTERSTOP_B_OUT", "distance_mm": value} for value in values]},
        {"stop_id": "INTERSTOP_B_OUT", "transfers": [
            {"to_stop_id": "INTERSTOP_B_IN", "distance_mm": 666799}]}]
    with pytest.raises(ValueError, match="distance"):
        assess(worker, runtime, [], transfers=transfers)


def test_an_unrelated_adapter_error_after_a_rejection_never_counts_as_slack(worker, runtime):
    trips = [boundary_trip(runtime, 60, offset) for offset in (0, 10)]
    trips[-1].legs[3].wait_time += timedelta(seconds=1)
    with pytest.raises(RuntimeError, match="upstream formula"):
        assess(worker, runtime, trips)


@pytest.mark.parametrize("fault", ["shared", "mutated", "near_match"])
def test_broken_correction_cannot_be_accepted_or_filtered(worker, runtime, monkeypatch, fault):
    correct = worker.chronology._correct_trip
    legs = []

    def broken(trip, classes, seconds, index):
        if fault == "near_match":
            raise RuntimeError(worker.SLACK_ERROR + " Extra failure")
        fixed, change = correct(trip, classes, seconds, index)
        legs.append(fixed.legs[0])
        if fault == "shared":
            fixed.legs[0] = legs[0]
        else:
            trip.legs[3].feed = "overwritten"
        return fixed, change

    monkeypatch.setattr(worker.chronology, "_correct_trip", broken)
    if fault == "near_match":
        with pytest.raises(RuntimeError, match="Extra failure"):
            assess(worker, runtime, runtime.network.raw_trips)
    else:
        with pytest.raises(ValueError, match="share leg" if fault == "shared" else "original"):
            assess(worker, runtime, runtime.network.raw_trips)


class TableRow(dict):
    """Minimal row interface for the actual frame-to-JSON serializer."""
    @property
    def geometry(self):
        return self["geometry"]


def frame(trips):
    rows = []
    for option, trip in enumerate(trips):
        for values in trip.as_table():
            rows.append(TableRow(zip(trip.COLUMNS, values), option=option,
                                 from_id="synthetic_origin", to_id="synthetic_destination"))
    return SimpleNamespace(iterrows=lambda: enumerate(rows), crs="EPSG:4326")


@pytest.fixture
def query(worker, runtime, monkeypatch):
    r = runtime
    request = r.RegionalTask(r.network)
    state = SimpleNamespace(planner=r.TripPlanner(r.network, request), events=[], fault=None,
                            report={"queries_attempted": 0, "native_queries_attempted": 0},
                            observed={"id": "mixed_gap_59", "departure": "2026-10-14T01:00:00",
                                      "street_transfers_before": worker.native.transfer_inventory(
                                          r.network.transit_layer._transit_layer)})

    def scope(label):
        @contextmanager
        def guard(*args, **kwargs):
            state.events.append(label)
            if label == "clock":
                state.observe = kwargs["native_observer"]
            audit = {"restored": False}
            try:
                yield audit
            finally:
                state.events.append("restore_" + label)
                audit["restored"] = True
        return guard

    def control(engine, network, native_request, planner, observed, report):
        assert network is r.network and native_request is request
        report["native_queries_attempted"] += 1
        state.events.append("native")
        observed["native_control"] = {"samples": ["preserve"]}
        if state.fault == "native":
            raise RuntimeError("native failure")

    def run(engine, network, origin, destination, departure):
        assert (origin, destination) == ((.0061, .018), (.0299, .018))
        assert departure == state.observed["departure"]
        if state.fault != "missing_observer":
            state.observe(request, object() if state.fault == "wrong_type" else state.planner)
        if state.fault == "duplicate":
            state.observe(request, state.planner)
        if state.fault == "missing_cache":
            return frame([])
        state.events.append("serialize")
        result = frame(state.planner.transit_paths)
        if state.fault in {"different_rows", "nonfinite"}:
            _, row = next(result.iterrows())
            row["distance"] = 1 if state.fault == "different_rows" else float("nan")
        return result

    monkeypatch.setattr(worker.base, "bounded_interstop_walk_searches", scope("bounds"))
    monkeypatch.setattr(worker.base, "align_interstop_projected_requests", scope("clock"))
    monkeypatch.setattr(worker.base, "_native_control", control)
    monkeypatch.setattr(worker.base, "_query", run)
    state.run = lambda: worker._observe_transit(r, r.network, state.report, state.observed)
    return state


@pytest.mark.parametrize("gap,outcome", [(59, "no_native_path"), (60, "rejected"), (61, "accepted")])
def test_post_serialization_reads_the_completed_cache_once(worker, runtime, query, gap, outcome):
    query.observed["id"] = f"mixed_gap_{gap}"
    trips = runtime.network.raw_trips = [] if gap == 59 else [boundary_trip(runtime, gap)]
    before = worker.chronology._snapshot(trips)
    query.run()
    obs = query.observed
    assert query.events == ["bounds", "clock", "native", "serialize", "restore_clock", "restore_bounds"]
    assert query.report == {"queries_attempted": 1, "native_queries_attempted": 1}
    assert runtime.network.calls == 1 and vars(query.planner)["transit_paths"] is trips
    assert obs["geometry_crs"] == "EPSG:4326" and obs["rows"] == before[0]
    assert obs["walking_limits"]["restored"] and obs["clock_alignment"]["restored"]
    audit = obs["boarding_assessment"]
    assert audit["raw_leg_extras"] == before[1] and audit["outcome"] == outcome
    assert audit["case_id"] == obs["id"] and audit["upstream_source_sha256"] == runtime.hashes
    source = Path(worker.chronology.__file__).read_bytes().replace(b"\r\n", b"\n")
    assert audit["chronology_source_sha256"] == hashlib.sha256(source).hexdigest()
    assert audit["planner_bindings_unchanged"] and audit["request_unchanged"]
    if gap == 59:
        assert audit["raw_options"] == 0
        assert audit["corrected_rows"] == audit["rejections"] == audit["modifications"] == []


@pytest.mark.parametrize("fault", [
    "missing_observer", "wrong_type", "duplicate", "missing_cache", "different_rows", "nonfinite", "native",
    "replaced_cache", "request", "binding", "trip_columns", "leg_columns", "source",
])
def test_untrusted_cache_or_runtime_never_yields_a_boarding_decision(worker, runtime, query, monkeypatch, fault):
    query.fault = fault
    original = worker._assess

    def assess_then_change(*args):
        result = original(*args)
        if fault == "replaced_cache":
            query.planner.transit_paths = list(args[0])
        elif fault == "request":
            query.planner.request._regional_task.fromTime += 1
        elif fault == "binding":
            monkeypatch.setattr(runtime.Trip, "as_table", object())
        elif fault in {"trip_columns", "leg_columns"}:
            cls = runtime.Trip if fault == "trip_columns" else runtime.TripLeg
            cls.COLUMNS.reverse()
        return result

    monkeypatch.setattr(worker, "_assess", assess_then_change)
    if fault == "source":
        (runtime.package / "r5" / "trip.py").write_bytes(b"changed")
    with pytest.raises((RuntimeError, ValueError)):
        query.run()
    assert query.events[-2:] == ["restore_clock", "restore_bounds"]
    assert "boarding_assessment" not in query.observed
    if fault in {"missing_cache", "native", "source"}:
        assert runtime.network.calls == 0
    if fault not in {"missing_observer", "source"}:
        assert query.observed["native_control"] == {"samples": ["preserve"]}
    if fault in {"binding", "replaced_cache", "request", "trip_columns", "leg_columns"}:
        assert len(query.observed["rows"]) == 10


@pytest.mark.parametrize("fault", [None, "origin", "geometry", "walking", "transit", "timezone", "inventory"])
def test_full_worker_restores_scopes_and_retains_failed_queries(worker, staged, monkeypatch, fault):
    active = SimpleNamespace(get=lambda i: True, nextSetBit=lambda i: -1)
    transit = SimpleNamespace(services=[1, 2], getActiveServicesForDate=lambda day: active)
    network = SimpleNamespace(timezone="Australia/Melbourne", transit_layer=SimpleNamespace(_transit_layer=transit))
    scopes, archives, audits = [], [], []
    report = {"status": "failed", "queries": [], "networks_attempted": 0, "walking_queries_attempted": 0}

    def open_network(pbf, timetables, *, allow_errors):
        assert pbf == staged / "streets.osm.pbf" and not allow_errors
        assert scopes == ["legs", "origin", "geometry"]
        archives.extend(timetables)
        network.timezone = "UTC" if fault == "timezone" and len(archives) == 1 else "Australia/Melbourne"
        return network

    def enter(name):
        @contextmanager
        def scope(*args):
            if fault == name:
                raise RuntimeError("entry failure")
            scopes.append(name)
            audit = {"restored": False}
            audits.append(audit)
            try:
                yield audit
            finally:
                audit["restored"] = True
                assert scopes.pop() == name
        return scope

    def walk(engine, actual, control, departure):
        assert scopes[-1] == "index" and actual is network
        if fault == "walking" and len(archives) == 1:
            raise RuntimeError("walking failure")
        return {"id": control["id"]}

    def observe(engine, actual, result, obs):
        assert scopes[-1] == "index" and actual is network
        assert [item["id"] for item in obs["walking_controls"]] == ["direct", "access", "transfer", "egress"]
        obs["rows"] = ["preserve uncorrected output"]
        if fault == "transit" and len(archives) == 1:
            raise RuntimeError("assessment failure")

    engine = SimpleNamespace(r5py=SimpleNamespace(TransportNetwork=open_network),
                             LocalDate=SimpleNamespace(parse=lambda day: day))
    monkeypatch.setattr(worker.native, "initialize_engine", lambda work, report: engine)
    monkeypatch.setattr(worker.base, "verify_transfer_serializer", lambda module: {"declared": "hash"})
    monkeypatch.setattr(worker.base, "isolate_cached_legs", enter("legs"))
    monkeypatch.setattr(worker.base, "correct_street_origins", enter("origin"))
    monkeypatch.setattr(worker.base, "correct_street_geometries", enter("geometry"))
    monkeypatch.setattr(worker.base, "correct_interstop_fixture_index", enter("index"))
    monkeypatch.setattr(worker.base, "native_catalog", lambda layer: {"services": layer.services.copy()})
    monkeypatch.setattr(worker.native, "transfer_inventory", lambda layer: [{"distance_mm": 666799}])
    monkeypatch.setattr(worker.base, "_walking_control", walk)
    monkeypatch.setattr(worker, "_observe_transit", observe)
    if fault == "inventory":
        monkeypatch.setattr(worker.fixture, "CASES", worker.fixture.CASES[:-1])
        with pytest.raises(ValueError, match="zip"):
            worker.execute(staged, report)
        assert len(report["queries"]) == 5 and report["status"] == "failed"
    elif fault in {"origin", "geometry"}:
        with pytest.raises(RuntimeError, match="entry failure"):
            worker.execute(staged, report)
        assert report["status"] == "failed" and not archives
        if fault == "geometry":
            assert report["walking_correction"]["origin"]["restored"]
    else:
        worker.execute(staged, report)
        queries = report["queries"]
        assert report["status"] == "completed" and report["networks_attempted"] == 6
        assert archives == [staged / f"projected-{q['id']}.gtfs.zip" for q in queries]
        assert [q["id"] for q in queries] == [case["id"] for case in worker.fixture.CASES]
        assert report["walking_queries_attempted"] == {"walking": 21, "timezone": 20}.get(fault, 24)
        assert [i for i, q in enumerate(queries) if "error" in q] == ([0] if fault else [])
        for q in queries[1:] if fault == "timezone" else queries:
            assert q["native_catalog_after"] == q["native_catalog_before"]
            assert q["street_transfers_before"] == q["street_transfers_after"]
            assert q["walking_index"]["restored"]
        if fault == "transit":
            assert queries[0]["rows"] == ["preserve uncorrected output"]
    assert report["itinerary_adapter"]["restored"] and all(a["restored"] for a in audits)
    assert not scopes


@pytest.mark.parametrize("fail", [True, False])
def test_main_writes_partial_evidence_preserves_flags_and_refuses_overwrite(worker, tmp_path, monkeypatch, fail):
    work = tmp_path / "homereach-boarding-boundary-unit"
    work.mkdir()
    monkeypatch.chdir(work)

    def execute(path, report):
        assert path == work
        report["queries"].append({"rows": ["uncorrected"]})
        warnings.warn("declared warning")
        warnings.warn("declared warning")
        if fail:
            raise RuntimeError("aborted")
        report["status"] = "completed"

    monkeypatch.setattr(worker, "execute", execute)
    assert worker.main() == (1 if fail else 0)
    path = work / "worker-result.json"
    raw = path.read_bytes()
    report = json.loads(raw)
    assert report["status"] == ("failed" if fail else "completed")
    assert report.get("error") == ("RuntimeError: aborted" if fail else None)
    assert report["warnings"] == ["declared warning"]
    assert report["queries"] == [{"rows": ["uncorrected"]}]
    assert report["boarding_model"] == "post_serialization_whole_query"
    assert report["explicit_egress_pad_seconds"] == 60
    assert report["native_transit_router_modified"] is report["fixed_artificial_access_egress_costs"] is False
    with pytest.raises(FileExistsError):
        worker.main()
    assert path.read_bytes() == raw


@pytest.mark.parametrize("name", ["homereach-interstop-chronology-other", "homereach-boarding-boundary-inside"])
def test_main_refuses_wrong_worker_directory_or_checkout(worker, tmp_path, monkeypatch, name):
    work = tmp_path / name
    work.mkdir()
    monkeypatch.chdir(work)
    if name.endswith("inside"):
        monkeypatch.setattr(worker.native.smoke, "ROOT", tmp_path)
    with pytest.raises(ValueError, match="run_routing_boarding_boundary_test"):
        worker.main()
    assert not list(work.iterdir())
