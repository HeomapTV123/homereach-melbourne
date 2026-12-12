"""Test retaining valid transfers and recovering missed connections in one search."""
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
import routing_mixed_feasibility_fixture as fixture
import run_routing_query_isolation_test as prior


ROOT = Path(__file__).resolve().parents[1]
WORKER = ROOT / "scripts" / "_routing_mixed_feasibility_worker.py"
WORKSPACE_PREFIX = "homereach-mixed-feasibility-"
# SHA-256 of the sorted compact JSON of all 52 normalized query isolation source hashes.
FROZEN_INVENTORY = "7300c18bbb510a6a147a2001d10749760f904b2ca020c6d7e4d3c00636ec397c"
SOURCE_PATHS = (*prior.SOURCE_PATHS,
    "scripts/routing_mixed_feasibility_fixture.py",
    "scripts/routing_mixed_feasibility_selection.py",
    "scripts/routing_mixed_feasibility_oracle.py",
    "scripts/_routing_mixed_feasibility_worker.py",
    "scripts/run_routing_mixed_feasibility_test.py",
)
CASE_IDS = tuple(case["id"] for case in fixture.CASES)
RETRY_IDS = tuple(key for key in CASE_IDS if key.endswith(("_recover", "_exhausted")))


def _source_hashes():
    sources = runner.execution_source_hashes(ROOT, SOURCE_PATHS)
    previous = {key: sources[key] for key in prior.SOURCE_PATHS}
    encoded = json.dumps(previous, sort_keys=True, separators=(",", ":")).encode("utf-8")
    if hashlib.sha256(encoded).hexdigest() != FROZEN_INVENTORY:
        raise OSError("Frozen query isolation source inventory changed.")
    return sources


def validate_result(report):
    from routing_mixed_feasibility_oracle import validate_mixed_feasibility

    return validate_mixed_feasibility(report)


def run_worker(work):
    return runner.run_worker(work, worker_path=WORKER, timeout_seconds=480,
                             report_limit_bytes=16_000_000, validator=validate_result)


def _input_hashes(audits):
    """Rebuild the six original timetables, including every unselected departure."""
    ledgers = {key: fixture.expected_ledger(key) for key in CASE_IDS}
    raw = fixture.sidecar_bytes(ledgers)
    if not isinstance(audits, dict) or fixture.sidecar_bytes(audits) != raw:
        raise ValueError("Expected the complete mixed feasibility projections.")
    expected = {runner.smoke.ENGINE_NAME: runner.smoke.ENGINE_SHA256,
                "streets.osm.pbf": runner.smoke.STREET_SHA256,
                fixture.SIDECAR_NAME: hashlib.sha256(raw).hexdigest()}
    for key, item in zip(CASE_IDS, fixture.SOURCE_FIXTURES, strict=True):
        ledger = ledgers[key]
        if (item["key"] != key or ledger["case_id"] != key
                or ledger["source_sha256"] != fixture.SOURCE_ZIP_SHA256[key]):
            raise ValueError("Source does not match its pinned mixed feasibility case.")
        expected[item["source_name"]] = ledger["source_sha256"]
        expected[item["projected_name"]] = ledger["projected_sha256"]
    return expected


def _check_parent_bindings(report):
    """Tie each original search and private retry to its own case and local adapters."""
    problems = []
    report["projection_input_fingerprints_verified"] = False
    report["adapter_source_fingerprints_verified"] = False
    try:
        if report["fixture_sha256"] != _input_hashes(report["projections"]):
            raise ValueError("Staged files differ from the mixed feasibility inventory.")
        report["projection_input_fingerprints_verified"] = True
    except (KeyError, TypeError, ValueError) as error:
        problems.append("Mixed feasibility input binding: " + str(error))
    try:
        sources = _source_hashes()
        if report["execution_source_sha256"] != sources:
            raise ValueError("Execution source fingerprints changed.")
        queries, retries = report["queries"], report["retries"]
        if not isinstance(queries, list) or not isinstance(retries, list):
            raise ValueError("Expected ordered query and retry observations.")
        for key, query in zip(CASE_IDS, queries, strict=True):
            prior._check_query(key, query, sources)
        for key, retry in zip(RETRY_IDS, retries, strict=True):
            if retry["id"] != key:
                raise ValueError("Missing or misplaced mixed feasibility retry.")
            prior._check_query(key, retry["query"], sources)
        report["adapter_source_fingerprints_verified"] = True
    except (KeyError, TypeError, ValueError, OSError) as error:
        problems.append("Mixed feasibility source binding: " + str(error))
    return problems


def inspect_mixed_feasibility(jar, work_root):
    report = runner.inspect_diagnostic(jar, work_root, metadata={
        "stage": "synthetic_mixed_feasibility", "production_correction": False,
        "date_service_projection_used": True, "fixed_fixture_walking_correction": True,
        "case_definitions": list(fixture.CASES),
    }, runtime_inventory=runtime.inspect_runtime, workspace_prefix=WORKSPACE_PREFIX,
        fixture_writer=fixture.write_fixtures, source_hashes=_source_hashes, execute_worker=run_worker)
    if {"queries", "retries", "projections"} & report.keys() or report["status"] == "passed":
        problems = _check_parent_bindings(report)
        if problems:
            report["status"] = "failed"
            report["problems"].extend(problems)
    if report["status"] != "passed":
        report["mixed_feasibility_verified"] = False
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jar", required=True, type=Path, help="Reviewed local R5 JAR.")
    parser.add_argument("--work-root", required=True, type=Path, help="Existing directory outside the checkout.")
    parser.add_argument("--json", action="store_true", help="Retain all searches, retries and departure decisions.")
    args = parser.parse_args(argv)
    report = inspect_mixed_feasibility(args.jar, args.work_root)
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False))
    else:
        print("Synthetic mixed feasibility:", report["status"])
        for key in ("cases_passed", "retries_checked", "retained_options", "recovered_options",
                    "no_feasible_options", "no_native_samples", "final_options"):
            print(key.replace("_", " ").capitalize() + ":", report.get(key))
        for problem in report["problems"][:12]:
            print("Detail:", problem)
        print("Protected inputs unchanged:", report["protected_inputs_unchanged"])
        print("Temporary workspace removed:", report["temporary_workspace_removed"])
        print("Real Melbourne journeys computed: 0 | Routing ready: False")
    return {"passed": 0, "blocked": 2}.get(report["status"], 1)


if __name__ == "__main__":
    raise SystemExit(main())
