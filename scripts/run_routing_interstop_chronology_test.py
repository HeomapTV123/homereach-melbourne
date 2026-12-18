"""Validate a separate, bounded correction of four-stop transfer chronology.

The native search and frozen eight-case fixture remain unchanged. Complete
uncorrected and corrected Python observations are retained together, checked by
the existing itinerary oracle and an independent correction-audit validator.
This experiment does not enable production routing.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.dont_write_bytecode = True

import check_routing_runtime as runtime
import routing_diagnostic_runner as runner
import routing_interstop_transfer_fixture as fixture
import run_routing_interstop_transfer_test as baseline


ROOT = Path(__file__).resolve().parents[1]
WORKER = ROOT / "scripts" / "_routing_interstop_chronology_worker.py"
WORKSPACE_PREFIX = "homereach-interstop-chronology-"
TIMEOUT_SECONDS = 480
REPORT_LIMIT_BYTES = 16_000_000
CORRECTION_SOURCE_PATH = "scripts/routing_interstop_chronology_adapter.py"
SOURCE_PATHS = (*baseline.SOURCE_PATHS,
    CORRECTION_SOURCE_PATH,
    "scripts/routing_interstop_chronology_oracle.py",
    "scripts/_routing_interstop_chronology_worker.py",
    "scripts/run_routing_interstop_chronology_test.py",
)


def _source_hashes():
    return runner.execution_source_hashes(ROOT, SOURCE_PATHS)


def validate_result(report):
    from routing_interstop_chronology_oracle import validate_interstop_chronology

    return validate_interstop_chronology(report)


def run_worker(work):
    return runner.run_worker(
        work, worker_path=WORKER, timeout_seconds=TIMEOUT_SECONDS,
        report_limit_bytes=REPORT_LIMIT_BYTES, validator=validate_result,
    )


def _check_parent_bindings(report):
    """Retain frozen input/graph checks and bind the new adapter independently."""
    problems = baseline._check_parent_bindings(report)
    correction_problems = []
    try:
        digest = report["execution_source_sha256"][CORRECTION_SOURCE_PATH]
        queries = report["queries"]
        if (not isinstance(digest, str) or len(digest) != 64
                or any(character not in "0123456789abcdef" for character in digest)
                or not isinstance(queries, list) or len(queries) != len(fixture.CASES)):
            raise ValueError("Incomplete chronology adapter source evidence.")
        for query, case in zip(queries, fixture.CASES):
            if (query["id"] != case["id"]
                    or query["chronology_correction"]["adapter_source_sha256"] != digest):
                raise ValueError("Chronology audit differs from its parent-owned case or adapter source.")
    except (KeyError, TypeError, ValueError) as error:
        correction_problems.append("Chronology adapter binding: " + str(error))
    report["chronology_source_fingerprints_verified"] = not correction_problems
    return problems + correction_problems


def inspect_interstop_chronology(jar, work_root):
    metadata = {
        "stage": "synthetic_python_interstop_chronology",
        "production_correction": False, "date_service_projection_used": True,
        "requested_itinerary_mode": "isolated_legs",
        "fixed_fixture_walking_correction": True,
        "requested_chronology_correction": True,
        "case_definitions": list(fixture.CASES),
    }
    report = runner.inspect_diagnostic(
        jar, work_root, metadata=metadata, runtime_inventory=runtime.inspect_runtime,
        workspace_prefix=WORKSPACE_PREFIX, fixture_writer=fixture.write_fixtures,
        source_hashes=_source_hashes, execute_worker=run_worker,
    )
    if "projections" in report or "queries" in report or report.get("status") == "passed":
        binding_problems = _check_parent_bindings(report)
        if binding_problems:
            report["status"] = "failed"
            report["problems"].extend(binding_problems)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jar", required=True, type=Path, help="Existing reviewed local R5 JAR.")
    parser.add_argument("--work-root", required=True, type=Path,
                        help="Existing temporary directory outside the checkout.")
    parser.add_argument("--json", action="store_true", help="Print complete before/after observations and audits.")
    args = parser.parse_args(argv)
    report = inspect_interstop_chronology(args.jar, args.work_root)
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False))
    else:
        print("SYNTHETIC INTERSTOP CHRONOLOGY EXPERIMENT:", report["status"].upper())
        print("Four fictional stops | Native transfers retained | Separate Python chronology adapter")
        print("Native cases passed:", report.get("native_cases_passed", 0))
        print("Corrected Python cases passed:", report.get("python_cases_passed", 0))
        print("Original Python cases passed:", report.get("original_python_cases_passed", 0))
        for case in report.get("case_diagnostics", []):
            print(case["id"], "native:", case.get("native_status"), "Python:", case.get("python_status"))
        for problem in report["problems"][:12]:
            print("Detail:", problem)
        print("Projection fingerprints:", report.get("projection_input_fingerprints_verified", False))
        print("Chronology fingerprints:", report.get("chronology_source_fingerprints_verified", False))
        print("Protected inputs unchanged:", report["protected_inputs_unchanged"])
        print("Temporary workspace removed:", report["temporary_workspace_removed"])
        print("Real project datasets read: 0 | Melbourne journeys computed: 0 | Routing ready: False")
    return {"passed": 0, "blocked": 2}.get(report["status"], 1)


if __name__ == "__main__":
    raise SystemExit(main())
