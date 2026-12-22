"""Load reviewed development inputs and inspect native links without journeys."""
from __future__ import annotations

import argparse
import csv
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time
from zipfile import BadZipFile
import zlib

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import check_routing_runtime as runtime
import routing_development_network_runtime as support

WORKER = ROOT / "scripts/_routing_development_network_worker.py"
NOT_VALIDATED = [
    "Public access, paid barriers, levels, wheelchair access or an approach-to-platform walk.",
    "Correctness or completeness of the unmodified native street spatial index.",
    "Source transfer/pathway/level semantics: the pinned loader uses OSM_ONLY transfers.",
    "Timetable compatibility, departure sampling, itinerary geometry or journey times.",
]


def _validate_worker(child: dict, prepared: dict, source_hashes: dict, inputs: dict) -> list[str]:
    from routing_development_network_validation import validate_observations
    problems = []
    if child.get("status") != "completed" or type(child.get("schema_version")) is not int or child["schema_version"] != 1:
        problems.append("Worker did not complete the requested inspection.")
    if child.get("stage") != "development_network_inspection":
        problems.append("Worker stage differs from the requested development inspection.")
    if child.get("execution_source_sha256") != source_hashes or child.get("input_sha256") != inputs:
        problems.append("Worker source/input fingerprints differ from the parent-bound bytes.")
    if child.get("r5py_source_sha256") != support.R5PY_SOURCE_SHA256:
        problems.append("Worker did not verify the pinned r5py loader/configuration sources.")
    if child.get("loader_behavior") != support.LOADER_BEHAVIOR:
        problems.append("Worker did not preserve the pinned loader's feature limitations.")
    engine = child.get("engine", {})
    if not isinstance(engine, dict):
        engine = {}
    expected = {"r5py": "1.1.7", "jar_sha256": support.ENGINE_SHA256,
                "jvm_started": True, "classpath_verified": True, "r5_class_source_verified": True,
                "temporary_directory_verified": True, "cache_directory_verified": True,
                "max_heap_bytes": support.HEAP_BYTES, "default_configuration_files": [],
                "allow_errors": False, "transfer_configuration": "OSM_ONLY"}
    if any(type(engine.get(k)) is not type(v) or engine[k] != v for k, v in expected.items()):
        problems.append("Embedded native runtime/configuration does not match the bounded contract.")
    if runtime.java_major_version("java " + str(engine.get("java_version", ""))) != 21:
        problems.append("Embedded JVM is not the selected Java 21 baseline.")
    if child.get("network_load_started") is not True or child.get("network_loaded") is not True:
        problems.append("Native network construction did not complete.")
    if child.get("native_engine_started") is not True:
        problems.append("Worker did not confirm the embedded JVM started.")
    if child.get("journeys_computed") != 0 or type(child.get("journeys_computed")) is not int:
        problems.append("Worker journey scope is invalid.")
    if child.get("routing_ready") is not False or child.get("corrections_applied") != []:
        problems.append("Worker attempted to enable routing or apply a correction.")
    problems.extend(validate_observations(child.get("observation"), prepared))
    return problems


def _execute_worker(work: Path, prepared: dict, source_hashes: dict, inputs: dict) -> tuple[dict, list[str]]:
    result, problems = {}, []
    returncode = None
    try:
        with (work / "worker.log").open("xb") as log:
            completed = subprocess.run(
                [sys.executable, "-I", "-B", str(WORKER)], cwd=work,
                env=support.child_environment(work), stdin=subprocess.DEVNULL,
                stdout=log, stderr=subprocess.STDOUT, shell=False, check=False,
                timeout=support.TIMEOUT_SECONDS,
            )
        returncode = completed.returncode
    except subprocess.TimeoutExpired:
        problems.append(f"Native worker exceeded {support.TIMEOUT_SECONDS} seconds and was stopped.")
    except OSError as error:
        problems.append(f"Cannot execute native worker: {type(error).__name__}: {error}")
    # A completed result may exist even when JVM shutdown timed out. Preserve
    # readable evidence without removing the invocation failure.
    try:
        result = support.read_json_object(work / support.RESULT_NAME)
        problems.extend(_validate_worker(result, prepared, source_hashes, inputs))
    except (OSError, ValueError, TypeError, KeyError, OverflowError) as error:
        problems.append(f"Cannot validate native worker: {type(error).__name__}: {error}")
    if returncode:
        problems.append(f"Native worker exited with code {returncode}.")
    if problems:
        result["worker_log_tail"] = support.log_tail(work / "worker.log")
    return result, problems


def _review_station_walks(child, prepared, requested):
    if child.get("station_walks_requested", False) is not requested or ("station_walks" in child) != requested:
        raise ValueError("Worker station walking scope differs from the request.")
    if requested:
        from routing_station_walks import review_walks
        return review_walks(child["observation"], prepared, child["station_walks"])


def _review_station_directions(child, walks, requested):
    if (child.get("station_directions_requested", False) is not requested
            or ("station_directions" in child) != requested):
        raise ValueError("Worker station direction scope differs from the request.")
    if requested:
        from routing_station_directions import review_directions
        return review_directions(child["observation"], walks, child["station_walks"], child["station_directions"])


def inspect_network(jar: Path, work_root: Path, *, project_root: Path = ROOT, progress=None,
                    station_walks: bool = False, station_directions: bool = False) -> dict:
    """Finalize observation success only after staging cleanup and byte rechecks."""
    started = time.monotonic()
    progress = progress or (lambda message: None)
    report = dict(schema_version=1, stage="development_network_inspection", status="blocked",
                  started_at_utc=datetime.now(timezone.utc).isoformat(),
                  network_inspection_complete=False, native_engine_started=False,
                  native_network_loaded=False, routing_ready=False, production_correction=False,
                  journeys_computed=0, project_files_written=0, corrections_applied=[],
                  input_preparation={}, worker={}, errors=[],
                  original_jar_unchanged=None, staged_runtime_inputs_unchanged=None,
                  execution_sources_unchanged=None, temporary_workspace_removed=True,
                  loader_behavior=dict(support.LOADER_BEHAVIOR),
                  not_validated=list(NOT_VALIDATED))
    if station_directions:
        station_walks = True
        report.update(station_directions_requested=True, station_directions_complete=False)
        report["not_validated"].append("Actual escalator operation, lift use and passenger travel times.")
    if station_walks:
        report.update(station_walks_requested=True, station_walks_complete=False)
        report["not_validated"][0] = "Physical station access, paid barriers, level changes or step-free access."
    originals, sources = {}, {}
    report["runtime_inventory"] = runtime.inspect_runtime()
    if report["runtime_inventory"]["blockers"]:
        report["errors"] = list(report["runtime_inventory"]["blockers"])
        report["elapsed_seconds"] = round(time.monotonic() - started, 3)
        return report
    try:
        jar = Path(jar).resolve()
        support.check_engine(jar)
        originals[jar] = support.sha256(jar)
        sources, canonical = support.capture_sources(directions=True) if station_directions else support.capture_sources()
        report["execution_source_sha256"] = canonical
        report["engine_input"] = dict(filename=jar.name, size_bytes=jar.stat().st_size,
                                       sha256=originals[jar])
        from homereach.routing.development_inputs import prepare_development_inputs
        progress("Checking and preparing complete original Melbourne inputs.")
        with prepare_development_inputs(project_root, work_root, report=report["input_preparation"],
                                        progress=progress) as prepared:
            work = prepared.street_path.parent
            for folder in ("config", "cache", "tmp"):
                (work / folder).mkdir()
            shutil.copyfile(jar, work / support.ENGINE_NAME)
            support.check_engine(work / support.ENGINE_NAME)
            manifest = dict(schema_version=1, stage="development_network_inspection",
                            input_preparation=prepared.report, execution_source_sha256=canonical)
            if station_walks:
                manifest["station_walks"] = True
            if station_directions:
                manifest["station_directions"] = True
            manifest_path = work / support.MANIFEST_NAME
            with manifest_path.open("x", encoding="utf-8", newline="\n") as handle:
                json.dump(manifest, handle, indent=2, ensure_ascii=False, allow_nan=False)
                handle.write("\n")
            staged = {work / support.ENGINE_NAME: originals[jar],
                      manifest_path: support.sha256(manifest_path)}
            expected_inputs = {prepared.street_path.name: prepared.report["staged_inputs"]["osm"]["sha256"],
                               prepared.gtfs_path.name: prepared.report["staged_inputs"]["gtfs"]["sha256"],
                               **{path.name: digest for path, digest in staged.items()}}
            report["worker_input_sha256"] = expected_inputs
            try:
                action = "inspecting links and directed station walks" if station_walks else "inspecting links"
                if station_directions:
                    action = "checking station walks and escalator directions"
                progress(f"Loading the unmodified native network and {action} (up to 15 minutes).")
                child, problems = _execute_worker(work, prepared.report, canonical, expected_inputs)
                report["worker"] = child
                report["errors"].extend(problems)
                for source, target in (("native_engine_started", "native_engine_started"),
                                       ("network_loaded", "native_network_loaded")):
                    value = child.get(source)
                    report[target] = value if type(value) is bool else None
                if not problems:
                    review = _review_station_walks(child, prepared.report, station_walks)
                    if station_walks:
                        report["station_walks"] = review
                    directions = _review_station_directions(child, review, station_directions)
                    if station_directions:
                        report["station_directions"] = directions
            finally:
                unchanged, errors = support.check_preservation(staged)
                report["staged_runtime_inputs_unchanged"] = unchanged
                report["errors"].extend(errors)
    except FileNotFoundError as error:
        report["errors"].append(str(error))
        report["status"] = "blocked" if not originals else "failed"
    except (OSError, ValueError, KeyError, TypeError, OverflowError, UnicodeError, csv.Error, BadZipFile, zlib.error) as error:
        report["errors"].append(f"{type(error).__name__}: {error}")
        report["status"] = "failed"
    except ImportError as error:
        report["errors"].append(f"Routing dependency unavailable: {error}")
        report["status"] = "blocked"
    finally:
        for paths, field in ((originals, "original_jar_unchanged"), (sources, "execution_sources_unchanged")):
            if paths:
                unchanged, errors = support.check_preservation(paths)
                report[field] = unchanged
                report["errors"].extend(errors)
        preparation = report["input_preparation"]
        if preparation:
            report["temporary_workspace_removed"] = preparation["temporary_workspace_removed"]
            report["errors"].extend(e for e in preparation["errors"] if e not in report["errors"])
            if preparation["status"] == "blocked" and preparation["missing_inputs"]:
                report["status"] = "blocked"
            elif preparation["status"] != "passed":
                report["status"] = "failed"
            elif not report["errors"]:
                report["status"] = "passed"
                report["network_inspection_complete"] = True
            else:
                report["status"] = "failed"
        # A missing dataset cannot downgrade a separate changed/unreadable
        # protected runtime input to an ordinary blocked prerequisite.
        if any(paths and report[field] is not True for paths, field in (
            (originals, "original_jar_unchanged"), (sources, "execution_sources_unchanged"))):
            report["status"] = "failed"
            report["network_inspection_complete"] = False
        if station_walks:
            report["station_walks_complete"] = report["network_inspection_complete"] and "station_walks" in report
        if station_directions:
            report["station_directions_complete"] = report["station_walks_complete"] and "station_directions" in report
        report["elapsed_seconds"] = round(time.monotonic() - started, 3)
    return report


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jar", type=Path, required=True)
    parser.add_argument("--work-root", type=Path, required=True)
    parser.add_argument("--project-root", type=Path, default=ROOT)
    parser.add_argument("--station-walks", action="store_true",
                        help="Also inspect directed station walks up to 1,600 metres, without a transit journey.")
    parser.add_argument("--station-directions", action="store_true",
                        help="Include station walks, inspect escalator directions and test filtered alternatives.")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    report = inspect_network(args.jar, args.work_root, project_root=args.project_root, station_walks=args.station_walks,
                             station_directions=args.station_directions,
                             progress=lambda text: print(text, file=sys.stderr, flush=True))
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False))
    else:
        print("DEVELOPMENT NETWORK INSPECTION:", report["status"].upper())
        print("Inspection complete:", report["network_inspection_complete"])
        if args.station_walks or args.station_directions:
            print("Station walk inspection complete:", report["station_walks_complete"])
            for row in report.get("station_walks", {}).get("walks", []):
                print(row["kind"], row["stop_key"], row["status"], row["distance_mm"], "mm")
        if args.station_directions:
            print("Direction check complete:", report["station_directions_complete"])
            for row in report.get("station_directions", {}).get("walks", []):
                if "original" in row:
                    policies = ("direction", "unpowered", "no_added_steps")
                    print(row["stop_key"], *(f"{k}={row[k]['status']}" for k in policies if k in row))
        print("Routing ready:", report["routing_ready"], "| Journeys computed:", report["journeys_computed"])
        for error in report["errors"]:
            print(error)
    return {"passed": 0, "blocked": 2}.get(report["status"], 1)


if __name__ == "__main__":
    raise SystemExit(main())
