"""Regression checks for Flinders Street levels, platform identity and gate evidence."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import check_routing_flinders_levels as cli
import routing_flinders_levels as model

REPORT = ROOT / "docs/evidence/routing_flinders_levels_2026-12-24.json"


@pytest.fixture(scope="module")
def inputs():
    return cli.inputs()


@pytest.fixture(scope="module")
def result(inputs):
    return cli.calculate(*inputs)


def test_offline_report_bytes_outside_repository(tmp_path):
    actual = subprocess.check_output([sys.executable, "-I", "-B", cli.__file__, "--json"], cwd=tmp_path)
    assert actual == REPORT.read_bytes()


def test_research_outcome_is_separate_from_the_data_check(result):
    assert result["status"] == "passed" and result["research_only"]
    assert result["physical_review"] == "partial" and result["trip_seconds"] is None
    assert result["passenger_estimates_published"] == 0
    for key in ("historical_operations_verified", "continuous_access_verified", "level_continuity_verified",
                "wide_lane_identity_verified", "feed_levels_changed", "paid_access_verified",
                "step_free_access_verified", "eligible_for_estimates", "routing_ready", "production_correction"):
        assert result[key] is False


def test_count_source_rows_once_and_compare_the_same_peers(result):
    data = result["feed"]
    assert data["stops_by_level"] == {"-1": 18, "0": 27, "1": 13}
    assert (data["stops"], data["street_entrances_at_zero"], data["station_rows"]) == (58, 11, 157)
    assert (data["walkway_rows"], data["changing_walkways"], data["swanston_changing_walkways"]) == (91, 37, 22)
    assert data["equal_seconds"] == ["DP2", "LI2", "LI3", "LI4", "LI5"]
    assert len(data["peers"]) == 11
    for key, north, south, outer in (("LI2", 42, 36, 30), ("LI3", 48, 54, 36),
                                     ("LI4", 66, 72, 54), ("LI5", 84, 90, 72)):
        assert data["peers"][key] == dict(sEN2_s=north, sEN3_s=south, CN1_s=outer,
                                          clocks_stairs_s=12, equal_to_clocks=True)
    assert not data["peers"]["DP5"]["equal_to_clocks"]
    assert data["li5_to_sen2"] == dict(pathway="vic:rail:FSS_sEN2_vic:rail:FSS_LI5_walkway_1",
                                        reverse=True, from_level=1, to_level=0, mode="1",
                                        seconds=84, grade=None, same_level=False)


def test_hypotheses_leave_graph_and_station_data_unchanged(inputs):
    graph = model.graph_for(inputs[3], inputs[4], model.FSS)
    saved = deepcopy(graph)
    levels = model.level_review(graph, inputs[4])
    assert graph == saved and not levels["controls_used_for_routing"]
    li5, north = levels["diagnostic_relabels"]
    assert (li5["original"], li5["hypothetical"], len(li5["affected"])) == (1, 0, 5)
    assert {e["peer"] for e in li5["affected"] if e["mode"] == "5" and not e["crosses_after"]} == {"12204", "12205"}
    assert [e["peer"] for e in li5["affected"] if e["crosses_after"]] == ["vic:rail:FSS_CN1"]
    assert (north["original"], north["hypothetical"], len(north["affected"])) == (0, 1, 12)
    assert [e["peer"] for e in north["affected"] if e["crosses_after"]] == ["26170"]


@pytest.mark.parametrize("start,end,field,value", [
    ("sEN2", "LI5", "is_bidirectional", "0"), ("sEN3", "DP3", "is_bidirectional", "0"),
    ("CN1", "LI2", "pathway_mode", "2"), ("sEN1", "CN1", "traversal_time", "13"),
    ("sEN2", "LI4", "traversal_time", "65"), ("sEN2", "DP3", "to_stop_id", "vic:rail:FSS_DP2"),
])
def test_changed_links_need_a_new_review(inputs, start, end, field, value):
    *args, raw = inputs
    changed = deepcopy(raw)
    p, = [r for r in changed["pathways"] if r["from_stop_id"] == model.FSS + start
          and r["to_stop_id"] == model.FSS + end]
    p[field] = value
    with pytest.raises(ValueError):
        cli.calculate(*args, changed)


@pytest.mark.parametrize("name,level", [("sEN2", "Level 1"), ("LI5", "Level 0"), ("CN1", "Level 0")])
def test_no_silent_level_override(inputs, name, level):
    prior, source, streets, raw, tables = inputs
    changed = deepcopy(raw)
    changed[model.FSS + name]["level_id"] = level
    with pytest.raises(ValueError):
        cli.calculate(prior, source, streets, changed, tables)


def test_platform_conflicts_do_not_merge_platforms(result):
    pairs = result["lifts"]
    assert [v["upper_join"] for v in pairs.values()] == [13055350565, 13055350564, 13055350563, 13055350562]
    assert all(v["upper_way_level"] is None for v in pairs.values())
    platforms = {k: p for entry in pairs.values() for k, p in entry["platforms"].items()}
    assert len({p["stop"] for p in platforms.values()}) == len(platforms) == 8
    assert [k for k, v in platforms.items() if v["reference_check"] == "conflict"] == ["3", "8"]
    assert [k for k, v in platforms.items() if v["reference_check"] == "absent"] == ["2", "6", "7"]
    assert platforms["8"]["tagged_stop"] == platforms["9"]["tagged_stop"] == "12204"
    assert (platforms["8"]["stop"], platforms["9"]["stop"]) == ("12205", "12204")
    assert (pairs["LI5"]["elevator"], pairs["LI5"]["shaft"]) == (5856680745, 1166108791)


def test_swapped_platform_point_fails_even_if_osm_reference_matches(inputs):
    prior, source, streets, raw, tables = inputs
    stops = deepcopy(raw)
    for key in ("stop_lon", "stop_lat"):
        stops["12205"][key] = stops["12204"][key]
    with pytest.raises(ValueError, match="outline"):
        cli.calculate(prior, source, streets, stops, tables)


@pytest.mark.parametrize("key,tag,value", [
    ("1166108791", "level", "0"), ("1166108789", "building:part", "roof"),
    ("1166108775", "wheelchair", "no"), ("1166108781", "level", "0"),
    ("1420649141", "level", "0"), ("113689449", "name", "Platform 9"),
])
def test_altered_landing_shaft_or_platform_requires_review(inputs, key, tag, value):
    prior, raw, *args = inputs
    source = deepcopy(raw)
    source["ways"][key]["tags"][tag] = value
    with pytest.raises(ValueError):
        cli.calculate(prior, source, *args)


def test_unlinked_lower_spur_cannot_use_coordinate_proximity(inputs):
    prior, raw, *args = inputs
    source = deepcopy(raw)
    source["ways"]["1166108781"]["refs"][-1] = 10846033635
    with pytest.raises(ValueError, match="lower lift"):
        cli.calculate(prior, source, *args)


def test_fence_and_detached_node_are_separate(result):
    gates = result["fare_boundary"]
    assert len(gates["on_fence"]) == 17 and 6738750071 not in gates["on_fence"]
    assert gates["detached"] == [dict(node=6738750071, fence_gap_mm=635, position_flagged=True)]
    assert gates["corridor_gates"] == {"185737824": 6738750072, "1420649145": 6738695240}
    assert gates["candidate"] == 6738695240
    for k in ("mapped_clear_width_mm", "wheelchair_lane_node", "exit_direction_on_date", "operation_on_date",
              "gate_seconds"):
        assert gates[k] is None


@pytest.mark.parametrize("name,value", [("width", "1.2"), ("wheelchair", "yes"), ("direction", "out"),
                                        ("tactile_paving", "yes"), ("opening_hours", "24/7")])
def test_new_lane_evidence_requires_review_even_on_an_adjacent_gate(inputs, name, value):
    prior, raw, *args = inputs
    source = deepcopy(raw)
    source["barrier_nodes"]["6738792185"]["tags"][name] = value
    with pytest.raises(ValueError, match="lane-specific"):
        cli.calculate(prior, source, *args)


def test_detached_node_cannot_be_snapped_or_silently_connected(inputs):
    prior, raw, *args = inputs
    source = deepcopy(raw)
    source["barrier_nodes"]["6738750071"]["point"] = source["barrier_nodes"]["6738695240"]["point"]
    with pytest.raises(ValueError, match="detached"):
        cli.calculate(prior, source, *args)
    source = deepcopy(raw)
    source["highway_memberships"]["1420649145"].append(6738750071)
    with pytest.raises(ValueError, match="membership"):
        cli.calculate(prior, source, *args)


def test_missing_and_changed_evidence_fail_closed(tmp_path, capsys, monkeypatch):
    other = tmp_path / "other.json"
    monkeypatch.setattr(cli, "MAP", other)
    assert cli.main(["--json"]) == 2
    assert json.loads(capsys.readouterr().out)["status"] == "blocked"
    other.write_bytes(b"{}")
    assert cli.main(["--json"]) == 1
    report = json.loads(capsys.readouterr().out)
    assert report["status"] == "failed" and not report["continuous_access_verified"]
