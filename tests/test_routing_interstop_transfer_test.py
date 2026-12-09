"""Four-stop process boundaries and provenance; no native runtime is loaded."""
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
import sys
from types import SimpleNamespace
from zipfile import ZipFile

import pytest


ROOT = Path(__file__).resolve().parents[1]
ADAPTER_PATH = "scripts/routing_interstop_transfer_adapter.py"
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
            raise AssertionError("Lifecycle tests must not import the native engine")
        return original(name, *args, **kwargs)

    def guarded_network(*args, **kwargs):
        raise AssertionError("Lifecycle tests must not open a network connection")

    monkeypatch.setattr(builtins, "__import__", guarded_import)
    monkeypatch.setattr(socket, "create_connection", guarded_network)
    monkeypatch.setattr(socket.socket, "connect", guarded_network)


@pytest.fixture
def parent(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    return importlib.import_module("run_routing_interstop_transfer_test")


@pytest.fixture
def worker(parent):
    before = sys.dont_write_bytecode
    try:
        return importlib.import_module("_routing_interstop_transfer_worker")
    finally:
        sys.dont_write_bytecode = before


def hash_files(work):
    return {path.name: hashlib.sha256(path.read_bytes()).hexdigest()
            for path in work.iterdir() if path.is_file()}


def declared_queries(digest):
    return [{"id": key, "walking_index": {"source_sha256": digest}} for key in CASE_IDS]


@pytest.fixture
def staged(parent, tmp_path):
    work = tmp_path / "staged"
    work.mkdir()
    parent.fixture.write_fixtures(work)
    digest = hashlib.sha256((ROOT / ADAPTER_PATH).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    return SimpleNamespace(work=work, report={
        "status": "failed", "problems": ["Declared Python transfer-time discrepancy."],
        "projections": parent.fixture.read_sidecar(work), "fixture_sha256": hash_files(work),
        "execution_source_sha256": {ADAPTER_PATH: digest}, "queries": declared_queries(digest),
    })


@pytest.mark.parametrize("mutation", [
    None, "original_hash", "projected_hash", "calendar_ledger", "instance_ledger", "ledger_boolean",
    "missing_projection", "extra_projection", "adapter_hash", "missing_adapter", "missing_query",
])
def test_parent_binds_complete_ledger_archive_and_adapter_evidence(parent, staged, mutation):
    report = deepcopy(staged.report)
    audit = report["projections"]["mixed_day_transfer"]
    if mutation == "original_hash":
        audit["source_sha256"] = "0" * 64
    elif mutation == "projected_hash":
        audit["projected_sha256"] = "0" * 64
    elif mutation == "calendar_ledger":
        audit["calendar_decisions"][0]["active"] = True
    elif mutation == "instance_ledger":
        audit["instances"][0]["original_stop_ids"] = ["INTERSTOP_A", "INTERSTOP_B_OUT"]
    elif mutation == "ledger_boolean":
        audit["original_source_unchanged"] = 1
    elif mutation == "missing_projection":
        del report["projections"]["mixed_day_transfer"]
    elif mutation == "extra_projection":
        report["projections"]["extra"] = deepcopy(audit)
    elif mutation == "adapter_hash":
        report["queries"][0]["walking_index"]["source_sha256"] = "0" * 64
    elif mutation == "missing_adapter":
        del report["queries"][0]["walking_index"]
    elif mutation == "missing_query":
        report["queries"].pop()
    problems = parent._check_parent_bindings(report)
    assert bool(problems) is (mutation is not None)
    assert report["projection_input_fingerprints_verified"] is (mutation in {None, "adapter_hash", "missing_adapter", "missing_query"})
    assert report["adapter_source_fingerprints_verified"] is (mutation not in {"adapter_hash", "missing_adapter", "missing_query"})
    # Passing byte provenance never upgrades a known failed timing result.
    assert report["status"] == "failed"
    assert report["problems"] == staged.report["problems"]


def test_worker_rebuilds_all_ledgers_before_native_start_without_input_writes(worker, staged, monkeypatch):
    calls = []
    monkeypatch.setattr(worker.native, "verify_engine_inputs", lambda path: calls.append(path))
    before = hash_files(staged.work)
    assert worker.verify_inputs(staged.work) == staged.report["projections"]
    assert calls == [staged.work]
    assert hash_files(staged.work) == before


@pytest.mark.parametrize("mutation", ["original_table", "projected_bytes", "projected_members", "calendar", "instance", "numeric_boolean"])
def test_worker_rejects_input_tampering_before_engine_initialization(worker, parent, staged, monkeypatch, mutation):
    monkeypatch.setattr(worker.native, "verify_engine_inputs", lambda path: None)
    original = staged.work / "source-mixed_day_transfer.gtfs.zip"
    projected = staged.work / "projected-mixed_day_transfer.gtfs.zip"
    if mutation == "original_table":
        with ZipFile(original) as archive:
            tables = {name: archive.read(name) for name in archive.namelist()}
        with ZipFile(original, "w") as archive:
            for name, value in tables.items():
                archive.writestr(name, value.replace(b"25:10:00", b"25:11:00") if name == "stop_times.txt" else value)
    elif mutation == "projected_bytes":
        projected.write_bytes(projected.read_bytes() + b"unreviewed trailing bytes")
    elif mutation == "projected_members":
        with ZipFile(projected, "a") as archive:
            archive.writestr("transfers.txt", b"injected transfer")
    else:
        audits = deepcopy(staged.report["projections"])
        audit = audits["mixed_day_transfer"]
        if mutation == "calendar":
            audit["calendar_decisions"][0]["active"] = True
        elif mutation == "instance":
            audit["instances"][0]["original_arrivals"] = [1, 2]
        else:
            audit["original_source_unchanged"] = 1
        (staged.work / parent.fixture.SIDECAR_NAME).write_bytes(parent.fixture.sidecar_bytes(audits))
    initialized = []
    monkeypatch.setattr(worker.native, "initialize_engine", lambda *args: initialized.append(True))
    with pytest.raises((OSError, ValueError)):
        worker.execute(staged.work, {})
    assert initialized == []


@pytest.fixture
def external_inputs(parent, tmp_path, monkeypatch):
    smoke = parent.runner.smoke
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    street = checkout / "streets.osm.pbf"
    shutil.copyfile(smoke.STREET_FIXTURE, street)
    jar = tmp_path / "fixture-engine.jar"
    jar.write_bytes(b"This lifecycle test never loads a native engine.")
    work = tmp_path / "external-work"
    work.mkdir()
    caller = work / "caller-owned.txt"
    caller.write_bytes(b"preserve")
    monkeypatch.setattr(smoke, "ROOT", checkout)
    monkeypatch.setattr(smoke, "STREET_FIXTURE", street)
    monkeypatch.setattr(smoke, "ENGINE_BYTES", jar.stat().st_size)
    monkeypatch.setattr(smoke, "ENGINE_SHA256", hashlib.sha256(jar.read_bytes()).hexdigest())
    monkeypatch.setattr(parent.runtime, "inspect_runtime", lambda: {"status": "prerequisites_passed", "blockers": []})
    monkeypatch.setattr(parent, "_source_hashes", lambda: {ADAPTER_PATH: "1" * 64})
    return SimpleNamespace(jar=jar, work=work, street=street, caller=caller)


@pytest.mark.parametrize("mutation", [None, "staged_sidecar", "staged_projected", "returned_ledger", "parent_scope"])
def test_failed_baseline_keeps_raw_evidence_and_cleanup_with_parent_owned_provenance(
        parent, external_inputs, monkeypatch, mutation):
    inputs = external_inputs
    raw = [{"transport_mode": "WALK", "wait_time": 60, "declared_discrepancy": "retained"}]
    originals = {path: path.read_bytes() for path in (inputs.jar, inputs.street)}

    def child(work):
        assert work.parent == inputs.work and work.name.startswith("homereach-interstop-transfer-")
        result = {"status": "failed", "problems": ["Declared Python transfer-time discrepancy."],
                  "projections": parent.fixture.read_sidecar(work), "queries": declared_queries("1" * 64)}
        result["queries"][0].update(rows=deepcopy(raw), native_control={"samples": [{"raw_state": 7}]})
        if mutation in {"staged_sidecar", "staged_projected"}:
            name = parent.fixture.SIDECAR_NAME if mutation == "staged_sidecar" else "projected-mixed_day_transfer.gtfs.zip"
            target = work / name
            target.write_bytes(target.read_bytes() + b"changed after capture")
        elif mutation == "returned_ledger":
            result["projections"]["mixed_day_transfer"]["calendar_decisions"] = []
        elif mutation == "parent_scope":
            result.update(routing_ready=True, production_correction=True,
                          execution_source_sha256={ADAPTER_PATH: "0" * 64})
        return result

    monkeypatch.setattr(parent, "run_worker", child)
    report = parent.inspect_interstop_transfer(inputs.jar, inputs.work)
    assert report["status"] == "failed"
    assert report["problems"][0] == "Declared Python transfer-time discrepancy."
    assert len(report["problems"]) == (1 if mutation is None else 2)
    assert report["queries"][0]["rows"] == raw
    assert report["queries"][0]["native_control"]["samples"] == [{"raw_state": 7}]
    assert report["routing_ready"] is report["production_correction"] is False
    assert report["execution_source_sha256"] == {ADAPTER_PATH: "1" * 64}
    assert report["protected_inputs_unchanged"] is True
    assert report["temporary_workspace_created"] is report["temporary_workspace_removed"] is True
    assert report["adapter_source_fingerprints_verified"] is True
    assert report["projection_input_fingerprints_verified"] is (mutation != "returned_ledger")
    assert {path: path.read_bytes() for path in originals} == originals
    assert list(inputs.work.iterdir()) == [inputs.caller]
    assert inputs.caller.read_bytes() == b"preserve"


@pytest.mark.parametrize("returncode", [0, 1])
def test_completed_child_with_valid_raw_timing_counterexample_still_fails(parent, tmp_path, monkeypatch, returncode):
    raw = {"status": "completed", "queries": [{"rows": [{"wait_time": 60}], "native_control": {"samples": [{"state": 1}]}}]}
    (tmp_path / "worker-result.json").write_text(json.dumps(raw), encoding="utf-8")
    (tmp_path / "worker.log").write_text("captured unmodified baseline", encoding="utf-8")
    calls = []

    def invoke(work, path, timeout):
        calls.append((work, path, timeout))
        return returncode

    def validate(report):
        assert report == raw
        return ["Transfer waits do not reconcile with the physical gap."]

    monkeypatch.setattr(parent.runner, "_invoke_worker", invoke)
    monkeypatch.setattr(parent, "validate_result", validate)
    result = parent.run_worker(tmp_path)
    assert calls == [(tmp_path, parent.WORKER, 480)]
    assert result["status"] == "failed"
    assert result["queries"] == raw["queries"]
    assert result["problems"][0] == "Transfer waits do not reconcile with the physical gap."
    assert len(result["problems"]) == (1 if returncode == 0 else 2)


@pytest.fixture
def native_control(worker, monkeypatch):
    task = SimpleNamespace(suboptimalMinutes=5, aligned=True)
    request = SimpleNamespace(_regional_task=task)
    access, egress = {"WALK": {0: 12}}, {"WALK": {3: 12}}
    planner = SimpleNamespace(_transit_access_times=access, _transit_egress_times=egress)
    active = SimpleNamespace(get=lambda index: True, nextSetBit=lambda start: -1)
    transit = SimpleNamespace(services=[object(), object()], getActiveServicesForDate=lambda day: active)
    network = SimpleNamespace(_transport_network=object(), timezone="Australia/Melbourne",
                              transit_layer=SimpleNamespace(_transit_layer=transit))
    state = SimpleNamespace(failure=None, constructor_calls=[], costs_calls=[], events=[], request=request,
                            planner=planner, access=access, egress=egress, network=network,
                            samples=[{"departure": 90000, "paths": [{"native_state": "retained"}]}])

    def router(*args):
        state.constructor_calls.append(args)
        assert args[0] is network._transport_network and args[1] is task
        assert args[2] is access and args[3] is egress
        assert args[4](90000) == ("DominatingList", 5)
        assert args[5:] == (None, True)

        def route():
            state.events.append("native_route")
            if state.failure == "native":
                raise RuntimeError("declared native failure")

        return SimpleNamespace(route=route)

    def costs(actual_access, actual_egress, actual_transit):
        assert actual_access is access and actual_egress is egress and actual_transit is transit
        state.costs_calls.append(True)
        return {"access": deepcopy(access), "egress": deepcopy(egress)}

    state.engine = SimpleNamespace(
        NativeRouter=router, DominatingList=lambda slack: ("DominatingList", slack),
        LocalDate=SimpleNamespace(parse=lambda value: value),
        r5py=SimpleNamespace(TransportNetwork=lambda *args, **kwargs: network),
    )
    monkeypatch.setattr(worker, "native_request_fields", lambda actual: {"aligned": actual.aligned})
    monkeypatch.setattr(worker, "native_costs", costs)
    monkeypatch.setattr(worker.native, "active_service_bits", lambda router, size: list(range(size)))
    monkeypatch.setattr(worker.native, "_native_samples", lambda router, actual: deepcopy(state.samples))
    return state


@pytest.mark.parametrize("failure", [False, True])
def test_native_control_uses_identical_cached_maps_and_keeps_after_evidence_on_failure(worker, native_control, failure):
    state = native_control
    state.failure = "native" if failure else None
    observed, report = {}, {"native_queries_attempted": 0}
    if failure:
        with pytest.raises(RuntimeError, match="declared native failure"):
            worker._native_control(state.engine, state.network, state.request, state.planner, observed, report)
    else:
        worker._native_control(state.engine, state.network, state.request, state.planner, observed, report)
    capture = observed["native_control"]
    assert report["native_queries_attempted"] == len(state.constructor_calls) == 1
    assert capture["request"] == capture["request_after"] == {"aligned": True}
    assert capture["costs_before"] == capture["costs_after"] == {
        "access": {"WALK": {0: 12}}, "egress": {"WALK": {3: 12}},
    }
    assert len(state.costs_calls) == 2
    assert capture["active_services"] == [0, 1]
    if failure:
        assert "samples" not in capture
    else:
        assert capture["samples"] == state.samples


@pytest.mark.parametrize("failure", [None, "native", "python"])
def test_case_keeps_native_and_python_observations_and_restores_all_query_scopes(
        worker, native_control, tmp_path, monkeypatch, failure):
    state = native_control
    state.failure = failure
    audits, observers = {}, {}

    def scope(name):
        @contextmanager
        def scoped(*args, **kwargs):
            audit = audits[name] = {"applied": True, "restored": False}
            state.events.append("enter_" + name)
            if name == "clock":
                observers["native"] = kwargs["native_observer"]
            try:
                yield audit
            finally:
                audit["restored"] = True
                state.events.append("exit_" + name)
        return scoped

    monkeypatch.setattr(worker, "correct_interstop_fixture_index", scope("index"))
    monkeypatch.setattr(worker, "bounded_interstop_walk_searches", scope("bounds"))
    monkeypatch.setattr(worker, "align_interstop_projected_requests", scope("clock"))
    monkeypatch.setattr(worker, "native_catalog", lambda layer: {"catalog": "unchanged"})
    monkeypatch.setattr(worker.native, "transfer_inventory", lambda layer: [{"generated_native_distance_mm": 667169}])
    monkeypatch.setattr(worker, "_walking_control", lambda engine, network, control, departure: {"id": control["id"]})
    raw_rows = [{"transport_mode": "WALK", "wait_time": 60, "raw_counterexample": "retained"}]

    def query(*args, **kwargs):
        observers["native"](state.request, state.planner)
        state.events.append("python_serialize")
        if failure == "python":
            raise RuntimeError("declared Python failure")
        return SimpleNamespace(crs="EPSG:4326")

    monkeypatch.setattr(worker, "_query", query)
    monkeypatch.setattr(worker, "records", lambda frame, **kwargs: raw_rows)
    report = {"networks_attempted": 0, "walking_queries_attempted": 0, "queries_attempted": 0, "native_queries_attempted": 0}
    observed = worker._observe_case(state.engine, tmp_path, report, worker.fixture.CASES[0], "projected-case.gtfs.zip")
    assert report == {"networks_attempted": 1, "walking_queries_attempted": 4, "queries_attempted": 1, "native_queries_attempted": 1}
    assert all(audit["restored"] for audit in audits.values())
    assert state.events[-3:] == ["exit_clock", "exit_bounds", "exit_index"]
    assert observed["native_catalog_before"] == observed["native_catalog_after"]
    assert observed["street_transfers_before"] == observed["street_transfers_after"]
    assert observed["native_control"]["costs_before"] == observed["native_control"]["costs_after"]
    if failure:
        assert "error" in observed and "rows" not in observed
    else:
        assert observed["rows"] is raw_rows
    if failure != "native":
        assert observed["native_control"]["samples"] == state.samples
    else:
        assert "python_serialize" not in state.events


@pytest.mark.parametrize("fail_case", [False, True])
def test_worker_restores_outer_corrections_and_verifies_input_before_engine_and_serializer(
        worker, tmp_path, monkeypatch, fail_case):
    events, audits = [], {}
    ledgers = {"declared": "boundary evidence only"}

    def verify(work):
        events.append("verify_inputs")
        return ledgers

    def initialize(work, report):
        assert report["projections"] is ledgers
        events.append("initialize_engine")
        return SimpleNamespace(r5py=object())

    def serializer(engine):
        events.append("verify_serializer")
        return {"declared": "pinned runtime source evidence"}

    def scope(name):
        @contextmanager
        def scoped(*args):
            audit = audits[name] = {"restored": False}
            events.append("enter_" + name)
            try:
                yield audit
            finally:
                audit["restored"] = True
                events.append("exit_" + name)
        return scoped

    def observe(engine, work, report, case, timetable):
        assert timetable == f"projected-{case['id']}.gtfs.zip"
        if fail_case:
            raise RuntimeError("declared observation failure")
        return {"id": case["id"], "raw_observation": True}

    monkeypatch.setattr(worker, "verify_inputs", verify)
    monkeypatch.setattr(worker.native, "initialize_engine", initialize)
    monkeypatch.setattr(worker, "verify_transfer_serializer", serializer)
    monkeypatch.setattr(worker, "isolate_cached_legs", scope("legs"))
    monkeypatch.setattr(worker, "correct_street_origins", scope("origin"))
    monkeypatch.setattr(worker, "correct_street_geometries", scope("geometry"))
    monkeypatch.setattr(worker, "_observe_case", observe)
    report = {"status": "failed", "queries": []}
    if fail_case:
        with pytest.raises(RuntimeError, match="declared observation failure"):
            worker.execute(tmp_path, report)
        assert report["status"] == "failed"
    else:
        worker.execute(tmp_path, report)
        assert report["status"] == "completed"
        assert [item["id"] for item in report["queries"]] == list(CASE_IDS)
    assert events[:6] == ["verify_inputs", "initialize_engine", "verify_serializer", "enter_legs", "enter_origin", "enter_geometry"]
    assert events[-3:] == ["exit_geometry", "exit_origin", "exit_legs"]
    assert all(audit["restored"] for audit in audits.values())


@pytest.mark.parametrize("status,code", [("passed", 0), ("failed", 1), ("blocked", 2)])
def test_json_cli_preserves_failed_raw_baseline_and_meaningful_exit_status(parent, monkeypatch, capsys, status, code):
    report = {"status": status, "problems": ["Declared physical-gap discrepancy."] if status == "failed" else [],
              "routing_ready": False, "queries": [{"id": "declared", "rows": [{"label": "Đăng", "wait_time": 60}],
                                                   "native_control": {"samples": [{"state": 1}]}}]}
    calls = []

    def inspect(jar, work):
        calls.append((jar, work))
        return deepcopy(report)

    monkeypatch.setattr(parent, "inspect_interstop_transfer", inspect)
    assert parent.main(["--jar", "engine.jar", "--work-root", "outside", "--json"]) == code
    assert calls == [(Path("engine.jar"), Path("outside"))]
    assert json.loads(capsys.readouterr().out) == report


def test_worker_main_keeps_partial_native_evidence_when_capture_raises(worker, tmp_path, monkeypatch):
    work = tmp_path / "homereach-interstop-transfer-error"
    work.mkdir()
    monkeypatch.chdir(work)

    def execute(path, report):
        report["queries"].append({"native_control": {"samples": [{"state": "captured"}]}})
        raise RuntimeError("declared serializer exception")

    monkeypatch.setattr(worker, "execute", execute)
    assert worker.main() == 1
    report = json.loads((work / "worker-result.json").read_text())
    assert report["status"] == "failed"
    assert report["error"] == "RuntimeError: declared serializer exception"
    assert report["queries"] == [{"native_control": {"samples": [{"state": "captured"}]}}]
    assert report["fixed_artificial_access_egress_costs"] is False
    assert report["native_transit_router_modified"] is False
    assert report["physical_transfer_model"] == "interstop_B_IN_to_B_OUT_native_street_walk"
