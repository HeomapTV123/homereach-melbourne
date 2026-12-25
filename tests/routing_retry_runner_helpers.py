"""Shared offline process setup for the synthetic retry runner tests.

The scenario modules supply their own case lists, report flags, source paths,
and expected summaries. These helpers only construct and corrupt observations
at the common worker boundary; no routing implementation is substituted.
"""
from __future__ import annotations

from contextlib import contextmanager
from copy import deepcopy
import hashlib
import importlib
import json
import subprocess
import sys
from types import SimpleNamespace

import pytest


PARENT_REPORT_FIELDS = frozenset({
    "schema_version", "status", "synthetic_fixture_only", "real_project_datasets_read",
    "melbourne_journeys_computed", "routing_ready", "temporary_workspace_created",
    "temporary_workspace_removed", "protected_inputs_unchanged", "problems", "started_at_utc",
    "stage", "production_correction", "date_service_projection_used", "fixed_fixture_walking_correction",
    "runtime_inventory", "execution_source_sha256", "fixture_sha256", "elapsed_seconds",
    "input_fingerprints_verified", "source_fingerprints_verified",
})


def digest(data):
    return hashlib.sha256(data).hexdigest()


def load_runner(monkeypatch, root, module):
    monkeypatch.syspath_prepend(str(root / "scripts"))
    monkeypatch.setattr(subprocess, "run", lambda *_a, **_kw: pytest.fail("Unexpected subprocess"))
    return importlib.import_module(module)


def copy_sources_with_windows_newlines(root, sources, destination):
    for key, expected in sources.items():
        raw = (root / key).read_bytes().replace(b"\r\n", b"\n")
        assert digest(raw) == expected, key
        path = destination / key
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw.replace(b"\n", b"\r\n"))


def bound_child_report(parent, path, cases, retries, verified_field, *, controls_per_retry=0):
    """Create only the fake worker fields that the real parent must bind."""
    sources = parent._source_hashes()

    def walk():
        return {"walking_index": {"source_sha256": sources["scripts/routing_interstop_transfer_adapter.py"]}}

    def query(name):
        return dict(walk(), id=name, boarding_assessment={
            "case_id": name,
            "chronology_source_sha256": sources["scripts/routing_interstop_chronology_adapter.py"],
        })

    report = {
        "status": "passed", "problems": [], verified_field: True,
        "projections": json.loads((path / parent.fixture.SIDECAR_NAME).read_bytes()),
        "queries": [query(key) for key in cases],
        "retries": [{"id": key, "query": query(key)} for key in retries],
    }
    if controls_per_retry:
        for retry in report["retries"]:
            retry["controls"] = [walk() for _ in range(controls_per_retry)]
    return report


def staged_evidence(parent, path, writer, report_factory):
    names = writer(path)
    files = {name: digest((path / name).read_bytes()) for name in names}
    files["streets.osm.pbf"] = digest(parent.runner.smoke.STREET_FIXTURE.read_bytes())
    files["r5-v7.5.1-r5py-all.jar"] = "d50be106cadd7b636cfc0e209052767d7df570629f79fdf98ecd5cf5d2d89be7"
    return dict(report_factory(parent, path), fixture_sha256=files,
                execution_source_sha256=parent._source_hashes())


def tamper_arrival_timetable(parent, evidence, monkeypatch, fault, *, last_trip_id):
    """Use the same corruptions against the two arrival-ranking experiments."""
    files, audits = evidence["fixture_sha256"], evidence["projections"]
    if fault == "missing_ledger":
        del audits["same_day_tied"]
    elif fault == "retry_ledger":
        audits["mixed_faster_retry"] = audits["mixed_faster"]
    elif fault == "swapped":
        audits["mixed_faster"] = audits["same_day_faster"]
    elif fault == "misplaced_source":
        monkeypatch.setattr(parent.fixture, "SOURCE_FIXTURES", tuple(reversed(parent.fixture.SOURCE_FIXTURES)))
    elif fault == "inactive":
        rows = audits["mixed_slower"]["instances"]
        rows.remove(next(r for r in rows if not r["active"]))
    elif fault == "first_ride":
        rows = audits["mixed_faster"]["instances"]
        next(r for r in rows if r["active"])["projected_arrivals"][1] += 1
    elif fault == "last_arrival":
        rows = audits["same_day_slower"]["instances"]
        last = next(r for r in rows if r["active"] and r["original_trip_id"] == last_trip_id)
        last["projected_arrivals"][1] -= 1
    elif fault == "added_file":
        files["projected-mixed_faster_retry.gtfs.zip"] = "0" * 64
    elif fault in ("source", "projected"):
        files[f"{fault}-mixed_faster.gtfs.zip"] = "0" * 64
        audits["mixed_faster"][fault + "_sha256"] = "0" * 64
    elif fault in ("street", "jar"):
        del files["streets.osm.pbf" if fault == "street" else parent.runner.smoke.ENGINE_NAME]
    elif fault != "missing_sidecar":
        raise AssertionError(f"Unknown timetable fault: {fault}")
    files[parent.fixture.SIDECAR_NAME] = digest(parent.fixture.sidecar_bytes(audits))
    if fault == "missing_sidecar":
        del files[parent.fixture.SIDECAR_NAME]


def tamper_arrival_observations(evidence, fault, *, worker, oracle, wrong_case):
    queries, retries = evidence["queries"], evidence["retries"]
    last = retries[-1]
    if fault == "order":
        queries.reverse()
    elif fault == "fewer":
        queries.pop()
    elif fault == "retry_order":
        retries.reverse()
    elif fault == "duplicate_retry":
        retries[2] = retries[0]
    elif fault == "missing_retry":
        retries.pop(1)
    elif fault == "extra_retry":
        retries.append({"id": "same_day_slower", "query": queries[-1]})
    elif fault == "wrong_case":
        last["query"]["id"] = wrong_case
    elif fault == "wrong_audit":
        last["query"]["boarding_assessment"] = queries[0]["boarding_assessment"]
    elif fault in ("graph", "retry_graph", "clock", "retry_clock"):
        query = last["query"] if fault.startswith("retry_") else queries[-1]
        if fault.endswith("graph"):
            del query["walking_index"]
        else:
            query["boarding_assessment"]["chronology_source_sha256"] = None
    else:
        key = {"worker": worker, "oracle": oracle, "unexpected_module": "scripts/other.py"}[fault]
        evidence["execution_source_sha256"][key] = "a" * 64


def simulated_engine(parent, path, monkeypatch, fault):
    jar = path / "engine.jar"
    jar.write_bytes(b"test-only placeholder")
    smoke = parent.runner.smoke
    monkeypatch.setattr(smoke, "ENGINE_BYTES", jar.stat().st_size)
    monkeypatch.setattr(smoke, "ENGINE_SHA256", digest(jar.read_bytes()))
    monkeypatch.setattr(parent.runtime, "inspect_runtime", lambda: {
        "blockers": ["Missing"] if fault == "blocked" else []})
    return jar


def install_child_result(parent, root, monkeypatch, fault, report_factory, *, prefix, mutated_feed):
    def execute(path):
        assert path.parent == root and path.name.startswith(prefix), path
        report = report_factory(parent, path)
        if fault == "reserved":
            report.update(stage="other", production_correction=True, routing_ready=True, case_definitions=[])
        elif fault == "mutated":
            (path / mutated_feed).write_bytes(b"changed")
        elif fault == "incomplete":
            del report["retries"]
        elif fault == "child_failure":
            report.update(status="failed", problems=["Worker exited with code 7."])
        return report

    monkeypatch.setattr(parent, "run_worker", execute)


def assert_parent_lifecycle(report, jar, root, fault, *, stage, cases, verified_field, input_count):
    assert list(root.iterdir()) == [jar] and jar.read_bytes() == b"test-only placeholder"
    assert report["temporary_workspace_removed"] and report["temporary_workspace_created"] == (fault != "blocked")
    assert report["stage"] == stage and report["synthetic_fixture_only"]
    assert report["production_correction"] is report["routing_ready"] is False
    assert report["melbourne_journeys_computed"] == report["real_project_datasets_read"] == 0
    assert [case["id"] for case in report["case_definitions"]] == cases
    assert report[verified_field] is (fault is None)
    assert report["status"] == {None: "passed", "blocked": "blocked"}.get(fault, "failed")
    assert bool(report["problems"]) is (fault is not None)
    if fault != "blocked":
        assert len(report["fixture_sha256"]) == input_count and report["protected_inputs_unchanged"]


def assert_isolated_worker(parent, root, path, monkeypatch, fault, *, worker, oracle,
                           validator, raw, invalid_message):
    """Exercise the real parent with one fake process and its real result-file limits."""
    seen = []

    def simulate(command, **kwargs):
        assert command == [sys.executable, "-I", "-B", str(root / worker)]
        assert kwargs["cwd"] == path and kwargs["timeout"] == 480
        assert kwargs["env"] == parent.runner.smoke.child_environment(path) and not kwargs["shell"]
        if fault == "timeout":
            raise subprocess.TimeoutExpired(command, 480)
        with (path / "worker-result.json").open("xb") as output:
            if fault == "oversize":
                output.truncate(16_000_001)
            else:
                output.write(json.dumps(raw).encode())
        return subprocess.CompletedProcess(command, 1 if fault == "nonzero" else 0)

    def validate(report):
        seen.append(dict(report))
        return [invalid_message] if fault == "invalid" else []

    monkeypatch.setattr(importlib.import_module(oracle), validator, validate)
    monkeypatch.setattr(subprocess, "run", simulate)
    result = parent.run_worker(path)
    assert result["status"] == ("passed" if fault is None else "failed")
    assert seen == ([] if fault in ("timeout", "oversize") else [raw])


def cli_output(parent, monkeypatch, capsys, inspector, report, code):
    monkeypatch.setattr(parent, inspector, lambda *_: report)
    args = ["--jar", "engine.jar", "--work-root", "external"]
    assert parent.main([*args, "--json"]) == code
    assert json.loads(capsys.readouterr().out) == report
    assert parent.main(args) == code
    return capsys.readouterr().out


def assert_seven_input_hashes(parent, path):
    """Reconstruct staged bytes, then prove a claimed ledger cannot repin them."""
    files = parent.fixture.write_fixtures(path)
    ledgers = parent.fixture.verify_inputs(path)
    expected = {name: digest((path / name).read_bytes()) for name in files}
    expected.update({parent.runner.smoke.ENGINE_NAME: parent.runner.smoke.ENGINE_SHA256,
                     "streets.osm.pbf": parent.runner.smoke.STREET_SHA256})
    assert len(expected) == 7 and parent._input_hashes(ledgers) == expected
    ledgers["mixed"]["source_sha256"] = "a" * 64
    with pytest.raises(ValueError, match="ledgers"):
        parent._input_hashes(ledgers)


def assert_recorded_sources(parent, report, *, source_count):
    """Keep the old inventory, exact additions, input binding and real oracle checks."""
    previous, current = parent.frozen._source_hashes(), parent._source_hashes()
    assert len(current) == source_count and previous.items() <= current.items()
    assert current.keys() - previous.keys() == set(parent.NEW_SOURCES)
    assert report["execution_source_sha256"] == current
    assert report["fixture_sha256"] == parent._input_hashes(report["projections"])
    assert parent._check_parent_bindings(report) == []
    assert parent.validate_result(report) == []


def child_observations(report, verified_field, *, fields=None,
                       poisoned_counts=("candidate_options", "candidate_legs")):
    """Copy child observations and poison summaries the real parent must rebuild.

    A stage may supply its existing allowlist; otherwise only parent-owned fields
    are removed. Scenario-specific corruption remains in the calling test.
    """
    names = fields if fields is not None else (name for name in report if name not in PARENT_REPORT_FIELDS)
    child = {name: deepcopy(report[name]) for name in names if name in report}
    child.update(status="completed", case_diagnostics=["untrusted"])
    child[verified_field] = False
    child.update({name: -999 for name in poisoned_counts})
    return child


def replay_cli_process(parent, report, tmp_path, monkeypatch, capsys, fault, observations, *,
                       workspace_prefix, changed_feed, verified_field, archive_count=4):
    """Replay real worker validation and cleanup with one isolated fake process."""
    jar = simulated_engine(parent, tmp_path, monkeypatch, fault)
    work_root = tmp_path / "independent work"
    work_root.mkdir()
    called = []

    def child_process(command, **options):
        called.append(command)
        work = options["cwd"]
        assert command == [sys.executable, "-I", "-B", str(parent.WORKER)]
        assert work.parent == work_root and work.name.startswith(workspace_prefix)
        assert options["env"] == parent.runner.smoke.child_environment(work)
        assert options["stdin"] is subprocess.DEVNULL and options["shell"] is options["check"] is False
        assert options["timeout"] == 480
        assert parent.fixture.verify_inputs(work) == report["projections"]
        assert len(list(work.glob("*.gtfs.zip"))) == archive_count
        if fault == "timeout":
            raise subprocess.TimeoutExpired(command, 480)
        if fault == "changed-feed":
            (work / changed_feed).write_bytes(b"changed after loading")
        with (work / "worker-result.json").open("xb") as output:
            if fault == "oversize":
                output.truncate(12_000_001)
            else:
                output.write(json.dumps(observations(report, fault), allow_nan=False).encode())
        return subprocess.CompletedProcess(command, int(fault == "nonzero"))

    monkeypatch.setattr(subprocess, "run", child_process)
    code = int(fault is not None)
    assert parent.main(["--jar", str(jar), "--work-root", str(work_root), "--json"]) == code
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == ("failed" if code else "passed")
    assert result[verified_field] is (not code) and bool(result["problems"]) is bool(code)
    assert len(called) == 1 and result["temporary_workspace_created"]
    assert result["temporary_workspace_removed"] and not list(work_root.iterdir())
    assert jar.read_bytes() == b"test-only placeholder"
    assert result["routing_ready"] is result["production_correction"] is False
    if fault in ("reserved", "oversize", "changed-feed"):
        message = {"reserved": "replace parent metadata", "oversize": "exceeds", "changed-feed": "staged input changed"}[fault]
        assert any(message in problem for problem in result["problems"])
    return result, code


def assert_worker_restoration(worker, path, monkeypatch, changed_binding, *, error_match, expected_networks):
    """Exercise the real worker's complete scope stack and binding exit guard."""
    original, planner_class, request_class = object(), object(), object()
    owner = SimpleNamespace(serializer=original)
    active, audits, captured, archives = [], [], [], []
    report = dict(status="failed", queries=[], networks_attempted=0)

    def scope(name):
        @contextmanager
        def guard(*args):
            active.append(name)
            audit = dict(restored=False)
            audits.append(audit)
            try:
                yield audit
            finally:
                audit["restored"] = True
                assert active.pop() == name
        return guard

    def network(streets, timetables, *, allow_errors):
        assert active == ["legs", "origin", "geometry"]
        assert streets == path / "streets.osm.pbf" and allow_errors is False
        archives.extend(timetables)
        return object()

    engine = SimpleNamespace(r5py=SimpleNamespace(TransportNetwork=network), RegionalTask=request_class)

    def capture(actual_engine, actual_network, case, result, planner, classes, graph):
        assert actual_engine is engine and planner is planner_class and active[-1] == "index"
        captured.append(case["id"])
        if changed_binding:
            owner.serializer = object()

    monkeypatch.setattr(worker.native, "verify_engine_inputs", lambda *_: None)
    monkeypatch.setattr(worker.fixture, "verify_inputs", lambda *_: {"declared": "offline inputs"})
    monkeypatch.setattr(worker.native, "initialize_engine", lambda *_: engine)
    monkeypatch.setattr(worker.accepted, "_verified_runtime", lambda *_: (
        planner_class, request_class, {}, {"declared": "serializer hash"}, [(owner, "serializer", original)]))
    monkeypatch.setattr(worker.base, "verify_transfer_serializer", lambda *_: {"declared": "transfer hash"})
    monkeypatch.setattr(worker.base, "isolate_cached_legs", scope("legs"))
    monkeypatch.setattr(worker.base, "correct_street_origins", scope("origin"))
    monkeypatch.setattr(worker.base, "correct_street_geometries", scope("geometry"))
    monkeypatch.setattr(worker.scopes, "corrected_index", scope("index"))
    monkeypatch.setattr(worker, "_capture_passenger", capture)
    if changed_binding:
        with pytest.raises(ValueError, match=error_match):
            worker.execute(path, report)
        assert report["status"] == "failed"
    else:
        worker.execute(path, report)
        assert report["status"] == "completed"
    assert captured == [case["id"] for case in worker.fixture.QUERY_CASES]
    assert report["networks_attempted"] == expected_networks
    assert archives == [path / source["projected_name"] for source in worker.fixture.SOURCE_FIXTURES]
    assert not active and all(audit["restored"] for audit in audits)
