"""Test the strict physical boarding boundary on six isolated fictional networks."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.dont_write_bytecode = True

import check_routing_runtime as runtime
import routing_boarding_boundary_fixture as fixture
import routing_diagnostic_runner as runner
import run_routing_interstop_chronology_test as prior


ROOT = Path(__file__).resolve().parents[1]
WORKER = ROOT / "scripts" / "_routing_boarding_boundary_worker.py"
WORKSPACE_PREFIX = "homereach-boarding-boundary-"
GRAPH_SOURCE = "scripts/routing_interstop_transfer_adapter.py"
CHRONOLOGY_SOURCE = prior.CORRECTION_SOURCE_PATH
# Sorted compact JSON of the 39 normalized source digests from the accepted run.
FROZEN_INVENTORY = "0845e825f040750ca82c46552eca85d3584d959edf9945ab9d162862e997622c"
SOURCE_PATHS = (*prior.SOURCE_PATHS,
    "scripts/routing_boarding_boundary_fixture.py",
    "scripts/routing_boarding_boundary_native.py",
    "scripts/routing_boarding_boundary_oracle.py",
    "scripts/_routing_boarding_boundary_worker.py",
    "scripts/run_routing_boarding_boundary_test.py",
)


def _source_hashes():
    sources = runner.execution_source_hashes(ROOT, SOURCE_PATHS)
    previous = {key: sources[key] for key in prior.SOURCE_PATHS}
    encoded = json.dumps(previous, sort_keys=True, separators=(",", ":")).encode("utf-8")
    if hashlib.sha256(encoded).hexdigest() != FROZEN_INVENTORY:
        raise OSError("Frozen four-stop source inventory changed.")
    return sources


def validate_result(report):
    from routing_boarding_boundary_oracle import validate_boarding_boundary

    return validate_boarding_boundary(report)


def run_worker(work):
    return runner.run_worker(work, worker_path=WORKER, timeout_seconds=480,
                             report_limit_bytes=16_000_000, validator=validate_result)


def _input_hashes(audits):
    if not isinstance(audits, dict) or set(audits) != {case["id"] for case in fixture.CASES}:
        raise ValueError("Expected six complete projection ledgers.")
    expected = {runner.smoke.ENGINE_NAME: runner.smoke.ENGINE_SHA256,
                "streets.osm.pbf": runner.smoke.STREET_SHA256,
                fixture.SIDECAR_NAME: hashlib.sha256(fixture.sidecar_bytes(audits)).hexdigest()}
    for item in fixture.SOURCE_FIXTURES:
        ledger = audits[item["key"]]
        if ledger["case_id"] != item["key"] or ledger["source_sha256"] != fixture.SOURCE_ZIP_SHA256[item["key"]]:
            raise ValueError("Source does not match its pinned boarding case.")
        expected[item["source_name"]] = ledger["source_sha256"]
        expected[item["projected_name"]] = ledger["projected_sha256"]
    return expected


def _check_parent_bindings(report):
    """Link the audit to original inputs, staged files and actual local source bytes."""
    problems = []
    report["projection_input_fingerprints_verified"] = False
    report["adapter_source_fingerprints_verified"] = False
    try:
        if report["fixture_sha256"] != _input_hashes(report["projections"]):
            raise ValueError("Staged files differ from the complete boarding inventory.")
        report["projection_input_fingerprints_verified"] = True
    except (KeyError, TypeError, ValueError) as error:
        problems.append("Boarding input binding: " + str(error))
    try:
        sources = _source_hashes()
        if report["execution_source_sha256"] != sources:
            raise ValueError("Execution source fingerprints changed.")
        queries = report["queries"]
        if not isinstance(queries, list) or len(queries) != len(fixture.CASES):
            raise ValueError("Missing or additional boarding observations.")
        for case, observed in zip(fixture.CASES, queries, strict=True):
            assessment = observed["boarding_assessment"]
            if (observed["id"] != case["id"] or assessment["case_id"] != case["id"]
                    or observed["walking_index"]["source_sha256"] != sources[GRAPH_SOURCE]
                    or assessment["chronology_source_sha256"] != sources[CHRONOLOGY_SOURCE]):
                raise ValueError("Graph or physical check differs from the parent-owned case or source.")
        report["adapter_source_fingerprints_verified"] = True
    except (KeyError, TypeError, ValueError, OSError) as error:
        problems.append("Boarding source binding: " + str(error))
    return problems


def inspect_boarding_boundary(jar, work_root):
    report = runner.inspect_diagnostic(jar, work_root, metadata={
        "stage": "synthetic_boarding_boundary", "production_correction": False,
        "date_service_projection_used": True, "fixed_fixture_walking_correction": True,
        "case_definitions": list(fixture.CASES),
    }, runtime_inventory=runtime.inspect_runtime, workspace_prefix=WORKSPACE_PREFIX,
        fixture_writer=fixture.write_fixtures, source_hashes=_source_hashes, execute_worker=run_worker)
    if "queries" in report or "projections" in report or report["status"] == "passed":
        problems = _check_parent_bindings(report)
        if problems:
            report["status"] = "failed"
            report["problems"].extend(problems)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jar", required=True, type=Path, help="Reviewed local R5 JAR.")
    parser.add_argument("--work-root", required=True, type=Path, help="Existing directory outside the checkout.")
    parser.add_argument("--json", action="store_true", help="Retain all paths, upstream options and physical decisions.")
    args = parser.parse_args(argv)
    report = inspect_boarding_boundary(args.jar, args.work_root)
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False))
    else:
        print("Synthetic boarding boundary:", report["status"])
        for case in report.get("case_diagnostics", []):
            print(case["id"], case["status"], "native paths:", case.get("native_path_count"),
                  "physical outcome:", case.get("outcome"), "accepted:", case.get("accepted_options"))
        for problem in report["problems"][:12]:
            print("Detail:", problem)
        print("Protected inputs unchanged:", report["protected_inputs_unchanged"])
        print("Temporary workspace removed:", report["temporary_workspace_removed"])
        print("Real Melbourne journeys computed: 0 | Routing ready: False")
    return {"passed": 0, "blocked": 2}.get(report["status"], 1)


if __name__ == "__main__":
    raise SystemExit(main())
