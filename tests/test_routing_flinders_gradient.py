"""Grade arithmetic, geometry, sampling sensitivity and limits on use."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import check_routing_flinders_gradient as cli
import routing_flinders_gradient as model

REPORT = ROOT / "docs/evidence/routing_flinders_gradient_2026-12-24.json"


@pytest.fixture(scope="module")
def inputs():
    return cli.inputs()


@pytest.fixture(scope="module")
def result(inputs):
    return cli.calculate(*inputs)


def test_data_check_does_not_promote_a_grade_or_route(result):
    assert result["status"] == "passed" and result["research_only"]
    assert result["walk_grade_percent"] is result["section_endpoints"] is result["trip_seconds"] is None
    assert result["physical_review"] == "partial" and not result["continuous_access_verified"]
    assert not result["eligible_for_estimates"] and not result["routing_ready"]


def test_section_must_fit_inside_the_asset(result):
    sweep = result["sweep"]
    assert sweep["first_start_mm"] == 5055 and sweep["last_start_mm"] == 48650 - 20080
    assert sweep["placements"] == 43595 - 20080 + 1
    assert sweep["distinct_cell_pairs"] == 606


def test_report_bytes_outside_repository(tmp_path):
    raw = subprocess.check_output([sys.executable, "-I", "-B", cli.__file__, "--json"], cwd=tmp_path)
    assert raw == REPORT.read_bytes()


def test_full_asset_query_adds_no_new_segment(result):
    data = result["asset"]
    assert (data["id"], data["records"], data["polygons"], data["missing_polygons"]) == (1388660, 24, 21, 3)
    assert data["distinct_measurements"] == 1
    assert (data["high_m"], data["low_m"], data["distance_m"]) == (9.43, 7.75, 20.08)
    assert round(100 * (9.43 - 7.75) / 20.08, 2) == data["percent"] == 8.37


def test_exact_limits_and_no_double_counting(inputs):
    groups = model.placements(*inputs[:2])
    assert groups[0][0] == 5055 and groups[-1][1] == 28570
    assert all(a[1] + 1 == b[0] for a, b in zip(groups, groups[1:]))
    assert len({(a, b) for _, _, a, b in groups}) == len(groups)
    assert sum(hi - lo + 1 for lo, hi, _, _ in groups) == 23516


def test_sensitivity_includes_negative_results_and_both_height_checks(result):
    windows = result["sweep"]["windows"]
    assert [r["width_px"] for r in windows] == [1, 3, 5, 7, 9, 11]
    assert [len(r["matching_pairs"]) for r in windows] == [0, 0, 0, 1, 1, 0]
    assert [r["numeric_level_pair_matches"] for r in windows] == [0] * 6
    seven, nine = (r["matching_pairs"][0] for r in windows[3:5])
    assert (seven["first_start_mm"], seven["last_start_mm"]) == (28455, 28460)
    assert (nine["first_start_mm"], nine["last_start_mm"]) == (28505, 28551)
    for item in (seven, nine):
        assert item["first_end_mm"] - item["first_start_mm"] == 20080
        assert item["last_end_mm"] - item["last_start_mm"] == 20080
        assert item["last_end_mm"] < 48650
        assert round(100 * (item["start_surface_m"] - item["end_surface_m"]) / 20.08, 2) == 8.37


def test_do_not_use_the_chord_or_pick_the_closest_percentage(result):
    data = result["terminal"]
    assert data["chord_mm"] == 18699 < data["end_mm"] - data["start_mm"] == 20080
    assert data["start_mm"] == 28570 and data["after_outline_mm"] == 724
    offsets = {(r["east_mm"], r["north_mm"]): r["apparent_percent"] for r in data["shifts"]}
    assert set(offsets) == {(i, j) for i in (-500, 0, 500) for j in (-500, 0, 500)}
    assert (min(offsets.values()), offsets[0, 0], max(offsets.values())) == (6.48, 8.05, 34.49)


def test_nearby_points_include_multiple_heights_and_stay_separate(result):
    rows = {r["from_gate_mm"]: r for r in result["samples"]}
    assert (rows[28570]["points"], rows[28570]["las_span_m"]) == (42, 5.9)
    assert (rows[30000]["points"], rows[30000]["las_span_m"]) == (11, 0.06)
    assert rows[48650]["las_span_m"] == 0.26
    assert result["las_height_reference_conflict"] and not result["ground_surface_identified"]
    assert result["threshold_height_mm"] is result["crossfall_percent"] is None
    for key in ("physical_access_verified", "step_free_access_verified", "paid_access_verified",
                "level_continuity_verified", "wide_lane_identity_verified", "historical_operations_verified",
                "production_correction"):
        assert result[key] is False
    assert result["passenger_estimates_published"] == 0


@pytest.mark.parametrize("key,value", [("gradepc", 8.36), ("mcc_id", 1388662), ("distance", 0), ("rlmin", 7.5)])
def test_unmapped_rows_still_need_consistent_numbers(inputs, key, value):
    data, _, city, source = deepcopy(inputs)
    source["asset"]["without_shape"][0][key] = value
    with pytest.raises(ValueError, match="Contradictory"):
        model.asset_review(data, city, source["asset"])


@pytest.mark.parametrize("at", [-1, 48651])
def test_no_interpolation_outside_walk(inputs, at):
    with pytest.raises(ValueError, match="beyond"):
        model.trace(*inputs[:2])(at)


def test_missing_and_duplicate_pixels_fail_closed(inputs):
    data, nodes, _, source = deepcopy(inputs)
    runs = source["raster"]
    with pytest.raises(ValueError, match="Duplicate"):
        model.raster_values(runs + [runs[0]], data, nodes)
    with pytest.raises(ValueError, match="coverage"):
        model.raster_values(runs[1:], data, nodes)


@pytest.mark.parametrize("field", ["header_height", "catalogue_height", "horizontal"])
def test_datum_conflict_cannot_be_silently_edited(inputs, field):
    data, nodes, _, source = deepcopy(inputs)
    source["las"][field] = "unknown"
    with pytest.raises(ValueError, match="vertical reference"):
        model.profile(data, nodes, {}, source["las"])


def test_point_class_needs_reassessment(inputs):
    data, nodes, _, source = deepcopy(inputs)
    source["las"]["points"][0][-1] = 2
    with pytest.raises(ValueError, match="classifications"):
        model.profile(data, nodes, {}, source["las"])


def test_median_is_local_and_ignores_an_isolated_spike():
    values = {(x, y): 9_000_000 for x in range(3) for y in range(3)}
    values[1, 1] = 16_000_000
    assert model.height(values, (1, 1), 1) == 16
    assert model.height(values, (1, 1), 3) == 9


def test_numeric_match_can_run_either_way():
    values = {(i, j): 7_750_000 if i < 20 else 9_430_000 for i in range(42) for j in range(12)}
    asset = dict(distance_m=20.08, percent=8.37, low_m=7.75, high_m=9.43)
    rows = model.sweep([(0, 4, (6, 6), (30, 6)), (5, 5, (30, 6), (6, 6))], values, asset)
    assert rows["placements"] == 6
    assert all(r["numeric_level_pair_matches"] == len(r["matching_pairs"]) == 2 for r in rows["windows"])


@pytest.mark.parametrize("filename", ["CITY", "PRIOR"])
def test_reject_modified_offline_files(tmp_path, monkeypatch, filename):
    path = tmp_path / "changed.json"
    path.write_bytes(getattr(cli, filename).read_bytes() + b" ")
    monkeypatch.setattr(cli, filename, path)
    with pytest.raises(ValueError, match="Changed evidence"):
        cli.inputs()


@pytest.mark.parametrize("argument", ["--asset", "--las", "--dsm"])
def test_invalid_raw_inputs_do_not_yield_a_grade(tmp_path, argument):
    path = tmp_path / "broken"
    path.write_bytes(b'{"total_count":24,"results":[]}')
    proc = subprocess.run([sys.executable, "-B", "-I", cli.__file__, argument, str(path), "--json"],
                          capture_output=True, cwd=tmp_path)
    report = json.loads(proc.stdout)
    assert proc.returncode == 1 and report["status"] == "failed"
    assert report["walk_grade_percent"] is None and not report["routing_ready"]


def test_missing_tile_is_blocked(tmp_path):
    proc = subprocess.run([sys.executable, "-B", "-I", cli.__file__, "--las", "missing.las", "--json"],
                          capture_output=True, cwd=tmp_path)
    assert proc.returncode == 2 and json.loads(proc.stdout)["status"] == "blocked"
