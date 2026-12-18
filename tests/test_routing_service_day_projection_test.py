"""Protect the projection CLI's source copies and parent-owned evidence binding."""
from __future__ import annotations

from copy import deepcopy
import hashlib
import importlib
import json
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def parent(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    return importlib.import_module("run_routing_service_day_projection_test")


@pytest.fixture
def staged(parent, tmp_path):
    names = parent._write_fixtures(tmp_path)
    audits = json.loads((tmp_path / "projections.json").read_text(encoding="utf-8"))
    hashes = {name: hashlib.sha256((tmp_path / name).read_bytes()).hexdigest() for name in names}
    return {"status": "passed", "problems": [], "projections": audits,
            "fixture_sha256": hashes}


def test_staging_preserves_each_source_and_retains_separate_derived_bytes(parent, staged, tmp_path):
    assert len(staged["fixture_sha256"]) == 19
    assert len(staged["projections"]) == 9
    assert parent._check_staged_projection_evidence(staged) == []
    for item in parent.projection.SOURCE_FIXTURES:
        source, derived = tmp_path / item["source_name"], tmp_path / item["projected_name"]
        assert source.read_bytes() != derived.read_bytes()
        _, replay = parent.projection.prepare_projection(
            source, fixture_kind=item["fixture_kind"], case_id=item["case_id"])
        assert replay == staged["projections"][item["key"]]


def test_staging_refuses_to_replace_a_callers_source(parent, tmp_path):
    first = tmp_path / parent.projection.SOURCE_FIXTURES[0]["source_name"]
    first.write_bytes(b"caller-owned source")
    with pytest.raises(FileExistsError):
        parent._write_fixtures(tmp_path)
    assert first.read_bytes() == b"caller-owned source"
    assert sorted(tmp_path.iterdir()) == [first]


@pytest.mark.parametrize("field", ["source_sha256", "projected_sha256"])
def test_child_mapping_cannot_disagree_with_parent_staged_hashes(parent, staged, field):
    staged["projections"]["mixed_day_transfer"][field] = "0" * 64
    assert parent._check_staged_projection_evidence(staged)


@pytest.mark.parametrize("missing", ["projections", "fixture_sha256"])
def test_absent_parent_binding_cannot_be_accepted(parent, staged, missing):
    del staged[missing]
    assert parent._check_staged_projection_evidence(staged)


def test_inspection_fails_if_child_fingerprint_is_forged(parent, staged, monkeypatch, tmp_path):
    staged["projections"]["service_day"]["projected_sha256"] = "0" * 64
    monkeypatch.setattr(parent.runner, "inspect_diagnostic", lambda *a, **k: deepcopy(staged))
    result = parent.inspect_service_day_projection(tmp_path / "engine.jar", tmp_path)
    assert result["status"] == "failed"
    assert result["projection_input_fingerprints_verified"] is False
    assert result["problems"]


def test_inspection_passes_only_after_binding_and_uses_fixed_scope(parent, staged, monkeypatch, tmp_path):
    def lifecycle(jar, work_root, **kwargs):
        assert kwargs["metadata"]["date_service_projection_used"] is True
        assert kwargs["metadata"]["production_correction"] is False
        assert len(kwargs["metadata"]["case_definitions"]) == 20
        assert kwargs["fixture_writer"] is parent._write_fixtures
        assert kwargs["source_hashes"] is parent._source_hashes
        assert kwargs["execute_worker"] is parent.run_worker
        return deepcopy(staged)

    monkeypatch.setattr(parent.runner, "inspect_diagnostic", lifecycle)
    result = parent.inspect_service_day_projection(tmp_path / "engine.jar", tmp_path)
    assert result["status"] == "passed"
    assert result["projection_input_fingerprints_verified"] is True
    assert result["problems"] == []


def test_runtime_block_is_preserved_without_claiming_projection_verification(parent, monkeypatch, tmp_path):
    blocked = {"status": "blocked", "problems": ["Missing reviewed engine."]}
    monkeypatch.setattr(parent.runner, "inspect_diagnostic", lambda *a, **k: deepcopy(blocked))
    assert parent.inspect_service_day_projection(tmp_path / "missing.jar", tmp_path) == blocked


@pytest.mark.parametrize("status,code", [("passed", 0), ("failed", 1), ("blocked", 2)])
def test_json_cli_preserves_report_and_exit_status(parent, monkeypatch, capsys, status, code):
    report = {"status": status, "problems": [], "routing_ready": False}
    monkeypatch.setattr(parent, "inspect_service_day_projection", lambda *a: deepcopy(report))
    assert parent.main(["--jar", "reviewed.jar", "--work-root", "outside", "--json"]) == code
    assert json.loads(capsys.readouterr().out) == report
