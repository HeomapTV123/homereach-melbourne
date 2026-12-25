"""Chronology candidate process/provenance checks using declared observations only."""
from __future__ import annotations

import builtins
from contextlib import contextmanager
from copy import deepcopy
import hashlib
import importlib
import json
from pathlib import Path
import shutil
import socket
import subprocess
import sys
from types import SimpleNamespace
import warnings

import pytest


ROOT = Path(__file__).resolve().parents[1]
GRAPH_SOURCE = "scripts/routing_interstop_transfer_adapter.py"
CHRONOLOGY_SOURCE = "scripts/routing_interstop_chronology_adapter.py"
CASE_IDS = (
    "mixed_day_transfer", "same_day_transfer", "mixed_remove_first",
    "mixed_remove_second", "mixed_too_short_walk", "same_day_remove_first",
    "same_day_remove_second", "same_day_too_short_walk",
)


@pytest.fixture(autouse=True)
def no_native_runtime_or_network(monkeypatch):
    original = builtins.__import__

    def guarded_import(name, *args, **kwargs):
        if name.split(".")[0] in {"r5py", "jpype", "java", "geopandas", "rasterio"}:
            raise AssertionError("Lifecycle tests must not import a native runtime")
        return original(name, *args, **kwargs)

    def guarded_network(*args, **kwargs):
        raise AssertionError("Lifecycle tests must not open a network connection")

    monkeypatch.setattr(builtins, "__import__", guarded_import)
    monkeypatch.setattr(socket, "create_connection", guarded_network)
    monkeypatch.setattr(socket.socket, "connect", guarded_network)


@pytest.fixture
def parent(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    return importlib.import_module("run_routing_interstop_chronology_test")


@pytest.fixture
def worker(parent):
    before = sys.dont_write_bytecode
    try:
        return importlib.import_module("_routing_interstop_chronology_worker")
    finally:
        sys.dont_write_bytecode = before


def hashes(work):
    return {path.name: hashlib.sha256(path.read_bytes()).hexdigest()
            for path in work.iterdir() if path.is_file()}


def declared_queries(graph_digest, chronology_digest):
    return [{"id": case, "walking_index": {"source_sha256": graph_digest},
             "chronology_correction": {"adapter_source_sha256": chronology_digest}}
            for case in CASE_IDS]


@pytest.fixture
def bound_report(parent, tmp_path):
    work = tmp_path / "staged"
    work.mkdir()
    parent.fixture.write_fixtures(work)
    return {
        "status": "failed", "problems": ["Declared independent rejection."],
        "projections": parent.fixture.read_sidecar(work), "fixture_sha256": hashes(work),
        "execution_source_sha256": {GRAPH_SOURCE: "1" * 64, CHRONOLOGY_SOURCE: "2" * 64},
        "queries": declared_queries("1" * 64, "2" * 64),
    }


@pytest.mark.parametrize("mutation", [
    None, "missing_source", "short_source", "nonhex_source", "numeric_source",
    "missing_audit", "list_audit", "missing_digest", "wrong_digest", "last_case_digest",
    "missing_query", "extra_query", "case_order", "duplicate_case", "missing_case_id",
])
def test_parent_binds_every_chronology_audit_to_case_order_and_owned_source(parent, bound_report, mutation):
    report = deepcopy(bound_report)
    sources, queries = report["execution_source_sha256"], report["queries"]
    if mutation == "missing_source":
        del sources[CHRONOLOGY_SOURCE]
    elif mutation in {"short_source", "nonhex_source", "numeric_source"}:
        sources[CHRONOLOGY_SOURCE] = {"short_source": "2" * 63,
                                      "nonhex_source": "z" * 64, "numeric_source": 2}[mutation]
    elif mutation == "missing_audit":
        del queries[0]["chronology_correction"]
    elif mutation == "list_audit":
        queries[0]["chronology_correction"] = []
    elif mutation == "missing_digest":
        del queries[0]["chronology_correction"]["adapter_source_sha256"]
    elif mutation in {"wrong_digest", "last_case_digest"}:
        queries[-1 if mutation == "last_case_digest" else 0]["chronology_correction"]["adapter_source_sha256"] = "0" * 64
    elif mutation == "missing_query":
        queries.pop()
    elif mutation == "extra_query":
        queries.append(deepcopy(queries[0]))
    elif mutation == "case_order":
        queries[0], queries[1] = queries[1], queries[0]
    elif mutation == "duplicate_case":
        queries[1]["id"] = queries[0]["id"]
    elif mutation == "missing_case_id":
        del queries[0]["id"]
    problems = parent._check_parent_bindings(report)
    assert bool(problems) is (mutation is not None)
    assert report["chronology_source_fingerprints_verified"] is (mutation is None)
    assert report["status"] == "failed"
    assert report["problems"] == bound_report["problems"]


@pytest.mark.parametrize("mutation", ["source_archive", "projected_archive", "complete_ledger", "graph_source"])
def test_new_parent_retains_frozen_projection_and_graph_bindings(parent, bound_report, mutation):
    report = deepcopy(bound_report)
    projection = report["projections"][CASE_IDS[0]]
    if mutation == "source_archive":
        projection["source_sha256"] = "0" * 64
    elif mutation == "projected_archive":
        projection["projected_sha256"] = "0" * 64
    elif mutation == "complete_ledger":
        projection["calendar_decisions"] = []
    else:
        report["queries"][-1]["walking_index"]["source_sha256"] = "0" * 64
    assert parent._check_parent_bindings(report)
    assert report["chronology_source_fingerprints_verified"] is True
    assert report["adapter_source_fingerprints_verified"] is (mutation != "graph_source")
    assert report["projection_input_fingerprints_verified"] is (mutation == "graph_source")


def test_source_inventory_extends_frozen_execution_and_preserves_its_bytes(parent):
    baseline = json.loads((ROOT / "docs/evidence/routing_python_interstop_transfer_linux_2026-12-09.json").read_text())
    expected = baseline["execution_source_sha256"]
    observed = parent._source_hashes()
    assert len(expected) == 35
    assert len(parent.SOURCE_PATHS) == len(set(parent.SOURCE_PATHS)) == 39
    assert set(observed) - set(expected) == {
        CHRONOLOGY_SOURCE, "scripts/routing_interstop_chronology_oracle.py",
        "scripts/_routing_interstop_chronology_worker.py", "scripts/run_routing_interstop_chronology_test.py",
    }
    assert {name: observed[name] for name in expected} == expected


@pytest.fixture
def external_inputs(parent, tmp_path, monkeypatch):
    smoke = parent.runner.smoke
    checkout = tmp_path / "checkout"
    (checkout / "scripts").mkdir(parents=True)
    for name in (GRAPH_SOURCE, CHRONOLOGY_SOURCE):
        shutil.copyfile(ROOT / name, checkout / name)
    street = checkout / "streets.osm.pbf"
    shutil.copyfile(smoke.STREET_FIXTURE, street)
    jar = tmp_path / "declared-engine.jar"
    jar.write_bytes(b"Declared process-boundary test; this is never executed as a JAR.")
    work_root = tmp_path / "external-work"
    work_root.mkdir()
    caller = work_root / "caller-owned.txt"
    caller.write_bytes(b"preserve caller file")
    monkeypatch.setattr(smoke, "ROOT", checkout)
    monkeypatch.setattr(smoke, "STREET_FIXTURE", street)
    monkeypatch.setattr(smoke, "ENGINE_BYTES", jar.stat().st_size)
    monkeypatch.setattr(smoke, "ENGINE_SHA256", hashlib.sha256(jar.read_bytes()).hexdigest())
    monkeypatch.setattr(parent.runtime, "inspect_runtime", lambda: {"status": "prerequisites_passed", "blockers": []})
    monkeypatch.setattr(parent, "_source_hashes", lambda: parent.runner.execution_source_hashes(
        checkout, (GRAPH_SOURCE, CHRONOLOGY_SOURCE)))
    return SimpleNamespace(jar=jar, street=street, checkout=checkout, work_root=work_root, caller=caller)


def child_observation(parent, work, status="passed"):
    sources = parent._source_hashes()
    queries = declared_queries(sources[GRAPH_SOURCE], sources[CHRONOLOGY_SOURCE])
    queries[0].update(rows=[{"wait_time": 113, "declared": "corrected"}],
                      native_control={"samples": [{"state": "retained"}]})
    queries[0]["chronology_correction"]["declared_original"] = [{"wait_time": 114}]
    return {"status": status, "problems": [] if status == "passed" else ["Declared rejected correction."],
            "queries": queries, "projections": parent.fixture.read_sidecar(work)}


def assert_clean(inputs):
    assert list(inputs.work_root.iterdir()) == [inputs.caller]
    assert inputs.caller.read_bytes() == b"preserve caller file"


@pytest.mark.parametrize("mutation", [
    None, "staged_jar", "staged_street", "staged_source", "staged_projected", "staged_sidecar",
    "returned_ledger", "chronology_hash", "graph_hash", "reserved_parent_fields", "oracle_failure",
])
def test_parent_preserves_raw_evidence_and_cleans_workspace_on_rejected_child(
        parent, external_inputs, monkeypatch, mutation):
    inputs = external_inputs
    originals = {path: path.read_bytes() for path in (inputs.jar, inputs.street)}
    source_hashes = parent._source_hashes()
    frozen_inputs = json.loads((ROOT / "docs/evidence/routing_python_interstop_transfer_linux_2026-12-09.json").read_text())["fixture_sha256"]

    def child(work):
        assert work.parent == inputs.work_root and work.name.startswith(parent.WORKSPACE_PREFIX)
        assert not work.is_relative_to(inputs.checkout)
        assert all((work / name).is_dir() for name in ("tmp", "cache", "config"))
        staged = hashes(work)
        assert len(staged) == 19
        assert {name: digest for name, digest in staged.items() if name != parent.runner.smoke.ENGINE_NAME} == {
            name: digest for name, digest in frozen_inputs.items() if name != parent.runner.smoke.ENGINE_NAME}
        report = child_observation(parent, work, "failed" if mutation == "oracle_failure" else "passed")
        staged_names = {
            "staged_jar": parent.runner.smoke.ENGINE_NAME, "staged_street": "streets.osm.pbf",
            "staged_source": "source-mixed_day_transfer.gtfs.zip",
            "staged_projected": "projected-mixed_day_transfer.gtfs.zip",
            "staged_sidecar": parent.fixture.SIDECAR_NAME,
        }
        if mutation in staged_names:
            path = work / staged_names[mutation]
            path.write_bytes(path.read_bytes() + b"changed staged input")
        elif mutation == "returned_ledger":
            report["projections"][CASE_IDS[0]]["calendar_decisions"] = []
        elif mutation == "chronology_hash":
            report["queries"][-1]["chronology_correction"]["adapter_source_sha256"] = "0" * 64
        elif mutation == "graph_hash":
            report["queries"][-1]["walking_index"]["source_sha256"] = "0" * 64
        elif mutation == "reserved_parent_fields":
            report.update(routing_ready=True, production_correction=True,
                          requested_chronology_correction=False, synthetic_fixture_only=False,
                          stage="production", execution_source_sha256={"forged": "hash"},
                          fixture_sha256={}, protected_inputs_unchanged=False,
                          temporary_workspace_removed=False, case_definitions=[])
        return report

    monkeypatch.setattr(parent, "run_worker", child)
    report = parent.inspect_interstop_chronology(inputs.jar, inputs.work_root)
    assert report["status"] == ("passed" if mutation is None else "failed"), report["problems"]
    assert bool(report["problems"]) is (mutation is not None)
    assert report["routing_ready"] is report["production_correction"] is False
    assert report["requested_chronology_correction"] is report["synthetic_fixture_only"] is True
    assert report["stage"] == "synthetic_python_interstop_chronology"
    assert report["execution_source_sha256"] == source_hashes
    assert len(report["fixture_sha256"]) == 19
    assert [case["id"] for case in report["case_definitions"]] == list(CASE_IDS)
    assert report["queries"][0]["rows"] == [{"wait_time": 113, "declared": "corrected"}]
    assert report["queries"][0]["chronology_correction"]["declared_original"] == [{"wait_time": 114}]
    assert report["queries"][0]["native_control"] == {"samples": [{"state": "retained"}]}
    assert report["protected_inputs_unchanged"] is True
    assert report["temporary_workspace_created"] is report["temporary_workspace_removed"] is True
    assert {path: path.read_bytes() for path in originals} == originals
    assert_clean(inputs)


@pytest.mark.parametrize("target", ["jar", "street", "chronology_source", "graph_source", "deleted_original"])
def test_changed_originals_or_execution_sources_override_child_success(parent, external_inputs, monkeypatch, target):
    inputs = external_inputs

    def child(work):
        report = child_observation(parent, work)
        path = (inputs.jar if target in {"jar", "deleted_original"} else inputs.street if target == "street"
                else inputs.checkout / (CHRONOLOGY_SOURCE if target == "chronology_source" else GRAPH_SOURCE))
        if target == "deleted_original":
            path.unlink()
        else:
            path.write_bytes(path.read_bytes() + b"changed original")
        return report

    monkeypatch.setattr(parent, "run_worker", child)
    report = parent.inspect_interstop_chronology(inputs.jar, inputs.work_root)
    assert report["status"] == "failed"
    assert report["protected_inputs_unchanged"] is not True
    assert report["temporary_workspace_removed"] is True
    assert any("original input" in problem.lower() for problem in report["problems"])
    assert_clean(inputs)


@pytest.mark.parametrize("failure", ["runtime", "jar", "street", "work_inside_checkout", "work_missing"])
def test_preflight_rejection_never_launches_child(parent, external_inputs, monkeypatch, failure):
    inputs, invoked = external_inputs, []
    work_root = inputs.work_root
    if failure == "runtime":
        monkeypatch.setattr(parent.runtime, "inspect_runtime", lambda: {"blockers": ["Missing reviewed runtime."]})
    elif failure == "jar":
        inputs.jar.write_bytes(b"unreviewed engine")
    elif failure == "street":
        inputs.street.write_bytes(b"unreviewed street")
    elif failure == "work_inside_checkout":
        work_root = inputs.checkout
    else:
        work_root = inputs.work_root / "missing"
    monkeypatch.setattr(parent, "run_worker", lambda *args: invoked.append(True))
    report = parent.inspect_interstop_chronology(inputs.jar, work_root)
    assert report["status"] == "blocked" and report["problems"]
    assert invoked == [] and report["temporary_workspace_created"] is False
    assert report["temporary_workspace_removed"] is True
    assert "chronology_source_fingerprints_verified" not in report
    assert_clean(inputs)


@pytest.mark.parametrize("fault", ["timeout", "missing", "malformed", "oversized"])
def test_process_faults_leave_no_workspace_and_retain_bounded_log(parent, external_inputs, monkeypatch, fault):
    def process(command, **kwargs):
        kwargs["stdout"].write(b"x" * 13_000 + b"controlled chronology process fault\n")
        kwargs["stdout"].flush()
        if fault == "timeout":
            raise subprocess.TimeoutExpired(command, kwargs["timeout"])
        if fault != "missing":
            payload = "{" if fault == "malformed" else '{"padding":"' + "x" * 200 + '"}'
            (kwargs["cwd"] / "worker-result.json").write_text(payload)
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(parent.runner.subprocess, "run", process)
    monkeypatch.setattr(parent, "REPORT_LIMIT_BYTES", 100)
    validated = []
    monkeypatch.setattr(parent, "validate_result", lambda report: validated.append(report) or [])
    report = parent.inspect_interstop_chronology(external_inputs.jar, external_inputs.work_root)
    assert report["status"] == "failed" and not validated
    assert report["protected_inputs_unchanged"] is report["temporary_workspace_removed"] is True
    assert len(report["worker_log_tail"].encode()) <= 12_000
    assert report["worker_log_tail"].endswith("controlled chronology process fault\n")
    assert_clean(external_inputs)


@pytest.mark.parametrize("returncode,oracle_problems", [(0, []), (7, []), (0, ["independent chronology rejection"])])
def test_child_completion_requires_independent_acceptance_and_zero_exit(parent, tmp_path, monkeypatch, returncode, oracle_problems):
    raw = {"status": "completed", "queries": [{"rows": [{"wait_time": 113}],
            "chronology_correction": {"declared_original": [{"wait_time": 114}]}}]}

    def process(command, **kwargs):
        assert command == [sys.executable, "-I", "-B", str(parent.WORKER)]
        assert kwargs["cwd"] == tmp_path and kwargs["timeout"] == 480
        assert kwargs["stdin"] is subprocess.DEVNULL and kwargs["stderr"] is subprocess.STDOUT
        assert kwargs["shell"] is kwargs["check"] is False
        assert kwargs["env"] == parent.runner.smoke.child_environment(tmp_path)
        kwargs["stdout"].write(b"preserved child context\n")
        (tmp_path / "worker-result.json").write_text(json.dumps(raw))
        return subprocess.CompletedProcess(command, returncode)

    seen = []

    def validate(report):
        seen.append(deepcopy(report))
        return list(oracle_problems)

    monkeypatch.setattr(parent.runner.subprocess, "run", process)
    monkeypatch.setattr(parent, "validate_result", validate)
    report = parent.run_worker(tmp_path)
    assert seen == [raw]
    assert report["queries"] == raw["queries"]
    assert report["status"] == ("failed" if returncode or oracle_problems else "passed")
    assert report["problems"] == oracle_problems + (["Worker exited with code 7."] if returncode else [])


@pytest.mark.parametrize("payload", ["[]", "null", '{"value":NaN}', '{"value":Infinity}', '{"value":1e999}'])
def test_nonobject_or_nonfinite_child_report_never_reaches_oracle(parent, tmp_path, monkeypatch, payload):
    def process(command, **kwargs):
        (tmp_path / "worker-result.json").write_text(payload)
        return subprocess.CompletedProcess(command, 0)

    validated = []
    monkeypatch.setattr(parent.runner.subprocess, "run", process)
    monkeypatch.setattr(parent, "validate_result", lambda report: validated.append(report) or [])
    report = parent.run_worker(tmp_path)
    assert report["status"] == "failed" and not validated
    assert any("Cannot validate worker report" in problem for problem in report["problems"])


def test_incomplete_cleanup_cannot_be_reported_as_success(parent, external_inputs, monkeypatch):
    work = external_inputs.work_root / (parent.WORKSPACE_PREFIX + "retained")

    @contextmanager
    def retained_workspace(**kwargs):
        assert kwargs == {"prefix": parent.WORKSPACE_PREFIX, "dir": external_inputs.work_root}
        work.mkdir()
        yield str(work)

    monkeypatch.setattr(parent.runner.tempfile, "TemporaryDirectory", retained_workspace)
    monkeypatch.setattr(parent, "run_worker", lambda work: child_observation(parent, work))
    report = parent.inspect_interstop_chronology(external_inputs.jar, external_inputs.work_root)
    assert report["status"] == "failed" and report["temporary_workspace_removed"] is False
    assert any("cleanup did not complete" in problem for problem in report["problems"])
    shutil.rmtree(work)
    assert_clean(external_inputs)


@pytest.fixture
def declared_engine(worker, monkeypatch):
    active = SimpleNamespace(get=lambda index: True, nextSetBit=lambda start: -1)
    transit = SimpleNamespace(services=[object(), object()], getActiveServicesForDate=lambda day: active)
    network = SimpleNamespace(timezone="Australia/Melbourne", transit_layer=SimpleNamespace(_transit_layer=transit))
    state = SimpleNamespace(events=[], audits={}, live=[], observers={}, network=network,
                            request=object(), planner=object(), failure=None)
    state.engine = SimpleNamespace(r5py=SimpleNamespace(TransportNetwork=lambda *args, **kwargs: network),
                                   LocalDate=SimpleNamespace(parse=lambda value: value))

    def scope(name):
        @contextmanager
        def scoped(*args, **kwargs):
            state.events.append("enter_" + name)
            if name == "clock":
                state.observers["native"] = kwargs["native_observer"]
            elif name == "chronology":
                assert args == (state.engine.r5py, network, CASE_IDS[0])
            if state.failure == name + "_enter":
                raise ValueError("declared " + name + " entry failure")
            audit = state.audits[name] = {"applied": True, "restored": False}
            state.live.append(name)
            try:
                yield audit
            finally:
                assert state.live.pop() == name
                audit["restored"] = True
                state.events.append("exit_" + name)
        return scoped

    monkeypatch.setattr(worker.baseline, "correct_interstop_fixture_index", scope("index"))
    monkeypatch.setattr(worker.baseline, "bounded_interstop_walk_searches", scope("bounds"))
    monkeypatch.setattr(worker.baseline, "align_interstop_projected_requests", scope("clock"))
    monkeypatch.setattr(worker, "correct_interstop_chronology", scope("chronology"))
    monkeypatch.setattr(worker.baseline, "native_catalog", lambda layer: {"unchanged_catalog": True})
    monkeypatch.setattr(worker.native, "transfer_inventory", lambda layer: [{"distance_mm": 666799}])

    def walking(engine, actual_network, control, departure):
        assert state.live == ["index"]
        state.events.append("walking_control")
        if state.failure == "walking":
            raise RuntimeError("declared walking failure")
        return {"id": control["id"]}

    def native_control(engine, actual_network, request, planner, observed, report):
        assert actual_network is network and request is state.request and planner is state.planner
        state.events.append("native_control")
        report["native_queries_attempted"] += 1
        observed["native_control"] = {"samples": [{"unchanged_state": 7}]}
        if state.failure == "native":
            raise RuntimeError("declared native failure")

    def query(*args):
        assert state.live == ["index", "bounds", "clock", "chronology"]
        state.observers["native"](state.request, state.planner)
        state.events.append("python_query")
        if state.failure == "query":
            raise RuntimeError("declared Python query failure")
        return SimpleNamespace(crs="EPSG:4326")

    def records(frame, **kwargs):
        assert kwargs == {"include_geometry": True}
        if state.failure == "records":
            raise RuntimeError("declared serialization failure")
        return [{"declared_corrected": True}]

    monkeypatch.setattr(worker.baseline, "_walking_control", walking)
    monkeypatch.setattr(worker.baseline, "_native_control", native_control)
    monkeypatch.setattr(worker.baseline, "_query", query)
    monkeypatch.setattr(worker.baseline, "records", records)
    return state


@pytest.mark.parametrize("failure", [None, "walking", "clock_enter", "chronology_enter", "native", "query", "records"])
def test_query_correction_scope_restores_guards_and_retains_native_evidence_on_failure(
        worker, declared_engine, tmp_path, failure):
    state = declared_engine
    state.failure = failure
    report = {"networks_attempted": 0, "walking_queries_attempted": 0,
              "queries_attempted": 0, "native_queries_attempted": 0}
    observed = worker._observe_case(state.engine, tmp_path, report, worker.fixture.CASES[0], "projected-case.gtfs.zip")
    assert state.live == [] and all(audit["restored"] for audit in state.audits.values())
    assert observed["native_catalog_before"] == observed["native_catalog_after"]
    assert observed["street_transfers_before"] == observed["street_transfers_after"] == [{"distance_mm": 666799}]
    assert report["networks_attempted"] == 1
    assert report["walking_queries_attempted"] == (1 if failure == "walking" else 4)
    assert report["queries_attempted"] == (0 if failure in {"walking", "clock_enter", "chronology_enter"} else 1)
    if failure:
        assert "error" in observed and "rows" not in observed
    else:
        assert observed["rows"] == [{"declared_corrected": True}]
        assert observed["geometry_crs"] == "EPSG:4326"
        assert state.events[-4:] == ["exit_chronology", "exit_clock", "exit_bounds", "exit_index"]
    if failure not in {"walking", "clock_enter", "chronology_enter"}:
        assert observed["native_control"] == {"samples": [{"unchanged_state": 7}]}
        assert observed["chronology_correction"]["restored"] is True


@pytest.mark.parametrize("invalid", ["timezone", "active_bits"])
def test_network_contract_rejection_precedes_walking_and_chronology(worker, declared_engine, tmp_path, invalid):
    state = declared_engine
    if invalid == "timezone":
        state.network.timezone = "UTC"
    else:
        state.network.transit_layer._transit_layer.getActiveServicesForDate = lambda day: SimpleNamespace(
            get=lambda index: True, nextSetBit=lambda start: start)
    report = {"networks_attempted": 0, "walking_queries_attempted": 0,
              "queries_attempted": 0, "native_queries_attempted": 0}
    observed = worker._observe_case(state.engine, tmp_path, report, worker.fixture.CASES[0], "projected-case.gtfs.zip")
    assert "error" in observed and state.events == []
    assert report == {"networks_attempted": 1, "walking_queries_attempted": 0,
                      "queries_attempted": 0, "native_queries_attempted": 0}


@pytest.mark.parametrize("failure", [None, "input", "geometry_enter", "fourth_case"])
def test_execute_verifies_inputs_first_retains_partial_audits_and_visits_all_cases(
        worker, tmp_path, monkeypatch, failure):
    events, audits, observed_cases = [], {}, []
    engine = SimpleNamespace(r5py=object())

    def verify(work):
        events.append("verify_inputs")
        if failure == "input":
            raise ValueError("declared input mismatch")
        return {"declared_ledger": True}

    def initialize(work, report):
        events.append("initialize_engine")
        return engine

    def serializer(r5py):
        events.append("verify_serializer")
        return {"declared_upstream_source": True}

    def scope(name):
        @contextmanager
        def scoped(*args):
            events.append("enter_" + name)
            if failure == name + "_enter":
                raise ValueError("declared " + name + " entry failure")
            audit = audits[name] = {"restored": False}
            try:
                yield audit
            finally:
                audit["restored"] = True
                events.append("exit_" + name)
        return scoped

    def observe(actual_engine, work, report, case, timetable):
        assert actual_engine is engine and timetable == f"projected-{case['id']}.gtfs.zip"
        observed_cases.append(case["id"])
        if failure == "fourth_case" and len(observed_cases) == 4:
            raise RuntimeError("declared fourth-case failure")
        return {"id": case["id"], "declared_observation": True}

    monkeypatch.setattr(worker.baseline, "verify_inputs", verify)
    monkeypatch.setattr(worker.native, "initialize_engine", initialize)
    monkeypatch.setattr(worker.baseline, "verify_transfer_serializer", serializer)
    monkeypatch.setattr(worker.baseline, "isolate_cached_legs", scope("legs"))
    monkeypatch.setattr(worker.baseline, "correct_street_origins", scope("origin"))
    monkeypatch.setattr(worker.baseline, "correct_street_geometries", scope("geometry"))
    monkeypatch.setattr(worker, "_observe_case", observe)
    report = {"status": "failed", "queries": []}
    if failure:
        with pytest.raises((ValueError, RuntimeError), match="declared"):
            worker.execute(tmp_path, report)
        assert report["status"] == "failed"
    else:
        worker.execute(tmp_path, report)
        assert report["status"] == "completed"
        assert observed_cases == [item["id"] for item in report["queries"]] == list(CASE_IDS)
    assert all(audit["restored"] for audit in audits.values())
    if failure == "input":
        assert events == ["verify_inputs"]
    else:
        assert events[:6] == ["verify_inputs", "initialize_engine", "verify_serializer",
                              "enter_legs", "enter_origin", "enter_geometry"]
        assert report["itinerary_adapter"]["restored"] is True
        assert report["walking_correction"]["origin"]["restored"] is True
        if failure == "geometry_enter":
            assert events[-2:] == ["exit_origin", "exit_legs"]
        else:
            assert events[-3:] == ["exit_geometry", "exit_origin", "exit_legs"]
    if failure == "fourth_case":
        assert [item["id"] for item in report["queries"]] == list(CASE_IDS[:3])


@pytest.mark.parametrize("outcome,code", [("completed", 0), ("failed", 1), ("exception", 1)])
def test_worker_main_preserves_partial_observations_and_scope_on_failure(worker, tmp_path, monkeypatch, outcome, code):
    work = tmp_path / "homereach-interstop-chronology-main"
    work.mkdir()
    monkeypatch.chdir(work)

    def execute(path, report):
        assert path == work
        report["queries"].append({"rows": [{"corrected": True}], "chronology_correction": {"original": True}})
        warnings.warn("second warning")
        warnings.warn("first warning")
        warnings.warn("second warning")
        if outcome == "exception":
            raise RuntimeError("declared capture exception")
        report["status"] = outcome

    monkeypatch.setattr(worker, "execute", execute)
    assert worker.main() == code
    report = json.loads((work / "worker-result.json").read_text())
    assert report["status"] == ("completed" if outcome == "completed" else "failed")
    assert report["queries"] == [{"rows": [{"corrected": True}], "chronology_correction": {"original": True}}]
    assert report["warnings"] == ["first warning", "second warning"]
    assert report["native_transit_router_modified"] is report["fixed_artificial_access_egress_costs"] is False
    assert report["chronology_correction_used"] is report["original_serialization_retained"] is True
    assert report["egress_padding_policy"] == "preserved_explicit_60_seconds"
    if outcome == "exception":
        assert report["error"] == "RuntimeError: declared capture exception"


@pytest.mark.parametrize("invalid", ["wrong_prefix", "inside_checkout"])
def test_worker_refuses_direct_or_checkout_launch(worker, tmp_path, monkeypatch, invalid):
    work = tmp_path / ("ordinary" if invalid == "wrong_prefix" else "homereach-interstop-chronology-inside")
    work.mkdir()
    if invalid == "inside_checkout":
        monkeypatch.setattr(worker.native.smoke, "ROOT", tmp_path)
    monkeypatch.chdir(work)
    called = []
    monkeypatch.setattr(worker, "execute", lambda *args: called.append(True))
    with pytest.raises(ValueError, match="Use run_routing_interstop_chronology_test.py"):
        worker.main()
    assert not called and not (work / "worker-result.json").exists()


def test_worker_refuses_to_overwrite_existing_result(worker, tmp_path, monkeypatch):
    work = tmp_path / "homereach-interstop-chronology-existing"
    work.mkdir()
    result = work / "worker-result.json"
    result.write_bytes(b"caller-owned result")
    monkeypatch.chdir(work)
    monkeypatch.setattr(worker, "execute", lambda work, report: report.update(status="completed"))
    with pytest.raises(FileExistsError):
        worker.main()
    assert result.read_bytes() == b"caller-owned result"


@pytest.mark.parametrize("status,code", [("passed", 0), ("failed", 1), ("blocked", 2)])
def test_json_cli_preserves_both_observations_and_exit_status(parent, monkeypatch, capsys, status, code):
    report = {"status": status, "problems": [], "routing_ready": False,
              "queries": [{"id": "declared", "rows": [{"label": "Đăng", "wait_time": 113}],
                           "chronology_correction": {"original": [{"wait_time": 114}]}}]}
    calls = []

    def inspect(jar, work):
        calls.append((jar, work))
        return deepcopy(report)

    monkeypatch.setattr(parent, "inspect_interstop_chronology", inspect)
    assert parent.main(["--jar", "engine.jar", "--work-root", "outside", "--json"]) == code
    assert calls == [(Path("engine.jar"), Path("outside"))]
    assert json.loads(capsys.readouterr().out) == report


def test_text_cli_distinguishes_original_failure_and_corrected_acceptance(parent, monkeypatch, capsys):
    report = {"status": "failed", "problems": [f"Declared problem {index}" for index in range(20)],
              "native_cases_passed": 8, "python_cases_passed": 7, "original_python_cases_passed": 6,
              "protected_inputs_unchanged": True, "temporary_workspace_removed": True}
    monkeypatch.setattr(parent, "inspect_interstop_chronology", lambda *args: report)
    assert parent.main(["--jar", "engine.jar", "--work-root", "outside"]) == 1
    output = capsys.readouterr().out
    assert "Corrected Python cases passed: 7" in output
    assert "Original Python cases passed: 6" in output
    assert "Routing ready: False" in output
    assert "Declared problem 11" in output and "Declared problem 12" not in output


@pytest.mark.parametrize("arguments", [[], ["--jar", "engine.jar"], ["--work-root", "outside"]])
def test_cli_requires_explicit_reviewed_engine_and_external_workspace(parent, arguments):
    with pytest.raises(SystemExit) as caught:
        parent.main(arguments)
    assert caught.value.code == 2
