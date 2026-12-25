"""A historical drawing and camera labels must never identify operating equipment."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import check_routing_flinders_fareline as cli
import routing_flinders_fareline as study

REPORT = ROOT / "docs/evidence/routing_flinders_fareline_2026-12-25.json"


@pytest.fixture(scope="module")
def inputs():
    return cli.inputs()


@pytest.fixture(scope="module")
def result(inputs):
    return cli.calculate(*inputs)


def test_hold_out_third_column_and_check_orientation(result):
    first, other = result["plans"].values()
    assert first["third_error_px"]["C36"] == pytest.approx(0.41, abs=0.01)
    assert first["third_error_px"]["C35"] == pytest.approx(1.79, abs=0.01)
    assert other["third_error_px"]["C36"] == pytest.approx(4.17, abs=0.01)
    assert first["reversed_error_px"] > 150
    assert other["reversed_error_px"] > 150


def test_distinguish_numbering_from_visual_order(result):
    assert result["housing_counts"] == {"H": 14, "M": 5, "B": 5}
    assert len(result["intervals"]) == 23
    assert [k for k, v in result["intervals"].items() if v == "rail"] == ["H10-H11", "H14-M1", "M5-B1"]
    assert result["intervals"]["H7-H8"] == "wide_candidate"
    assert result["official_gate_id"] is None
    assert result["passable_lane_count"] is None
    assert result["new_edges"] == 0 and result["trip_seconds"] is None
    assert result["comparisons"][0]["opening_to_fence_m"] == pytest.approx(9.73, abs=0.01)


def test_read_the_permit_index_only(result):
    assert result["index"] == dict(permit="P33487", listed_sheets=35, scope="Degraves upgrade",
                                   reviewed_sheet_content=False, swanston_lane_schedule_verified=False)


def test_room_scale_is_separate_from_the_facade(result):
    dims = result["dimensions"]
    assert dims["m_per_pixel"][0] == pytest.approx((20+2/12) * .3048 / 65, abs=1e-6)
    assert dims["median_m_per_pixel"] == pytest.approx((22+7/12) * .3048 / 72, abs=1e-6)
    assert dims["ab_check_m"] == 4.30
    assert result["comparisons"][0]["metres_per_px"] == 0.10275
    assert result["comparisons"][-1]["metres_per_px"] == dims["median_m_per_pixel"]


def test_omit_one_face_and_check_against_unused_posts(result):
    rows = result["comparisons"]
    assert [r["fit"] for r in rows] == [
        "all_corners", "omit_straight", "omit_angled", "omit_clocks", "fixed_scale"]
    assert [r["controls"] for r in rows] == [6, 4, 4, 4, 6]
    assert [r["opening_to_fence_m"] for r in rows] == [9.73, 9.33, 9.96, 9.18, 8.97]
    assert rows[0]["post_errors_m"] == [1.48, 1.52, 1.62, 1.67]
    assert rows[0]["facade_rms_m"] == 0.58
    assert rows[0]["crossing_local_m"] == [-3.48, 13.05]
    assert all(r["unpaid_crosses_fence"] and r["crossing_to_turnstile_m"] > 8 for r in rows)


def test_numbered_markers_are_multiple_views_of_local_candidates(result):
    assert result["tactile_candidate"] == "H7-H8"
    assert result["non_rail_intervals"] == 20
    assert {k: [a["tour_hotspot"] for a in v.values()] for k, v in result["markers"].items()} == {
        "H7-H8": [32937, 29420], "H13-H14": [15774, 29424],
        "M1-M2": [15775, 32938], "B4-B5": [15781, 32945]}
    assert [k for k, status in result["intervals"].items() if status == "wide_candidate"] == list(result["markers"])
    assert all(m["strictly_between"] and m["stable_2px"] for v in result["markers"].values() for m in v.values())
    assert [m["tour_hotspot"] for v in result["markers"].values() for m in v.values()
            if not m["stable_5px"]] == [29420]


def test_rank_gaps_separately_in_each_run(result):
    groups = result["sections"]
    assert list(groups) == ["H1-H10", "H11-H14", "M1-M5", "B1-B5"]
    assert [len(s["views"]) for s in groups.values()] == [2, 2, 3, 2]
    for row in groups.values():
        for stats in row["views"].values():
            xs = stats["base_fractions"]
            assert xs[0] == 0 and xs[-1] == 1 and sorted(set(xs)) == xs
            assert stats["largest_to_median"] > 1.25


def test_wrapped_bearing_between_faces():
    # Either side of the 180 degree seam on the back face.
    a, b = [2, 900, 1380], [2, 1148, 1490]
    assert study.azimuth_fraction(a, b, -180) == pytest.approx(.5)
    assert study.azimuth_fraction(b, a, 180) == pytest.approx(.5)
    assert not 0 < study.azimuth_fraction(a, b, 0) < 1
    assert study.bearing_test(a, b, 180, 2)
    assert not study.bearing_test(a, b, 180, 140)


def test_evidence_change_cannot_turn_a_diagram_into_a_route(result):
    for k in ("official_gate_id", "gate_node", "arch_marker", "passable_lane_count", "second_physical_gate",
              "trip_seconds", "clear_width_mm", "threshold_mm"):
        assert result[k] is None
    for k in ("wide_lane_identity_verified", "physical_access_verified", "continuous_access_verified",
              "tactile_continuity_verified", "paid_access_verified", "historical_operations_verified",
              "step_free_access_verified", "eligible_for_estimates", "routing_ready", "feed_levels_changed",
              "unpaid_connection_to_sen2_verified", "production_correction"):
        assert result[k] is False
    assert result["physical_review"] == "partial" and result["research_only"] is True
    assert result["passenger_estimates_published"] == result["new_edges"] == 0


@pytest.mark.parametrize("change", [
    lambda d: d["permit"]["pages"]["3"].pop(),
    lambda d: d["first"]["supports"].reverse(),
    lambda d: d["concourse"]["supports"].__setitem__(2, [60, 200]),
    lambda d: d["first"]["rooms"][0].__setitem__(3, 12),
    lambda d: d["first"]["rooms"][0].__setitem__(-1, 370),
    lambda d: d["first"]["rooms"][0].__setitem__(2, 30),
    lambda d: d["c_rims"]["C36"].pop(),
    lambda d: d["c_rims"]["C35"].__setitem__(0, [2, 9, 1200]),
    lambda d: d["city"].update(vertex_index=0),
    lambda d: d["first"]["facade_pairs"]["angled"].pop(),
    lambda d: d["rows"]["B"]["C30"].reverse(),
    lambda d: d["rows"]["M"].pop("C30"),
    lambda d: d["rows"]["M"]["C38"].pop(),
    lambda d: d["rows"]["B"]["C22"].__setitem__(0, [4, 400, 1550]),
    lambda d: d["rails"].pop(),
    lambda d: d["rails"][0].__setitem__(1, "H8"),
    lambda d: d["marker_views"]["H7-H8"].update(C20=15774),
    lambda d: d["marker_views"]["B4-B5"].pop("C22"),
    lambda d: d.update(manual_review=False),
    lambda d: d.update(drawing_dates="2026-10-13"),
])
def test_reject_changed_evidence(inputs, change):
    data = deepcopy(inputs[-1])
    change(data)
    with pytest.raises(ValueError):
        cli.calculate(*inputs[:-1], data)


def test_changed_prior_and_sources(inputs, tmp_path, monkeypatch):
    prior = dict(inputs[0], gate_node=123)
    with pytest.raises(ValueError, match="physical evidence"):
        cli.calculate(prior, *inputs[1:])
    changed = tmp_path / "changed.json"
    changed.write_bytes(cli.SOURCES.read_bytes() + b" ")
    monkeypatch.setattr(cli, "SOURCES", changed)
    with pytest.raises(ValueError, match="Changed evidence"):
        cli.inputs()


def test_raw_checks_reject_a_different_source(inputs, tmp_path):
    (tmp_path / "first.jpg").write_bytes(b"changed")
    with pytest.raises(ValueError, match="Changed original"):
        cli.verify(inputs[-1], drawing_dir=tmp_path)
    (tmp_path / "buildings.json").write_text('{"results":[]}')
    with pytest.raises(ValueError, match="Clocks vertex"):
        cli.verify(inputs[-1], city_dir=tmp_path)
    (tmp_path / "index.xml").write_bytes(b"<xml/>")
    with pytest.raises(ValueError, match="Different tour"):
        cli.verify(inputs[-1], tour_dir=tmp_path)


def test_saved_evidence_and_cli_from_outside_the_repo(result, tmp_path):
    assert json.loads(REPORT.read_bytes()) == result
    r = subprocess.run([sys.executable, "-B", cli.__file__, "--json"], cwd=tmp_path,
                       capture_output=True, check=True)
    assert r.stdout == REPORT.read_bytes()


@pytest.mark.parametrize("changed,code,status", [(False, 2, "blocked"), (True, 1, "failed")])
def test_missing_or_changed_input(tmp_path, capfd, changed, code, status):
    if changed:
        (tmp_path / "first.jpg").write_bytes(b"changed")
    assert cli.main(["--drawing-dir", str(tmp_path), "--json"]) == code
    report = json.loads(capfd.readouterr().out)
    assert report["status"] == status and report["official_gate_id"] is None
    assert report["new_edges"] == 0 and not report["routing_ready"]


def test_short_report(result, capsys):
    cli.display(result)
    out = capsys.readouterr().out
    assert "24 housings" in out and "5/5" in out and "unverified" in out
    assert "C20 / 32937" in out and "C37 / 29420" in out
    assert "Official lane number" in out
