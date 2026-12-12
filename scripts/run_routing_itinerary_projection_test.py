"""Check actual Python itineraries on the bounded two-stop timetable projection.

This separate experiment retains the original twelve civil queries and the
existing walking acceptance. It does not replace either retained baseline or
establish production routing, three-stop walking, or general date/DST handling.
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
import routing_itinerary_projection_oracle as oracle
import routing_service_day_fixture as fixture
import routing_service_day_projection as projection
import run_routing_service_day_test as baseline
import run_routing_smoke_test as smoke


ROOT = Path(__file__).resolve().parents[1]
WORKER = ROOT / "scripts" / "_routing_itinerary_projection_worker.py"
WORKSPACE_PREFIX = "homereach-itinerary-projection-"
SOURCE_NAME = "source-service_day.gtfs.zip"
PROJECTED_NAME = "projected-service_day.gtfs.zip"
SIDECAR_NAME = "itinerary-projection.json"
TIMEOUT_SECONDS = 240
REPORT_LIMIT_BYTES = 4_000_000
SOURCE_PATHS = (*baseline.SOURCE_PATHS,
    "scripts/_routing_service_day_anchor_worker.py",
    "scripts/routing_service_day_anchor.py",
    "scripts/routing_native_transit_worker.py",
    "scripts/routing_service_day_transfer.py",
    "scripts/routing_service_day_projection.py",
    "scripts/routing_service_day_projection_oracle.py",
    "scripts/routing_itinerary_projection_adapter.py",
    "scripts/routing_itinerary_projection_oracle.py",
    "scripts/_routing_itinerary_projection_worker.py",
    "scripts/run_routing_itinerary_projection_test.py",
)


def _source_hashes() -> dict:
    return runner.execution_source_hashes(ROOT, SOURCE_PATHS)


def validate_result(report: dict) -> list[str]:
    """Apply unchanged walking/date guards, then the independent projection oracle."""
    problems = baseline.validate_result(report)
    problems.extend(oracle.validate_projection_itineraries(report))
    # A case is successful only if both its old walking/civil-clock contract and
    # its new projection/identity/clock-alignment contract pass.
    old = {item["id"]: item for item in report.get("case_diagnostics", [])}
    new = report.get("itinerary_projection_diagnostics", [])
    report["cases_passed"] = sum(
        item.get("status") == "passed" and old.get(item["id"], {}).get("status") == "passed"
        for item in new
    )
    return sorted(set(problems))


def run_worker(work: Path) -> dict:
    return runner.run_worker(work, worker_path=WORKER, timeout_seconds=TIMEOUT_SECONDS,
                             report_limit_bytes=REPORT_LIMIT_BYTES, validator=validate_result)


def _sidecar_bytes(audit: dict) -> bytes:
    return (json.dumps(audit, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False)
            + "\n").encode("utf-8")


def _write_fixtures(work: Path) -> tuple[str, ...]:
    fixture.write_gtfs(work / SOURCE_NAME)
    audit = projection.project_fixture(work / SOURCE_NAME, work / PROJECTED_NAME,
                                       fixture_kind="service_day")
    with (work / SIDECAR_NAME).open("xb") as handle:
        handle.write(_sidecar_bytes(audit))
    return SOURCE_NAME, PROJECTED_NAME, SIDECAR_NAME


def _check_staged_projection_evidence(report: dict) -> list[str]:
    """Bind the complete returned ledger to bytes hashed by the parent process."""
    audit, staged = report.get("projection"), report.get("fixture_sha256")
    if not isinstance(audit, dict) or not isinstance(staged, dict):
        return ["Missing projection ledger or parent-owned staged fingerprints."]
    problems = []
    for field, name in (("source_sha256", SOURCE_NAME), ("projected_sha256", PROJECTED_NAME)):
        if not isinstance(audit.get(field), str) or audit[field] != staged.get(name):
            problems.append("Projection evidence differs from parent-owned staged bytes: " + name)
    try:
        digest = hashlib.sha256(_sidecar_bytes(audit)).hexdigest()
        if digest != staged.get(SIDECAR_NAME):
            problems.append("Returned projection ledger differs from the staged sidecar.")
    except (TypeError, ValueError):
        problems.append("Projection ledger cannot be encoded as finite JSON.")
    return problems


def inspect_itinerary_projection(jar: Path, work_root: Path) -> dict:
    metadata = {
        "stage": "synthetic_python_itinerary_projection",
        "production_correction": False,
        "date_service_projection_used": True,
        "requested_itinerary_mode": "isolated_legs",
        "fixed_fixture_walking_correction": True,
        "cases": list(fixture.CASES),
    }
    report = runner.inspect_diagnostic(
        jar, work_root, metadata=metadata, runtime_inventory=runtime.inspect_runtime,
        workspace_prefix=WORKSPACE_PREFIX, fixture_writer=_write_fixtures,
        source_hashes=_source_hashes, execute_worker=run_worker,
    )
    if report.get("status") == "passed" or "projection" in report:
        problems = _check_staged_projection_evidence(report)
        report["projection_input_fingerprints_verified"] = not problems
        if problems:
            report["status"] = "failed"
            report["problems"].extend(problems)
    return report


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jar", required=True, type=Path, help="Existing reviewed local R5 JAR.")
    parser.add_argument("--work-root", required=True, type=Path,
                        help="Existing temporary directory outside the checkout.")
    parser.add_argument("--json", action="store_true", help="Print complete raw itineraries and audits.")
    args = parser.parse_args(argv)
    report = inspect_itinerary_projection(args.jar, args.work_root)
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False))
    else:
        print("SYNTHETIC PYTHON ITINERARY PROJECTION:", report["status"].upper())
        print("Twelve fictional two-stop cases | Actual pinned Python serializer and walking guards")
        print("Cases passed:", report.get("cases_passed", 0))
        for check in report.get("case_diagnostics", []):
            print(f"{check['id']}: {check['status']} | itineraries: {check['options_checked']}")
        for problem in report["problems"][:12]:
            print("Detail:", problem)
        print("Projection/input fingerprints verified:", report.get("projection_input_fingerprints_verified", False))
        print("Protected inputs unchanged:", report["protected_inputs_unchanged"])
        print("Temporary workspace removed:", report["temporary_workspace_removed"])
        print("Real project datasets read: 0 | Melbourne journeys computed: 0 | Routing ready: False")
    return {"passed": 0, "blocked": 2}.get(report["status"], 1)


if __name__ == "__main__":
    raise SystemExit(main())
