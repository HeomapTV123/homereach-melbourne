"""Verify three scheduled rides joined by two distinct physical walking transfers."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

if __name__ == "__main__":
    sys.dont_write_bytecode = True

import run_routing_loop_visits_test as frozen
import routing_two_transfers_fixture as fixture


ROOT, runner, runtime = frozen.ROOT, frozen.runner, frozen.runtime
WORKSPACE_PREFIX = "homereach-two-transfers-"
WORKER = ROOT / "scripts/_routing_two_transfers_worker.py"
NEW_SOURCES = tuple("scripts/" + name for name in (
    "routing_two_transfers_fixture.py", "routing_two_transfers_scopes.py",
    "routing_two_transfers_adapter.py", "routing_two_transfers_oracle.py",
    "_routing_two_transfers_worker.py", "run_routing_two_transfers_test.py"))
SOURCE_PATHS = (*frozen.SOURCE_PATHS, *NEW_SOURCES)
FROZEN_INVENTORY = "8cb566d635b3f1a917e47ecc6310274bbe320fb22535bc47f92434104d53a788"
SELECTION_POLICY = list(frozen.SELECTION_POLICY)
WORKER_TIMEOUT_SECONDS, REPORT_LIMIT_BYTES = 480, 24_000_000


def _source_hashes():
    previous = frozen._source_hashes()
    raw = json.dumps(previous, sort_keys=True, separators=(",", ":")).encode()
    if hashlib.sha256(raw).hexdigest() != FROZEN_INVENTORY:
        raise OSError("The accepted repeated-stop execution sources changed.")
    return previous | runner.execution_source_hashes(ROOT, NEW_SOURCES)


def _input_hashes(projections):
    expected = {key: fixture.expected_ledger(key) for key in fixture.CASE_IDS}
    if type(projections) is not dict or fixture.sidecar_bytes(projections) != fixture.sidecar_bytes(expected):
        raise ValueError("Two-transfer source and projected ledgers differ from the reviewed inputs.")
    result = {runner.smoke.ENGINE_NAME: runner.smoke.ENGINE_SHA256,
              "streets.osm.pbf": runner.smoke.STREET_SHA256,
              fixture.SIDECAR_NAME: fixture.SIDECAR_SHA256}
    for files in fixture.SOURCE_FIXTURES:
        for role in ("source", "projected"):
            result[files[role + "_name"]] = expected[files["key"]][role + "_sha256"]
    return result


def _check_parent_bindings(report):
    problems = []
    report["input_fingerprints_verified"] = report["source_fingerprints_verified"] = False
    try:
        if report["fixture_sha256"] != _input_hashes(report["projections"]):
            raise ValueError("The staged engine, street, archive or ledger fingerprints differ.")
        report["input_fingerprints_verified"] = True
    except (KeyError, TypeError, ValueError) as error:
        problems.append("Two-transfer inputs: " + str(error))
    try:
        sources = _source_hashes()
        if report["execution_source_sha256"] != sources or report["selection_policy"] != SELECTION_POLICY:
            raise ValueError("Execution fingerprints or passenger selection policy changed.")
        fields = ("id", "projection_key", "family", "variant", "destination_lon", "max_public_transport_rides")
        for case, query in zip(fixture.QUERY_CASES, report["queries"], strict=True):
            if any(type(query[key]) is not type(case[key]) or query[key] != case[key] for key in fields):
                raise ValueError("A query is not bound to its declared feed and ride limit.")
            request = query["native_control"]["request"]
            actual = (query["departure"], query["origin_lon"], request["from_lon"], request["from_lat"],
                request["to_lon"], request["to_lat"], query["walking_index"]["source_sha256"])
            expected = (fixture.CIVIL_DEPARTURE, fixture.ORIGIN[0], *fixture.ORIGIN,
                *fixture.DESTINATION, sources["scripts/routing_two_transfers_scopes.py"])
            if actual != expected:
                raise ValueError("A query clock, endpoint or six-stop graph scope is unbound.")
        report["source_fingerprints_verified"] = True
    except (KeyError, TypeError, ValueError, OSError) as error:
        problems.append("Two-transfer sources: " + str(error))
    return problems


def validate_result(report):
    from routing_two_transfers_oracle import validate_two_transfers

    return validate_two_transfers(report)


def run_worker(work):
    """Keep partial native observations available when execution or acceptance fails."""
    problems, returncode = [], None
    try:
        returncode = runner._invoke_worker(work, WORKER, WORKER_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired:
        problems.append(f"Worker exceeded {WORKER_TIMEOUT_SECONDS} seconds.")
    except OSError as error:
        problems.append("Cannot start two-transfer worker: " + str(error))
    result = {}
    try:
        result = runner._read_worker_report(work, REPORT_LIMIT_BYTES)
    except (OSError, ValueError, TypeError, OverflowError) as error:
        problems.append("Cannot read two-transfer worker report: " + str(error))
    else:
        try:
            problems.extend(validate_result(result))
        except Exception as error:
            problems.append(f"Cannot validate two-transfer worker report: {type(error).__name__}: {error}")
    if returncode:
        problems.append(f"Worker exited with code {returncode}.")
    result.update(status="failed" if problems else "passed", problems=problems)
    if problems:
        result["two_transfers_verified"] = False
        result["worker_log_tail"] = runner.smoke.read_log_tail(work / "worker.log")
    return result


def inspect_two_transfers(jar, work_root):
    report = runner.inspect_diagnostic(jar, work_root,
        metadata=dict(stage="synthetic_two_transfers", production_correction=False,
                      date_service_projection_used=True, fixed_fixture_walking_correction=True),
        runtime_inventory=runtime.inspect_runtime, workspace_prefix=WORKSPACE_PREFIX,
        fixture_writer=fixture.write_fixtures, source_hashes=_source_hashes, execute_worker=run_worker)
    if report["status"] == "passed":
        report["problems"].extend(_check_parent_bindings(report))
        if report["problems"]:
            report["status"] = "failed"
    if report["status"] != "passed":
        report["two_transfers_verified"] = False
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jar", type=Path, required=True)
    parser.add_argument("--work-root", type=Path, required=True)
    parser.add_argument("--json", action="store_true", help="Retain complete raw paths and seven-leg passenger journeys.")
    options = parser.parse_args(argv)
    report = inspect_two_transfers(options.jar, options.work_root)
    if options.json:
        print(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False))
    else:
        print("Synthetic three rides with two walking transfers:", report["status"])
        for key in ("two_transfers_verified", "cases_passed", "native_physical_transfers_respected",
                    "native_options", "rejected_native_options", "candidate_options", "final_options", "routing_ready"):
            if key in report:
                print(key, "=", report[key])
        for problem in report["problems"]:
            print(problem)
    return {"passed": 0, "blocked": 2}.get(report["status"], 1)


if __name__ == "__main__":
    raise SystemExit(main())
