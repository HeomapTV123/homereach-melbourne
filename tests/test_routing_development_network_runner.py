"""The native diagnostic owns a separate process and preserves source inputs."""
from __future__ import annotations

import json
from contextlib import contextmanager
from pathlib import Path
import shutil
import subprocess
import sys
from types import ModuleType, SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import check_routing_development_network as subject
import routing_development_network_runtime as support


def test_missing_runtime_does_not_open_inputs_or_start_worker(tmp_path, monkeypatch):
    monkeypatch.setattr(subject.runtime, "inspect_runtime", lambda: {"blockers": ["Missing r5py."]})
    monkeypatch.setattr(subject, "_execute_worker", lambda *a, **kw: pytest.fail("must not run"))
    result = subject.inspect_network(tmp_path / "missing.jar", tmp_path)
    assert result["status"] == "blocked"
    assert result["network_inspection_complete"] is False
    assert result["native_engine_started"] is False
    assert result["routing_ready"] is False
    assert result["journeys_computed"] == 0
    assert result["input_preparation"] == {}
    assert result["errors"] == ["Missing r5py."]


def test_isolated_environment_removes_injected_python_and_java_options(tmp_path, monkeypatch):
    for name in ("JAVA_TOOL_OPTIONS", "JDK_JAVA_OPTIONS", "_JAVA_OPTIONS", "CLASSPATH",
                 "PYTHONPATH", "PYTHONSTARTUP"):
        monkeypatch.setenv(name, "unreviewed")
    env = support.child_environment(tmp_path)
    assert not set(("JAVA_TOOL_OPTIONS", "JDK_JAVA_OPTIONS", "_JAVA_OPTIONS", "CLASSPATH",
                    "PYTHONPATH", "PYTHONSTARTUP")) & set(env)
    for name in ("TEMP", "TMP", "TMPDIR"):
        assert env[name] == str(tmp_path / "tmp")
    assert env["XDG_CACHE_HOME"] == str(tmp_path / "cache")
    assert env["PROJ_NETWORK"] == "OFF"


@pytest.mark.parametrize("payload", ['{"x":1,"x":2}', '{"x":NaN}', '{"x":1e999}', '[]'])
def test_worker_json_rejects_ambiguous_or_nonfinite_objects(tmp_path, payload):
    path = tmp_path / "result.json"
    path.write_text(payload)
    with pytest.raises(ValueError):
        support.read_json_object(path, limit_bytes=1000)


def test_worker_report_size_limit_is_checked_before_parsing(tmp_path):
    path = tmp_path / "result.json"
    path.write_text(json.dumps({"message": "x" * 50}))
    with pytest.raises(ValueError, match="limit"):
        support.read_json_object(path, limit_bytes=10)


def test_preservation_checks_every_file_even_after_a_read_error(tmp_path, monkeypatch):
    first, second = tmp_path / "first", tmp_path / "second"
    first.write_bytes(b"one")
    second.write_bytes(b"two")
    original = {first: support.sha256(first), second: support.sha256(second)}
    second.write_bytes(b"changed")
    actual = support.sha256
    checked = []
    def read(path):
        checked.append(path)
        if path == first:
            raise OSError("unreadable")
        return actual(path)
    monkeypatch.setattr(support, "sha256", read)
    unchanged, errors = support.check_preservation(original)
    assert unchanged is False
    assert checked == [first, second]
    assert len(errors) == 2


def test_unknown_preservation_is_never_reported_as_true(tmp_path, monkeypatch):
    path = tmp_path / "missing"
    monkeypatch.setattr(support, "sha256", lambda p: (_ for _ in ()).throw(OSError("unreadable")))
    unchanged, errors = support.check_preservation({path: "a" * 64})
    assert unchanged is None
    assert errors


@pytest.fixture
def lifecycle(tmp_path, monkeypatch):
    """Real file IO around a fake native-process/preparation boundary."""
    from homereach.routing import development_inputs
    jar, source = tmp_path / "original.jar", tmp_path / "source.py"
    jar.write_bytes(b"reviewed fake jar")
    source.write_bytes(b"reviewed source\n")
    work = tmp_path / (support.WORKSPACE_PREFIX + "test")
    monkeypatch.setattr(subject.runtime, "inspect_runtime", lambda: {"blockers": []})
    monkeypatch.setattr(support, "check_engine", lambda path: None)
    monkeypatch.setattr(support, "capture_sources", lambda **kwargs: (
        {source: support.sha256(source)}, {"source.py": support.sha256(source)}))
    @contextmanager
    def prepare(project_root, work_root, *, report, progress):
        assert work_root == tmp_path
        work.mkdir()
        pbf, gtfs = work / "victoria-261001.osm.pbf", work / "train.gtfs.zip"
        pbf.write_bytes(b"complete street input")
        gtfs.write_bytes(b"complete feed input")
        report.update(status="blocked", preparation_complete=True, temporary_workspace_removed=False,
                      errors=[], missing_inputs=[], development_inputs_verified=False,
                      staged_inputs={"osm": {"sha256": support.sha256(pbf)},
                                     "gtfs": {"sha256": support.sha256(gtfs)}})
        try:
            yield SimpleNamespace(street_path=pbf, gtfs_path=gtfs, report=report)
        finally:
            shutil.rmtree(work)
            report.update(status="passed", temporary_workspace_removed=True, development_inputs_verified=True)
    monkeypatch.setattr(development_inputs, "prepare_development_inputs", prepare)
    child = {"status": "completed", "native_engine_started": True, "network_loaded": True}
    monkeypatch.setattr(subject, "_execute_worker", lambda *args: (dict(child), []))
    return SimpleNamespace(jar=jar, source=source, work=work, root=tmp_path, child=child)


@pytest.mark.parametrize("requested, returned", [(True, False), (False, True)])
def test_walk_request_must_match_worker_scope(lifecycle, monkeypatch, requested, returned):
    def execute(work, *args):
        manifest = support.read_json_object(work / support.MANIFEST_NAME)
        assert manifest.get("station_walks", False) is requested
        child = dict(lifecycle.child)
        if returned:
            child.update(station_walks_requested=True, station_walks={})
        return child, []
    monkeypatch.setattr(subject, "_execute_worker", execute)
    result = subject.inspect_network(lifecycle.jar, lifecycle.root, station_walks=requested)
    assert result["status"] == "failed" and "scope" in result["errors"][0]
    assert result.get("station_walks_complete", False) is False
    assert result["temporary_workspace_removed"] is True


@pytest.mark.parametrize("changed", [False, True])
def test_walk_cli_finishes_after_preservation_checks(lifecycle, monkeypatch, capsys, changed):
    import routing_station_walks as walks
    def execute(work, *args):
        assert support.read_json_object(work / support.MANIFEST_NAME)["station_walks"] is True
        if changed:
            lifecycle.source.write_bytes(b"changed")
        return dict(lifecycle.child, station_walks_requested=True, observation={}, station_walks={}), []
    monkeypatch.setattr(subject, "_execute_worker", execute)
    monkeypatch.setattr(walks, "review_walks", lambda *args: {"walks": []})
    code = subject.main(["--jar", str(lifecycle.jar), "--work-root", str(lifecycle.root),
                         "--station-walks", "--json"])
    report = json.loads(capsys.readouterr().out)
    assert code == int(changed)
    assert report["station_walks_complete"] is (not changed)
    assert report["temporary_workspace_removed"] is True
    assert not report["routing_ready"] and report["journeys_computed"] == 0


@pytest.mark.parametrize("requested, returned", [(True, False), (False, True)])
def test_direction_request_must_match_worker_scope(lifecycle, monkeypatch, requested, returned):
    import routing_station_walks as walks

    def execute(work, *args):
        manifest = support.read_json_object(work / support.MANIFEST_NAME)
        assert manifest["station_walks"] is True and manifest.get("station_directions", False) is requested
        child = dict(lifecycle.child, observation={}, station_walks_requested=True, station_walks={})
        if returned:
            child.update(station_directions_requested=True, station_directions={})
        return child, []

    monkeypatch.setattr(subject, "_execute_worker", execute)
    monkeypatch.setattr(walks, "review_walks", lambda *args: {"walks": []})
    report = subject.inspect_network(lifecycle.jar, lifecycle.root, station_walks=True, station_directions=requested)
    assert report["status"] == "failed" and "scope" in report["errors"][0]
    assert not report.get("station_directions_complete") and not report["station_walks_complete"]
    assert report["temporary_workspace_removed"] is True


@pytest.mark.parametrize("changed", [False, True])
def test_direction_cli_includes_walks_and_waits_for_rechecks(lifecycle, monkeypatch, capsys, changed):
    import routing_station_directions as directions
    import routing_station_walks as walks

    def execute(work, *args):
        manifest = support.read_json_object(work / support.MANIFEST_NAME)
        assert manifest["station_walks"] is True and manifest["station_directions"] is True
        if changed:
            lifecycle.source.write_bytes(b"changed")
        return dict(lifecycle.child, observation={}, station_walks_requested=True, station_walks={},
                    station_directions_requested=True, station_directions={}), []

    monkeypatch.setattr(subject, "_execute_worker", execute)
    monkeypatch.setattr(walks, "review_walks", lambda *args: {"walks": []})
    monkeypatch.setattr(directions, "review_directions", lambda *args: {"walks": [], "eligible_for_estimates": False})
    code = subject.main(["--jar", str(lifecycle.jar), "--work-root", str(lifecycle.root),
                         "--station-directions", "--json"])
    report = json.loads(capsys.readouterr().out)
    assert code == int(changed)
    assert report["station_walks_complete"] is report["station_directions_complete"] is (not changed)
    assert report["temporary_workspace_removed"] is True
    assert not report["routing_ready"] and report["journeys_computed"] == 0


@pytest.mark.parametrize("scope", [{"station_directions": True},
                                   {"station_directions": 1, "station_walks": True},
                                   {"station_directions": False, "station_walks": True}])
def test_worker_accepts_directions_only_as_an_explicit_extension(tmp_path, scope):
    import _routing_development_network_worker as worker

    manifest = dict(schema_version=1, stage="development_network_inspection", **scope)
    (tmp_path / support.MANIFEST_NAME).write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match="explicit station walk"):
        worker._verify_inputs(tmp_path, {})


def test_optional_directions_pin_both_extra_execution_sources():
    _, normal = support.capture_sources()
    _, extended = support.capture_sources(directions=True)
    assert extended.keys() - normal.keys() == {
        "scripts/routing_station_directions.py", "scripts/routing_station_directions_native.py"}
    assert normal.items() <= extended.items()


def test_success_is_finalized_after_context_cleanup_and_rechecks(lifecycle):
    result = subject.inspect_network(lifecycle.jar, lifecycle.root)
    assert result["status"] == "passed"
    assert result["network_inspection_complete"] is True
    assert result["input_preparation"]["development_inputs_verified"] is True
    assert result["temporary_workspace_removed"] is True
    assert result["original_jar_unchanged"] is True
    assert result["staged_runtime_inputs_unchanged"] is True
    assert result["execution_sources_unchanged"] is True
    assert result["native_engine_started"] is True
    assert result["native_network_loaded"] is True
    assert result["routing_ready"] is False
    assert result["production_correction"] is False
    assert result["journeys_computed"] == 0
    assert not lifecycle.work.exists()


@pytest.mark.parametrize("target,field", [("original_jar", "original_jar_unchanged"),
                                         ("source", "execution_sources_unchanged"),
                                         ("staged_jar", "staged_runtime_inputs_unchanged"),
                                         ("manifest", "staged_runtime_inputs_unchanged")])
def test_successful_worker_cannot_hide_changed_protected_bytes(lifecycle, monkeypatch, target, field):
    def execute(work, *args):
        path = {"original_jar": lifecycle.jar, "source": lifecycle.source,
                "staged_jar": work / support.ENGINE_NAME, "manifest": work / support.MANIFEST_NAME}[target]
        path.write_bytes(path.read_bytes() + b"changed")
        return lifecycle.child, []
    monkeypatch.setattr(subject, "_execute_worker", execute)
    result = subject.inspect_network(lifecycle.jar, lifecycle.root)
    assert result["status"] == "failed"
    assert result["network_inspection_complete"] is False
    assert result[field] is False
    assert result["temporary_workspace_removed"] is True


def test_missing_worker_evidence_does_not_claim_java_never_started(lifecycle, monkeypatch):
    monkeypatch.setattr(subject, "_execute_worker", lambda *args: ({}, ["Worker timed out."]))
    result = subject.inspect_network(lifecycle.jar, lifecycle.root)
    assert result["status"] == "failed"
    assert result["native_engine_started"] is None
    assert result["native_network_loaded"] is None
    assert result["temporary_workspace_removed"] is True


def test_child_cannot_replace_parent_scope_or_cleanup_facts(lifecycle, monkeypatch):
    child = {**lifecycle.child, "routing_ready": True, "production_correction": True,
             "temporary_workspace_removed": False, "errors": []}
    monkeypatch.setattr(subject, "_execute_worker", lambda *args: (child, ["Worker scope invalid."]))
    result = subject.inspect_network(lifecycle.jar, lifecycle.root)
    assert result["status"] == "failed"
    assert result["routing_ready"] is False
    assert result["production_correction"] is False
    assert result["temporary_workspace_removed"] is True
    assert result["worker"]["routing_ready"] is True
    assert result["errors"] == ["Worker scope invalid."]


def test_unreadable_final_source_prevents_pass(lifecycle, monkeypatch):
    actual = support.sha256
    def execute(*args):
        def read(path):
            if path == lifecycle.source:
                raise OSError("final source unreadable")
            return actual(path)
        monkeypatch.setattr(support, "sha256", read)
        return lifecycle.child, []
    monkeypatch.setattr(subject, "_execute_worker", execute)
    result = subject.inspect_network(lifecycle.jar, lifecycle.root)
    assert result["status"] == "failed"
    assert result["execution_sources_unchanged"] is None
    assert result["network_inspection_complete"] is False


def test_child_invocation_is_isolated_and_bounded(tmp_path, monkeypatch):
    observed = {}
    def run(command, **kwargs):
        observed.update(command=command, **kwargs)
        (tmp_path / support.RESULT_NAME).write_text('{"observed":true}')
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr(subject.subprocess, "run", run)
    monkeypatch.setattr(subject, "_validate_worker", lambda *args: [])
    report, errors = subject._execute_worker(tmp_path, {}, {}, {})
    assert not errors and report == {"observed": True}
    assert observed["command"] == [sys.executable, "-I", "-B", str(subject.WORKER)]
    assert observed["cwd"] == tmp_path
    assert observed["shell"] is False
    assert observed["stdin"] == subprocess.DEVNULL
    assert observed["timeout"] == 900
    assert observed["env"]["TEMP"] == str(tmp_path / "tmp")


@pytest.mark.parametrize("failure", ["timeout", "launch", "invalid_json", "nonzero"])
def test_process_failures_are_reported_with_log_tail(tmp_path, monkeypatch, failure):
    def run(command, **kwargs):
        kwargs["stdout"].write(b"native failure detail\n")
        kwargs["stdout"].flush()
        if failure == "timeout":
            raise subprocess.TimeoutExpired(command, 900)
        if failure == "launch":
            raise OSError("cannot start child")
        (tmp_path / support.RESULT_NAME).write_text('bad' if failure == "invalid_json" else '{"observation":{"kept":true}}')
        return SimpleNamespace(returncode=3 if failure == "nonzero" else 0)
    monkeypatch.setattr(subject.subprocess, "run", run)
    monkeypatch.setattr(subject, "_validate_worker", lambda *args: [])
    report, errors = subject._execute_worker(tmp_path, {}, {}, {})
    assert errors
    assert "native failure detail" in report["worker_log_tail"]
    if failure == "nonzero":
        assert report["observation"] == {"kept": True}


def test_timeout_preserves_readable_result_without_accepting_it(tmp_path, monkeypatch):
    def run(command, **kwargs):
        (tmp_path / support.RESULT_NAME).write_text('{"network_loaded":true,"observation":{"kept":true}}')
        raise subprocess.TimeoutExpired(command, 900)
    monkeypatch.setattr(subject.subprocess, "run", run)
    monkeypatch.setattr(subject, "_validate_worker", lambda *args: [])
    report, errors = subject._execute_worker(tmp_path, {}, {}, {})
    assert report["observation"] == {"kept": True}
    assert report["network_loaded"] is True
    assert any("exceeded" in error for error in errors)


@pytest.mark.parametrize("change", ["pbf", "gtfs", "sources", "preparation"])
def test_worker_rejects_changed_inputs_before_starting_java(tmp_path, monkeypatch, change):
    import _routing_development_network_worker as worker
    pbf, gtfs, jar = (tmp_path / name for name in ("victoria-261001.osm.pbf", "train.gtfs.zip", support.ENGINE_NAME))
    for path, data in ((pbf, b"street"), (gtfs, b"timetable"), (jar, b"engine")):
        path.write_bytes(data)
    monkeypatch.setattr(support, "ENGINE_SHA256", support.sha256(jar))
    monkeypatch.setattr(support, "check_engine", lambda path: None)
    monkeypatch.setattr(support, "capture_sources", lambda: ({}, {"source.py": "a" * 64}))
    prepared = {"preparation_complete": True, "staged_inputs": {
        "osm": {"sha256": support.sha256(pbf)}, "gtfs": {"sha256": support.sha256(gtfs)}}}
    manifest = {"schema_version": 1, "stage": "development_network_inspection",
                "execution_source_sha256": {"source.py": "a" * 64}, "input_preparation": prepared}
    if change in ("pbf", "gtfs"):
        (pbf if change == "pbf" else gtfs).write_bytes(b"changed")
    elif change == "sources":
        manifest["execution_source_sha256"]["source.py"] = "b" * 64
    else:
        prepared["preparation_complete"] = False
    (tmp_path / support.MANIFEST_NAME).write_text(json.dumps(manifest))
    monkeypatch.setattr(worker, "_start_runtime", lambda *a: pytest.fail("Java must not start"))
    with pytest.raises(ValueError):
        worker.execute(tmp_path, {})


def wrapper_evidence():
    return dict(schema_version=1, stage="development_network_inspection", status="completed",
                execution_source_sha256={"source.py": "a" * 64}, input_sha256={"data": "b" * 64},
                r5py_source_sha256=dict(support.R5PY_SOURCE_SHA256), loader_behavior=dict(support.LOADER_BEHAVIOR),
                native_engine_started=True, network_load_started=True, network_loaded=True,
                journeys_computed=0, routing_ready=False, corrections_applied=[], observation={},
                engine=dict(r5py="1.1.7", jar_sha256="d50be106cadd7b636cfc0e209052767d7df570629f79fdf98ecd5cf5d2d89be7",
                            jvm_started=True, classpath_verified=True, r5_class_source_verified=True,
                            temporary_directory_verified=True, cache_directory_verified=True,
                            max_heap_bytes=4 * 1024 ** 3, default_configuration_files=[], allow_errors=False,
                            transfer_configuration="OSM_ONLY", java_version="21.0.13.1"))


@pytest.mark.parametrize("change", [None, "sources", "inputs", "library", "loader", "status", "schema",
                                   "jvm", "classpath", "heap", "java_version", "loaded", "readiness", "journey"])
def test_parent_checks_worker_runtime_and_scope_receipt(monkeypatch, change):
    import routing_development_network_validation as validation
    monkeypatch.setattr(validation, "validate_observations", lambda *args: [])
    child = wrapper_evidence()
    if change in ("sources", "inputs"):
        child["execution_source_sha256" if change == "sources" else "input_sha256"] = {}
    elif change == "library": child["r5py_source_sha256"] = {}
    elif change == "loader": child["loader_behavior"]["source_transfer_rules_applied"] = True
    elif change == "status": child["status"] = "failed"
    elif change == "schema": child["schema_version"] = True
    elif change == "jvm": child["native_engine_started"] = False
    elif change == "classpath": child["engine"]["classpath_verified"] = False
    elif change == "heap": child["engine"]["max_heap_bytes"] = 8 * 1024 ** 3
    elif change == "java_version": child["engine"]["java_version"] = "22.0.1"
    elif change == "loaded": child["network_loaded"] = False
    elif change == "readiness": child["routing_ready"] = True
    elif change == "journey": child["journeys_computed"] = 1
    problems = subject._validate_worker(child, {}, {"source.py": "a" * 64}, {"data": "b" * 64})
    assert bool(problems) is (change is not None)


def test_python_guard_limits_file_writes_and_network_access(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    guard = support.python_write_guard(work)
    guard("open", (str(work / "result.json"), "w", 0))
    with pytest.raises(PermissionError):
        guard("open", (str(tmp_path / "outside.json"), "w", 0))
    with pytest.raises(PermissionError):
        guard("socket.getaddrinfo", ("example.invalid",))


def test_wrong_embedded_java_is_rejected_before_network_construction(tmp_path, monkeypatch):
    """PATH Java can pass while JPype selects another JVM via JAVA_HOME."""
    import _routing_development_network_worker as worker
    package = tmp_path / "installed-r5py"
    jar = tmp_path / support.ENGINE_NAME
    monkeypatch.setattr(support, "verify_r5py_sources", lambda: (package, dict(support.R5PY_SOURCE_SHA256)))
    monkeypatch.setattr(support, "sha256", lambda path: support.ENGINE_SHA256)
    monkeypatch.setattr(worker, "_verify_inputs", lambda *args: {})
    monkeypatch.setattr(sys, "addaudithook", lambda hook: None)
    monkeypatch.setattr(sys, "argv", ["test"])
    r5py = ModuleType("r5py")
    r5py.__file__ = str(package / "__init__.py")
    r5py.__version__ = "1.1.7"
    r5py.TransportNetwork = lambda *args, **kwargs: pytest.fail("wrong-Java network construction must not start")
    properties = {"java.class.path": str(jar), "java.io.tmpdir": str(tmp_path / "tmp"),
                  "java.version": "22.0.1"}
    location = SimpleNamespace(toURI=lambda: str(jar))
    code_source = SimpleNamespace(getLocation=lambda: location)
    domain = SimpleNamespace(getCodeSource=lambda: code_source)
    native_class = SimpleNamespace(class_=SimpleNamespace(getProtectionDomain=lambda: domain))
    classes = {
        "java.lang.System": SimpleNamespace(getProperty=properties.__getitem__),
        "java.io.File": lambda uri: SimpleNamespace(getPath=lambda: uri),
        "com.conveyal.r5.transit.TransportNetwork": native_class,
        "java.lang.Runtime": SimpleNamespace(getRuntime=lambda: SimpleNamespace(maxMemory=lambda: 4 * 1024 ** 3)),
    }
    config = SimpleNamespace(CACHE_DIR=tmp_path / "cache", arguments=SimpleNamespace(r5_classpath=jar))
    for name, module in {
        "r5py": r5py,
        "jpype": SimpleNamespace(JClass=classes.__getitem__, isJVMStarted=lambda: True),
        "configargparse": SimpleNamespace(get_argument_parser=lambda **kwargs: None),
        "r5py.util.config": SimpleNamespace(Config=lambda: config),
    }.items():
        monkeypatch.setitem(sys.modules, name, module)
    with pytest.raises(ValueError, match="Java 21"):
        worker.execute(tmp_path, {})
