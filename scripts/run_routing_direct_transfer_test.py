"""Verify direct and one-transfer destination choices in one synthetic query."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.dont_write_bytecode = True

import run_routing_transfer_final_walk_test as frozen
import routing_direct_transfer_fixture as fixture


ROOT, runner, runtime = frozen.ROOT, frozen.runner, frozen.runtime
WORKSPACE_PREFIX = "homereach-direct-transfer-"
WORKER = ROOT / "scripts/_routing_direct_transfer_worker.py"
NEW_SOURCES = ("scripts/routing_direct_transfer_fixture.py", "scripts/routing_direct_transfer_adapter.py",
               "scripts/routing_direct_transfer_oracle.py", "scripts/_routing_direct_transfer_worker.py",
               "scripts/run_routing_direct_transfer_test.py")
SOURCE_PATHS = (*frozen.SOURCE_PATHS, *NEW_SOURCES)
FROZEN_INVENTORY = "4458dff1f470ba0b5583952c0079f1fa9245ddbbb18dabb10200e4bedb321880"
SELECTION_POLICY = ["destination_arrival", "ride_count", "boarding_times", "scoped_trip_ids"]


def _source_hashes():
    previous = frozen._source_hashes()
    canonical = json.dumps(previous, sort_keys=True, separators=(",", ":")).encode()
    if hashlib.sha256(canonical).hexdigest() != FROZEN_INVENTORY:
        raise OSError("Frozen final-walk execution sources changed.")
    return previous | runner.execution_source_hashes(ROOT, NEW_SOURCES)


def _input_hashes(projections):
    expected = {family: fixture.expected_ledger(family) for family in fixture.CASE_IDS}
    sidecar = fixture.sidecar_bytes(expected)
    if type(projections) is not dict or fixture.sidecar_bytes(projections) != sidecar:
        raise ValueError("Direct-transfer service-date ledgers differ from the reviewed feeds.")
    inputs = {runner.smoke.ENGINE_NAME: runner.smoke.ENGINE_SHA256,
              "streets.osm.pbf": runner.smoke.STREET_SHA256,
              fixture.SIDECAR_NAME: hashlib.sha256(sidecar).hexdigest()}
    for files in fixture.SOURCE_FIXTURES:
        ledger = expected[files["key"]]
        inputs[files["source_name"]] = ledger["source_sha256"]
        inputs[files["projected_name"]] = ledger["projected_sha256"]
    return inputs


def _check_parent_bindings(report):
    problems = []
    report["input_fingerprints_verified"] = report["source_fingerprints_verified"] = False
    try:
        if report["fixture_sha256"] != _input_hashes(report["projections"]):
            raise ValueError("The seven staged inputs differ from the direct-transfer fixture.")
        report["input_fingerprints_verified"] = True
    except (KeyError, TypeError, ValueError) as error:
        problems.append("Direct-transfer inputs: " + str(error))
    try:
        sources = _source_hashes()
        if report["execution_source_sha256"] != sources or report["selection_policy"] != SELECTION_POLICY:
            raise ValueError("Execution sources or the direct-versus-transfer ranking policy changed.")
        for case, query in zip(fixture.QUERY_CASES, report["queries"], strict=True):
            observed = (query["id"], query["projection_key"], query["destination_lon"],
                        query["walking_index"]["source_sha256"])
            expected = (case["id"], case["projection_key"], case["destination_lon"],
                        sources["scripts/routing_transfer_final_walk_scopes.py"])
            if observed != expected:
                raise ValueError("A query or its unchanged five-stop graph source is unbound.")
        report["source_fingerprints_verified"] = True
    except (KeyError, TypeError, ValueError, OSError) as error:
        problems.append("Direct-transfer sources: " + str(error))
    return problems


def validate_result(report):
    from routing_direct_transfer_oracle import validate_direct_transfer

    return validate_direct_transfer(report)


def run_worker(work):
    return runner.run_worker(work, worker_path=WORKER, timeout_seconds=480,
                             report_limit_bytes=12_000_000, validator=validate_result)


def inspect_direct_transfer(jar, work_root):
    report = runner.inspect_diagnostic(jar, work_root,
        metadata=dict(stage="synthetic_direct_transfer", production_correction=False,
                      date_service_projection_used=True, fixed_fixture_walking_correction=True),
        runtime_inventory=runtime.inspect_runtime, workspace_prefix=WORKSPACE_PREFIX,
        fixture_writer=fixture.write_fixtures, source_hashes=_source_hashes, execute_worker=run_worker)
    if report["status"] == "passed":
        report["problems"].extend(_check_parent_bindings(report))
        if report["problems"]:
            report["status"] = "failed"
    if report["status"] != "passed":
        report["direct_transfer_verified"] = False
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jar", type=Path, required=True)
    parser.add_argument("--work-root", type=Path, required=True)
    parser.add_argument("--json", action="store_true", help="Retain native paths and complete direct/transfer legs.")
    args = parser.parse_args(argv)
    report = inspect_direct_transfer(args.jar, args.work_root)
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False))
    else:
        print("Synthetic direct and transfer choices:", report["status"])
        for key in ("direct_transfer_verified", "cases_passed", "candidate_options", "candidate_legs",
                    "final_options", "no_path_samples", "routing_ready"):
            if key in report:
                print(key, "=", report[key])
        for problem in report["problems"]:
            print(problem)
    return {"passed": 0, "blocked": 2}.get(report["status"], 1)


if __name__ == "__main__":
    raise SystemExit(main())
