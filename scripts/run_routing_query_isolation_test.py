"""Test bounded transfer retries and passenger isolation on shared synthetic networks."""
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
import run_routing_alternatives_test as prior


ROOT = Path(__file__).resolve().parents[1]
WORKER = ROOT / "scripts" / "_routing_query_isolation_worker.py"
WORKSPACE_PREFIX = "homereach-query-isolation-"
GRAPH_SOURCE = prior.GRAPH_SOURCE
CHRONOLOGY_SOURCE = prior.CHRONOLOGY_SOURCE
# Sorted compact JSON of the 49 normalized source digests from the alternatives run.
FROZEN_INVENTORY = "7ce1a1fe7e9690ba4fe87294b9d10e15d6262021fd467042d9d76ad28fc6f615"
SOURCE_PATHS = (*prior.SOURCE_PATHS,
    "scripts/routing_query_isolation_oracle.py",
    "scripts/_routing_query_isolation_worker.py",
    "scripts/run_routing_query_isolation_test.py",
)
CASES = tuple(case for case in fixture.CASES if not case["id"].endswith("_retry"))
SOURCE_FIXTURES = tuple(item for item in fixture.SOURCE_FIXTURES if not item["key"].endswith("_retry"))
CASE_IDS = tuple(case["id"] for case in CASES)
RETRY_IDS = tuple(key for key in CASE_IDS if key.endswith(("_tight", "_none")))


def _source_hashes():
    sources = runner.execution_source_hashes(ROOT, SOURCE_PATHS)
    previous = {key: sources[key] for key in prior.SOURCE_PATHS}
    encoded = json.dumps(previous, sort_keys=True, separators=(",", ":")).encode("utf-8")
    if hashlib.sha256(encoded).hexdigest() != FROZEN_INVENTORY:
        raise OSError("Frozen alternatives source inventory changed.")
    return sources


def write_fixtures(work: Path) -> tuple[str, ...]:
    """Stage only original timetables. Every rejected connection stays in its feed."""
    work = Path(work)
    if not work.is_dir() or work.is_symlink():
        raise ValueError("Expected a regular query isolation workspace.")
    audits, names = {}, []
    for key, case, item in zip(CASE_IDS, CASES, SOURCE_FIXTURES, strict=True):
        if case != fixture._case(key) or item != fixture._files(key):
            raise ValueError("Changed query isolation input inventory.")
        source, projected = work / item["source_name"], work / item["projected_name"]
        fixture.write_gtfs(source, case)
        audits[key] = fixture.project_fixture(source, projected, case_id=key)
        names.extend((source.name, projected.name))
    with (work / fixture.SIDECAR_NAME).open("xb") as handle:
        handle.write(fixture.sidecar_bytes(audits))
    return (*names, fixture.SIDECAR_NAME)


def _ledgers():
    return {key: fixture.expected_ledger(key) for key in CASE_IDS}


def read_sidecar(work: Path) -> dict:
    path = Path(work) / fixture.SIDECAR_NAME
    if not path.is_file() or path.is_symlink():
        raise ValueError("Expected a regular query isolation sidecar.")
    expected = _ledgers()
    raw = fixture.sidecar_bytes(expected)
    with path.open("rb") as handle:
        if handle.read(len(raw) + 1) != raw:
            raise ValueError("Query isolation sidecar differs from the eight original timetables.")
    return expected


def validate_result(report):
    from routing_query_isolation_oracle import validate_isolation

    return validate_isolation(report)


def run_worker(work):
    return runner.run_worker(work, worker_path=WORKER, timeout_seconds=480,
                             report_limit_bytes=16_000_000, validator=validate_result)


def _input_hashes(audits):
    raw = fixture.sidecar_bytes(_ledgers())
    if not isinstance(audits, dict) or fixture.sidecar_bytes(audits) != raw:
        raise ValueError("Expected complete projections of the eight original timetables.")
    expected = {runner.smoke.ENGINE_NAME: runner.smoke.ENGINE_SHA256,
                "streets.osm.pbf": runner.smoke.STREET_SHA256,
                fixture.SIDECAR_NAME: hashlib.sha256(raw).hexdigest()}
    for item in SOURCE_FIXTURES:
        ledger = audits[item["key"]]
        expected[item["source_name"]] = ledger["source_sha256"]
        expected[item["projected_name"]] = ledger["projected_sha256"]
    return expected


def _check_walk(observed, sources):
    if observed["walking_index"]["source_sha256"] != sources[GRAPH_SOURCE]:
        raise ValueError("Walking observation differs from the local graph adapter.")


def _check_query(key, observed, sources):
    _check_walk(observed, sources)
    assessment = observed["boarding_assessment"]
    if (observed["id"] != key or assessment["case_id"] != key
            or assessment["chronology_source_sha256"] != sources[CHRONOLOGY_SOURCE]):
        raise ValueError("Boarding observation differs from its case or the local chronology adapter.")


def _check_parent_bindings(report):
    """Link all searches and passenger controls to the staged files and local adapters."""
    problems = []
    report["projection_input_fingerprints_verified"] = False
    report["adapter_source_fingerprints_verified"] = False
    try:
        if report["fixture_sha256"] != _input_hashes(report["projections"]):
            raise ValueError("Staged files differ from the query isolation inventory.")
        report["projection_input_fingerprints_verified"] = True
    except (KeyError, TypeError, ValueError) as error:
        problems.append("Query isolation input binding: " + str(error))
    try:
        sources = _source_hashes()
        if report["execution_source_sha256"] != sources:
            raise ValueError("Execution source fingerprints changed.")
        queries, retries = report["queries"], report["retries"]
        if not isinstance(queries, list) or not isinstance(retries, list):
            raise ValueError("Expected ordered query and retry observations.")
        for key, query in zip(CASE_IDS, queries, strict=True):
            _check_query(key, query, sources)
        for key, retry in zip(RETRY_IDS, retries, strict=True):
            controls = retry["controls"]
            if retry["id"] != key or not isinstance(controls, list) or len(controls) != 3:
                raise ValueError("Missing or misplaced retry or passenger controls.")
            _check_query(key, retry["query"], sources)
            for control in controls:
                _check_walk(control, sources)
        report["adapter_source_fingerprints_verified"] = True
    except (KeyError, TypeError, ValueError, OSError) as error:
        problems.append("Query isolation source binding: " + str(error))
    return problems


def inspect_isolation(jar, work_root):
    report = runner.inspect_diagnostic(jar, work_root, metadata={
        "stage": "synthetic_query_isolation", "production_correction": False,
        "date_service_projection_used": True, "fixed_fixture_walking_correction": True,
        "case_definitions": list(CASES),
    }, runtime_inventory=runtime.inspect_runtime, workspace_prefix=WORKSPACE_PREFIX,
        fixture_writer=write_fixtures, source_hashes=_source_hashes, execute_worker=run_worker)
    if {"queries", "retries", "projections"} & report.keys() or report["status"] == "passed":
        problems = _check_parent_bindings(report)
        if problems:
            report["status"] = "failed"
            report["problems"].extend(problems)
    if report["status"] != "passed":
        report["query_isolation_verified"] = False
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jar", required=True, type=Path, help="Reviewed local R5 JAR.")
    parser.add_argument("--work-root", required=True, type=Path, help="Existing directory outside the checkout.")
    parser.add_argument("--json", action="store_true", help="Retain original searches, retries and control evidence.")
    args = parser.parse_args(argv)
    report = inspect_isolation(args.jar, args.work_root)
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False))
    else:
        print("Synthetic query isolation:", report["status"])
        for choice in report.get("decisions", []):
            print(choice["id"], choice["outcome"], choice["selected_trip_id"], choice["options"],
                  "retried:", choice["retried"])
        print("Retries checked:", report.get("retries_checked"), "Passenger controls:", report.get("controls_checked"))
        for problem in report["problems"][:12]:
            print("Detail:", problem)
        print("Protected inputs unchanged:", report["protected_inputs_unchanged"])
        print("Temporary workspace removed:", report["temporary_workspace_removed"])
        print("Real Melbourne journeys computed: 0 | Routing ready: False")
    return {"passed": 0, "blocked": 2}.get(report["status"], 1)


if __name__ == "__main__":
    raise SystemExit(main())
