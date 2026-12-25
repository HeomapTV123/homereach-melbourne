"""Verify repeated-stop visits, complete loop geometry and permission eligibility."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

if __name__ == "__main__":
    sys.dont_write_bytecode = True

import run_routing_stop_permissions_test as frozen
import routing_loop_visits_fixture as fixture


ROOT, runner, runtime = frozen.ROOT, frozen.runner, frozen.runtime
WORKSPACE_PREFIX = "homereach-loop-visits-"
WORKER = ROOT / "scripts/_routing_loop_visits_worker.py"
NEW_SOURCES = ("scripts/routing_loop_visits_fixture.py", "scripts/routing_loop_visits_adapter.py",
               "scripts/routing_loop_visits_oracle.py", "scripts/_routing_loop_visits_worker.py",
               "scripts/run_routing_loop_visits_test.py")
SOURCE_PATHS = (*frozen.SOURCE_PATHS, *NEW_SOURCES)
FROZEN_INVENTORY = "a2f03b7e9268d2db7e62df6b6812483eb4cda95356be88d46698597dd99bf9d0"
SELECTION_POLICY = list(frozen.SELECTION_POLICY)
WORKER_TIMEOUT_SECONDS, REPORT_LIMIT_BYTES = 480, 24_000_000


def _source_hashes():
    previous = frozen._source_hashes()
    encoded = json.dumps(previous, sort_keys=True, separators=(",", ":")).encode()
    if hashlib.sha256(encoded).hexdigest() != FROZEN_INVENTORY:
        raise OSError("Frozen stop-permission execution sources changed.")
    return previous | runner.execution_source_hashes(ROOT, NEW_SOURCES)


def _input_hashes(projections):
    expected = {case: fixture.expected_ledger(case) for case in fixture.CASE_IDS}
    sidecar = fixture.sidecar_bytes(expected)
    if type(projections) is not dict or fixture.sidecar_bytes(projections) != sidecar:
        raise ValueError("Loop-visit source/projection ledgers differ from the reviewed inputs.")
    inputs = {runner.smoke.ENGINE_NAME: runner.smoke.ENGINE_SHA256,
              "streets.osm.pbf": runner.smoke.STREET_SHA256,
              fixture.SIDECAR_NAME: hashlib.sha256(sidecar).hexdigest()}
    for files in fixture.SOURCE_FIXTURES:
        for role in ("source", "projected"):
            inputs[files[role + "_name"]] = expected[files["key"]][role + "_sha256"]
    return inputs


def _check_parent_bindings(report):
    problems = []
    report["input_fingerprints_verified"] = report["source_fingerprints_verified"] = False
    try:
        if report["fixture_sha256"] != _input_hashes(report["projections"]):
            raise ValueError("The 23 staged fingerprints differ from the repeated-stop fixture.")
        report["input_fingerprints_verified"] = True
    except (KeyError, TypeError, ValueError) as error:
        problems.append("Loop-visit inputs: " + str(error))
    try:
        sources = _source_hashes()
        if report["execution_source_sha256"] != sources or report["selection_policy"] != SELECTION_POLICY:
            raise ValueError("Execution-source fingerprints or position-aware selection policy changed.")
        for case, query in zip(fixture.QUERY_CASES, report["queries"], strict=True):
            if any(query[key] != case[key] for key in
                   ("id", "projection_key", "family", "permission_variant", "destination_lon")):
                raise ValueError("A query differs from its declared loop-visit variant.")
            request = query["native_control"]["request"]
            actual = (query["departure"], query["origin_lon"], request["from_lon"], request["from_lat"],
                      request["to_lon"], request["to_lat"], query["walking_index"]["source_sha256"])
            expected = (case["civil_departure"], fixture.ORIGIN[0], *fixture.ORIGIN,
                        case["destination_lon"], .018, sources["scripts/routing_transfer_final_walk_scopes.py"])
            if actual != expected:
                raise ValueError("A query clock, endpoint or frozen walking graph is unbound.")
        report["source_fingerprints_verified"] = True
    except (KeyError, TypeError, ValueError, OSError) as error:
        problems.append("Loop-visit sources: " + str(error))
    return problems


def validate_result(report):
    from routing_loop_visits_oracle import validate_loop_visits

    return validate_loop_visits(report)


def run_worker(work):
    """Keep readable partial observations even when the process or validator fails."""
    problems, returncode = [], None
    try:
        returncode = runner._invoke_worker(work, WORKER, WORKER_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired:
        problems.append(f"Worker exceeded {WORKER_TIMEOUT_SECONDS} seconds.")
    except OSError as error:
        problems.append("Cannot start loop-visit worker: " + str(error))
    result = {}
    try:
        result = runner._read_worker_report(work, REPORT_LIMIT_BYTES)
    except (OSError, ValueError, TypeError, OverflowError) as error:
        problems.append("Cannot read loop-visit worker report: " + str(error))
    else:
        try:
            problems.extend(validate_result(result))
        except Exception as error:
            problems.append(f"Cannot validate loop-visit worker report: {type(error).__name__}: {error}")
    if returncode:
        problems.append(f"Worker exited with code {returncode}.")
    result.update(status="failed" if problems else "passed", problems=problems)
    if problems:
        result["loop_visits_verified"] = False
        result["worker_log_tail"] = runner.smoke.read_log_tail(work / "worker.log")
    return result


def inspect_loop_visits(jar, work_root):
    report = runner.inspect_diagnostic(jar, work_root,
        metadata=dict(stage="synthetic_loop_visits", production_correction=False,
                      date_service_projection_used=True, fixed_fixture_walking_correction=True),
        runtime_inventory=runtime.inspect_runtime, workspace_prefix=WORKSPACE_PREFIX,
        fixture_writer=fixture.write_fixtures, source_hashes=_source_hashes, execute_worker=run_worker)
    if report["status"] == "passed":
        report["problems"].extend(_check_parent_bindings(report))
        if report["problems"]:
            report["status"] = "failed"
    if report["status"] != "passed":
        report["loop_visits_verified"] = False
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jar", type=Path, required=True)
    parser.add_argument("--work-root", type=Path, required=True)
    parser.add_argument("--json", action="store_true", help="Retain every native path and complete position-bound journey.")
    options = parser.parse_args(argv)
    report = inspect_loop_visits(options.jar, options.work_root)
    if options.json:
        print(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False))
    else:
        print("Synthetic repeated-stop visits:", report["status"])
        for key in ("loop_visits_verified", "cases_passed", "native_duplicate_paths_observed",
                    "native_stop_permissions_respected", "candidate_options", "final_options",
                    "selected_timetable_options", "selected_loop_journeys", "routing_ready"):
            if key in report:
                print(key, "=", report[key])
        for problem in report["problems"]:
            print(problem)
    return {"passed": 0, "blocked": 2}.get(report["status"], 1)


if __name__ == "__main__":
    raise SystemExit(main())
