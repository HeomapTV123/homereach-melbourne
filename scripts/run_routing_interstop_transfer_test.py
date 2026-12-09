"""Capture the four-stop walking-transfer compatibility baseline.

Eight fictional cases distinguish native feasibility from unchanged Python
serialization. A timing defect remains a failed result, with the raw native
states and Python rows retained for diagnosis. No production routing is enabled.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.dont_write_bytecode = True

import check_routing_runtime as runtime
import routing_diagnostic_runner as runner
import routing_interstop_transfer_fixture as fixture
from run_routing_transfer_itinerary_test import SOURCE_PATHS as PREVIOUS_SOURCE_PATHS


ROOT = Path(__file__).resolve().parents[1]
WORKER = ROOT / "scripts" / "_routing_interstop_transfer_worker.py"
WORKSPACE_PREFIX = "homereach-interstop-transfer-"
TIMEOUT_SECONDS = 480
REPORT_LIMIT_BYTES = 16_000_000
SOURCE_PATHS = (*PREVIOUS_SOURCE_PATHS,
    "scripts/routing_interstop_transfer_fixture.py",
    "scripts/routing_interstop_transfer_adapter.py",
    "scripts/routing_interstop_transfer_oracle.py",
    "scripts/_routing_interstop_transfer_worker.py",
    "scripts/run_routing_interstop_transfer_test.py",
)


def _source_hashes():
    return runner.execution_source_hashes(ROOT, SOURCE_PATHS)


def validate_result(report):
    from routing_interstop_transfer_oracle import validate_interstop_transfer

    return validate_interstop_transfer(report)


def run_worker(work):
    return runner.run_worker(work, worker_path=WORKER, timeout_seconds=TIMEOUT_SECONDS,
                             report_limit_bytes=REPORT_LIMIT_BYTES, validator=validate_result)


def _check_parent_bindings(report):
    """Bind the complete returned ledgers and graph audit to parent-owned bytes."""
    staged, sources = report.get("fixture_sha256"), report.get("execution_source_sha256")
    audits, queries = report.get("projections"), report.get("queries")
    projection_problems, adapter_problems = [], []
    try:
        if not isinstance(audits, dict) or set(audits) != {item["key"] for item in fixture.SOURCE_FIXTURES}:
            raise ValueError("Four-stop projection inventory differs from the eight fixed cases.")
        for item in fixture.SOURCE_FIXTURES:
            audit = audits[item["key"]]
            for field, filename in (("source_sha256", item["source_name"]), ("projected_sha256", item["projected_name"])):
                value = audit[field]
                if not isinstance(value, str) or len(value) != 64 or value != staged[filename]:
                    raise ValueError("Four-stop projection fingerprint differs from parent-owned staged bytes.")
        if hashlib.sha256(fixture.sidecar_bytes(audits)).hexdigest() != staged[fixture.SIDECAR_NAME]:
            raise ValueError("Four-stop complete ledgers differ from the staged sidecar.")
    except (KeyError, TypeError, ValueError) as error:
        projection_problems.append("Four-stop projection binding: " + str(error))
    try:
        expected = sources["scripts/routing_interstop_transfer_adapter.py"]
        if (not isinstance(expected, str) or len(expected) != 64 or not isinstance(queries, list)
                or len(queries) != len(fixture.CASES)):
            raise ValueError("Incomplete four-stop adapter source evidence.")
        if any(query["walking_index"]["source_sha256"] != expected for query in queries):
            raise ValueError("Four-stop graph audit differs from the parent-owned adapter source.")
    except (KeyError, TypeError, ValueError) as error:
        adapter_problems.append("Four-stop adapter binding: " + str(error))
    report["projection_input_fingerprints_verified"] = not projection_problems
    report["adapter_source_fingerprints_verified"] = not adapter_problems
    return projection_problems + adapter_problems


def inspect_interstop_transfer(jar, work_root):
    metadata = {"stage": "synthetic_python_interstop_transfer", "production_correction": False,
                "date_service_projection_used": True, "requested_itinerary_mode": "isolated_legs",
                "fixed_fixture_walking_correction": True, "case_definitions": list(fixture.CASES)}
    report = runner.inspect_diagnostic(
        jar, work_root, metadata=metadata, runtime_inventory=runtime.inspect_runtime,
        workspace_prefix=WORKSPACE_PREFIX, fixture_writer=fixture.write_fixtures,
        source_hashes=_source_hashes, execute_worker=run_worker)
    if "projections" in report or report.get("status") == "passed":
        problems = _check_parent_bindings(report)
        if problems:
            report["status"] = "failed"
            report["problems"].extend(problems)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jar", required=True, type=Path, help="Existing reviewed local R5 JAR.")
    parser.add_argument("--work-root", required=True, type=Path, help="Existing temporary directory outside the checkout.")
    parser.add_argument("--json", action="store_true", help="Print complete raw observations, audits and failures.")
    args = parser.parse_args(argv)
    report = inspect_interstop_transfer(args.jar, args.work_root)
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False))
    else:
        print("SYNTHETIC INTERSTOP TRANSFER BASELINE:", report["status"].upper())
        print("Four fictional stops | Native generated walking transfers | Unchanged Python serialization")
        print("Native cases passed:", report.get("native_cases_passed", 0))
        print("Python cases passed:", report.get("python_cases_passed", 0))
        for case in report.get("case_diagnostics", []):
            print(case["id"], "native:", case.get("native_status"), "Python:", case.get("python_status"))
        for problem in report["problems"][:12]:
            print("Detail:", problem)
        print("Projection fingerprints:", report.get("projection_input_fingerprints_verified", False))
        print("Protected inputs unchanged:", report["protected_inputs_unchanged"])
        print("Temporary workspace removed:", report["temporary_workspace_removed"])
        print("Real project datasets read: 0 | Melbourne journeys computed: 0 | Routing ready: False")
    return {"passed": 0, "blocked": 2}.get(report["status"], 1)


if __name__ == "__main__":
    raise SystemExit(main())
