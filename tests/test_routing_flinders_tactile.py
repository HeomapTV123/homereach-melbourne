"""Photo positions, map topology and service-day permission are separate questions."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys

import pytest
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import check_routing_flinders_tactile as cli
import routing_flinders_tactile as study
import routing_flinders_tour as tour

REPORT = ROOT / "docs/evidence/routing_flinders_tactile_2026-12-25.json"


@pytest.fixture(scope="module")
def inputs():
    return cli.inputs()


@pytest.fixture(scope="module")
def result(inputs):
    return cli.calculate(*inputs)


def test_landing_and_opposite_views(result):
    assert result["li5_upper_doors_visible_in_tour"]
    assert result["tour"]["view_order"][:3] == ["P9-16", "C14", "C15"]
    assert result["tour"]["view_order"][-2:] == ["C36", "C31"]
    assert len(result["tour"]["wide_markers"]) == 11
    assert result["tour"]["scene_count"] == 22
    assert result["tour"]["capture_date"] is None
    assert result["gate"]["gap_from_atms"] == 7
    assert result["gate"]["manual_strip_gap_from_atms"] == [7, 7]
    a, b = result["gate"]["views"]
    assert (a["scene"], a["face"], a["marker"]) == ("C20", 3, 32937)
    assert (b["scene"], b["face"], b["marker"]) == ("C37", 1, 29420)
    assert a["lamp_bracket_px"] == [1047.2, 1133.4]
    assert b["lamp_bracket_px"] == [1215.8, 1146.8]
    assert a["marker_xy"][0] == pytest.approx(1059, abs=1)
    assert b["marker_xy"][0] == pytest.approx(1210, abs=1)
    for v in (a, b):
        assert v["gaps_by_threshold"] == [7, 7, 7]
        assert v["stress"]["trials_per_shift"] == 19683
        assert v["stress"]["unique_wins_1px"] == 19683
        assert 0 < v["stress"]["unique_wins_2px"] < 19683


def test_corridor_fork(result):
    direct, clocks = result["corridors"]
    assert (direct["target"], direct["shared_gate"], direct["sequences"]) == (13316343402, 6738695240, 144)
    assert (clocks["target"], clocks["shared_gate"], clocks["sequences"]) == (13293687371, 6738750072, 192)
    assert (direct["shortest_mm"], clocks["shortest_mm"]) == (80254, 93235)
    assert direct["shortest_lift_joins"] == ["LI5", "LI4", "LI3"]
    assert clocks["shortest_lift_joins"] == ["LI5", "LI4", "LI3", "LI2"]
    assert [row["sequences_via_all_four_in_order"] for row in result["corridors"]] == [12, 24]
    assert clocks["beyond_gate"] == [4714436860, 13293687371]
    assert result["unpaid_connection_to_sen2"] is False


def test_research_only(result):
    assert result["physical_review"] == "partial"
    assert result["research_only"] and result["passenger_estimates_published"] == 0
    for k in ("gate_node", "clear_width_mm", "outbound_on_service_date", "trip_seconds"):
        assert result[k] is None
    for k in ("continuous_access_verified", "tactile_continuity_verified", "li5_upper_landing_verified",
              "wide_lane_identity_verified", "historical_operations_verified", "step_free_access_verified",
              "physical_access_verified", "routing_ready", "production_correction", "eligible_for_estimates",
              "feed_levels_changed", "paid_access_verified"):
        assert result[k] is False


def test_offline_replay_from_another_directory(tmp_path):
    out = subprocess.check_output([sys.executable, "-I", "-B", cli.__file__, "--json"], cwd=tmp_path)
    assert out == REPORT.read_bytes()
    assert json.loads(out)["status"] == "passed"


@pytest.mark.parametrize("h,v,which", [
    (0, 0, 0), (90, 0, 1), (-180, 0, 2), (-90, 0, 3), (0, -90, 4), (0, 90, 5),
])
def test_cardinal_views(h, v, which):
    assert study.cube_position(h, v) == (which, [1024.0, 1024.0])


def test_cube_orientation():
    # East is right of centre. On the downward face the front is at the top.
    assert study.cube_position(30, 0) == (0, [1615.2, 1024.0])
    assert study.cube_position(0, 60) == (5, [1024.0, 432.8])
    assert study.cube_position(90, 60) == (5, [1615.2, 1024.0])
    assert study.cube_position(-120, 30) == (3, [432.8, 1706.7])


@pytest.mark.parametrize("angle", [(181, 0), (0, -91), (float("nan"), 0), (0, float("inf"))])
def test_invalid_angles(angle):
    with pytest.raises(ValueError):
        study.cube_position(*angle)


def test_indicator_order_and_colour_controls():
    # Nine three-pixel runs. Exclude white, isolated bright pixels and dim LEDs.
    rgb = np.zeros((6, 110, 3), dtype=np.uint8)
    for x in range(10, 100, 10):
        rgb[1:4, x - 1:x + 2, 1] = 246
    rgb[:, 1] = 240
    rgb[1, 5, 1] = 249
    rgb[2:5, 102, 1] = 126
    expected = list(range(100, 1000, 100))
    assert tour.lamp_centres(rgb, "green", 154) == expected
    assert tour.lamp_centres(rgb[:, :, [1, 0, 2]], "red", 154) == expected[::-1]
    with pytest.raises(ValueError):
        tour.lamp_centres(rgb, "red", 154)
    with pytest.raises(ValueError):
        tour.lamp_centres(rgb, "green", 100)


def test_projective_invariance_and_no_end_extrapolation():
    line = [0, 1, 2, 3, 4, 5, 7, 8, 9]
    # Uniform spacing away from the central change, then a perspective transform.
    before = study.ratios(line)
    assert before[:3] == pytest.approx([4 / 3] * 3)
    assert before[4] == pytest.approx(9 / 8)
    assert study.ratios([(500 - 13 * x) / (3 + x) for x in line]) == pytest.approx(before)
    assert study.gap([100 * x for x in line], 2) == 7
    assert study.gap([1800 - 100 * x for x in line], 1) == 6
    with pytest.raises(ValueError, match="unique"):
        study.gap(list(range(0, 900, 100)), 2)


def test_marker_selection_and_sensitivity(result):
    gate = result["gate"]
    assert gate["thresholds"] == [132, 154, 176]
    assert [row["stress"]["unique_wins_2px"] for row in gate["views"]] == [19671, 18519]
    assert [item["marker"] for item in result["tour"]["wide_markers"] if item["scene"] == "C20"] == [
        15774, 15775, 32937]
    assert result["tour"]["face_count"] == 49 and not result["tour"]["links_used_as_walks"]
    assert result["arch_marker"] is None and gate["operator_lane_id"] is None
    assert gate["inferred_width_mm"] is None and not gate["continuous_view_through_gate"]


@pytest.mark.parametrize("issue", [
    "date", "missing_face", "missing_return", "wrong_floor", "missing_label", "other_gate",
    "wrong_angle", "mirrored", "added_light", "drift", "reused_image",
])
def test_damaged_or_misassigned_views(inputs, issue):
    source = deepcopy(inputs[1])
    scenes = source["scenes"]
    if issue == "date":
        source["capture_date"] = "2026-10-13"
    elif issue == "missing_face":
        del scenes["C14"]["faces"]["5"]
    elif issue == "missing_return":
        scenes["P9-16"]["links"].remove("C14")
    elif issue == "wrong_floor":
        scenes["C14"]["markers"]["2109"][0] = "To Concourse"
    elif issue == "missing_label":
        del scenes["C37"]["markers"]["29423"]
    elif issue == "other_gate":
        scenes["C20"]["markers"]["32937"][1] = -17
    elif issue == "wrong_angle":
        scenes["C20"]["markers"]["32937"][1] = -101
    elif issue == "mirrored":
        source["lamp_x_tenths_px"]["C37"]["132"].reverse()
    elif issue == "added_light":
        source["lamp_x_tenths_px"]["C20"]["154"].append(13400)
    elif issue == "drift":
        source["lamp_x_tenths_px"]["C20"]["176"][5] += 200
    elif issue == "reused_image":
        scenes["C14"]["faces"]["0"] = scenes["C16"]["faces"]["3"]
    with pytest.raises(ValueError):
        study.gate_review(source, study.inventory(source))


def test_missing_arch_cannot_be_filled_by_guesswork(inputs):
    _, _, full, ways, nodes, lifts = inputs
    modified = deepcopy(full)
    modified[1] = {"refs": [4714436860, 13316343402]}
    with pytest.raises(ValueError, match="crossing|gate"):
        study.branches(modified, ways, nodes, lifts)


def test_refuse_prior_gate_assignment(inputs):
    prior = deepcopy(inputs[0])
    prior["order_test"]["confirmed_assignment"] = [1, 2, 3]
    with pytest.raises(ValueError):
        cli.calculate(prior, *inputs[1:])


@pytest.mark.parametrize("write,code", [(False, 2), (True, 1)])
def test_raw_tour_is_optional_but_cannot_silently_fall_back(tmp_path, write, code):
    if write:
        (tmp_path / "index.xml").write_bytes(b"<changed/>")
    run = subprocess.run([sys.executable, "-I", "-B", cli.__file__, "--tour-dir", str(tmp_path), "--json"],
                         cwd=tmp_path, stdout=subprocess.PIPE, check=False)
    assert run.returncode == code
    doc = json.loads(run.stdout)
    assert doc["status"] == ("blocked" if code == 2 else "failed")
    assert doc["gate_node"] is None and not doc["continuous_access_verified"]
    assert not doc["routing_ready"] and doc["passenger_estimates_published"] == 0
