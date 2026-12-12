"""Test a bounded temporary service-instance projection with native R5 paths.

Twenty fictional cases cover the mixed-date transfer and the original twelve
service-day expectations. Source archives stay unchanged. This experiment does
not validate production data, physical walking or Python itinerary serialization.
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
import routing_service_day_fixture as service_day
import routing_service_day_projection as projection
import routing_service_day_projection_oracle as oracle
import routing_service_day_transfer as transfer
from routing_native_validation import validate_native_runtime
from run_routing_service_day_transfer_test import SOURCE_PATHS as BASELINE_SOURCE_PATHS


ROOT = Path(__file__).resolve().parents[1]
WORKER = ROOT / "scripts" / "_routing_service_day_projection_worker.py"
WORKSPACE_PREFIX = "homereach-service-day-projection-"
TIMEOUT_SECONDS = 480
REPORT_LIMIT_BYTES = 12_000_000
SOURCE_PATHS = (*BASELINE_SOURCE_PATHS,
                "scripts/run_routing_service_day_projection_test.py",
                "scripts/_routing_service_day_projection_worker.py",
                "scripts/routing_service_day_projection.py",
                "scripts/routing_service_day_projection_oracle.py")


def _source_hashes() -> dict:
    return runner.execution_source_hashes(ROOT, SOURCE_PATHS)


def validate_result(report: dict) -> list[str]:
    problems = validate_native_runtime(report, case_count=20)
    problems.extend(oracle.validate_cases(report))
    return sorted(set(problems))


def run_worker(work: Path) -> dict:
    return runner.run_worker(work, worker_path=WORKER, timeout_seconds=TIMEOUT_SECONDS,
                             report_limit_bytes=REPORT_LIMIT_BYTES, validator=validate_result)


def _write_fixtures(work: Path) -> tuple[str, ...]:
    """Stage immutable source copies, distinct derived ZIPs and their audit map."""
    audits, names = {}, []
    transfer_cases = {case["id"]: case for case in transfer.CASES}
    for item in projection.SOURCE_FIXTURES:
        source, derived = work / item["source_name"], work / item["projected_name"]
        if item["fixture_kind"] == "service_day":
            service_day.write_gtfs(source)
        else:
            transfer.write_gtfs(source, transfer_cases[item["case_id"]])
        audits[item["key"]] = projection.project_fixture(
            source, derived, fixture_kind=item["fixture_kind"], case_id=item["case_id"])
        names.extend((source.name, derived.name))
    with (work / "projections.json").open("x", encoding="utf-8", newline="\n") as handle:
        json.dump(audits, handle, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False)
        handle.write("\n")
    return (*names, "projections.json")


def _check_staged_projection_evidence(report: dict) -> list[str]:
    """Bind the returned scientific mapping to parent-owned immutable bytes."""
    audits, staged = report.get("projections"), report.get("fixture_sha256")
    if not isinstance(audits, dict) or not isinstance(staged, dict):
        return ["Projection audits or parent-owned staged fingerprints are missing."]
    problems = []
    for item in projection.SOURCE_FIXTURES:
        audit = audits.get(item["key"])
        if not isinstance(audit, dict):
            problems.append(item["key"] + ": Missing source/projection fingerprint binding.")
            continue
        for digest_key, file_key in (("source_sha256", "source_name"),
                                     ("projected_sha256", "projected_name")):
            if (not isinstance(audit.get(digest_key), str)
                    or audit[digest_key] != staged.get(item[file_key])):
                problems.append(item["key"] + ": Projection evidence differs from parent-owned staged bytes.")
    return sorted(set(problems))


def inspect_service_day_projection(jar: Path, work_root: Path) -> dict:
    metadata = {
        "stage": "synthetic_service_instance_projection",
        "native_state_diagnostic_only": True, "production_correction": False,
        "date_service_projection_used": True,
        "fixed_fixture_walking_correction": False,
        "transit_only_model": "Artificial 12-second access/egress; no interstop walking",
        "case_definitions": projection.case_definitions(),
    }
    report = runner.inspect_diagnostic(
        jar, work_root, metadata=metadata, runtime_inventory=runtime.inspect_runtime,
        workspace_prefix=WORKSPACE_PREFIX, fixture_writer=_write_fixtures,
        source_hashes=_source_hashes, execute_worker=run_worker,
    )
    if report.get("status") == "passed" or "projections" in report:
        binding_problems = _check_staged_projection_evidence(report)
        report["projection_input_fingerprints_verified"] = not binding_problems
        if binding_problems:
            report["status"] = "failed"
            report["problems"].extend(binding_problems)
    return report


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jar", required=True, type=Path, help="Existing reviewed local R5 JAR.")
    parser.add_argument("--work-root", required=True, type=Path, help="Existing temporary directory outside checkout.")
    parser.add_argument("--json", action="store_true", help="Print the complete projection audit and native observations.")
    args = parser.parse_args(argv)
    report = inspect_service_day_projection(args.jar, args.work_root)
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False))
    else:
        print("SYNTHETIC SERVICE-INSTANCE PROJECTION:", report["status"].upper())
        print("Twenty fictional native cases | Temporary timetables with original-date mapping")
        print("Artificial endpoint costs | Physical walking and itinerary serialization untested")
        for case in report.get("case_diagnostics", []):
            print(f"{case['id']}: {case['status']} | native paths: {case['native_paths_checked']}")
        print("Cases passed:", report.get("cases_passed", 0))
        for problem in report["problems"][:12]:
            print("Detail:", problem)
        if len(report["problems"]) > 12:
            print("Additional problems:", len(report["problems"]) - 12, "| Use --json for the full report.")
        print("Projection/input fingerprints verified:", report.get("projection_input_fingerprints_verified", False))
        print("Protected inputs unchanged:", report["protected_inputs_unchanged"])
        print("Temporary workspace removed:", report["temporary_workspace_removed"])
        print("Real project datasets read: 0 | Melbourne journeys computed: 0 | Routing ready: False")
    return {"passed": 0, "blocked": 2}.get(report["status"], 1)


if __name__ == "__main__":
    raise SystemExit(main())
