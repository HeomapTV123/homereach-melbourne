"""Keep route continuity separate from physical threshold and gradient evidence."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import check_routing_flinders_surface as cli
import routing_flinders_surface as model

REPORT = ROOT / "docs/evidence/routing_flinders_surface_2026-12-24.json"


@pytest.fixture(scope="module")
def inputs():
    return cli.inputs()


@pytest.fixture(scope="module")
def result(inputs):
    return cli.calculate(*inputs)


def test_pinned_result_from_outside_checkout(tmp_path):
    actual = subprocess.check_output([sys.executable, "-I", "-B", cli.__file__, "--json"], cwd=tmp_path)
    assert actual == REPORT.read_bytes()


def test_missing_or_incomplete_council_input(tmp_path):
    for code, status in ((2, "blocked"), (1, "failed")):
        run = subprocess.run([sys.executable, "-I", "-B", cli.__file__, "--json", "--city-dir", str(tmp_path)],
                             capture_output=True, cwd=tmp_path)
        report = json.loads(run.stdout)
        assert run.returncode == code and report["status"] == status
        assert not report["continuous_access_verified"] and not report["routing_ready"]
        (tmp_path / "surface-footpaths.json").write_text('{"total_count":2,"results":[{}]}')


@pytest.mark.parametrize("name", ["MAP", "CITY", "PRIOR"])
def test_pinned_inputs_reject_edits(name, tmp_path, monkeypatch):
    path = tmp_path / "changed.json"
    path.write_bytes(getattr(cli, name).read_bytes() + b" ")
    monkeypatch.setattr(cli, name, path)
    with pytest.raises(ValueError, match="Changed evidence"):
        cli.inputs()


def test_no_access_or_timing_assumptions(result):
    assert result["status"] == "passed" and result["research_only"] and result["physical_review"] == "partial"
    assert result["passenger_estimates_published"] == 0
    for key in ("threshold_height_mm", "kerb_height_mm", "crossfall_percent", "minimum_width_mm",
                "gate_extra_seconds", "trip_seconds"):
        assert result[key] is None
    for key in ("continuous_access_verified", "wide_lane_identity_verified", "level_continuity_verified",
                "historical_operations_verified", "step_free_access_verified", "physical_access_verified",
                "paid_access_verified", "eligible_for_estimates", "production_correction", "routing_ready"):
        assert result[key] is False


def test_count_corridor_tail_and_short_joint_once(result):
    walk = result["walk"]
    assert result["fixed_finish_node"] == walk["nodes"][-1] == 591431019
    lengths = [row["length_mm"] for row in walk["segments"]]
    assert lengths == [5498, 4375, 18137, 20640]
    assert [row["lit"] for row in walk["segments"]] == [None, None, "yes", "no"]
    assert [row["surface"] for row in walk["segments"]] == [None, None, "paving_stones", "paving_stones"]
    assert walk["from_gate_mm"]["13038330043"] - walk["from_gate_mm"]["13293687372"] == 164
    assert sum(lengths) == walk["total_mm"] == 48650
    assert walk["indoor_surface_unknown_mm"] == 9873 and walk["paved_mm"] == 38777


def test_three_different_handoffs(result):
    w = result["walk"]
    assert result["li5_to_sen2_feed_s"] == 84
    assert (w["after_marker_mm"], w["after_projection_mm"], w["paved_mm"]) == (43152, 39825, 38777)
    assert w["feed_projection_mm"] == 8825 and w["feed_lateral_mm"] == 804
    assert w["after_marker_mm"] - w["after_projection_mm"] == w["possible_overlap_mm"] == 3327
    assert w["overlap_correction_s"] is None


def test_do_not_propagate_kerb_or_stairs(result):
    row = result["adjacent"]
    assert row["step_count"] == 9 and not row["stairs_used"]
    assert row["flush_kerb"] not in result["walk"]["nodes"]
    assert not row["kerb_on_walk"] and row["beyond_finish_mm"] == 12079


def test_no_pedestrian_join_from_a_plan_crossing(result):
    row = result["rail_context"]
    assert row["footprint_change_mm"] == 27846 and row["building_node"] != row["plaza_node"]
    assert [rail["from_gate_mm"] for rail in row["rails"]] == [12315, 23839, 27824, 28573, 31541]
    assert row["fence_from_gate_mm"] == 32144 and row["vertical_clearance_mm"] is None
    assert not row["shared_pedestrian_node"] and [x["platform"] for x in row["attachments"]] == ["14", "1"]


def test_only_one_asset_and_no_slope_assignment(result):
    city = result["municipal"]
    assert (city["asset"], city["from_gate_mm"], city["before_marker_mm"]) == (1388660, 5055, 443)
    assert (city["gradient_records"], city["intersecting_fragments"]) == (21, 2)
    assert (city["record_grade_percent"], city["record_height_range_m"], city["record_distance_m"]) == (8.37, 1.68, 20.08)
    assert city["coverage_mm"] == 43595 and city["coverage_mm"] + city["from_gate_mm"] == result["walk"]["total_mm"]
    assert city["walk_grade_percent"] is city["downhill_direction"] is city["grade_applies_to_walk"] is None
    assert (city["tactile_asset"], city["tactile_offset_at_finish_mm"]) == (1506993, 7307)


def test_repeated_fragment_cannot_add_a_second_walk(inputs, result):
    levels, north, streets, city = deepcopy(inputs)
    rows = city["sources"][model.GRADE]["rows"]
    rows.extend(rows[::-1])
    data = cli.calculate(levels, north, streets, city)["municipal"]
    assert data["gradient_records"] == 42
    assert data["coverage_mm"] == result["municipal"]["coverage_mm"] and data["walk_grade_percent"] is None


@pytest.mark.parametrize("key,value", [("distance", 10), ("gradepc", 0), ("deltaz", 35)])
def test_conflicting_fragments_require_review(inputs, key, value):
    levels, north, streets, city = deepcopy(inputs)
    rows = city["sources"][model.GRADE]["rows"]
    next(r for r in rows if r["mcc_id"] == 1388660)[key] = value
    with pytest.raises(ValueError, match="Conflicting gradients"):
        cli.calculate(levels, north, streets, city)


def test_unrelated_steepness_asset_is_excluded(inputs, result):
    levels, north, streets, city = deepcopy(inputs)
    rows = city["sources"][model.GRADE]["rows"]
    next(r for r in rows if r["mcc_id"] == 1388662)["gradepc"] = 100
    assert cli.calculate(levels, north, streets, city) == result


@pytest.mark.parametrize("way,key,value", [
    (model.CORRIDOR, "surface", "concrete"), (model.FIRST, "surface", "gravel"),
    (model.LAST, "incline", "8%"), (model.LOWER_FENCE, "layer", "0"),
    (model.STEPS, "step_count", "8"), (1079190323, "level", "0"),
    (1492421527, "name", "Platform 3"), (292492931, "layer", "1"),
])
def test_changed_surface_or_context(inputs, way, key, value):
    args = deepcopy(inputs)
    args[2][0][way]["tags"][key] = value
    with pytest.raises(ValueError):
        cli.calculate(*args)


def test_fence_needs_both_real_joins(inputs):
    args = deepcopy(inputs)
    args[2][0][1079190324]["refs"][0] = model.STREET
    with pytest.raises(ValueError, match="attachment"):
        cli.calculate(*args)


def test_nearby_unconnected_barrier_must_be_reviewed(inputs):
    source = json.loads(cli.MAP.read_bytes())
    source["within_one_metre"]["999"] = source["nodes"][str(model.KERB)]
    with pytest.raises(ValueError, match="nearby"):
        model.reconcile(source, inputs[2])


@pytest.mark.parametrize("key,value", [("kerb", "raised"), ("tactile_paving", "yes"), ("door", "yes"), ("level", "1")])
def test_new_threshold_evidence_needs_review(inputs, key, value):
    args = deepcopy(inputs)
    args[2][1][model.MARKER]["tags"][key] = value
    with pytest.raises(ValueError, match="threshold"):
        cli.calculate(*args)


def test_short_way_cannot_be_collapsed(inputs):
    args = deepcopy(inputs)
    args[2][0][model.FIRST]["refs"].pop()
    with pytest.raises(ValueError, match="Broken"):
        cli.calculate(*args)
