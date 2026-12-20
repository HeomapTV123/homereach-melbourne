"""Verify used-stop pickup/drop-off eligibility on bounded physical transfers."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.dont_write_bytecode = True

import run_routing_transfer_positions_test as frozen
import routing_stop_permissions_fixture as fixture


ROOT, runner, runtime = frozen.ROOT, frozen.runner, frozen.runtime
WORKSPACE_PREFIX = "homereach-stop-permissions-"
WORKER = ROOT / "scripts/_routing_stop_permissions_worker.py"
NEW_SOURCES = ("scripts/routing_stop_permissions_fixture.py", "scripts/routing_stop_permissions_adapter.py",
               "scripts/routing_stop_permissions_oracle.py", "scripts/_routing_stop_permissions_worker.py",
               "scripts/run_routing_stop_permissions_test.py")
SOURCE_PATHS = (*frozen.SOURCE_PATHS, *NEW_SOURCES)
FROZEN_INVENTORY = "9a4f24f45e80f6de1f35c393ac4f4d6c0f7e08a8e27b111f795a213e9bad23a7"
SELECTION_POLICY = list(frozen.SELECTION_POLICY)


def _source_hashes():
    previous = frozen._source_hashes()
    fingerprint = hashlib.sha256(json.dumps(previous, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    if fingerprint != FROZEN_INVENTORY:
        raise OSError("Frozen transfer-position execution sources changed.")
    return previous | runner.execution_source_hashes(ROOT, NEW_SOURCES)


def _input_hashes(projections):
    expected = {case: fixture.expected_ledger(case) for case in fixture.CASE_IDS}
    sidecar = fixture.sidecar_bytes(expected)
    if type(projections) is not dict or fixture.sidecar_bytes(projections) != sidecar:
        raise ValueError("Permission source/projection ledgers differ from the reviewed inputs.")
    result = {runner.smoke.ENGINE_NAME: runner.smoke.ENGINE_SHA256,
              "streets.osm.pbf": runner.smoke.STREET_SHA256,
              fixture.SIDECAR_NAME: hashlib.sha256(sidecar).hexdigest()}
    for files in fixture.SOURCE_FIXTURES:
        for role in ("source", "projected"):
            result[files[role + "_name"]] = expected[files["key"]][role + "_sha256"]
    return result


def _check_parent_bindings(report):
    problems = []
    for field in ("input_fingerprints_verified", "source_fingerprints_verified"):
        report[field] = False
    try:
        if report["fixture_sha256"] != _input_hashes(report["projections"]):
            raise ValueError("The 35 staged input fingerprints differ from the permission fixture.")
        report["input_fingerprints_verified"] = True
    except (KeyError, TypeError, ValueError) as error:
        problems.append("Stop-permission inputs: " + str(error))
    try:
        sources = _source_hashes()
        if report["execution_source_sha256"] != sources or report["selection_policy"] != SELECTION_POLICY:
            raise ValueError("Execution-source fingerprints or selection policy changed.")
        for case, query in zip(fixture.QUERY_CASES, report["queries"], strict=True):
            fields = ("id", "projection_key", "family", "permission_variant", "destination_lon")
            if any(query[key] != case[key] for key in fields):
                raise ValueError("A query differs from its declared permission variant.")
            request = query["native_control"]["request"]
            binding = (query["origin_lon"], request["from_lon"], request["from_lat"],
                       query["walking_index"]["source_sha256"])
            if binding != (fixture.ORIGIN[0], *fixture.ORIGIN,
                           sources["scripts/routing_transfer_final_walk_scopes.py"]):
                raise ValueError("A query origin or frozen walking graph is unbound.")
        report["source_fingerprints_verified"] = True
    except (KeyError, TypeError, ValueError, OSError) as error:
        problems.append("Stop-permission sources: " + str(error))
    return problems


def validate_result(report):
    from routing_stop_permissions_oracle import validate_stop_permissions

    return validate_stop_permissions(report)


def run_worker(work):
    return runner.run_worker(work, worker_path=WORKER, timeout_seconds=480,
                             report_limit_bytes=12_000_000, validator=validate_result)


def inspect_stop_permissions(jar, work_root):
    report = runner.inspect_diagnostic(jar, work_root,
        metadata=dict(stage="synthetic_stop_permissions", production_correction=False,
                      date_service_projection_used=True, fixed_fixture_walking_correction=True),
        runtime_inventory=runtime.inspect_runtime, workspace_prefix=WORKSPACE_PREFIX,
        fixture_writer=fixture.write_fixtures, source_hashes=_source_hashes, execute_worker=run_worker)
    if report["status"] == "passed":
        report["problems"].extend(_check_parent_bindings(report))
        if report["problems"]:
            report["status"] = "failed"
    if report["status"] != "passed":
        report["stop_permissions_verified"] = False
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jar", type=Path, required=True)
    parser.add_argument("--work-root", type=Path, required=True)
    parser.add_argument("--json", action="store_true", help="Retain permission inventories, native paths and guarded journeys.")
    options = parser.parse_args(argv)
    report = inspect_stop_permissions(options.jar, options.work_root)
    if options.json:
        print(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False))
    else:
        print("Synthetic stop-permission eligibility:", report["status"])
        for key in ("stop_permissions_verified", "native_stop_permissions_respected", "cases_passed",
                    "native_forbidden_options", "excluded_options", "candidate_options", "final_options", "routing_ready"):
            if key in report:
                print(key, "=", report[key])
        for problem in report["problems"]:
            print(problem)
    return {"passed": 0, "blocked": 2}.get(report["status"], 1)


if __name__ == "__main__":
    raise SystemExit(main())
