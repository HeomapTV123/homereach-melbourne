"""Protect the three-ride process boundary and independently bound evidence."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest

from routing_retry_runner_helpers import load_runner, simulated_engine


ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def cli(monkeypatch):
    return load_runner(monkeypatch, ROOT, "run_routing_two_transfers_test")


def queries(cli):
    scope = cli._source_hashes()["scripts/routing_two_transfers_scopes.py"]
    return [dict({key: case[key] for key in ("id", "projection_key", "family", "variant",
        "destination_lon", "max_public_transport_rides")}, departure="2026-10-14T01:00:00", origin_lon=.0061,
        native_control=dict(request=dict(from_lon=.0061, from_lat=.018, to_lon=.0359, to_lat=.018)),
        walking_index=dict(source_sha256=scope)) for case in cli.fixture.QUERY_CASES]


@pytest.fixture
def bindings(cli, tmp_path):
    names = cli.fixture.write_fixtures(tmp_path)
    inputs = {name: hashlib.sha256((tmp_path / name).read_bytes()).hexdigest() for name in names}
    inputs.update({cli.runner.smoke.ENGINE_NAME: cli.runner.smoke.ENGINE_SHA256,
                   "streets.osm.pbf": cli.runner.smoke.STREET_SHA256})
    return dict(projections=cli.fixture.verify_inputs(tmp_path), fixture_sha256=inputs,
        execution_source_sha256=cli._source_hashes(), selection_policy=list(cli.SELECTION_POLICY), queries=queries(cli))


def test_preflight_failure_creates_no_workspace_or_child(cli, tmp_path, monkeypatch):
    jar = simulated_engine(cli, tmp_path, monkeypatch, "blocked")
    report = cli.inspect_two_transfers(jar, tmp_path)
    assert report["status"] == "blocked" and report["problems"] == ["Missing"]
    assert report["stage"] == "synthetic_two_transfers"
    assert report["routing_ready"] is report["production_correction"] is report["two_transfers_verified"] is False
    assert not report["temporary_workspace_created"] and report["temporary_workspace_removed"]
    assert list(tmp_path.iterdir()) == [jar]


def test_preserves_all_108_predecessor_sources(cli, monkeypatch):
    old = cli.frozen._source_hashes()
    assert len(old) == 108
    raw = json.dumps(old, sort_keys=True, separators=(",", ":")).encode()
    assert hashlib.sha256(raw).hexdigest() == "8cb566d635b3f1a917e47ecc6310274bbe320fb22535bc47f92434104d53a788"
    current = cli._source_hashes()
    assert len(current) == len(cli.SOURCE_PATHS) == len(set(cli.SOURCE_PATHS)) == 114
    assert old.items() <= current.items()
    assert current.keys() - old.keys() == set(cli.NEW_SOURCES)
    old["scripts/routing_loop_visits_adapter.py"] = "0" * 64
    monkeypatch.setattr(cli.frozen, "_source_hashes", lambda: old)
    with pytest.raises(OSError, match="accepted repeated-stop"):
        cli._source_hashes()


def test_all_inputs_and_twelve_requests_are_bound(cli, bindings):
    assert len(bindings["fixture_sha256"]) == 23 and len(bindings["queries"]) == 12
    assert cli._input_hashes(bindings["projections"]) == bindings["fixture_sha256"]
    assert cli._check_parent_bindings(bindings) == []
    assert bindings["input_fingerprints_verified"] and bindings["source_fingerprints_verified"]


@pytest.mark.parametrize("path,value,flag", [
    (("fixture_sha256", "two-transfers-projected-mixed_valid.gtfs.zip"), "0" * 64, "input"),
    (("projections", "mixed_valid", "instances", 0, "active"), True, "input"),
    (("execution_source_sha256", "scripts/routing_two_transfers_adapter.py"), "0" * 64, "source"),
    (("queries", 0, "id"), "same_day_valid", "source"),
    (("queries", 0, "projection_key"), "same_day_valid", "source"),
    (("queries", 0, "family"), "same_day", "source"),
    (("queries", 0, "variant"), "two_rides", "source"),
    (("queries", 0, "max_public_transport_rides"), 2, "source"),
    (("queries", 0, "max_public_transport_rides"), 3.0, "source"),
    (("queries", 10, "max_public_transport_rides"), 3, "source"),
    (("queries", 0, "destination_lon"), .030, "source"),
    (("queries", 0, "departure"), "2026-10-15T01:00:00", "source"),
    (("queries", 0, "origin_lon"), .0121, "source"),
    (("queries", 0, "native_control", "request", "to_lon"), .030, "source"),
    (("queries", 0, "walking_index", "source_sha256"), "0" * 64, "source"),
    (("selection_policy",), ["destination_arrival"], "source"),
])
def test_rebound_source_inputs_and_ride_caps_fail_closed(cli, bindings, path, value, flag):
    target = bindings
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    assert cli._check_parent_bindings(bindings)
    assert bindings[flag + "_fingerprints_verified"] is False


@pytest.mark.parametrize("change", ("missing", "extra", "order"))
def test_query_inventory_cannot_be_replaced_with_partial_success(cli, bindings, change):
    if change == "missing":
        bindings["queries"].pop()
    elif change == "extra":
        bindings["queries"].append(deepcopy(bindings["queries"][0]))
    else:
        bindings["queries"].reverse()
    assert cli._check_parent_bindings(bindings)
    assert bindings["source_fingerprints_verified"] is False


def test_independent_validator_receives_original_observations(cli, monkeypatch):
    raw = {"queries": [{"native_control": {"samples": [1, 2, 3]}}]}
    seen = []
    def validate(report):
        assert report is raw
        seen.append(deepcopy(report))
        return ["Rejected by independent oracle"]
    monkeypatch.setitem(sys.modules, "routing_two_transfers_oracle", SimpleNamespace(validate_two_transfers=validate))
    assert cli.validate_result(raw) == ["Rejected by independent oracle"]
    assert seen == [raw]


@pytest.mark.parametrize("fault", (None, "nonzero", "timeout", "invalid", "validator_error", "launch", "malformed", "oversized"))
def test_child_failures_retain_readable_raw_chains(cli, tmp_path, monkeypatch, fault):
    raw = dict(status="completed", two_transfers_verified=True,
               queries=[dict(native_control=dict(samples=[dict(chains=[[1, 2, 3, 4, 5, 6, 7]])]))])
    def process(command, **options):
        assert command == [sys.executable, "-I", "-B", str(cli.WORKER)]
        assert options["cwd"] == tmp_path and options["timeout"] == 480
        assert options["env"] == cli.runner.smoke.child_environment(tmp_path)
        assert options["shell"] is options["check"] is False
        if fault == "launch":
            raise OSError("Injected launch failure")
        path = tmp_path / "worker-result.json"
        if fault == "oversized":
            with path.open("wb") as stream:
                stream.truncate(24_000_001)
        else:
            path.write_text("{broken" if fault == "malformed" else json.dumps(raw))
        if fault == "timeout":
            raise subprocess.TimeoutExpired(command, 480)
        return subprocess.CompletedProcess(command, 8 if fault == "nonzero" else 0)
    def validate(report):
        if fault == "validator_error":
            raise RuntimeError("Injected oracle exception")
        return ["Bad second transfer"] if fault == "invalid" else []
    monkeypatch.setattr(subprocess, "run", process)
    monkeypatch.setattr(cli, "validate_result", validate)
    result = cli.run_worker(tmp_path)
    assert result["status"] == ("passed" if fault is None else "failed")
    assert result["two_transfers_verified"] is (fault is None)
    if fault not in ("launch", "malformed", "oversized"):
        assert result["queries"] == raw["queries"]
    assert bool(result["problems"]) is (fault is not None)


@pytest.mark.parametrize("fault", (None, "reserved", "changed_feed", "timeout"))
def test_parent_preserves_scope_and_cleans_every_external_workspace(cli, tmp_path, monkeypatch, fault):
    jar = simulated_engine(cli, tmp_path, monkeypatch, fault)
    query_records = queries(cli)
    work_root = tmp_path / "independent workspace"
    work_root.mkdir()
    def process(command, **options):
        work = options["cwd"]
        assert work.parent == work_root and work.name.startswith("homereach-two-transfers-")
        assert len(list(work.glob("*.gtfs.zip"))) == 20
        report = dict(status="completed", two_transfers_verified=True, queries=query_records,
            projections=cli.fixture.verify_inputs(work), selection_policy=list(cli.SELECTION_POLICY))
        if fault == "reserved":
            report.update(routing_ready=True, production_correction=True)
        if fault == "changed_feed":
            (work / "two-transfers-projected-mixed_valid.gtfs.zip").write_bytes(b"changed")
        (work / "worker-result.json").write_text(json.dumps(report))
        if fault == "timeout":
            raise subprocess.TimeoutExpired(command, 480)
        return subprocess.CompletedProcess(command, 0)
    monkeypatch.setattr(subprocess, "run", process)
    monkeypatch.setattr(cli, "validate_result", lambda report: [])
    result = cli.inspect_two_transfers(jar, work_root)
    assert result["status"] == ("passed" if fault is None else "failed")
    assert result["two_transfers_verified"] is (fault is None)
    assert result["routing_ready"] is result["production_correction"] is False
    assert result["queries"] == query_records
    assert result["temporary_workspace_created"] and result["temporary_workspace_removed"]
    assert result["protected_inputs_unchanged"] and not list(work_root.iterdir())
    assert len(result["fixture_sha256"]) == 23 and len(result["execution_source_sha256"]) == 114


@pytest.mark.parametrize("status,code", (("passed", 0), ("failed", 1), ("blocked", 2)))
def test_cli_exposes_machine_readable_status_and_raw_observations(cli, monkeypatch, capsys, status, code):
    report = dict(status=status, problems=[] if not code else ["Cannot accept second connection"],
                  queries=[dict(raw_observation="preserved")], two_transfers_verified=not code)
    monkeypatch.setattr(cli, "inspect_two_transfers", lambda *args: report)
    args = ["--jar", "engine.jar", "--work-root", "external"]
    assert cli.main(args + ["--json"]) == code
    assert json.loads(capsys.readouterr().out) == report
    assert cli.main(args) == code
    assert status in capsys.readouterr().out
