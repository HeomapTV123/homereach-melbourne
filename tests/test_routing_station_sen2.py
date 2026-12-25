"""Boundary geometry, directed pathways and the limits of the sEN2 evidence."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import check_routing_station_sen2 as cli
import routing_station_sen2 as audit


REPORT = ROOT / "docs/evidence/routing_station_sen2_2026-12-24.json"


@pytest.fixture(scope="module")
def inputs():
    return cli.inputs()


@pytest.fixture(scope="module")
def result(inputs):
    return cli.calculate(*inputs)


def test_pinned_report_is_reproducible_outside_project(tmp_path):
    output = subprocess.check_output([sys.executable, "-I", "-B", cli.__file__, "--json"], cwd=tmp_path)
    assert output == REPORT.read_bytes()


def test_only_the_data_checks_pass(result):
    assert result["status"] == "passed" and result["research_only"]
    assert result["physical_review"] == "partial" and result["trip_seconds"] is None
    assert result["passenger_estimates_published"] == 0
    for flag in ("continuous_access_verified", "step_free_access_verified", "equipment_operation_verified",
                 "physical_access_verified", "paid_access_verified", "entrance_identity_verified",
                 "routing_ready", "eligible_for_estimates", "production_correction"):
        assert result[flag] is False
    north = result["north_exit"]
    assert not north["permitted_for_timing"]
    for key in ("confirmed_wide_lane", "gate_open_outbound_on_date", "gate_extra_seconds",
                "kerb_height_mm", "minimum_width_mm", "slope"):
        assert north[key] is None


def test_fence_precedes_both_entrance_references(result):
    north = result["north_exit"]
    assert north["nodes"][9:13] == [1964021911, 6738695240, 13316343402, 591431015]
    assert north["wheelchair_yes_nodes"] == [5856680745, 13316343402]
    assert north["ways_without_explicit_level"] == north["ways"]
    assert north["gate_to_marker_mm"] == 5498
    positions = north["position_mm"]
    assert [positions[str(k)] for k in (5856680745, 6738695240, 13316343402, 591431015, 591431019)] == [
        0, 74756, 80254, 84629, 123406]
    assert result["comparisons"][0]["nearest_entrance_gap_mm"] == 3424
    p = north["projected_locations"]
    assert (p["LI5"]["from_lift_mm"], p["LI5"]["lateral_mm"]) == (6943, 526)
    assert p["sEN2"] == dict(edge=[13316343402, 591431015], from_lift_mm=83581, lateral_mm=804, remaining_mm=39825)
    assert north["projected_overlap_mm"] == 3327
    assert p["sEN2"]["remaining_mm"] + north["projected_overlap_mm"] == 43152


def test_nearby_turnstiles_are_not_graph_connections(result):
    matches = {m["marker"]: m for m in result["comparisons"]}
    for marker, fence, node, gap in ((13306187130, 1420649154, 13055350585, 460),
                                     (13306187131, 1420649155, 6738695239, 176)):
        row = matches[marker]
        assert row["entrance"] == "sEN3"
        hit = row["crossings"][0]
        assert hit["kind"] == "line_crossing_only" and hit["shared_gate"] is None
        assert (hit["way"], hit["nearest_turnstile"], hit["nearest_turnstile_gap_mm"]) == (fence, node, gap)
    for marker, gate, stairs in ((13316343402, 6738695240, False), (13293687371, 6738750072, True)):
        row = matches[marker]
        hit = row["crossings"][0]
        assert hit["kind"] == "shared_turnstile" and hit["way"] == 717565131 and hit["shared_gate"] == gate
        assert row["route_uses_stairs"] is stairs
    for row in matches.values():
        other = row["crossings"][1]
        assert other["way"] == 1079618329 and other["kind"] == "other_layer_no_shared_node"
        assert other["shared_gate"] is other["nearest_turnstile"] is None


def test_same_position_different_id_is_not_a_gate_connection(inputs):
    _, traces, streets, barriers, stops, _ = inputs
    ways, nodes = deepcopy(streets)
    nodes[1] = nodes[audit.GATE]
    ways[audit.FENCE]["refs"][1] = 1
    ids = traces[audit.MARKER]["nodes"]
    hit = audit.crossings(ways, nodes, ids, barriers)[0]
    assert hit["nearest_turnstile_gap_mm"] == 0 and hit["shared_gate"] is None
    with pytest.raises(ValueError, match="gate identity"):
        audit.compare_exits(traces, ways, nodes, barriers, stops)


@pytest.mark.parametrize("end", [13316343402, 591431015])
def test_fence_that_touches_or_follows_route_requires_review(inputs, end):
    ways, nodes = deepcopy(inputs[2])
    ways[audit.FENCE]["refs"] = [6738695240, end]
    with pytest.raises(ValueError, match="Ambiguous"):
        audit.crossings(ways, nodes, inputs[1][audit.MARKER]["nodes"], [audit.FENCE])


@pytest.mark.parametrize("idx,key,tag,value", [
    (1, 6738695240, "barrier", "gate"), (1, 6738695240, "width", "0.9"),
    (1, 6738695240, "wheelchair", "no"), (1, 6738695240, "direction", "entry"),
    (1, 6738695240, "locked", "yes"), (1, 5856680745, "level", "0"),
    (1, 13316343402, "wheelchair", "limited"), (1, 591431017, "kerb", "raised"),
    (0, 1420649145, "oneway:foot", "-1"), (0, 1420649145, "level", "1"),
    (0, 1163237368, "highway", "steps"), (0, 46324976, "incline", "8%"),
    (0, 46324976, "access", "private"), (0, 1079618329, "layer", "0"), (0, 717565131, "level", "1"),
])
def test_changed_geometry_or_permissions_need_review(inputs, idx, key, tag, value):
    old, traces, streets, *rest = inputs
    changed = deepcopy(streets)
    changed[idx][key]["tags"][tag] = value
    with pytest.raises(ValueError):
        cli.calculate(old, traces, changed, *rest)


def test_cannot_skip_gate_even_with_original_start_and_end(inputs):
    trace = deepcopy(inputs[1][audit.MARKER])
    trace["nodes"].remove(audit.GATE)
    trace["ways"].remove(1420649145)
    with pytest.raises(ValueError, match="Noncontiguous"):
        audit.check_trace(trace, audit.MARKER, *inputs[2])


def test_supplement_must_match_earlier_map(inputs):
    source = json.loads(cli.MAP.read_bytes())
    source["nodes"][str(audit.MARKER)]["point"][0] += 1e-6
    with pytest.raises(ValueError, match="Conflicting"):
        audit.checked_map(source, *inputs[2], inputs[1])


def test_entrance_label_cannot_resolve_the_level_change(result):
    data = result["feed"]
    assert (data["station_rows"], data["explicit_gate_rows"]) == (157, 0)
    assert data["sen2_links"] == 12 and data["sen2_level_changing_walkways"] == 11
    assert data["same_level_peer"] == "26170"
    assert data["gate_time_in_walkway"] is None
    assert not data["level_continuity_verified"] and not data["lift_to_entrance_cost_used"]
    labels = data["wheelchair_boarding_by_entrance"]
    assert len(labels) == 11 and labels["vic:rail:FSS_sEN2"] == labels["vic:rail:FSS_sEN1"] == "1"
    for platform, stop in (("8", "12205"), ("9", "12204")):
        route = data["arrivals"][platform]
        assert route["steps"] == [stop, "vic:rail:FSS_LI5", "vic:rail:FSS_sEN2"]
        assert route["levels"] == [0, 1, 0] and route["strict_path"] is None
        assert route["reverse_walkway"] and (route["lift_seconds"], route["walkway_seconds"]) == (120, 84)


@pytest.mark.parametrize("key,value", [("is_bidirectional", "0"), ("pathway_mode", "7"), ("traversal_time", "85")])
def test_changed_outbound_walkway_requires_review(inputs, key, value):
    old, _, _, _, stops, tables = inputs
    changed = deepcopy(tables)
    row, = [p for p in changed["pathways"] if p["from_stop_id"] == "vic:rail:FSS_sEN2"
            and p["to_stop_id"] == "vic:rail:FSS_LI5"]
    row[key] = value
    with pytest.raises(ValueError):
        audit.feed_review(stops, changed, old["evidence"])


def test_cannot_silently_accept_new_entrance_or_level_evidence(inputs):
    old, _, _, _, stops, tables = inputs
    for key, value in (("level_id", "Level 1"), ("wheelchair_boarding", "2")):
        changed = deepcopy(stops)
        changed["vic:rail:FSS_sEN2"][key] = value
        with pytest.raises(ValueError):
            audit.feed_review(changed, tables, old["evidence"])


def test_existing_assumptions_cannot_be_upgraded(inputs):
    old = dict(inputs[0], physical_review="complete")
    with pytest.raises(ValueError, match="historical"):
        cli.calculate(old, *inputs[1:])


def test_missing_and_incorrect_inputs_fail_closed(tmp_path, capsys):
    path = tmp_path / "other.osm.pbf"
    assert cli.main(["--osm", str(path), "--json"]) == 2
    assert json.loads(capsys.readouterr().out)["status"] == "blocked"
    path.write_bytes(b"wrong snapshot")
    assert cli.main(["--osm", str(path), "--json"]) == 1
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "failed" and not result["continuous_access_verified"]
