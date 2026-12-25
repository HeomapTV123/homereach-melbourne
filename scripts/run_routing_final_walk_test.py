"""Compare arrival at the last bus stop with arrival after the final walk."""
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
import routing_final_walk_fixture as fixture
import run_routing_valid_alternatives_test as prior


ROOT = Path(__file__).resolve().parents[1]
WORKSPACE_PREFIX = "homereach-final-walk-"
WORKER = ROOT / "scripts" / "_routing_final_walk_worker.py"
GRAPH_SOURCE = "scripts/routing_interstop_transfer_adapter.py"
# SHA-256 of the sorted compact JSON of the 65 normalized valid alternatives source hashes.
FROZEN_INVENTORY = "e2f245f2f5360d1ce87d4b04d45395cc95e4ba62ad3de23b552149975fe5c9dc"
SOURCE_PATHS = (*prior.SOURCE_PATHS,
    "scripts/routing_final_walk_fixture.py",
    "scripts/routing_final_walk_oracle.py",
    "scripts/_routing_final_walk_worker.py",
    "scripts/run_routing_final_walk_test.py",
)


def _source_hashes():
    sources = runner.execution_source_hashes(ROOT, SOURCE_PATHS)
    previous = {name: sources[name] for name in prior.SOURCE_PATHS}
    encoded = json.dumps(previous, sort_keys=True, separators=(",", ":")).encode("utf-8")
    if hashlib.sha256(encoded).hexdigest() != FROZEN_INVENTORY:
        raise OSError("Frozen valid alternatives source inventory changed.")
    return sources


def validate_result(report):
    from routing_final_walk_oracle import validate_final_walk

    return validate_final_walk(report)


def run_worker(work):
    return runner.run_worker(work, worker_path=WORKER, timeout_seconds=480,
                             report_limit_bytes=12_000_000, validator=validate_result)


def _input_hashes():
    expected = {runner.smoke.ENGINE_NAME: runner.smoke.ENGINE_SHA256,
                "streets.osm.pbf": runner.smoke.STREET_SHA256}
    for key in fixture.CASE_IDS:
        expected[key + ".gtfs.zip"] = hashlib.sha256(fixture.archive(key)).hexdigest()
    return expected


def _check_parent_bindings(report):
    """Check the three calendars and link every network to the reviewed street adapter."""
    problems = []
    report["input_fingerprints_verified"] = report["source_fingerprints_verified"] = False
    try:
        if report["fixture_sha256"] != _input_hashes():
            raise ValueError("Staged files differ from the five reviewed inputs.")
        report["input_fingerprints_verified"] = True
    except (KeyError, TypeError, ValueError) as error:
        problems.append(f"Final walk input binding failed. {error}")
    try:
        sources = _source_hashes()
        if report["execution_source_sha256"] != sources:
            raise ValueError("Execution source fingerprints changed.")
        networks = report["networks"]
        if not isinstance(networks, list) or tuple(item["id"] for item in networks) != fixture.CASE_IDS:
            raise ValueError("Expected both services followed by the local and express controls.")
        for item in networks:
            if item["walking_index"]["source_sha256"] != sources[GRAPH_SOURCE]:
                raise ValueError(f"Walking adapter mismatch for {item['id']}.")
        report["source_fingerprints_verified"] = True
    except (KeyError, TypeError, ValueError, OSError) as error:
        problems.append(f"Final walk source binding failed. {error}")
    return problems


def inspect_final_walk(jar, work_root):
    report = runner.inspect_diagnostic(jar, work_root, metadata={
        "stage": "synthetic_final_walk", "production_correction": False,
        "fixed_fixture_walking_correction": True, "date_service_projection_used": False,
        "input_fingerprints_verified": False, "source_fingerprints_verified": False,
    }, runtime_inventory=runtime.inspect_runtime, workspace_prefix=WORKSPACE_PREFIX,
        fixture_writer=fixture.write_fixtures, source_hashes=_source_hashes, execute_worker=run_worker)
    if "networks" in report or report["status"] == "passed":
        problems = _check_parent_bindings(report)
        if problems:
            report["status"] = "failed"
            report["problems"].extend(problems)
    if report["status"] != "passed":
        report["final_walk_verified"] = False
    return report


def _summary(report):
    print("Synthetic final walk", report["status"])
    labels = {
        "final_walk_verified": "Final walk verified",
        "cases_passed": "Cases passed",
        "both_reachable_samples": "Departures with both routes available",
        "stop_only_mistakes": "Wrong choices when comparing stops alone",
        "destination_ties": "Ties at the destination",
        "no_path_samples": "Departures with no path",
        "final_options": "Final journeys",
        "input_fingerprints_verified": "Input fingerprints verified",
        "source_fingerprints_verified": "Source fingerprints verified",
        "protected_inputs_unchanged": "Protected inputs unchanged",
        "temporary_workspace_removed": "Temporary workspace removed",
        "melbourne_journeys_computed": "Melbourne journeys computed",
        "routing_ready": "Routing ready",
    }
    for key, label in labels.items():
        if key in report:
            print(label, "=", report[key])
    for problem in report["problems"][:12]:
        print(problem)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jar", required=True, type=Path, help="Reviewed local R5 JAR.")
    parser.add_argument("--work-root", required=True, type=Path, help="Existing directory outside the checkout.")
    parser.add_argument("--json", action="store_true", help="Keep all observations and checks.")
    args = parser.parse_args(argv)
    report = inspect_final_walk(args.jar, args.work_root)
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False))
    else:
        _summary(report)
    return {"passed": 0, "blocked": 2}.get(report["status"], 1)


if __name__ == "__main__":
    raise SystemExit(main())
