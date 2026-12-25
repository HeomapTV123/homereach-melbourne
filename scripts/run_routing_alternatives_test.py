"""Check same-route alternatives and one bounded physical-transfer retry."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.dont_write_bytecode = True

import check_routing_runtime as runtime
import routing_alternatives_fixture as fixture
import routing_diagnostic_runner as runner
import run_routing_boarding_boundary_test as prior


ROOT = Path(__file__).resolve().parents[1]
WORKER = ROOT / "scripts" / "_routing_alternatives_worker.py"
WORKSPACE_PREFIX = "homereach-alternatives-"
GRAPH_SOURCE = "scripts/routing_interstop_transfer_adapter.py"
CHRONOLOGY_SOURCE = prior.CHRONOLOGY_SOURCE
# Sorted compact JSON of the 44 normalized source digests from the accepted run.
FROZEN_INVENTORY = "eb654d37dedd4676e7d6b1a52651e06b1e464a62cf2637e7d271acd7b1855d30"
SOURCE_PATHS = (*prior.SOURCE_PATHS,
    "scripts/routing_alternatives_fixture.py",
    "scripts/routing_alternatives_native.py",
    "scripts/routing_alternatives_oracle.py",
    "scripts/_routing_alternatives_worker.py",
    "scripts/run_routing_alternatives_test.py",
)


def _source_hashes():
    sources = runner.execution_source_hashes(ROOT, SOURCE_PATHS)
    previous = {key: sources[key] for key in prior.SOURCE_PATHS}
    encoded = json.dumps(previous, sort_keys=True, separators=(",", ":")).encode("utf-8")
    if hashlib.sha256(encoded).hexdigest() != FROZEN_INVENTORY:
        raise OSError("Frozen four-stop source inventory changed.")
    return sources


def validate_result(report):
    from routing_alternatives_oracle import validate_alternatives

    return validate_alternatives(report)


def run_worker(work):
    return runner.run_worker(work, worker_path=WORKER, timeout_seconds=480,
                             report_limit_bytes=16_000_000, validator=validate_result)


def _input_hashes(audits):
    if not isinstance(audits, dict) or set(audits) != {case["id"] for case in fixture.CASES}:
        raise ValueError("Expected twelve complete projection ledgers.")
    expected = {runner.smoke.ENGINE_NAME: runner.smoke.ENGINE_SHA256,
                "streets.osm.pbf": runner.smoke.STREET_SHA256,
                fixture.SIDECAR_NAME: hashlib.sha256(fixture.sidecar_bytes(audits)).hexdigest()}
    for item in fixture.SOURCE_FIXTURES:
        ledger = audits[item["key"]]
        if ledger["case_id"] != item["key"] or ledger["source_sha256"] != fixture.SOURCE_ZIP_SHA256[item["key"]]:
            raise ValueError("Source does not match its pinned alternatives case.")
        expected[item["source_name"]] = ledger["source_sha256"]
        expected[item["projected_name"]] = ledger["projected_sha256"]
    return expected


def _check_parent_bindings(report):
    """Link the audit to original inputs, staged files and actual local source bytes."""
    problems = []
    report["projection_input_fingerprints_verified"] = False
    report["adapter_source_fingerprints_verified"] = False
    try:
        expected = {case["id"]: fixture.expected_ledger(case["id"]) for case in fixture.CASES}
        if (fixture.sidecar_bytes(report["projections"]) != fixture.sidecar_bytes(expected)
                or report["fixture_sha256"] != _input_hashes(expected)):
            raise ValueError("Staged files differ from the complete alternatives inventory.")
        report["projection_input_fingerprints_verified"] = True
    except (KeyError, TypeError, ValueError) as error:
        problems.append("Alternatives input binding: " + str(error))
    try:
        sources = _source_hashes()
        if report["execution_source_sha256"] != sources:
            raise ValueError("Execution source fingerprints changed.")
        queries = report["queries"]
        if not isinstance(queries, list) or len(queries) != len(fixture.CASES):
            raise ValueError("Missing or additional alternatives observations.")
        for case, observed in zip(fixture.CASES, queries, strict=True):
            assessment = observed["boarding_assessment"]
            if (observed["id"] != case["id"] or assessment["case_id"] != case["id"]
                    or observed["walking_index"]["source_sha256"] != sources[GRAPH_SOURCE]
                    or assessment["chronology_source_sha256"] != sources[CHRONOLOGY_SOURCE]):
                raise ValueError("Graph or physical check differs from the parent-owned case or source.")
        report["adapter_source_fingerprints_verified"] = True
    except (KeyError, TypeError, ValueError, OSError) as error:
        problems.append("Alternatives source binding: " + str(error))
    return problems


def inspect_alternatives(jar, work_root):
    report = runner.inspect_diagnostic(jar, work_root, metadata={
        "stage": "synthetic_alternatives", "production_correction": False,
        "date_service_projection_used": True, "fixed_fixture_walking_correction": True,
        "case_definitions": list(fixture.CASES),
    }, runtime_inventory=runtime.inspect_runtime, workspace_prefix=WORKSPACE_PREFIX,
        fixture_writer=fixture.write_fixtures, source_hashes=_source_hashes, execute_worker=run_worker)
    if "queries" in report or "projections" in report or report["status"] == "passed":
        problems = _check_parent_bindings(report)
        if problems:
            report["status"] = "failed"
            report["problems"].extend(problems)
    if report["status"] == "failed":
        report["alternatives_verified"] = False
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jar", required=True, type=Path, help="Reviewed local R5 JAR.")
    parser.add_argument("--work-root", required=True, type=Path, help="Existing directory outside the checkout.")
    parser.add_argument("--json", action="store_true", help="Retain native paths, physical decisions and paired retries.")
    args = parser.parse_args(argv)
    report = inspect_alternatives(args.jar, args.work_root)
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False))
    else:
        print("Synthetic alternative connections:", report["status"])
        for case in report.get("case_diagnostics", []):
            print(case["id"], case["status"], "native paths:", case.get("native_path_count"),
                  "physical outcome:", case.get("outcome"), "accepted:", case.get("accepted_options"))
        for choice in report.get("decisions", []):
            print(choice["id"], choice["outcome"], choice["selected_trip_id"], choice["options"])
        for problem in report["problems"][:12]:
            print("Detail:", problem)
        print("Protected inputs unchanged:", report["protected_inputs_unchanged"])
        print("Temporary workspace removed:", report["temporary_workspace_removed"])
        print("Real Melbourne journeys computed: 0 | Routing ready: False")
    return {"passed": 0, "blocked": 2}.get(report["status"], 1)


if __name__ == "__main__":
    raise SystemExit(main())
