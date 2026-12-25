"""Verify all feasible two-bus choices from eight synthetic schedules and walks."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.dont_write_bytecode = True

import run_routing_all_paths_test as frozen
import run_routing_valid_alternatives_test as transfers
from routing_transfer_candidates_oracle import validate_transfer_candidates as validate_result


ROOT, runner, fixture, runtime = transfers.ROOT, transfers.runner, transfers.fixture, transfers.runtime
WORKSPACE_PREFIX = "homereach-transfer-candidates-"
WORKER = ROOT / "scripts" / "_routing_transfer_candidates_worker.py"
NEW_SOURCES = ("scripts/routing_transfer_candidates_adapter.py", "scripts/routing_transfer_candidates_oracle.py",
               "scripts/_routing_transfer_candidates_worker.py", "scripts/run_routing_transfer_candidates_test.py")
SOURCE_PATHS = (*frozen.SOURCE_PATHS, *NEW_SOURCES)
FROZEN_INVENTORY = "acf432cf4fccd1fc2ba0db6522295466102640c9dd2efaa03f60de344ad33a8d"


def _source_hashes():
    previous = frozen._source_hashes()
    encoded = json.dumps(previous, sort_keys=True, separators=(",", ":")).encode()
    if hashlib.sha256(encoded).hexdigest() != FROZEN_INVENTORY:
        raise OSError("Frozen single-ride sources changed.")
    return previous | runner.execution_source_hashes(ROOT, NEW_SOURCES)


def _check_parent_bindings(report):
    """Bind every projected calendar and physical walking graph to this run."""
    problems = []
    report["input_fingerprints_verified"] = report["source_fingerprints_verified"] = False
    try:
        if report["fixture_sha256"] != transfers._input_hashes(report["projections"]):
            raise ValueError("Staged inputs differ from the eight reviewed timetables.")
        report["input_fingerprints_verified"] = True
    except (KeyError, ValueError, TypeError) as error:
        problems.append(f"Transfer candidate inputs failed verification. {error}")
    try:
        sources = _source_hashes()
        if report["execution_source_sha256"] != sources:
            raise ValueError("Execution source fingerprints changed.")
        for name, query in zip(transfers.CASE_IDS, report["queries"], strict=True):
            if query["id"] != name:
                raise ValueError("Missing or misplaced transfer query.")
            transfers.isolation._check_walk(query, sources)
        report["source_fingerprints_verified"] = True
    except (KeyError, ValueError, TypeError, OSError) as error:
        problems.append(f"Transfer candidate sources failed verification. {error}")
    return problems


def run_worker(work):
    return runner.run_worker(work, worker_path=WORKER, timeout_seconds=480,
                             report_limit_bytes=12_000_000, validator=validate_result)


def inspect_transfer_candidates(jar, work_root):
    scope = dict(stage="synthetic_transfer_candidates", production_correction=False,
                 date_service_projection_used=True, fixed_fixture_walking_correction=True,
                 input_fingerprints_verified=False, source_fingerprints_verified=False)
    report = runner.inspect_diagnostic(
        jar, work_root, metadata=scope, runtime_inventory=runtime.inspect_runtime,
        workspace_prefix=WORKSPACE_PREFIX, fixture_writer=fixture.write_fixtures,
        source_hashes=_source_hashes, execute_worker=run_worker)
    if report["status"] == "passed":
        report["problems"].extend(_check_parent_bindings(report))
        if report["problems"]:
            report["status"] = "failed"
    if report["status"] != "passed":
        report["transfer_candidates_verified"] = False
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("--jar", "--work-root"):
        parser.add_argument(name, type=Path, required=True)
    parser.add_argument("--json", action="store_true", help="Retain all native observations and candidate legs.")
    args = parser.parse_args(argv)
    report = inspect_transfer_candidates(args.jar, args.work_root)
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False))
    else:
        print("Synthetic transfer candidates", report["status"])
        for name in ("transfer_candidates_verified", "cases_passed", "candidate_options",
                     "added_options", "improved_options", "no_path_samples", "final_options", "routing_ready"):
            if name in report:
                print(name, "=", report[name])
        for problem in report["problems"]:
            print(problem)
    return {"passed": 0, "blocked": 2}.get(report["status"], 1)


if __name__ == "__main__":
    raise SystemExit(main())
