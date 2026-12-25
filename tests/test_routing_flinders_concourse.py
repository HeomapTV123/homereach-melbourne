"""Floor correspondence, map sensitivity and physical access have separate checks."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import check_routing_flinders_concourse as cli
import routing_flinders_concourse as study
import routing_flinders_floor as floor

REPORT = ROOT / "docs/evidence/routing_flinders_concourse_2026-12-25.json"


@pytest.fixture(scope="module")
def inputs():
    return cli.inputs()


@pytest.fixture(scope="module")
def result(inputs):
    return cli.calculate(*inputs)


def test_photo_extent_and_overlap(result):
    data = result["floor"]
    assert (result["scenes"], result["faces"]) == (11, 37)
    assert result["tour_build_year"] == 2021 and result["capture_date"] is None
    assert sum(s["controls"] for s in data["fits"].values()) == 45
    assert all(s["max_residual"] < .07 for s in data["fits"].values())
    assert len(data["shared_details"]["C35_C36"]) == 5
    assert max(data["shared_details"]["C37_C35"].values()) < .07
    assert max(data["shared_details"]["C35_C36"].values()) < .05
    assert data["diagonal_fractions"]["C37"]["end"] > data["diagonal_fractions"]["C35"]["start"]
    assert data["diagonal_fractions"]["C35"]["end"] > data["diagonal_fractions"]["C36"]["start"]
    assert 0 < data["after_bend"]["C35"]["fraction"] < data["after_bend"]["C36"]["fraction"] < 1
    assert .35 < data["strip_end_fraction_from_north"] < .5
    assert data["strip_end_offset"] != 0


def test_count_from_atms_across_both_faces(result):
    data = result["floor"]
    a, b = data["relative_row_positions"].values()
    assert len(a) == len(b) == 14
    assert a == pytest.approx(b, abs=.01)
    assert all(.4 < item["fraction_from_7"] < .6 for item in data["strip_mouths"].values())
    assert result["phase"]["mean_separation"] < result["phase"]["best_other_one_interval_shift"]


def test_rank_does_not_supply_an_edge(result):
    bank = result["cluster"]
    assert len(bank["order_from_atm"]) == 13
    assert bank["chord_mm"] == 2897
    assert (min(bank["consecutive_mm"]), max(bank["consecutive_mm"])) == (203, 308)
    assert bank["order_from_atm"][6] == bank["hypothetical_seventh"] == 6738750077
    assert bank["rank_accepted"] is False
    assert bank["corridor_member"] == 6738750072
    assert bank["unpaid_clocks_component"] == [4714436860, 13293687371]
    assert result["new_edges"] == 0


def test_cross_validation_and_unpaid_mismatch(result):
    overlay = result["overlay"]
    assert overlay["turnstiles_checked"] == 27
    rows = overlay["sensitivity"]
    assert [s["omit"] for s in rows] == [None, "ANZ", "LI2", "toilets", "police"]
    assert rows[0]["fit_rms_m"] == 1.46
    assert all(7 < s["gate_to_fence_m"] < 8 and s["unpaid_intersects_fence"] for s in rows)
    assert all(s["gate_to_closest_turnstile_m"] > s["gate_to_fence_m"] for s in rows)
    assert rows[-1]["omitted_error_m"] > 7
    assert overlay["intersection_to_nearest_turnstile_m"] > 7
    assert overlay["diagnostic_positions"]["bollards"][1] > overlay["mapped_police"][1] > overlay["sen2_feed"][1]
    assert all(s["arch_along_frontage_from_police_m"] > 8 and s["arch_to_sen2_feed_m"] > 15 for s in rows)
    assert min(overlay["holdout_myki_m"]["at_bend"].values()) > 5


def test_research_only(result):
    assert result["status"] == "passed" and result["research_only"] and result["physical_review"] == "partial"
    assert result["passenger_estimates_published"] == 0
    for k in ("trip_seconds", "gate_node", "arch_marker", "threshold_mm", "clear_width_mm", "second_physical_gate"):
        assert result[k] is None
    for k in ("step_free_access_verified", "paid_access_verified", "tactile_continuity_verified",
              "wide_lane_identity_verified", "continuous_access_verified", "historical_operations_verified",
              "unpaid_connection_to_sen2_verified", "feed_levels_changed", "routing_ready", "production_correction",
              "eligible_for_estimates", "physical_access_verified", "entrance_identity_verified"):
        assert result[k] is False


@pytest.mark.parametrize("face,expected", [(0, -2j), (1, 2), (2, 2j), (3, -2), (5, .5j)])
def test_directions(face, expected):
    assert floor.ray([face, 1024, 1536]) == expected


@pytest.mark.parametrize("obs", [[0, 0, 1024], [0, 1024, 900], [4, 800, 900], [5, 2048, 1500],
                                 [1, -1, 1200], [False, 1024, 1600]])
def test_bad_observations(obs):
    with pytest.raises(ValueError):
        floor.ray(obs)


def test_grid_recovery_at_unseen_point():
    rows = [[5, 1024 + 256*x, 1024 + 256*y, 3-y, 2+x] for x in range(3) for y in range(3)]
    h, error = floor.floor_fit(rows)
    assert error < 1e-11
    assert floor.project(h, complex(.125, .375)) == pytest.approx(1.5+2.5j)


def test_degenerate_projection():
    with pytest.raises(ValueError, match="Singular"):
        floor.floor_fit([[5, 10*i, 256, i, 0] for i in range(8)])
    with pytest.raises(ValueError, match="projection"):
        floor.project(np.zeros((3, 3)), 1j)
    with pytest.raises(ValueError, match="zero"):
        floor.along(1j, 1j, 2)


def test_registration_has_no_free_reflection_or_shear():
    pairs = [(0j, 2+4j), (1, 2+6j), (1j, 4+4j)]
    scale, transform = study.similarity(pairs)
    assert scale == pytest.approx(2)
    assert transform(2-3j) == pytest.approx(-4+8j)
    with pytest.raises(ValueError, match="Coincident"):
        study.similarity([(1, 2), (1, 3)])


@pytest.mark.parametrize("case", ["count", "order", "repeated_cross", "wrong_side", "gap", "no_overlap",
                                  "shift", "date", "image", "missing_face"])
def test_reject_changed_photo_evidence(inputs, case):
    views = deepcopy(inputs[1])
    scenes = views["scenes"]
    if case == "count":
        scenes["C20"]["housings"].pop()
    elif case == "order":
        arr = scenes["C37"]["housings"]
        arr[1], arr[2] = arr[2], arr[1]
    elif case == "repeated_cross":
        arr = scenes["C18"]["crossings"]
        arr[0] = arr[1]
    elif case == "wrong_side":
        scenes["C35"]["features"]["column_a"] = scenes["C35"]["features"]["column_b"]
    elif case == "gap":
        scenes["C21"]["features"]["mouth"] = scenes["C21"]["features"]["h1"]
    elif case == "no_overlap":
        scenes["C37"]["features"]["strip_b"] = scenes["C37"]["features"]["mouth"]
    elif case == "shift":
        for key in ("C18", "C21"):
            for cross in scenes[key]["crossings"]:
                cross[3] += 1
    elif case == "date":
        views["capture_date"] = "2026-10-13"
    elif case == "image":
        scenes["C20"]["faces"]["3"] = "0"*64
    else:
        del scenes["C18"]["faces"]["5"]
    with pytest.raises(ValueError):
        cli.calculate(inputs[0], views, *inputs[2:])


@pytest.mark.parametrize("case", ["ATM", "outline", "overlap", "rank", "connection", "time"])
def test_reject_changed_map_or_scope(inputs, case):
    prior, views, tour, extra, full, nodes, fence, stops = deepcopy(inputs)
    if case == "ATM":
        extra["nodes"][str(study.ATM)]["tags"]["brand"] = "Other"
    elif case == "outline":
        extra["ways"][str(study.OUTLINES[0])]["refs"].reverse()
    elif case == "overlap":
        extra["nodes"][str(study.CLOCKS)]["point"][0] += .001
    elif case == "rank":
        fence.remove(6738750077)
    elif case == "connection":
        full[0] = {"refs": [4714436860, study.MARKER]}
    else:
        prior["trip_seconds"] = 1
    with pytest.raises(ValueError):
        cli.calculate(prior, views, tour, extra, full, nodes, fence, stops)


def test_offline_replay_and_missing_input(tmp_path):
    cmd = [sys.executable, "-I", "-B", cli.__file__, "--json"]
    assert subprocess.check_output(cmd, cwd=tmp_path) == REPORT.read_bytes()
    bad = subprocess.run([*cmd, "--tour-dir", str(tmp_path)], cwd=tmp_path, capture_output=True)
    assert bad.returncode == 2 and not bad.stderr
    result = json.loads(bad.stdout)
    assert result["status"] == "blocked" and result["trip_seconds"] is None
    assert result["eligible_for_estimates"] is False
