"""Dated photos can test a row without certifying an operator lane or a route."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import check_routing_flinders_labels as cli
import routing_flinders_labels as study

REPORT = ROOT / "docs/evidence/routing_flinders_labels_2026-12-25.json"


@pytest.fixture(scope="module")
def inputs():
    return cli.inputs()


@pytest.fixture(scope="module")
def result(inputs):
    return cli.calculate(*inputs)


@pytest.mark.parametrize("ends", [(10, 590), (590, 10)])
def test_recover_exact_perspective_and_predict_held_out_front(ends):
    def x(s):
        return ends[0] + (ends[1] - ends[0]) * 2 * s / (8 + s)

    pts = [0, 1, 2, 4, 5, 8]
    rms, predict = study.fit(pts, [x(s) for s in pts])
    assert rms < 1e-10
    assert predict(3) == pytest.approx(x(3))


@pytest.mark.parametrize("xs", [[1, 2, 3], [1, 1, 4, 6], [1, 5, 4, 8], [1, 2, 3, float("inf")]])
def test_degenerate_comparison(xs):
    with pytest.raises(ValueError):
        study.fit([0, 1, 2, 3], xs)


def test_recover_a_different_hidden_position():
    template = [0, 1, 2, 3, 4, 5, 6, 7.4, 8.4, 9.4]
    fit = study.hidden_panel(template, [20 + 40 * s for i, s in enumerate(template) if i != 3])
    assert fit["omitted"] == "H4" and fit["historical_x_px"] == pytest.approx(140)


def test_swapping_gaps_can_never_distinguish_the_two_locations(inputs, result):
    prior, data = inputs
    xs = data["photos"]["H110_7078"]["rows"]["to_rail"]
    for name, row in result["long_row"].items():
        positions = prior["sections"]["H1-H10"]["views"][name]["base_fractions"].copy()
        positions[6] = positions[5] + positions[7] - positions[6]
        alternate = study.hidden_panel(positions, xs)
        assert alternate["omitted"] == "H7"
        assert alternate["rms_px_by_omission"]["H7"] == row["rms_px_by_omission"]["H7"]
        assert alternate["historical_x_px"] == row["swapped_x_px"] > row["historical_x_px"] + 30


def test_long_row_and_visibility(result):
    cases = result["long_row"]
    assert {k: v["rms_px_by_omission"]["H7"] for k, v in cases.items()} == {"C20": 3.381, "C37": 2.33}
    assert result["reverse_end_rms_px"] == pytest.approx(1.148)
    for row in cases.values():
        assert row["omitted"] == "H7" and row["margin_px"] > 21
        assert list(row["rms_px_by_omission"]) == [f"H{i}" for i in range(2, 10)]
        assert row["corners"] == [dict(shift_px=d, same_unique_minimum=512, cases=512) for d in (2, 5)]


def test_five_front_group_with_a_post_service_view(result):
    rows = result["five_front_comparison"]
    assert [v["expected"] for v in rows.values()] == ["B1-B5", "M1-M5", "M1-M5"]
    for row in rows.values():
        scores = row["rms_px"]
        assert max(scores[row["expected"]].values()) < 2
        assert row["corners"][0]["all_expected_fits_better"] == 32
        assert row["corners"][1]["all_expected_fits_better"] < 32
    assert rows["dusk_middle"]["rms_px"]["B1-B5"]["C30"] == pytest.approx(6.656)


def test_both_seven_panel_rows_fit_both_inward_photos(result):
    for view in result["seven_front_rms_px"].values():
        assert set(view) == {"C27", "C28"}
        assert all(v["inward"] <= 1.1 and v["reversed"] > 9 for v in view.values())


def test_readable_text_and_calendar_evidence_are_separate(result):
    dates = result["photographs"]
    assert [d["days_from_service"] for d in dates.values()] == [-364, -363, -322, -321, -321, -263, 28]
    assert result["service_date_photos"] == 0 and result["tour_capture_date"] is None
    assert result["complete_readings"]["H111_7954"] == {"EG-140": ["bakery divider"]}
    assert result["repeated_in_one_frame"] == {"H112_8807": {"EG-142": ["left", "right"]}}
    assert set(result["complete_readings"]).isdisjoint({"H110_7078", "H110_7238", "H117_7048"})
    assert result["tour_hotspots"] == {"C20": 32937, "C37": 29420}


def test_no_routing_inference(result):
    assert result["physical_review"] == "partial" and result["research_only"] is True
    assert result["tactile_candidate"] == "H7-H8" and result["archived_fence_offset_m"] == pytest.approx(9.73)
    for k in ("observed_target_code", "official_gate_id", "gate_node", "arch_marker", "second_physical_gate",
              "passable_lane_count", "clear_width_mm", "threshold_mm", "trip_seconds"):
        assert result[k] is None
    for k in ("operator_crosswalk_verified", "dated_boundary_verified", "outbound_on_service_date_verified",
              "wide_lane_identity_verified", "continuous_access_verified", "historical_operations_verified",
              "tactile_continuity_verified", "unpaid_connection_to_sen2_verified", "feed_levels_changed",
              "paid_access_verified", "step_free_access_verified", "routing_ready", "eligible_for_estimates"):
        assert result[k] is False
    assert result["new_edges"] == result["passenger_estimates_published"] == 0


@pytest.mark.parametrize("mutate", [
    lambda p: p.pop("H110_7238"),
    lambda p: p["H110_7078"]["rows"]["to_rail"].pop(),
    lambda p: p["H111_7954"]["rows"]["middle"].reverse(),
    lambda p: p["H111_8202"].update(role="long"),
    lambda p: p["H111_8219"]["labels"][0].update(box=[0, 0, 100, 100]),
    lambda p: p["H112_8807"]["labels"][0].update(box=[0, 1, 1700, 1080]),
    lambda p: p["H112_8807"]["labels"][1].update(read=None),
    lambda p: p["H110_7078"]["labels"][0].update(read="EG-140"),
    lambda p: p["H111_7954"]["labels"][2].update(read="EG-139"),
    lambda p: p["H117_7048"].update(gallery_day="2026-10-13"),
    lambda p: p["H117_7048"].update(gallery_day="2026-10-13", exif_local="2026-10-13T19:36:46"),
])
def test_reassess_altered_observations(inputs, mutate):
    prior, data = deepcopy(inputs)
    mutate(data["photos"])
    with pytest.raises(ValueError):
        cli.calculate(prior, data)


def test_control_or_crosswalk_changed(inputs):
    prior, data = deepcopy(inputs)
    data["tour_controls"]["C27"]["sha256"] = data["tour_controls"]["C28"]["sha256"]
    with pytest.raises(ValueError, match="historical photo"):
        cli.verify_controls(data["tour_controls"])
    with pytest.raises(ValueError, match="operator record"):
        study.photo_review(dict(data, operator_lane_crosswalk="EG-142"), prior["service_date"])


@pytest.mark.parametrize("edit", [dict(official_gate_id=32937), dict(new_edges=1),
                                  dict(wide_lane_identity_verified=True), dict(historical_operations_verified=True)])
def test_prior_changes_require_review(inputs, edit):
    with pytest.raises(ValueError, match="prior access"):
        cli.calculate({**inputs[0], **edit}, inputs[1])


@pytest.mark.parametrize("file", ["PRIOR", "SOURCES"])
def test_pinned_inputs(file, tmp_path, monkeypatch):
    changed = tmp_path / "changed.json"
    changed.write_bytes(getattr(cli, file).read_bytes() + b" ")
    monkeypatch.setattr(cli, file, changed)
    with pytest.raises(ValueError, match="Changed evidence"):
        cli.inputs()


@pytest.mark.parametrize("changed,code,status", [(False, 2, "blocked"), (True, 1, "failed")])
def test_missing_or_changed_original(tmp_path, capfd, changed, code, status):
    if changed:
        (tmp_path / "H110_7078.jpg").write_bytes(b"changed")
    assert cli.main(["--photo-dir", str(tmp_path), "--json"]) == code
    report = json.loads(capfd.readouterr().out)
    assert report["status"] == status and report["official_gate_id"] is None
    assert report["new_edges"] == 0 and not report["routing_ready"]


def test_original_metadata_replay(tmp_path):
    image = pytest.importorskip("PIL.Image")
    exif = image.Exif()
    exif[34665] = {36867: "2026:01:23 18:02:43"}
    photos = {}
    for name in study.PHOTOS:
        path = tmp_path / (name + ".jpg")
        image.new("RGB", (8, 6)).save(path, exif=exif)
        photos[name] = dict(sha256=cli.sha256_file(path), size=[8, 6], exif_local="2026-01-23T18:02:43")
    cli.verify_photos({"photos": photos}, tmp_path)
    photos["H117_7048"]["exif_local"] = "2026-10-13T18:02:43"
    with pytest.raises(ValueError, match="EXIF"):
        cli.verify_photos({"photos": photos}, tmp_path)


def test_snapshot_and_cli_from_another_directory(result, tmp_path):
    assert result == json.loads(REPORT.read_bytes())
    out = subprocess.run([sys.executable, "-B", cli.__file__, "--json"], cwd=tmp_path,
                         capture_output=True, check=True)
    assert out.stdout == REPORT.read_bytes()


def test_display(result, capsys):
    cli.display(result)
    out = capsys.readouterr().out
    assert "EG-142 | left, right" in out and "0 on the service date" in out
    assert "No complete H7-H8 label" in out and "unverified" in out
