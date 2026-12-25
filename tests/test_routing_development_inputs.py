"""Development input preparation binds real bytes without enabling routing."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
from zipfile import ZipFile

import pytest

from homereach.routing import development_inputs as subject
from homereach.routing import preflight
from development_feed_helpers import write_train_feed


ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "project"
    for name in (
        "config/routing_pilot.json", "config/gtfs_snapshot.json",
        "config/routing_development_references.json",
        "docs/evidence/footscray_flinders_access_2026-11-18.opl.txt",
        "docs/evidence/routing_timetable_windows_2026-11-22.json",
    ):
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, target)
    return root


def tree(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() if p.is_file() else None
            for p in root.rglob("*")}


def test_missing_originals_are_blocked_without_creating_workspace(project, tmp_path):
    before = tree(project)
    result = subject.inspect_development_inputs(project, tmp_path)
    assert result["status"] == "blocked"
    assert result["missing_inputs"] == [
        "data/raw/routing/victoria-261001.osm.pbf", "data/raw/transport/gtfs.zip"]
    assert result["temporary_workspace_created"] is False
    assert result["temporary_workspace_removed"] is True
    assert result["development_inputs_verified"] is False
    assert result["routing_ready"] is False
    assert result["production_correction"] is False
    assert result["journeys_computed"] == 0
    assert result["protected_inputs_unchanged"] is True
    assert tree(project) == before


def test_manifest_cannot_promote_provisional_access_to_verified(project, tmp_path):
    path = project / "config/routing_development_references.json"
    value = json.loads(path.read_text())
    value["validation"]["public_access_at_service_time_verified"] = True
    path.write_text(json.dumps(value))
    result = subject.inspect_development_inputs(project, tmp_path)
    assert result["status"] == "failed"
    assert "reference manifest fingerprint" in " ".join(result["errors"])
    assert result["development_inputs_verified"] is False


def test_canonical_text_crlf_is_allowed_but_raw_hashes_are_recorded(project, tmp_path):
    for name in ("config/routing_development_references.json",
                 "docs/evidence/footscray_flinders_access_2026-11-18.opl.txt"):
        path = project / name
        path.write_bytes(path.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    result = subject.inspect_development_inputs(project, tmp_path)
    assert result["status"] == "blocked"
    ref = result["reference_binding"]
    assert ref["canonical_lf_sha256"] == subject.REFERENCES_SHA256
    assert ref["raw_sha256"] == hashlib.sha256(
        (project / "config/routing_development_references.json").read_bytes()).hexdigest()
    assert ref["raw_sha256"] != ref["canonical_lf_sha256"]
    assert result["osm_evidence"]["pbf_objects_reextracted"] is False


def test_temporary_directory_cannot_be_inside_checkout(project):
    result = subject.inspect_development_inputs(project, project)
    assert result["status"] == "failed"
    assert "outside" in " ".join(result["errors"])
    assert result["temporary_workspace_created"] is False


def test_historical_timetable_capture_is_bound_as_prior_evidence(project, tmp_path):
    result = subject.inspect_development_inputs(project, tmp_path)
    prior = result["historical_timetable_audit"]
    assert prior["execution_repeated"] is False
    assert prior["raw_sha256"] == "eea15e02ba4b255939a4be7c20954323d43436e629bd53218a4f60bf13a2ab49"
    assert prior["train_source_rows"] == 688380
    assert prior["train_active_rows"] == 49389
    assert prior["train_maximum_time_seconds"] == 100140
    # Actual original bytes are absent, so prior evidence cannot verify this run.
    assert prior["current_archive_matched"] is False
    assert result["development_inputs_verified"] is False


def install_sources(project, tmp_path, monkeypatch, *, omitted_member=None, transform=None):
    """Substitute only reviewed pins, while exercising real byte checks and IO."""
    inner = tmp_path / "source_train.zip"
    snapshot = write_train_feed(inner, transform)
    archive = project / "data/raw/transport/gtfs.zip"
    archive.parent.mkdir(parents=True)
    with ZipFile(archive, "w") as outer:
        for member in snapshot["outer_members"]:
            if member != omitted_member:
                outer.writestr(member, inner.read_bytes() if member == subject.FEED_MEMBER else b"unused feed preserved")
    snapshot["sha256"] = hashlib.sha256(archive.read_bytes()).hexdigest()
    (project / "config/gtfs_snapshot.json").write_text(json.dumps(snapshot), encoding="utf-8")
    # The original snapshot loader pins one large historical dataset. Only that
    # expected-data boundary changes; paths/calendars/actual hashes stay real.
    monkeypatch.setattr(preflight, "load_transport_snapshot", lambda path: json.loads(path.read_text()))
    manifest_path = project / subject.REFERENCES_PATH
    manifest = json.loads(manifest_path.read_text())
    street = project / manifest["osm_source"]["path"]
    street.parent.mkdir(parents=True)
    street.write_bytes(b"fictional PBF bytes; contents are deliberately not parsed\x00\xff")
    manifest["osm_source"].update(size_bytes=street.stat().st_size,
                                  sha256=hashlib.sha256(street.read_bytes()).hexdigest())
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    monkeypatch.setattr(subject, "REFERENCES_SHA256", hashlib.sha256(manifest_path.read_bytes()).hexdigest())
    audit_path = project / subject.TIMETABLE_PATH
    audit = json.loads(audit_path.read_text())
    audit.update(actual_sha256=snapshot["sha256"], expected_sha256=snapshot["sha256"])
    audit["feeds"][0].update(rows_scanned=11, active_rows_scanned=7,
                             active_trip_records=3, defined_trip_records=5,
                             minimum_time_seconds=24900)
    audit_path.write_text(json.dumps(audit), encoding="utf-8")
    monkeypatch.setattr(subject, "TIMETABLE_SHA256", hashlib.sha256(audit_path.read_bytes()).hexdigest())
    return street, archive, inner


def test_stages_complete_exact_inputs_and_finalizes_only_after_context_exit(project, tmp_path, monkeypatch):
    street, archive, inner = install_sources(project, tmp_path, monkeypatch)
    before = tree(project)
    report = {}
    with subject.prepare_development_inputs(project, tmp_path, report=report) as prepared:
        work = prepared.street_path.parent
        assert prepared.street_path.read_bytes() == street.read_bytes()
        assert prepared.gtfs_path.read_bytes() == inner.read_bytes()
        assert prepared.report is report
        assert report["preparation_complete"] is True
        assert report["development_inputs_verified"] is False
        assert report["status"] != "passed"
        assert report["train_feed"]["service"]["source_trip_records"] == 5
        assert report["train_feed"]["service"]["active_trip_records"] == 3
        assert report["source_transformations"] == []
    assert not work.exists()
    assert report["status"] == "passed"
    assert report["development_inputs_verified"] is True
    assert report["staged_inputs_unchanged"] is True
    assert report["protected_inputs_unchanged"] is True
    assert report["source_files_unchanged"] is True
    assert report["temporary_workspace_removed"] is True
    assert report["historical_timetable_audit"]["current_archive_matched"] is True
    assert report["historical_timetable_audit"]["execution_repeated"] is False
    assert report["osm_evidence"]["pbf_objects_reextracted"] is False
    assert report["routing_ready"] is False
    assert report["journeys_computed"] == 0
    assert report["native_engine_started"] is False
    assert report["historical_inventory_reconciliation"] == {
        "matched": True, "compared_values": {"source_rows": 11, "active_rows": 7,
        "defined_trips": 5, "minimum_time_seconds": 24900, "maximum_time_seconds": 100140},
        "ordered_chronology_revalidated": False}
    assert tree(project) == before


@pytest.mark.parametrize("kind", ["osm", "gtfs"])
def test_changed_original_bytes_are_rejected_before_staging(project, tmp_path, monkeypatch, kind):
    street, archive, _ = install_sources(project, tmp_path, monkeypatch)
    target = street if kind == "osm" else archive
    original = target.read_bytes()
    target.write_bytes(bytes([original[0] ^ 1]) + original[1:])
    report = subject.inspect_development_inputs(project, tmp_path)
    assert report["status"] == "failed"
    assert report["temporary_workspace_created"] is False
    assert f"Original {kind} fingerprint" in " ".join(report["errors"])


def test_changed_pbf_size_is_rejected(project, tmp_path, monkeypatch):
    street, _, _ = install_sources(project, tmp_path, monkeypatch)
    street.write_bytes(street.read_bytes() + b"extra")
    report = subject.inspect_development_inputs(project, tmp_path)
    assert report["status"] == "failed"
    assert "size" in " ".join(report["errors"])


def test_no_outer_member_can_be_discarded_even_when_not_selected(project, tmp_path, monkeypatch):
    install_sources(project, tmp_path, monkeypatch, omitted_member="4/google_transit.zip")
    report = subject.inspect_development_inputs(project, tmp_path)
    assert report["status"] == "failed"
    assert "outer archive inventory" in " ".join(report["errors"])
    assert report["temporary_workspace_removed"] is True


@pytest.mark.parametrize("target", ["staged", "original", "config", "canonical_newlines"])
def test_final_rechecks_detect_changes_and_cleanup(project, tmp_path, monkeypatch, target):
    street, _, _ = install_sources(project, tmp_path, monkeypatch)
    report = {}
    with pytest.raises(ValueError, match="preservation"):
        with subject.prepare_development_inputs(project, tmp_path, report=report) as prepared:
            work = prepared.street_path.parent
            if target == "staged":
                path = prepared.gtfs_path
            elif target == "original":
                path = street
            else:
                path = project / subject.REFERENCES_PATH
            if target == "canonical_newlines":
                path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
            else:
                path.write_bytes(path.read_bytes() + b"changed")
    assert not work.exists()
    assert report["status"] == "failed"
    assert report["development_inputs_verified"] is False
    assert report["staged_inputs_unchanged" if target == "staged" else "protected_inputs_unchanged"] is False


def test_consumer_failure_does_not_reuse_old_pass_and_still_checks_sources(project, tmp_path, monkeypatch):
    install_sources(project, tmp_path, monkeypatch)
    report = {"status": "passed", "development_inputs_verified": True, "routing_ready": True}
    with pytest.raises(RuntimeError, match="consumer failed"):
        with subject.prepare_development_inputs(project, tmp_path, report=report) as prepared:
            work = prepared.street_path.parent
            raise RuntimeError("consumer failed")
    assert not work.exists()
    assert report["status"] == "failed"
    assert report["development_inputs_verified"] is False
    assert report["routing_ready"] is False
    assert report["protected_inputs_unchanged"] is True
    assert report["staged_inputs_unchanged"] is True


def test_original_read_failure_during_final_recheck_is_not_claimed_unchanged(project, tmp_path, monkeypatch):
    street, _, _ = install_sources(project, tmp_path, monkeypatch)
    report = {}
    original_hash = subject.sha256_file
    with pytest.raises(ValueError, match="preservation"):
        with subject.prepare_development_inputs(project, tmp_path, report=report):
            def failing_hash(path):
                if path == street:
                    raise PermissionError("deliberate final read failure")
                return original_hash(path)
            monkeypatch.setattr(subject, "sha256_file", failing_hash)
    assert report["status"] == "failed"
    assert report["protected_inputs_unchanged"] is None
    assert report["temporary_workspace_removed"] is True


def test_missing_input_cli_keeps_json_separate_and_returns_two(project, tmp_path):
    result = subprocess.run([sys.executable, "-B", str(ROOT / "scripts/check_routing_development_inputs.py"),
                             "--project-root", str(project), "--work-root", str(tmp_path), "--json"],
                            capture_output=True, text=True, check=False)
    assert result.returncode == 2
    report = json.loads(result.stdout)
    assert report["status"] == "blocked"
    assert report["journeys_computed"] == 0


def test_real_default_manifest_requires_no_native_or_network_imports(project, tmp_path, monkeypatch):
    import builtins
    import socket

    original_import = builtins.__import__

    def guarded(name, *args, **kwargs):
        assert name.split(".")[0] not in {"r5py", "jpype", "geopandas", "pyogrio"}
        return original_import(name, *args, **kwargs)

    def forbidden(*args, **kwargs):
        raise AssertionError("No network or archive extraction in development preparation.")

    monkeypatch.setattr(builtins, "__import__", guarded)
    monkeypatch.setattr(socket, "create_connection", forbidden)
    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(ZipFile, "extract", forbidden)
    monkeypatch.setattr(ZipFile, "extractall", forbidden)
    assert subject.inspect_development_inputs(project, tmp_path)["status"] == "blocked"


def test_referenced_snapshot_is_protected_even_at_a_different_safe_path(project, tmp_path, monkeypatch):
    install_sources(project, tmp_path, monkeypatch)
    original = project / "config/gtfs_snapshot.json"
    alternate = project / "config/alternate_snapshot.json"
    original.rename(alternate)
    pilot_path = project / "config/routing_pilot.json"
    pilot = json.loads(pilot_path.read_text())
    pilot["gtfs_snapshot_path"] = "config/alternate_snapshot.json"
    pilot_path.write_text(json.dumps(pilot))
    report = {}
    with pytest.raises(ValueError, match="preservation"):
        with subject.prepare_development_inputs(project, tmp_path, report=report):
            assert report["configurations"]["snapshot"]["path"] == "config/alternate_snapshot.json"
            assert report["configurations"]["snapshot"]["raw_sha256"] == hashlib.sha256(alternate.read_bytes()).hexdigest()
            alternate.write_bytes(alternate.read_bytes() + b"\n")
    assert report["protected_inputs_unchanged"] is False
    assert report["development_inputs_verified"] is False


def test_malformed_csv_has_a_failed_report_and_removes_temporary_copy(project, tmp_path, monkeypatch):
    def malformed(tables):
        tables["pathways.txt"] = b'pathway_id,from_stop_id\n"unterminated quote\n'
    install_sources(project, tmp_path, monkeypatch, transform=malformed)
    before = tree(project)
    report = subject.inspect_development_inputs(project, tmp_path)
    assert report["status"] == "failed"
    assert "unexpected end of data" in " ".join(report["errors"])
    assert report["temporary_workspace_removed"] is True
    assert report["staged_inputs_unchanged"] is True
    assert tree(project) == before


def test_cleanup_failure_cannot_be_reported_as_a_pass(project, tmp_path, monkeypatch):
    install_sources(project, tmp_path, monkeypatch)
    real_temporary = subject.tempfile.TemporaryDirectory
    retained = []

    class FailingCleanup:
        def __init__(self, *args, **kwargs):
            self.temporary = real_temporary(*args, **kwargs)
            retained.append(self.temporary)

        def __enter__(self):
            return self.temporary.__enter__()

        def __exit__(self, *args):
            raise PermissionError("deliberate cleanup failure")

    monkeypatch.setattr(subject.tempfile, "TemporaryDirectory", FailingCleanup)
    try:
        report = subject.inspect_development_inputs(project, tmp_path)
        assert report["status"] == "failed"
        assert report["development_inputs_verified"] is False
        assert report["temporary_workspace_removed"] is False
        assert report["protected_inputs_unchanged"] is True
        assert report["staged_inputs_unchanged"] is True
        assert "cleanup" in " ".join(report["errors"])
    finally:
        for temporary in retained:
            temporary.cleanup()


def test_fresh_inventory_cannot_contradict_reused_timetable_evidence(project, tmp_path, monkeypatch):
    install_sources(project, tmp_path, monkeypatch)
    prior_path = project / subject.TIMETABLE_PATH
    prior = json.loads(prior_path.read_text())
    prior["feeds"][0]["maximum_time_seconds"] = 100141
    prior_path.write_text(json.dumps(prior))
    monkeypatch.setattr(subject, "TIMETABLE_SHA256", hashlib.sha256(prior_path.read_bytes()).hexdigest())
    report = subject.inspect_development_inputs(project, tmp_path)
    assert report["status"] == "failed"
    assert "Fresh train inventory differs" in " ".join(report["errors"])
    assert report["development_inputs_verified"] is False
    assert report["temporary_workspace_removed"] is True


def test_unreadable_cleanup_probe_does_not_skip_original_rechecks(project, tmp_path, monkeypatch):
    street, _, _ = install_sources(project, tmp_path, monkeypatch)
    original_exists = Path.exists
    report = {}
    with pytest.raises(ValueError, match="preservation"):
        with subject.prepare_development_inputs(project, tmp_path, report=report) as prepared:
            owned = prepared.street_path.parent
            street.write_bytes(street.read_bytes() + b"changed")

            def unreadable(path):
                if path == owned:
                    raise PermissionError("deliberate cleanup probe error")
                return original_exists(path)

            monkeypatch.setattr(Path, "exists", unreadable)
    assert report["status"] == "failed"
    assert report["temporary_workspace_removed"] is None
    assert report["protected_inputs_unchanged"] is False
    assert report["source_files_unchanged"] is True
    assert report["development_inputs_verified"] is False
    assert original_exists(owned) is False


def test_raw_source_symlink_cannot_escape_project(project, tmp_path, monkeypatch):
    street, _, _ = install_sources(project, tmp_path, monkeypatch)
    outside = tmp_path / "outside.pbf"
    street.rename(outside)
    try:
        street.symlink_to(outside)
    except OSError:
        pytest.skip("The test host cannot create symbolic links.")
    report = subject.inspect_development_inputs(project, tmp_path)
    assert report["status"] == "failed"
    assert "outside" in " ".join(report["errors"])
    assert report["temporary_workspace_created"] is False
