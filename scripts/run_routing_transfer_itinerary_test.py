"""Check actual two-bus Python itineraries on eight fictional three-stop cases.

Real street searches supply bounded access and egress costs. The connection is
at the same physical stop B; this experiment does not certify a nonzero station
transfer, arbitrary timetables, DST handling or production Melbourne routing.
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
import routing_transfer_itinerary_fixture as fixture
import routing_transfer_itinerary_oracle as oracle
import run_routing_smoke_test as smoke
from run_routing_itinerary_projection_test import SOURCE_PATHS as BASELINE_SOURCE_PATHS


ROOT = Path(__file__).resolve().parents[1]
WORKER = ROOT / "scripts" / "_routing_transfer_itinerary_worker.py"
WORKSPACE_PREFIX = "homereach-transfer-itinerary-"
TIMEOUT_SECONDS = 480
REPORT_LIMIT_BYTES = 12_000_000
SIDECAR_NAME = fixture.SIDECAR_NAME
SOURCE_PATHS = (*BASELINE_SOURCE_PATHS,
    "tests/fixtures/routing_smoke/streets.osm",
    "scripts/routing_transfer_itinerary_fixture.py",
    "scripts/routing_transfer_itinerary_adapter.py",
    "scripts/routing_transfer_itinerary_oracle.py",
    "scripts/_routing_transfer_itinerary_worker.py",
    "scripts/run_routing_transfer_itinerary_test.py",
)


def _source_hashes() -> dict:
    return runner.execution_source_hashes(ROOT, SOURCE_PATHS)


def validate_result(report: dict) -> list[str]:
    return oracle.validate_transfer_itineraries(report)


def run_worker(work: Path) -> dict:
    return runner.run_worker(work, worker_path=WORKER, timeout_seconds=TIMEOUT_SECONDS,
                             report_limit_bytes=REPORT_LIMIT_BYTES, validator=validate_result)


def _write_fixtures(work: Path) -> tuple[str, ...]:
    return fixture.write_fixtures(work)


def _check_staged_projection_evidence(report: dict) -> list[str]:
    """Bind every returned ledger and its full sidecar to parent-owned bytes."""
    audits, staged = report.get("projections"), report.get("fixture_sha256")
    if not isinstance(audits, dict) or not isinstance(staged, dict):
        return ["Missing transfer projections or parent-owned staged fingerprints."]
    problems = []
    if set(audits) != {item["key"] for item in fixture.SOURCE_FIXTURES}:
        problems.append("Returned transfer projection inventory differs from the eight fixed cases.")
    for item in fixture.SOURCE_FIXTURES:
        audit = audits.get(item["key"])
        if not isinstance(audit, dict):
            problems.append(item["key"] + ": Missing source/projection fingerprint binding.")
            continue
        for digest_key, file_key in (("source_sha256", "source_name"),
                                     ("projected_sha256", "projected_name")):
            if (not isinstance(audit.get(digest_key), str)
                    or audit[digest_key] != staged.get(item[file_key])):
                problems.append(item["key"] + ": Projection differs from parent-owned staged bytes.")
    try:
        digest = hashlib.sha256(fixture.sidecar_bytes(audits)).hexdigest()
        if digest != staged.get(SIDECAR_NAME):
            problems.append("Returned transfer ledgers differ from the staged complete sidecar.")
    except (TypeError, ValueError):
        problems.append("Transfer projection ledgers cannot be encoded as finite JSON.")
    return sorted(set(problems))


def _check_adapter_source_evidence(report: dict) -> list[str]:
    """Bind scoped three-stop graph audits to the parent's source inventory."""
    sources, queries = report.get("execution_source_sha256"), report.get("queries")
    if not isinstance(sources, dict) or not isinstance(queries, list):
        return ["Missing parent source fingerprints or three-stop adapter observations."]
    expected = sources.get("scripts/routing_transfer_itinerary_adapter.py")
    if not isinstance(expected, str) or len(expected) != 64 or len(queries) != len(fixture.CASES):
        return ["Missing complete three-stop adapter source binding."]
    for query in queries:
        index = query.get("walking_index") if isinstance(query, dict) else None
        if not isinstance(index, dict) or index.get("source_sha256") != expected:
            return ["Three-stop index audit differs from the parent-owned execution source."]
    return []


def inspect_transfer_itineraries(jar: Path, work_root: Path) -> dict:
    metadata = {
        "stage": "synthetic_python_transfer_itinerary",
        "production_correction": False,
        "date_service_projection_used": True,
        "requested_itinerary_mode": "isolated_legs",
        "fixed_fixture_walking_correction": True,
        "case_definitions": list(fixture.CASES),
    }
    report = runner.inspect_diagnostic(
        jar, work_root, metadata=metadata, runtime_inventory=runtime.inspect_runtime,
        workspace_prefix=WORKSPACE_PREFIX, fixture_writer=_write_fixtures,
        source_hashes=_source_hashes, execute_worker=run_worker,
    )
    if report.get("status") == "passed" or "projections" in report:
        problems = _check_staged_projection_evidence(report)
        report["projection_input_fingerprints_verified"] = not problems
        source_problems = _check_adapter_source_evidence(report)
        report["adapter_source_fingerprints_verified"] = not source_problems
        problems.extend(source_problems)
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
    report = inspect_transfer_itineraries(args.jar, args.work_root)
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False))
    else:
        print("SYNTHETIC PYTHON TRANSFER ITINERARIES:", report["status"].upper())
        print("Eight fictional three-stop cases | Actual walking and two-bus Python serialization")
        print("Same-stop B connection | Five-minute physical access/egress search bounds")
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
