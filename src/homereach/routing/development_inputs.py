"""Bind and temporarily stage the first Melbourne development inputs.

This is a separate preparation boundary, not a routing implementation. Source
archives are copied whole; the accepted synthetic adapters are never imported.
The context manager finalizes its evidence only after source checks and cleanup.
"""
from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
import csv
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import shutil
import sys
import tempfile
import time
from typing import Any
from zipfile import BadZipFile, ZipFile
import zlib

from .preflight import _load_inputs, _project_path, _reject_constant, _unique_object
from homereach.transport.gtfs import require, sha256_file


REFERENCES_PATH = "config/routing_development_references.json"
REFERENCES_SHA256 = "ad6a3010f95d2756e6f92c3063a23304a5ba72aad4c68cd15bfa1cd34395a339"
TIMETABLE_PATH = "docs/evidence/routing_timetable_windows_2026-11-22.json"
TIMETABLE_SHA256 = "eea15e02ba4b255939a4be7c20954323d43436e629bd53218a4f60bf13a2ab49"
FEED_MEMBER = "2/google_transit.zip"
WORKSPACE_PREFIX = "homereach-development-inputs-"
CODE_ROOT = Path(__file__).resolve().parents[3]
SOURCE_PATHS = (
    "src/homereach/__init__.py", "src/homereach/routing/__init__.py",
    "src/homereach/routing/development_inputs.py",
    "src/homereach/routing/development_gtfs.py",
    "src/homereach/routing/preflight.py", "src/homereach/routing/timetable_audit.py",
    "src/homereach/routing/stop_times_audit.py", "src/homereach/transport/__init__.py",
    "src/homereach/transport/gtfs.py", "src/homereach/transport/snapshot.py",
    "src/homereach/transport/service.py", "scripts/check_routing_development_inputs.py",
)
NOT_VALIDATED = [
    "The PBF's objects, coverage, street graph or current pedestrian access.",
    "Native network loading, coordinate/stop linkage and walking paths.",
    "Public access at the service time, paid barriers, levels and accessibility.",
    "Transfer, pathway, shape and other inventoried optional-feature semantics.",
    "Native timetable compatibility, departure sampling, journeys and travel times.",
]


class MissingDevelopmentInputs(FileNotFoundError):
    """The reviewed original datasets are absent; no substitute is downloaded."""


@dataclass(frozen=True)
class PreparedDevelopmentInputs:
    """Paths are valid only inside ``prepare_development_inputs``'s context."""

    street_path: Path
    gtfs_path: Path
    references: dict[str, Any]
    snapshot: dict[str, Any]
    report: dict[str, Any]


def _new_report() -> dict:
    return dict(
        schema_version=1, stage="development_input_preparation", status="blocked",
        development_inputs_verified=False, preparation_complete=False,
        routing_ready=False, production_correction=False, journeys_computed=0,
        native_engine_started=False, project_files_written=0,
        temporary_workspace_created=False, temporary_workspace_removed=True,
        protected_inputs_unchanged=None, staged_inputs_unchanged=None,
        source_files_unchanged=None, missing_inputs=[], errors=[],
        not_validated=list(NOT_VALIDATED),
        started_at_utc=datetime.now(timezone.utc).isoformat(),
    )


def _read(path: Path, protected: dict[Path, str]) -> bytes:
    data = path.read_bytes()
    protected[path] = hashlib.sha256(data).hexdigest()
    return data


def _json(data: bytes) -> dict:
    value = json.loads(data.decode("utf-8-sig"), object_pairs_hook=_unique_object,
                       parse_constant=_reject_constant)
    require(type(value) is dict, "A development contract must be a JSON object.")
    return value


def _evidence_binding(root: Path, manifest: dict, protected: dict) -> dict:
    """Parse only the pinned OPL record; retain its original escaped tag values."""
    evidence = manifest["evidence"]
    path = _project_path(root, evidence["path"], "OSM evidence")
    raw = _read(path, protected)
    data = raw.replace(b"\r\n", b"\n")
    digest = hashlib.sha256(data).hexdigest()
    require(digest == evidence["canonical_lf_sha256"], "OSM evidence fingerprint changed.")
    nodes, ways = {}, {}
    for line in data.decode("utf-8").splitlines():
        fields = line.split(" ")
        kind, identifier = fields[0][0], int(fields[0][1:])
        values = {field[0]: field[1:] for field in fields[1:] if field}
        require(len(values) == len([field for field in fields[1:] if field]),
                "Duplicate OPL field.")
        tags = {}
        for item in values.get("T", "").split(","):
            if item:
                key, separator, value = item.partition("=")
                require(bool(separator) and key not in tags, "Malformed OPL tags.")
                tags[key] = value
        if kind == "n":
            coordinates = [float(values["x"]), float(values["y"])]
            require(identifier not in nodes and all(math.isfinite(x) for x in coordinates)
                    and -180 <= coordinates[0] <= 180 and -90 <= coordinates[1] <= 90,
                    "Malformed or duplicate OPL node.")
            nodes[identifier] = dict(coordinates=coordinates, tags=tags)
        elif kind == "w":
            refs = values["N"].split(",")
            require(identifier not in ways and len(refs) >= 2
                    and all(ref.startswith("n") and ref[1:].isdigit() for ref in refs),
                    "Malformed or duplicate OPL way.")
            ways[identifier] = dict(node_ids=[int(ref[1:]) for ref in refs], tags=tags)
        else:
            raise ValueError("Only the reviewed OPL nodes and ways are supported.")
    require(len(nodes) == evidence["node_count"] and len(ways) == evidence["way_count"]
            and all(node in nodes for way in ways.values() for node in way["node_ids"]),
            "OSM evidence inventory or referenced coordinates are incomplete.")
    bindings = []
    for point in manifest["points"]:
        node = nodes[point["osm_node_id"]]
        require(node["coordinates"] == [point["longitude"], point["latitude"]],
                "Development point differs from the OPL coordinates.")
        require(all(node["tags"].get(k) == v for k, v in point["observed_node_tags"].items()),
                "Development point tags differ from the OPL evidence.")
        for way_id in point["supporting_way_ids"]:
            require(point["osm_node_id"] in ways[way_id]["node_ids"],
                    "Development point is absent from its supporting OPL way.")
            require(all(ways[way_id]["tags"].get(k) == v
                        for k, v in point.get("supporting_way_tags", {}).items()),
                    "Development way tags differ from the OPL evidence.")
        if point["role"] == "destination":
            stair = ways[46325052]
            require(stair["node_ids"] == [point["osm_node_id"], point["upper_stair_node_id"]]
                    and stair["tags"]["incline"] == "up",
                    "The destination must remain the lower endpoint of the upward stair way.")
        bindings.append(dict(point_id=point["id"], osm_node_id=point["osm_node_id"],
                             coordinates=node["coordinates"],
                             supporting_way_ids=point["supporting_way_ids"]))
    return dict(path=evidence["path"], raw_sha256=protected[path],
                canonical_lf_sha256=digest, node_count=len(nodes), way_count=len(ways),
                points=bindings, pbf_objects_reextracted=False,
                provenance="Previously supplied OPL object record, bound separately from the full PBF bytes.")


def _historical_audit(root: Path, snapshot: dict, protected: dict) -> dict:
    path = _project_path(root, TIMETABLE_PATH, "accepted timetable report")
    data = _read(path, protected)
    require(protected[path] == TIMETABLE_SHA256, "Accepted timetable report fingerprint changed.")
    prior = _json(data)
    require(prior["status"] == "passed" and prior["scan_complete"] is True
            and prior["actual_sha256"] == prior["expected_sha256"] == snapshot["sha256"]
            and prior["service_date"] == snapshot["service_date"]
            and prior["timezone"] == snapshot["timezone"]
            and prior["errors"] == prior["blockers"] == [],
            "The accepted timetable audit is not bound to this source/date.")
    trains = [feed for feed in prior["feeds"] if feed["feed_id"] == "2"]
    require(len(trains) == 1, "Missing unique train timetable evidence.")
    train = trains[0]
    require(train["status"] == "passed" and train["scan_complete"] is True
            and train["logical_trip_checks_complete"] is True and train["issues"] == []
            and train["rows_scanned"] == snapshot["scan_rows"]["2"]
            and train["active_trip_records"] == snapshot["active_trip_counts"]["2"],
            "The accepted train timetable evidence is incomplete.")
    return dict(path=TIMETABLE_PATH, raw_sha256=protected[path], execution_repeated=False,
                current_archive_matched=False, train_source_rows=train["rows_scanned"],
                train_active_rows=train["active_rows_scanned"],
                train_defined_trips=train["defined_trip_records"],
                train_minimum_time_seconds=train["minimum_time_seconds"],
                train_maximum_time_seconds=train["maximum_time_seconds"],
                boundary="Historical full chronology validation, reusable only for identical original archive bytes.")


def _load_contract(root: Path, protected: dict, report: dict) -> tuple[dict, dict, dict]:
    pilot_path = _project_path(root, "config/routing_pilot.json", "pilot configuration")
    pilot_bytes = _read(pilot_path, protected)
    declared_pilot = _json(pilot_bytes)
    snapshot_path = _project_path(root, declared_pilot["gtfs_snapshot_path"], "snapshot configuration")
    snapshot_bytes = _read(snapshot_path, protected)
    _, pilot, snapshot, loaded_snapshot_path = _load_inputs(root)
    require(loaded_snapshot_path == snapshot_path and pilot == declared_pilot
            and snapshot == _json(snapshot_bytes), "A configuration changed while its contract was loaded.")
    report["configurations"] = {
        "pilot": dict(path=pilot_path.relative_to(root).as_posix(), raw_sha256=protected[pilot_path]),
        "snapshot": dict(path=snapshot_path.relative_to(root).as_posix(), raw_sha256=protected[snapshot_path]),
    }
    path = _project_path(root, REFERENCES_PATH, "development references")
    raw = _read(path, protected)
    canonical = hashlib.sha256(raw.replace(b"\r\n", b"\n")).hexdigest()
    require(canonical == REFERENCES_SHA256, "Development reference manifest fingerprint changed.")
    references = _json(raw)
    require(references["service_date"] == snapshot["service_date"]
            and references["timezone"] == snapshot["timezone"]
            and references["crs"] == "EPSG:4326"
            and references["status"] == "provisional_development_references",
            "Development references disagree with the reviewed source contract.")
    report.update(service_date=snapshot["service_date"], timezone=snapshot["timezone"],
                  departure_times=pilot["departure_times"], feed_ids=["2"],
                  reference_binding=dict(path=REFERENCES_PATH, raw_sha256=protected[path],
                                         canonical_lf_sha256=canonical),
                  reference_points=references["points"],
                  access_validation=references["validation"])
    report["osm_evidence"] = _evidence_binding(root, references, protected)
    report["historical_timetable_audit"] = _historical_audit(root, snapshot, protected)
    return pilot, snapshot, references


def _input_files(root: Path, pilot: dict, snapshot: dict, references: dict,
                 protected: dict, report: dict, progress: Callable) -> dict[str, Path]:
    osm = references["osm_source"]
    pins = {"osm": (osm["path"], osm["sha256"], osm["size_bytes"]),
            "gtfs": (pilot["gtfs_path"], snapshot["sha256"], None)}
    result = {}
    report["inputs"] = {}
    for key, (relative, expected, size) in pins.items():
        path = _project_path(root, relative, key + " source")
        if not path.exists():
            report["missing_inputs"].append(relative)
            continue
        require(path.is_file(), f"The {key} source is not a regular file.")
        progress(f"Checking original {key.upper()} bytes: {relative}")
        actual_size = path.stat().st_size
        require(size is None or actual_size == size, f"Original {key} size differs from its pin.")
        digest = sha256_file(path)
        protected[path] = digest
        require(digest == expected, f"Original {key} fingerprint differs from its pin.")
        result[key] = path
        report["inputs"][key] = dict(path=relative, size_bytes=actual_size, sha256=digest)
        if key == "gtfs":
            report["historical_timetable_audit"]["current_archive_matched"] = True
    if report["missing_inputs"]:
        raise MissingDevelopmentInputs("Missing reviewed originals: " + ", ".join(report["missing_inputs"]))
    return result


def _stage(work: Path, originals: dict, snapshot: dict, report: dict) -> dict[Path, str]:
    """Use fixed destination filenames; archive member names are never extracted."""
    street = work / "victoria-261001.osm.pbf"
    feed = work / "train.gtfs.zip"
    with ZipFile(originals["gtfs"]) as archive:
        names = archive.namelist()
        require(len(names) == len(set(names)) and set(names) == set(snapshot["outer_members"]),
                "GTFS outer archive inventory differs from the pinned snapshot.")
        require(names.count(FEED_MEMBER) == 1, "Missing unique complete train feed.")
        member = archive.getinfo(FEED_MEMBER)
        require(not member.is_dir() and not member.flag_bits & 1, "Train feed must be an ordinary unencrypted ZIP member.")
        report["outer_members"] = names
        shutil.copyfile(originals["osm"], street)
        source_digest, copied = hashlib.sha256(), 0
        with archive.open(member) as source, feed.open("xb") as target:
            while block := source.read(1024 * 1024):
                target.write(block)
                source_digest.update(block)
                copied += len(block)
        require(copied == member.file_size, "Incomplete train feed copy.")
    staged = {street: report["inputs"]["osm"]["sha256"], feed: source_digest.hexdigest()}
    require(all(sha256_file(path) == digest for path, digest in staged.items()),
            "A staged input differs from its complete source bytes.")
    report["staged_inputs"] = {
        "osm": dict(filename=street.name, size_bytes=street.stat().st_size, sha256=staged[street],
                    source=report["inputs"]["osm"]["path"], complete_source_copy=True),
        "gtfs": dict(filename=feed.name, size_bytes=copied, sha256=staged[feed],
                     source_member=FEED_MEMBER, complete_source_copy=True),
    }
    report["source_transformations"] = []
    return staged


def _reconcile_inventory(train: dict, prior: dict) -> dict:
    """Fresh inventory must agree with the byte-bound historical coverage."""
    observed = train["stop_times"]
    comparisons = {
        "source_rows": (observed["rows_scanned"], prior["train_source_rows"]),
        "active_rows": (observed["active_rows_scanned"], prior["train_active_rows"]),
        "defined_trips": (train["service"]["source_trip_records"], prior["train_defined_trips"]),
        "minimum_time_seconds": (observed["minimum_time_seconds"], prior["train_minimum_time_seconds"]),
        "maximum_time_seconds": (observed["maximum_time_seconds"], prior["train_maximum_time_seconds"]),
    }
    require(all(type(left) is int and type(right) is int and left == right
                for left, right in comparisons.values()),
            "Fresh train inventory differs from the accepted timetable audit.")
    return dict(matched=True, compared_values={key: values[0] for key, values in comparisons.items()},
                ordered_chronology_revalidated=False)


def _verify_preservation(paths: dict[Path, str], report: dict, field: str) -> list[str]:
    if not paths:
        return []
    changed, errors = [], []
    for path, digest in paths.items():
        try:
            if not path.is_file() or sha256_file(path) != digest:
                changed.append(str(path))
        except OSError as error:
            errors.append(f"Cannot recheck {field}: {path}: {error}")
    report[field] = False if changed else None if errors else True
    return [f"{field}: changed or missing input: {path}" for path in changed] + errors


@contextmanager
def prepare_development_inputs(project_root: Path, work_root: Path, *, report: dict | None = None,
                               progress: Callable[[str], None] | None = None
                               ) -> Iterator[PreparedDevelopmentInputs]:
    """Yield complete temporary inputs; raise on failed preparation or preservation.

    A yielded report is provisional. Only normal context exit, including final
    byte rechecks and cleanup, can set ``development_inputs_verified`` true.
    A consumer exception leaves it false. No cache or prepared bundle is kept.
    """
    result = {} if report is None else report
    result.clear()
    result.update(_new_report())
    progress = progress or (lambda message: None)
    started = time.monotonic()
    protected, sources, staged = {}, {}, {}
    workspace = None
    completed = False
    try:
        root, temporary_root = Path(project_root).resolve(), Path(work_root).resolve()
        require(root.is_dir(), "The project directory is missing.")
        require(temporary_root.is_dir() and not temporary_root.is_relative_to(root)
                and not temporary_root.is_relative_to(CODE_ROOT),
                "--work-root must be an existing directory outside both project and executing checkout.")
        pilot, snapshot, references = _load_contract(root, protected, result)
        originals = _input_files(root, pilot, snapshot, references, protected, result, progress)
        for relative in SOURCE_PATHS:
            path = CODE_ROOT / relative
            data = _read(path, sources)
            result.setdefault("execution_source_sha256", {})[relative] = hashlib.sha256(
                data.replace(b"\r\n", b"\n")).hexdigest()
        with tempfile.TemporaryDirectory(prefix=WORKSPACE_PREFIX, dir=temporary_root) as directory:
            workspace = Path(directory)
            result["temporary_workspace_created"] = True
            result["temporary_workspace_removed"] = False
            try:
                progress("Staging complete street bytes and the entire metropolitan-train source feed.")
                staged = _stage(workspace, originals, snapshot, result)
                from .development_gtfs import inspect_train_feed

                result["train_feed"] = inspect_train_feed(
                    workspace / "train.gtfs.zip", snapshot=snapshot,
                    references=references["points"], progress=progress)
                result["historical_inventory_reconciliation"] = _reconcile_inventory(
                    result["train_feed"], result["historical_timetable_audit"])
                result["preparation_complete"] = True
                yield PreparedDevelopmentInputs(workspace / "victoria-261001.osm.pbf",
                                                workspace / "train.gtfs.zip", references, snapshot, result)
            finally:
                result["errors"].extend(_verify_preservation(staged, result, "staged_inputs_unchanged"))
        completed = True
    finally:
        pending_exception = sys.exc_info()[0]
        if pending_exception is not None:
            result["status"] = "blocked" if issubclass(pending_exception, MissingDevelopmentInputs) else "failed"
            result["development_inputs_verified"] = False
        try:
            result["temporary_workspace_removed"] = workspace is None or not workspace.exists()
        except OSError as error:
            result["temporary_workspace_removed"] = None
            result["errors"].append(f"Cannot determine temporary workspace cleanup: {error}")
        if result["temporary_workspace_removed"] is False:
            result["errors"].append("Temporary development workspace cleanup failed.")
        result["errors"].extend(_verify_preservation(protected, result, "protected_inputs_unchanged"))
        result["errors"].extend(_verify_preservation(sources, result, "source_files_unchanged"))
        result["elapsed_seconds"] = round(time.monotonic() - started, 3)
        if result["errors"]:
            result["status"] = "failed"
            if pending_exception is None:
                raise ValueError("Development input preservation or cleanup failed.")
        if completed and not result["errors"]:
            result["status"] = "passed"
            result["development_inputs_verified"] = True


def inspect_development_inputs(project_root: Path, work_root: Path, *,
                               progress: Callable[[str], None] | None = None) -> dict:
    """Prepare, inspect, verify preservation and remove temporary inputs."""
    report = _new_report()
    try:
        with prepare_development_inputs(project_root, work_root, report=report, progress=progress):
            pass
    except MissingDevelopmentInputs as error:
        if report["status"] != "failed":
            report["status"] = "blocked"
        report["errors"].append(str(error))
    except (OSError, ValueError, KeyError, TypeError, UnicodeError, csv.Error, BadZipFile, zlib.error) as error:
        report["status"] = "failed"
        report["errors"].append(f"{type(error).__name__}: {error}")
    if report["status"] != "passed":
        report["development_inputs_verified"] = False
    return report
