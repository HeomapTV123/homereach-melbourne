"""Distinguish supported station layouts from dated permission to use a gate."""
from copy import deepcopy
import json
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import check_routing_station_boundaries as audit


@pytest.fixture(scope="module")
def inputs():
    return audit.baseline()


@pytest.fixture(scope="module")
def report(inputs):
    return audit.analyse(*inputs)


def test_footscray_identified_by_four_directed_paths(report):
    origin = report["footscray"]
    assert origin["entrances_checked"] == 15
    assert origin["matching_entrances"] == ["vic:rail:FSY_EN9"]
    assert origin["approach_nodes"] == [2311217158, 12888161631, 2492542319, 6208159034, 2492542323]
    assert origin["gate_node"] == 6208159034
    assert origin["crossing"] == "unpaid_to_paid"
    assert [(b["platform"], b["stop_id"], b["main_tag_after_gate"]) for b in origin["platforms"]] == [
        ("4", "15521", 3953464544), ("5", "26508", 3953464542)]
    for branch in origin["platforms"]:
        key = branch["stop_id"]
        assert branch["entry_id"] == f"vic:rail:FSY_EN9_{key}_fare_gate_0"
        assert branch["exit_id"] == f"{key}_vic:rail:FSY_EN9_exit_gate_0"


def test_same_ref_different_gates_and_street_endpoints(report):
    exit_ = report["flinders_street"]
    assert exit_["entrances_checked"] == 11
    assert exit_["crossing"] == "paid_to_unpaid"
    assert exit_["gtfs_gate_rows"] == 0 and exit_["pathway_rows"] == 157
    a, b = exit_["corridors"]
    assert a["ref"] == b["ref"] == "1"
    assert (a["gate"], a["tagged_entrance"], a["endpoint"]) == (6738750072, 13293687371, 591431019)
    assert (b["gate"], b["tagged_entrance"], b["endpoint"]) == (6738695240, 13316343402, 591431015)
    s1, s2 = "vic:rail:FSS_sEN1", "vic:rail:FSS_sEN2"
    assert a["nearby_entrance"] == s1 and b["nearby_entrance"] == s2
    assert [a["gap_m"][s1], a["gap_m"][s2], b["gap_m"][s1], b["gap_m"][s2]] == [1.350, 34.960, 37.112, 1.318]
    assert a["matched_walks"] == 6 and b["matched_walks"] == 0
    assert a["stairs"] == 9 and b["stairs"] is None
    assert exit_["missing_gate_intervals"] == [
        ["vic:rail:FSS_DP5", "vic:rail:FSS_CN1"], ["vic:rail:FSS_DP6", "vic:rail:FSS_CN1"]]


def test_no_permission_or_time_inferred(report):
    assert report["service_date"] == "2026-10-13"
    assert report["shared_osm_nodes_checked"] == 16
    assert report["status"] == "passed" and report["physical_review"] == "partial"
    for key in ("physical_access_verified", "paid_access_verified", "entrance_identity_verified",
                "step_free_access_verified", "routing_ready", "eligible_for_estimates", "production_correction"):
        assert report[key] is False
    assert report["journeys_computed"] == report["passenger_times_computed"] == 0
    for name in ("footscray", "flinders_street"):
        station = report[name]
        assert station["operating_direction_on_service_date"] is None
        assert station["physical_gate_id_verified"] is False and station["extra_gate_seconds"] is None


@pytest.mark.parametrize("change", ["missing", "wrong_direction", "bidirectional", "duplicate", "second_match"])
def test_no_footscray_match_on_incomplete_or_ambiguous_gate_evidence(inputs, change):
    native, source, prior, nodes, ways = inputs
    table = deepcopy(source)
    gate = next(p for p in table if p["pathway_id"] == "15521_vic:rail:FSY_EN9_exit_gate_0")
    if change == "missing":
        table.remove(gate)
    elif change == "wrong_direction":
        gate["from_stop_id"], gate["to_stop_id"] = gate["to_stop_id"], gate["from_stop_id"]
    elif change == "bidirectional":
        gate["is_bidirectional"] = "1"
    elif change == "duplicate":
        table.append(dict(gate, pathway_id="extra"))
    else:
        for p in source:
            if "FSY_EN9" in p["pathway_id"] and p["pathway_mode"] in ("6", "7"):
                table.append({k: v.replace("EN9", "EN8") for k, v in p.items()})
    with pytest.raises(ValueError, match="directed gate"):
        audit.analyse(native, table, prior, nodes, ways)


@pytest.mark.parametrize("change", ["switched_gate", "moved_endpoint", "reversed_stair", "missing_barrier",
                                    "shared_ref_only", "missing_platform_tag", "wrong_turnstile", "new_gate"])
def test_inconsistent_geography_or_new_gate_requires_review(inputs, change):
    native, source, prior, nodes, ways = inputs
    prior, nodes, ways = deepcopy((prior, nodes, ways))
    if change == "switched_gate":
        prior["egress"][0]["gate_node"] = 6738695240
    elif change == "moved_endpoint":
        nodes[591431015]["point"] = nodes[591431019]["point"]
    elif change == "reversed_stair":
        ways[46325052]["refs"].reverse()
    elif change == "missing_barrier":
        nodes[6738750072]["tags"].pop("barrier")
    elif change == "shared_ref_only":
        ways[1420649145]["refs"][1] = 6738750072
    elif change == "missing_platform_tag":
        nodes[3953464542]["tags"].clear()
    elif change == "wrong_turnstile":
        prior["access"]["gate_node"] = 2492542319
    else:
        source = source + [dict(pathway_id="new", from_stop_id="vic:rail:FSS_DP5", to_stop_id="vic:rail:FSS_CN1",
                                pathway_mode="7", is_bidirectional="0", traversal_time="25")]
    with pytest.raises(ValueError):
        audit.analyse(native, source, prior, nodes, ways)


def test_gate_id_cannot_hide_a_changed_coordinate(inputs):
    native, source, prior, nodes, ways = inputs
    changed = deepcopy(nodes)
    changed[6738750072]["point"] = changed[6738695240]["point"]
    with pytest.raises(ValueError, match="coordinate"):
        audit.analyse(native, source, prior, changed, ways)


def test_partial_walk_coverage_cannot_pass(inputs):
    native, source, prior, nodes, ways = inputs
    incomplete = dict(prior, egress=prior["egress"][:-1])
    with pytest.raises(ValueError, match="coverage"):
        audit.analyse(native, source, incomplete, nodes, ways)


def test_november_text_matches_windows_checkout(tmp_path, monkeypatch):
    raw = (audit.EVIDENCE_DIR / audit.BOTH).read_bytes().replace(b"\r\n", b"\n")
    (tmp_path / audit.BOTH).write_bytes(raw.replace(b"\n", b"\r\n"))
    monkeypatch.setattr(audit, "EVIDENCE_DIR", tmp_path)
    assert audit._read(audit.BOTH) == raw


def test_replay_matches_report(capsys):
    assert audit.main(["--json"]) == 0
    expected = ROOT / "docs/evidence/routing_station_boundaries_2026-12-23.json"
    assert capsys.readouterr().out == expected.read_text(encoding="utf-8")


@pytest.mark.parametrize("missing", [True, False])
def test_blocked_or_modified_evidence_disables_estimates(tmp_path, monkeypatch, capsys, missing):
    monkeypatch.setattr(audit, "EVIDENCE_DIR", tmp_path)
    if not missing:
        (tmp_path / audit.ENTRANCES).write_bytes(b"{}")
    assert audit.main(["--json"]) == (2 if missing else 1)
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == ("blocked" if missing else "failed")
    assert result["eligible_for_estimates"] is result["routing_ready"] is False
