"""Test the map and feed comparisons separately from human photo interpretation."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import check_routing_flinders_landmarks as cli
import routing_flinders_landmarks as review

REPORT = ROOT / "docs/evidence/routing_flinders_landmarks_2026-12-25.json"


@pytest.fixture(scope="module")
def inputs():
    return cli.inputs()


@pytest.fixture(scope="module")
def result(inputs):
    return cli.calculate(*inputs)


def test_two_lifts_lead_to_opposite_levels(result):
    lifts = result["lifts"]
    assert lifts["node_separation_mm"] == 62847
    assert lifts["feed_point_separation_mm"] == 80008
    assert lifts["li5"]["node"] == 5856680745 and lifts["degraves"]["node"] == 638049332
    assert lifts["li5"]["feed_levels"] == [0, 1] and lifts["degraves"]["feed_levels"] == [0, -1]
    assert lifts["li5"]["map_levels"] == [-1, 0] and lifts["degraves"]["map_levels"] == [-1, -2]
    assert lifts["li5"]["to_feed_mm"] == 6963 and lifts["degraves"]["to_feed_mm"] == 10290
    assert lifts["li5"]["join_to_feed_mm"] == 2065 and lifts["degraves"]["join_to_feed_mm"] == 766
    assert lifts["li5"]["seconds"] == lifts["degraves"]["seconds"] == [120, 120]


def test_no_photo_approval_or_production_change(result):
    assert result["status"] == "passed" and result["physical_review"] == "partial"
    assert result["research_only"] and result["trip_seconds"] is None
    assert result["passenger_estimates_published"] == 0
    for key in ("li5_upper_landing_verified", "tactile_continuity_verified", "continuous_access_verified",
                "level_continuity_verified", "physical_access_verified", "step_free_access_verified",
                "wide_lane_identity_verified", "historical_operations_verified", "paid_access_verified",
                "feed_levels_changed", "eligible_for_estimates", "production_correction", "routing_ready"):
        assert result[key] is False


def test_offline_bytes_outside_repository(tmp_path):
    data = subprocess.check_output([sys.executable, "-I", "-B", cli.__file__, "--json"], cwd=tmp_path)
    assert data == REPORT.read_bytes()


def test_operator_orientation_is_at_platform_only(result):
    lifts = result["lifts"]
    assert lifts["side_leaving_lift_at_platform"] == {"8": "right", "9": "left"}
    assert (lifts["platform_spur_bearing_deg"], lifts["upper_spur_bearing_deg"]) == (249.72, 71.694)
    assert lifts["upper_door_bearing_deg"] is None
    assert lifts["adjacent_li4_mm"] == 16975


def test_landmarks_do_not_force_exit_numbers(result):
    rows = result["entrances"]
    assert [(r["marker"], r["feed"], r["osm_ref"]) for r in rows] == [
        (13293687371, "sEN1", "1"), (13316343402, "sEN2", "1"),
        (13306187131, "sEN3", "2"), (13306187130, "sEN3", "2")]
    assert [r["police_mm"] for r in rows] == [26122, 6996, 48677, 56911]
    assert [r["rozzis_mm"] for r in rows] == [71254, 39779, 5385, 12147]
    assert [r["shared_gate"] for r in rows] == [6738750072, 6738695240, None, None]
    assert [r["stairs"] for r in rows] == [True, False, False, False]


def test_opposing_anchors_and_no_unique_historical_match(result):
    rows = result["gate_order"]
    assert [(r["police_mm"], r["bakery_mm"]) for r in rows] == [
        (3455, 8170), (4751, 6749), (6016, 5472)]
    test = result["order_test"]
    assert test["from_booth"] == [6738792186, 6738792185, 6738695240]
    assert test["possible_assignments"] == [[1, 2, 3], [1, 2, 4], [1, 3, 4], [2, 3, 4]]
    assert test["far_end_unmatched"] == 1 and test["confirmed_assignment"] is None
    assert not test["one_to_one_assumed_for_routing"]


def test_manual_observations_remain_separate(result):
    s = result["sources"]
    assert (s["checked_sources"], s["dated_photos"], s["bank_photo"]) == (11, 7, "E120_7797")
    assert s["first_capture"] == "2013-02-22" and s["latest_capture"] == "2026-03-24"
    assert not s["photo_analysis_automated"] and not s["capture_on_service_date"]
    assert s["operator_guidance_documented"] and all(x is None for x in s["direct_observation"].values())


@pytest.mark.parametrize("change", [
    "subway_photo", "capture", "undated", "wrong_bank", "duplicate", "url", "guide", "readers",
    "width", "gate", "doors", "operation", "continuous", "removed",
])
def test_cannot_promote_indirect_evidence(inputs, change):
    prior, extra, source, args = inputs
    src = deepcopy(source)
    rows = {r["id"]: r for r in src["records"]}
    if change == "subway_photo":
        rows["degraves"]["role"] = "upper_landing"
    elif change == "capture":
        rows["H113_8860"]["captured"] = prior["service_date"]
    elif change == "undated":
        rows["wheeleasy"]["captured"] = "2026-11-03"
    elif change == "wrong_bank":
        src["historical_bank"]["source"] = "H111_8219"
    elif change == "duplicate":
        src["records"].append(rows["H110_7087"])
    elif change == "url":
        rows["H110_7087"]["url"] = rows["H113_8643"]["url"]
    elif change == "guide":
        rows["guide"]["observation"] = "  "
    elif change == "readers":
        src["historical_bank"]["visible_reader_fronts"] = 4
    elif change == "width":
        src["historical_bank"]["measured_clear_width_mm"] = 1426
    elif change == "gate":
        src["historical_bank"]["assigned_node"] = 6738695240
    elif change == "doors":
        src["direct_observation"]["li5_upper_doors"] = True
    elif change == "operation":
        src["direct_observation"]["service_date_operation"] = True
    elif change == "continuous":
        src["direct_observation"]["continuous_guidance"] = True
    else:
        src["records"].pop()
    with pytest.raises(ValueError):
        cli.calculate(prior, extra, src, args)


@pytest.mark.parametrize("change", ["booth", "retail", "hash", "absent", "lift", "join", "platform",
                                     "level", "name", "anchor_side"])
def test_recheck_missing_or_conflicting_landmarks(inputs, change):
    prior, raw, sources, args = inputs
    extra = deepcopy(raw)
    n, w = extra["nodes"], extra["ways"]
    if change == "booth":
        n["613987395"]["point"] = n["5856680722"]["point"]
    elif change == "retail":
        n["5856680722"]["tags"]["name"] = "Unknown"
    elif change == "hash":
        extra["sha256"] = ""
    elif change == "absent":
        del n["638049333"]
    elif change == "lift":
        n["638049332"]["tags"]["level"] = "-1;0"
    elif change == "join":
        w["1416655784"]["refs"][1] = 243097405
    elif change == "platform":
        w["1159871378"]["refs"].reverse()
    elif change == "level":
        w["1416655785"]["tags"]["level"] = "0"
    elif change == "name":
        w["1416655787"]["tags"]["name"] = "Swanston Street"
    else:
        n["2163364028"]["point"] = n["613987395"]["point"]
    with pytest.raises(ValueError):
        cli.calculate(prior, extra, sources, args)


@pytest.mark.parametrize("field,value", [
    ("pathway_mode", "2"), ("to_stop_id", "vic:rail:FSS_LI5"),
    ("traversal_time", "90"), ("is_bidirectional", "0"),
])
def test_lift_and_stair_rows_are_distinct(inputs, field, value):
    prior, extra, sources, (levels, snapshot, (*others, tables)) = inputs
    changed = deepcopy(tables)
    r, = [r for r in changed["pathways"] if r["pathway_id"] == "12204_vic:rail:FSS_dDP8_elevator_1"]
    r[field] = value
    with pytest.raises(ValueError):
        cli.calculate(prior, extra, sources, (levels, snapshot, (*others, changed)))


@pytest.mark.parametrize("change", ["upper", "neighbour", "crossing", "number", "lane"])
def test_prior_paths_and_lift_references_are_binding(inputs, change):
    prior, extra, sources, (levels, snapshot, (sen2, *rest)) = inputs
    previous = deepcopy(prior)
    lv = deepcopy(levels)
    markers = deepcopy(sen2)
    snap = deepcopy(snapshot)
    if change == "upper":
        lv["lifts"]["LI5"]["upper_join"] = 638049333
    elif change == "neighbour":
        lv["lifts"]["LI4"]["elevator"] = 5856680745
    elif change == "crossing":
        markers["comparisons"][1]["crossings"][0]["shared_gate"] = 6738695240
    elif change == "number":
        snap["nodes"]["13316343402"]["tags"]["ref"] = "2"
    else:
        previous["gates"]["wide_lane_node"] = 6738695240
    with pytest.raises(ValueError):
        cli.calculate(previous, extra, sources, (lv, snap, (markers, *rest)))


@pytest.mark.parametrize("name", ["MAP", "SOURCES", "PRIOR"])
def test_missing_or_modified_evidence_blocks_results(name, tmp_path, monkeypatch, capsys):
    file = tmp_path / "record.json"
    monkeypatch.setattr(cli, name, file)
    assert cli.main(["--json"]) == 2
    assert json.loads(capsys.readouterr().out)["status"] == "blocked"
    file.write_bytes(b"{}")
    assert cli.main(["--json"]) == 1
    failed = json.loads(capsys.readouterr().out)
    assert failed["status"] == "failed" and not failed["eligible_for_estimates"]
    assert not failed["continuous_access_verified"] and failed["passenger_estimates_published"] == 0
