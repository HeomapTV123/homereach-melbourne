"""Exercise boundary provenance, process isolation and CLI without starting R5.

Use the real generated fixtures and source files. A fake worker returns only
the fields consumed by the parent, and child validation is tested separately.
"""
from __future__ import annotations

from contextlib import contextmanager
from copy import deepcopy
import hashlib
import importlib
import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest


ROOT = Path(__file__).resolve().parents[1]
CASES = ("mixed_gap_59", "mixed_gap_60", "mixed_gap_61",
         "same_day_gap_59", "same_day_gap_60", "same_day_gap_61")
GRAPH = "scripts/routing_interstop_transfer_adapter.py"
CHRONOLOGY = "scripts/routing_interstop_chronology_adapter.py"
WORKER = "scripts/_routing_boarding_boundary_worker.py"
INVENTORY = "0845e825f040750ca82c46552eca85d3584d959edf9945ab9d162862e997622c"


def digest(content):
    return hashlib.sha256(content).hexdigest()


@pytest.fixture
def parent(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    monkeypatch.setattr(sys, "dont_write_bytecode", True)
    module = importlib.import_module("run_routing_boarding_boundary_test")
    monkeypatch.setattr(subprocess, "run", lambda *_a, **_kw: pytest.fail("Unexpected process launch"))
    return module


def test_execution_sources_include_frozen_39_and_exactly_five_new_modules(parent):
    sources = parent._source_hashes()
    expected = {p: digest((ROOT / p).read_bytes().replace(b"\r\n", b"\n")) for p in parent.SOURCE_PATHS}
    assert sources == expected and len(expected) == len(parent.SOURCE_PATHS) == 44
    prior = {p: sources[p] for p in parent.prior.SOURCE_PATHS}
    assert len(prior) == 39 and digest(json.dumps(prior, sort_keys=True, separators=(",", ":")).encode()) == INVENTORY
    assert set(sources) - set(prior) == {
        WORKER, "scripts/run_routing_boarding_boundary_test.py", "scripts/routing_boarding_boundary_fixture.py",
        "scripts/routing_boarding_boundary_native.py", "scripts/routing_boarding_boundary_oracle.py",
    }


@pytest.mark.parametrize("edited", [None, GRAPH, CHRONOLOGY, WORKER])
def test_sources_normalize_line_endings_and_pin_old_bytes(parent, tmp_path, monkeypatch, edited):
    original = parent._source_hashes()
    for source in parent.SOURCE_PATHS:
        target = tmp_path / source
        target.parent.mkdir(exist_ok=True, parents=True)
        data = (ROOT / source).read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
        target.write_bytes(data + (b"# altered" if source == edited else b""))
    monkeypatch.setattr(parent, "ROOT", tmp_path)
    if edited in (GRAPH, CHRONOLOGY):
        with pytest.raises(OSError, match="Frozen"):
            parent._source_hashes()
    else:
        now = parent._source_hashes()
        assert [path for path in now if now[path] != original[path]] == ([WORKER] if edited else [])


def child_evidence(parent, work):
    hashes = parent._source_hashes()
    return {
        "status": "passed", "problems": [], "projections": parent.fixture.read_sidecar(work),
        "queries": [{"id": name, "walking_index": {"source_sha256": hashes[GRAPH]},
                     "rows": [{"declared": "upstream"}],
                     "boarding_assessment": {"case_id": name, "chronology_source_sha256": hashes[CHRONOLOGY]}}
                    for name in CASES],
    }


@pytest.fixture
def evidence(parent, tmp_path):
    names = parent.fixture.write_fixtures(tmp_path)
    assert len(names) == 13
    files = {name: digest((tmp_path / name).read_bytes()) for name in names}
    files.update({"streets.osm.pbf": digest(parent.runner.smoke.STREET_FIXTURE.read_bytes()),
                  "r5-v7.5.1-r5py-all.jar": "d50be106cadd7b636cfc0e209052767d7df570629f79fdf98ecd5cf5d2d89be7"})
    report = child_evidence(parent, tmp_path)
    report.update(fixture_sha256=files, execution_source_sha256=parent._source_hashes(),
                  status="failed", problems=["Existing independent diagnosis"])
    return report


def test_parent_rebuilds_file_inventory_without_replacing_child_diagnosis(parent, evidence):
    assert parent._input_hashes(evidence["projections"]) == evidence["fixture_sha256"]
    before = deepcopy(evidence)
    assert not parent._check_parent_bindings(evidence)
    assert evidence == dict(before, projection_input_fingerprints_verified=True,
                            adapter_source_fingerprints_verified=True)


@pytest.mark.parametrize("change", [
    "missing_case", "extra_case", "null", "case_id", "unpinned_source", "calendar", "instance",
    "projected_hash", "missing_ledger", "extra_file", "source_file", "projected_file", "engine", "pbf",
])
def test_binding_rejects_partial_substituted_or_unpinned_input(parent, evidence, change):
    ledgers, files = evidence["projections"], evidence["fixture_sha256"]
    last = ledgers[CASES[-1]]
    paths = {"source_file": "source-same_day_gap_61.gtfs.zip",
             "projected_file": "projected-same_day_gap_61.gtfs.zip",
             "engine": parent.runner.smoke.ENGINE_NAME, "pbf": "streets.osm.pbf"}
    if change == "missing_case":
        del ledgers[CASES[-1]]
    elif change == "extra_case":
        ledgers["spare"] = last
    elif change == "null":
        evidence["projections"] = None
    elif change == "case_id":
        last["case_id"] = CASES[0]
    elif change == "unpinned_source":
        # Even consistent ledger and file hash substitutions must fail the source pin.
        files[paths["source_file"]] = last["source_sha256"] = "a" * 64
        files[parent.fixture.SIDECAR_NAME] = digest(parent.fixture.sidecar_bytes(ledgers))
    elif change == "calendar":
        last["calendar_decisions"] = []
    elif change == "instance":
        last["instances"][0]["active"] = not last["instances"][0]["active"]
    elif change == "projected_hash":
        del last["projected_sha256"]
    elif change == "missing_ledger":
        del files[parent.fixture.SIDECAR_NAME]
    elif change == "extra_file":
        files["new.gtfs.zip"] = "b" * 64
    else:
        files[paths[change]] = "0" * 64
    errors = parent._check_parent_bindings(evidence)
    assert len(errors) == 1 and errors[0].startswith("Boarding input binding")
    assert evidence["projection_input_fingerprints_verified"] is False
    assert evidence["adapter_source_fingerprints_verified"] is True


@pytest.mark.parametrize("change", [
    "missing_source", "new_module", "extra_source", "matched_forgery", "last_graph", "last_chronology",
    "missing_audit", "ill_typed", "wrong_case", "missing_id", "duplicate", "reorder", "short", "extra", "null",
])
def test_parent_binds_each_audit_and_source_to_real_checkout(parent, evidence, change):
    sources, queries = evidence["execution_source_sha256"], evidence["queries"]
    last = queries[-1]
    if change == "missing_source":
        del sources[GRAPH]
    elif change == "new_module":
        sources[WORKER] = "f" * 64
    elif change == "extra_source":
        sources["scripts/untrusted.py"] = "f" * 64
    elif change == "matched_forgery":
        sources[CHRONOLOGY] = "f" * 64
        for item in queries:
            item["boarding_assessment"]["chronology_source_sha256"] = sources[CHRONOLOGY]
    elif change == "last_graph":
        last["walking_index"]["source_sha256"] = "0" * 64
    elif change == "last_chronology":
        last["boarding_assessment"]["chronology_source_sha256"] = 1
    elif change == "missing_audit":
        del last["boarding_assessment"]
    elif change == "ill_typed":
        last["boarding_assessment"] = None
    elif change == "wrong_case":
        last["boarding_assessment"]["case_id"] = CASES[0]
    elif change == "missing_id":
        del last["id"]
    elif change == "duplicate":
        queries[-1] = queries[0]
    elif change == "reorder":
        queries.reverse()
    elif change == "short":
        queries.pop()
    elif change == "extra":
        queries.append(last)
    else:
        evidence["queries"] = None
    errors = parent._check_parent_bindings(evidence)
    assert len(errors) == 1 and errors[0].startswith("Boarding source binding")
    assert evidence["adapter_source_fingerprints_verified"] is False
    assert evidence["projection_input_fingerprints_verified"] is True


@pytest.fixture
def inputs(parent, monkeypatch, tmp_path):
    """Give tamper tests private copies of every input, including execution sources."""
    smoke = parent.runner.smoke
    checkout = tmp_path / "checkout"
    for name in parent.SOURCE_PATHS:
        copy = checkout / name
        copy.parent.mkdir(parents=True, exist_ok=True)
        copy.write_bytes((ROOT / name).read_bytes())
    street = checkout / "streets.osm.pbf"
    street.write_bytes(smoke.STREET_FIXTURE.read_bytes())
    jar = tmp_path / "engine.jar"
    jar.write_bytes(b"Test-only local engine placeholder")
    work = tmp_path / "external"
    work.mkdir()
    keep = work / "preserve.txt"
    keep.write_bytes(b"caller-owned")
    monkeypatch.setattr(parent, "ROOT", checkout)
    monkeypatch.setattr(smoke, "ROOT", checkout)
    monkeypatch.setattr(smoke, "STREET_FIXTURE", street)
    monkeypatch.setattr(smoke, "ENGINE_BYTES", jar.stat().st_size)
    monkeypatch.setattr(smoke, "ENGINE_SHA256", digest(jar.read_bytes()))
    monkeypatch.setattr(parent.runtime, "inspect_runtime", lambda: {"blockers": []})
    yield SimpleNamespace(jar=jar, street=street, work=work, checkout=checkout)
    assert list(work.iterdir()) == [keep] and keep.read_bytes() == b"caller-owned"


@pytest.mark.parametrize("fault", ["runtime", "engine", "street", "frozen", "missing_root", "inside_checkout"])
def test_preflight_refusal_never_stages_or_executes(parent, inputs, monkeypatch, fault):
    directory = inputs.work
    if fault == "runtime":
        monkeypatch.setattr(parent.runtime, "inspect_runtime", lambda: {"blockers": ["No engine"]})
    elif fault == "engine":
        inputs.jar.write_bytes(b"x" * inputs.jar.stat().st_size)
    elif fault == "street":
        inputs.street.write_bytes(b"altered PBF")
    elif fault == "frozen":
        (inputs.checkout / CHRONOLOGY).write_bytes(b"prior source changed")
    elif fault == "missing_root":
        directory = inputs.work / "missing"
    else:
        directory = inputs.checkout / "scripts"
    report = parent.inspect_boarding_boundary(inputs.jar, directory)
    # The final recheck also detects a frozen-source mismatch.
    assert report["status"] == ("failed" if fault == "frozen" else "blocked") and report["problems"]
    assert report["temporary_workspace_created"] is False and report["temporary_workspace_removed"] is True
    assert "fixture_sha256" not in report and "queries" not in report


@pytest.mark.parametrize("fault", [
    None, "staged_zip", "staged_projection", "staged_ledger", "staged_jar", "deleted_street",
    "original_jar", "original_source", "original_frozen", "removed_frozen", "source_audit",
    "input_ledger", "reserved", "independent_failure", "worker_error", "empty_success",
])
def test_parent_owns_provenance_and_cleanup_even_on_worker_failure(parent, inputs, monkeypatch, fault):
    initial_sources = parent._source_hashes()
    staged = {}

    def child(work):
        assert work.parent == inputs.work and work.name.startswith("homereach-boarding-boundary-")
        assert {p.name for p in work.iterdir() if p.is_dir()} == {"config", "cache", "tmp"}
        staged.update({p.name: digest(p.read_bytes()) for p in work.iterdir() if p.is_file()})
        assert len(staged) == 15
        result = child_evidence(parent, work)
        assert staged == parent._input_hashes(result["projections"])
        paths = {"staged_zip": work / "source-mixed_gap_60.gtfs.zip",
                 "staged_projection": work / "projected-same_day_gap_59.gtfs.zip",
                 "staged_ledger": work / parent.fixture.SIDECAR_NAME,
                 "staged_jar": work / parent.runner.smoke.ENGINE_NAME,
                 "original_jar": inputs.jar, "original_source": inputs.checkout / WORKER,
                 "original_frozen": inputs.checkout / GRAPH}
        if fault in paths:
            paths[fault].write_bytes(b"changed")
        elif fault == "deleted_street":
            (work / "streets.osm.pbf").unlink()
        elif fault == "removed_frozen":
            (inputs.checkout / CHRONOLOGY).unlink()
        elif fault == "source_audit":
            result["queries"][-1]["boarding_assessment"]["chronology_source_sha256"] = "1" * 64
        elif fault == "input_ledger":
            result["projections"][CASES[-1]]["calendar_decisions"] = []
        elif fault == "reserved":
            result.update(execution_source_sha256={}, fixture_sha256={}, routing_ready=True, case_definitions=[],
                          synthetic_fixture_only=False, production_correction=True, stage="other",
                          temporary_workspace_removed=False, protected_inputs_unchanged=False)
        elif fault == "independent_failure":
            result.update(status="failed", problems=["Declared rejection"])
        elif fault == "worker_error":
            raise OSError("Cannot start worker")
        elif fault == "empty_success":
            return {"status": "passed", "problems": []}
        return result

    monkeypatch.setattr(parent, "run_worker", child)
    report = parent.inspect_boarding_boundary(inputs.jar, inputs.work)
    assert report["temporary_workspace_created"] and report["temporary_workspace_removed"]
    assert report["execution_source_sha256"] == initial_sources and report["fixture_sha256"] == staged
    assert [case["id"] for case in report["case_definitions"]] == list(CASES)
    assert report["stage"] == "synthetic_boarding_boundary" and report["synthetic_fixture_only"]
    assert report["routing_ready"] is report["production_correction"] is False
    assert report["real_project_datasets_read"] == report["melbourne_journeys_computed"] == 0
    assert report["status"] == ("passed" if fault is None else "failed")
    assert bool(report["problems"]) is (fault is not None)
    if fault in {"original_jar", "original_source", "removed_frozen", "original_frozen"}:
        assert report["protected_inputs_unchanged"] is not True
    else:
        assert report["protected_inputs_unchanged"] is True
    if fault not in {"worker_error", "empty_success"}:
        assert report["queries"][0]["rows"] == [{"declared": "upstream"}]
    if fault is None:
        assert report["projection_input_fingerprints_verified"] and report["adapter_source_fingerprints_verified"]
    if fault == "independent_failure":
        assert report["problems"] == ["Declared rejection"]


def test_success_cannot_mask_incomplete_cleanup(parent, inputs, monkeypatch):
    @contextmanager
    def retained(prefix, dir):
        path = dir / (prefix + "retained")
        path.mkdir()
        yield str(path)

    monkeypatch.setattr(parent.runner.tempfile, "TemporaryDirectory", retained)
    monkeypatch.setattr(parent, "run_worker", lambda work: child_evidence(parent, work))
    # Use a different root so teardown can still verify the caller-owned workspace.
    other = inputs.checkout.parent / "retained-work"
    other.mkdir()
    result = parent.inspect_boarding_boundary(inputs.jar, other)
    assert result["status"] == "failed" and result["temporary_workspace_removed"] is False
    assert any("cleanup" in p for p in result["problems"])


@pytest.mark.parametrize("fault", [None, "oracle", "nonzero", "timeout", "missing", "bad_json", "infinite", "oversize"])
def test_process_boundary_requires_a_bounded_validated_result_and_exit_zero(parent, tmp_path, monkeypatch, fault):
    raw = {"status": "completed", "queries": [{"rows": ["upstream"], "boarding_assessment": {"rejections": [0]}}]}
    seen = []

    def process(command, **kwargs):
        assert command == [sys.executable, "-I", "-B", str(ROOT / WORKER)]
        assert kwargs["cwd"] == tmp_path and kwargs["timeout"] == 480
        assert kwargs["stdin"] == subprocess.DEVNULL and kwargs["stderr"] == subprocess.STDOUT
        assert not kwargs["shell"] and not kwargs["check"]
        assert kwargs["env"] == parent.runner.smoke.child_environment(tmp_path)
        kwargs["stdout"].write(b"x" * 13_000 + b"declared worker context\n")
        kwargs["stdout"].flush()
        if fault == "timeout":
            raise subprocess.TimeoutExpired(command, 480)
        result = tmp_path / "worker-result.json"
        if fault == "oversize":
            with result.open("xb") as handle:
                handle.truncate(16_000_001)
        elif fault != "missing":
            payload = {"bad_json": "{", "infinite": '{"time":1e999}'}.get(fault, json.dumps(raw))
            result.write_text(payload, encoding="utf-8")
        return subprocess.CompletedProcess(command, 7 if fault == "nonzero" else 0)

    def validate(report):
        seen.append(deepcopy(report))
        return ["Independent refusal"] if fault == "oracle" else []

    oracle = importlib.import_module("routing_boarding_boundary_oracle")
    monkeypatch.setattr(oracle, "validate_boarding_boundary", validate)
    monkeypatch.setattr(subprocess, "run", process)
    report = parent.run_worker(tmp_path)
    assert report["status"] == ("passed" if fault is None else "failed")
    if fault in {None, "nonzero", "oracle"}:
        assert seen == [raw] and report["queries"] == raw["queries"]
    else:
        assert not seen
    if fault:
        assert report["problems"] and len(report["worker_log_tail"]) <= 12_000
        assert report["worker_log_tail"].endswith("declared worker context\n")


ARGS = ["--jar", "engine.jar", "--work-root", "outside"]


@pytest.mark.parametrize("status,code", [("passed", 0), ("failed", 1), ("blocked", 2)])
def test_cli_json_keeps_full_raw_and_assessment_evidence(parent, monkeypatch, capsys, status, code):
    expected = {"status": status, "queries": [{"rows": ["preserved"], "boarding_assessment": {"outcome": "rejected"}}],
                "routing_ready": False, "problems": [] if status == "passed" else ["Unusable observation"]}

    def inspect(jar, work):
        assert (jar, work) == (Path("engine.jar"), Path("outside"))
        return expected

    monkeypatch.setattr(parent, "inspect_boarding_boundary", inspect)
    assert parent.main([*ARGS, "--json"]) == code
    assert json.loads(capsys.readouterr().out) == expected


def test_text_cli_distinguishes_native_paths_from_physically_usable_options(parent, monkeypatch, capsys):
    observations = [("no_native_path", 0, 0), ("rejected", 2, 0), ("accepted", 2, 2)]
    cases = [{"id": name, "status": "passed", "native_path_count": paths,
              "outcome": outcome, "accepted_options": accepted}
             for name, (outcome, paths, accepted) in zip(CASES[:3], observations, strict=True)]
    report = {"status": "failed", "case_diagnostics": cases, "protected_inputs_unchanged": True,
              "temporary_workspace_removed": True, "problems": [f"problem {i}" for i in range(15)]}
    monkeypatch.setattr(parent, "inspect_boarding_boundary", lambda *_: report)
    assert parent.main(ARGS) == 1
    text = capsys.readouterr().out
    for outcome, paths, accepted in observations:
        assert f"native paths: {paths} physical outcome: {outcome} accepted: {accepted}" in text
    assert "problem 11" in text and "problem 12" not in text
    assert "Protected inputs unchanged: True" in text and "Temporary workspace removed: True" in text
    assert "Real Melbourne journeys computed: 0 | Routing ready: False" in text


@pytest.mark.parametrize("arguments", [[], ARGS[:2], ARGS[2:]])
def test_cli_requires_both_paths(parent, arguments):
    with pytest.raises(SystemExit) as caught:
        parent.main(arguments)
    assert caught.value.code == 2
