"""Geographical alignment is not an assertion about a walkable exit."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import check_routing_flinders_architecture as cli
import routing_flinders_architecture as study

REPORT = ROOT / "docs/evidence/routing_flinders_architecture_2026-12-25.json"


@pytest.fixture(scope="module")
def inputs():
    return cli.inputs()


@pytest.fixture(scope="module")
def result(inputs):
    return cli.calculate(*inputs)


def test_two_pairs_and_both_frontages(result):
    match = result["match"]
    assert match["assignments"] == 24
    assert match["in_photo_order"] == [1486723, 1486722, 1508624, 1508623]
    assert match["rms_m"] == .202
    assert match["next_rms_m"] > .70
    assert match["metres_per_interval"] == 4.411
    assert result["frontage"]["side"]["separation_m"] == 1.663
    assert result["frontage"]["angled"]["separation_m"] == 2.315


def test_distances_do_not_resolve_a_gate(result):
    cases = result["comparisons"]
    assert len(cases) >= 8
    assert cases[0]["opening_to_fence_m"] == 9.11
    assert result["earlier_opening_to_fence_m"] == 7.41
    assert all(c["unpaid_crosses_fence"] and c["opening_to_fence_m"] > 6 for c in cases)
    assert result["gate_node"] is None and result["new_edges"] == 0
    assert result["trip_seconds"] is None and result["passenger_estimates_published"] == 0
    assert result["arch_marker"] is None and result["physical_review"] == "partial"


def test_compare_both_sides_of_booth(result):
    assert result["side_pair_to_feed_m"] == 13.81
    assert result["side_pair_to_osm_marker_m"] == 14.18
    assert result["frontage_from_booth_m"] == {"side": 8.38, "feed": -4.99}
    assert result["clock_post_to_marker_m"] == 3.43
    assert result["grid_field_offsets_m"] == [1.552] * 4
    for side in result["frontage"].values():
        for layer in ("footpath", "building"):
            assert side[layer]["within_span"] and side[layer]["angle_deg"] < 5


def test_approximate_columns_and_distant_view(result):
    cols = result["columns"]
    assert cols["separation_m"] == 4.80
    assert cols["A"]["approximate_lon_lat"] == [144.96720, -37.81796]
    assert cols["B"]["approximate_lon_lat"] == [144.96715, -37.81798]
    assert [cols[k]["c36_centre_error_m"] for k in "AB"] == [.60, 1.52]
    assert all(cols[k]["close_centres_apart_m"] < .25 for k in "AB")
    full, *bands = result["upper_alignment"]
    assert full["count"] == sum(b["count"] for b in bands) == 363
    assert full["column_to_line_m"] == {"A": .42, "B": .55}
    assert all(.40 <= d < .60 for b in bands for d in b["column_to_line_m"].values())


def test_sensitivity_includes_both_pairs_and_clock(result):
    base, *cases = result["comparisons"]
    assert base["crossing_to_turnstile_m"] == 8.75
    assert [c["fit"] for c in cases[-3:]] == ["side_only", "angled_only", "include_clocks_marker"]
    assert all(len(r["excluded_errors_m"]) == 1 for r in cases[:4])
    assert [c["opening_to_fence_m"] for c in cases[-3:]] == [9.87, 13.28, 6.59]
    assert result["pixel_check"] == dict(variants=256, crossings=256, opening_to_fence_m=[8.92, 9.29])


def test_access_and_operations_stay_unresolved(result):
    assert result["status"] == "passed" and result["research_only"] and result["manual_visual_review"]
    assert result["historical_post_match"] == "candidate" and result["tour_build_year"] == 2021
    for k in ("original_fabric_verified", "column_centres_surveyed", "tactile_continuity_verified",
              "unpaid_connection_to_sen2_verified", "wide_lane_identity_verified", "continuous_access_verified",
              "physical_access_verified", "paid_access_verified", "step_free_access_verified", "routing_ready",
              "production_correction", "feed_levels_changed", "eligible_for_estimates", "historical_operations_verified"):
        assert result[k] is False
    for k in ("capture_date", "second_physical_gate", "clear_width_mm", "threshold_mm"):
        assert result[k] is None


def test_circle_from_two_partial_arcs():
    angles = np.r_[np.linspace(.6, 1.5, 7), np.linspace(3.5, 4.6, 7)]
    c, r, residual = study.circle(2 - 3j + .25*np.exp(1j*angles))
    assert c == pytest.approx(2-3j) and r == pytest.approx(.25) and residual < 1e-10


@pytest.mark.parametrize("points", [[1j]*7, list(range(7)), [0, 1, 1j]])
def test_degenerate_base(points):
    with pytest.raises(ValueError):
        study.circle(points)


def test_matching_does_not_depend_on_record_order(inputs):
    _, args, data, paths = inputs
    posts = data["city"]["cast_iron"]
    changed = deepcopy(data)
    changed["city"]["cast_iron"] = dict(reversed(list(posts.items())))
    assert cli.calculate(inputs[0], args, changed, paths)["match"]["in_photo_order"] == list(study.POST_ORDER)


def test_short_line_signed_crossing_and_near_miss():
    points = dict(opening=-1j, unpaid=0j, bend=1j, end=2j)
    for x, crosses in ((-1, True), (0, False), (1, False)):
        boundary = study.LineString([(x, 1.5), (2, 1.5)])
        _, _, trace, _ = study.conflict(lambda z: z, points, boundary)
        assert trace.crosses(boundary) == crosses


@pytest.mark.parametrize("case", ["camera", "date", "face", "order", "post", "circle", "swap", "edge",
                                  "identity", "count", "omitted", "geometry", "height", "points", "classification",
                                  "tier", "booth", "gate", "route", "time"])
def test_changed_evidence_is_rejected(inputs, case):
    prior, args, data, paths = deepcopy(inputs)
    photo, city = data["observations"], data["city"]
    posts, tiers = city["cast_iron"], city["tiers"]
    if case == "camera":
        del photo["column_bases"]["C36"]
    elif case == "date":
        photo["capture_date"] = "2026-10-13"
    elif case == "face":
        photo["c35_clock_post"][0] = 4
    elif case == "order":
        photo["c36_posts"].reverse()
    elif case == "post":
        photo["c36_posts"][2] = photo["c36_posts"][3]
    elif case == "circle":
        photo["column_bases"]["C35"]["A"] = [[580, 1400]]*7
    elif case == "swap":
        photo["column_bases"]["C37"]["B"] = photo["column_bases"]["C37"]["A"]
    elif case == "edge":
        paths["sources"]["footpaths"]["rows"] = []
    elif case == "identity":
        posts["1486722"]["modelno"] = "unidentified"
    elif case == "count":
        city["bollards"][study.facade.CAST] = 5
    elif case == "omitted":
        del posts["1486722"]
    elif case == "geometry":
        posts["1486722"]["point"] = posts["1486723"]["point"]
    elif case == "height":
        data["cloud"]["file_height"] = "AHD"
    elif case == "points":
        data["cloud"]["points"][0][0] += 100000000
    elif case == "classification":
        data["cloud"]["classification"] = 2
    elif case == "tier":
        tiers["1148"]["vertices"].reverse()
    elif case == "booth":
        args[5][study.hall.POLICE]["point"][1] += .001
    elif case == "gate":
        prior["gate_node"] = study.hall.GATE
    elif case == "route":
        prior["unpaid_connection_to_sen2_verified"] = True
    else:
        prior["trip_seconds"] = 1
    with pytest.raises(ValueError):
        cli.calculate(prior, args, data, paths)


@pytest.mark.parametrize("total,ids", [(3, [1, 2]), (2, [1, 1])])
def test_city_page_must_be_complete(tmp_path, total, ids):
    src = tmp_path / "furniture.json"
    src.write_text(json.dumps(dict(total_count=total, results=[dict(assetid=i) for i in ids])))
    with pytest.raises(ValueError, match="duplicate"):
        study.facade.extract_city(tmp_path)


def test_bad_scan(tmp_path, inputs):
    las = tmp_path / "tile.las"
    las.write_bytes(b"unverified")
    with pytest.raises(ValueError, match="2018"):
        study.facade.extract_cloud(las, inputs[1][5])


def test_offline_result_and_optional_files(tmp_path):
    cmd = [sys.executable, "-I", "-B", cli.__file__, "--json"]
    assert subprocess.check_output(cmd, cwd=tmp_path) == REPORT.read_bytes()
    for code in [2, 1]:
        if code == 1:
            (tmp_path / "furniture.json").write_bytes(b"not JSON")
        run = subprocess.run([*cmd, "--city-dir", str(tmp_path)], cwd=tmp_path, capture_output=True)
        assert run.returncode == code and not run.stderr
        result = json.loads(run.stdout)
        assert result["status"] == ("blocked" if code == 2 else "failed")
        assert result["trip_seconds"] is None and result["gate_node"] is None
        assert result["new_edges"] == 0 and not result["eligible_for_estimates"]
