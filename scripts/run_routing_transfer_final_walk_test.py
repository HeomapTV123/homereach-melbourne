"""Verify two-bus destination choices on both sides of a final-walk tie."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.dont_write_bytecode = True

import run_routing_transfer_candidates_test as frozen
import routing_transfer_final_walk_fixture as fixture


ROOT, runner, runtime = frozen.ROOT, frozen.runner, frozen.runtime
WORKSPACE_PREFIX = "homereach-transfer-final-walk-"
WORKER = ROOT / "scripts/_routing_transfer_final_walk_worker.py"
NEW_SOURCES = ("scripts/routing_transfer_final_walk_fixture.py",
               "scripts/routing_transfer_final_walk_scopes.py", "scripts/routing_transfer_final_walk_adapter.py",
               "scripts/routing_transfer_final_walk_oracle.py", "scripts/_routing_transfer_final_walk_worker.py",
               "scripts/run_routing_transfer_final_walk_test.py")
SOURCE_PATHS = (*frozen.SOURCE_PATHS, *NEW_SOURCES)
FROZEN_INVENTORY = "e09967643ecbaa25353ee572594bc9c8d994ca46f034ea79a49f4eacb670f7f9"


def _source_hashes():
    previous = frozen._source_hashes()
    raw = json.dumps(previous, sort_keys=True, separators=(",", ":")).encode()
    if hashlib.sha256(raw).hexdigest() != FROZEN_INVENTORY:
        raise OSError("Frozen transfer-candidate execution sources changed.")
    return previous | runner.execution_source_hashes(ROOT, NEW_SOURCES)


def _input_hashes(projections):
    expected = {family: fixture.expected_ledger(family) for family in fixture.CASE_IDS}
    raw = fixture.sidecar_bytes(expected)
    if type(projections) is not dict or fixture.sidecar_bytes(projections) != raw:
        raise ValueError("The original service-date ledgers do not match both projected feeds.")
    result = {runner.smoke.ENGINE_NAME: runner.smoke.ENGINE_SHA256,
              "streets.osm.pbf": runner.smoke.STREET_SHA256,
              fixture.SIDECAR_NAME: hashlib.sha256(raw).hexdigest()}
    for files in fixture.SOURCE_FIXTURES:
        ledger = expected[files["key"]]
        result[files["source_name"]] = ledger["source_sha256"]
        result[files["projected_name"]] = ledger["projected_sha256"]
    return result


def _check_parent_bindings(report):
    failures = []
    report["input_fingerprints_verified"] = report["source_fingerprints_verified"] = False
    try:
        if report["fixture_sha256"] != _input_hashes(report["projections"]):
            raise ValueError("The staged files differ from the five-stop fixture.")
        report["input_fingerprints_verified"] = True
    except (KeyError, TypeError, ValueError) as error:
        failures.append("Transfer final-walk inputs: " + str(error))
    try:
        hashes = _source_hashes()
        if report["execution_source_sha256"] != hashes:
            raise ValueError("Execution sources changed.")
        for case, query in zip(fixture.QUERY_CASES, report["queries"], strict=True):
            if (query["id"] != case["id"] or query["projection_key"] != case["projection_key"]
                    or query["destination_lon"] != case["destination_lon"]
                    or query["walking_index"]["source_sha256"]
                    != hashes["scripts/routing_transfer_final_walk_scopes.py"]):
                raise ValueError("A passenger query is missing, misplaced or uses a different graph adapter.")
        report["source_fingerprints_verified"] = True
    except (KeyError, TypeError, ValueError, OSError) as error:
        failures.append("Transfer final-walk sources: " + str(error))
    return failures


def validate_result(report):
    from routing_transfer_final_walk_oracle import validate_transfer_final_walk

    return validate_transfer_final_walk(report)


def run_worker(work):
    return runner.run_worker(work, worker_path=WORKER, timeout_seconds=480,
                             report_limit_bytes=12_000_000, validator=validate_result)


def inspect_transfer_final_walk(jar, work_root):
    report = runner.inspect_diagnostic(jar, work_root,
        metadata=dict(stage="synthetic_transfer_final_walk", production_correction=False,
                      date_service_projection_used=True, fixed_fixture_walking_correction=True),
        runtime_inventory=runtime.inspect_runtime, workspace_prefix=WORKSPACE_PREFIX,
        fixture_writer=fixture.write_fixtures, source_hashes=_source_hashes, execute_worker=run_worker)
    if report["status"] == "passed":
        report["problems"].extend(_check_parent_bindings(report))
        if report["problems"]:
            report["status"] = "failed"
    if report["status"] != "passed":
        report["transfer_final_walk_verified"] = False
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jar", type=Path, required=True)
    parser.add_argument("--work-root", type=Path, required=True)
    parser.add_argument("--json", action="store_true", help="Retain all native paths and complete candidate legs.")
    args = parser.parse_args(argv)
    report = inspect_transfer_final_walk(args.jar, args.work_root)
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False))
    else:
        print("Synthetic transfer final walks:", report["status"])
        for key in ("transfer_final_walk_verified", "cases_passed", "candidate_options", "candidate_legs",
                    "final_options", "no_path_samples", "destination_ties", "stop_only_mistakes", "routing_ready"):
            if key in report:
                print(key, "=", report[key])
        for problem in report["problems"]:
            print(problem)
    return {"passed": 0, "blocked": 2}.get(report["status"], 1)


if __name__ == "__main__":
    raise SystemExit(main())
