"""Check all alternatives from one native routing query per synthetic destination."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.dont_write_bytecode = True

import run_routing_final_walk_test as prior
from routing_all_paths_oracle import validate_all_paths as validate_result


runner, fixture = prior.runner, prior.fixture
WORKSPACE_PREFIX = "homereach-all-paths-"
FEED = "both.gtfs.zip"
NEW_SOURCES = ("scripts/routing_all_paths_adapter.py", "scripts/routing_all_paths_oracle.py",
               "scripts/_routing_all_paths_worker.py", "scripts/run_routing_all_paths_test.py")
SOURCE_PATHS = (*prior.SOURCE_PATHS, *NEW_SOURCES)
WORKER = prior.ROOT / "scripts" / "_routing_all_paths_worker.py"
FROZEN_INVENTORY = "a00462a8590cea17d42316089aa88a2f25837e9e509bc0bd2b4ba3205315974e"


def _source_hashes():
    previous = prior._source_hashes()
    encoded = json.dumps(previous, sort_keys=True, separators=(",", ":")).encode()
    if hashlib.sha256(encoded).hexdigest() != FROZEN_INVENTORY:
        raise OSError("Frozen final walk source inventory changed.")
    return previous | runner.execution_source_hashes(prior.ROOT, NEW_SOURCES)


def write_fixtures(work):
    with (work / FEED).open("xb") as handle:
        handle.write(fixture.archive("both"))
    return (FEED,)


def verify_feed(work):
    path = work / FEED
    if (list(work.glob("*.zip")) != [path] or path.is_symlink() or not path.is_file()
            or runner.smoke.sha256(path) != fixture.SOURCE_ZIP_SHA256["both"]):
        raise ValueError("Only the reviewed combined feed is allowed.")


def _check_parent_bindings(report):
    """Bind the reviewed inputs and the observed walking index to this checkout."""
    expected = {runner.smoke.ENGINE_NAME: runner.smoke.ENGINE_SHA256,
                "streets.osm.pbf": runner.smoke.STREET_SHA256, FEED: fixture.SOURCE_ZIP_SHA256["both"]}
    problems = []
    report["input_fingerprints_verified"] = report.get("fixture_sha256") == expected
    if not report["input_fingerprints_verified"]:
        problems.append("Expected exactly the reviewed engine, street graph and combined feed.")
    report["source_fingerprints_verified"] = False
    try:
        sources = _source_hashes()
        network, = report["networks"]
        if (network["id"] != "both" or report["execution_source_sha256"] != sources
                or network["walking_index"]["source_sha256"] != sources[prior.GRAPH_SOURCE]):
            raise ValueError("Combined network or execution fingerprints changed.")
        report["source_fingerprints_verified"] = True
    except (KeyError, ValueError, TypeError, OSError) as error:
        problems.append(f"Cannot verify all paths sources. {error}")
    return problems


def run_worker(work):
    return runner.run_worker(work, worker_path=WORKER, timeout_seconds=240,
                             report_limit_bytes=6_000_000, validator=validate_result)


def inspect_all_paths(jar, work_root):
    scope = dict(stage="synthetic_all_paths", production_correction=False, date_service_projection_used=False,
                 fixed_fixture_walking_correction=True, input_fingerprints_verified=False,
                 source_fingerprints_verified=False)
    report = runner.inspect_diagnostic(
        jar, work_root, metadata=scope, runtime_inventory=prior.runtime.inspect_runtime,
        workspace_prefix=WORKSPACE_PREFIX, fixture_writer=write_fixtures,
        source_hashes=_source_hashes, execute_worker=run_worker)
    if report["status"] == "passed":
        report["problems"].extend(_check_parent_bindings(report))
        if report["problems"]:
            report["status"] = "failed"
    if report["status"] != "passed":
        report["all_paths_verified"] = False
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("--jar", "--work-root"):
        parser.add_argument(option, type=Path, required=True)
    parser.add_argument("--json", action="store_true", help="Write all native paths, legs and choices.")
    args = parser.parse_args(argv)
    result = inspect_all_paths(args.jar, args.work_root)
    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False))
    else:
        print("Synthetic all paths", result["status"])
        for name in ("all_paths_verified", "candidate_options", "candidate_legs", "final_options",
                     "no_path_samples", "time_improvements", "ties", "routing_ready"):
            if name in result:
                print(name, "=", result[name])
        for problem in result["problems"]:
            print(problem)
    return {"passed": 0, "blocked": 2}.get(result["status"], 1)


if __name__ == "__main__":
    raise SystemExit(main())
