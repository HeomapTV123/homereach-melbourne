"""Tests for the distinction between mapped gate connectivity and physical access."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import check_routing_flinders_turnstiles as cli
import routing_flinders_turnstiles as model

REPORT = ROOT / "docs/evidence/routing_flinders_turnstiles_2026-12-24.json"
G1, G2, G3 = 6738695240, 6738792185, 6738792186


@pytest.fixture(scope="module")
def inputs():
    return cli.inputs()


@pytest.fixture(scope="module")
def result(inputs):
    return cli.calculate(*inputs)


def test_report_matches_offline_outside_repo(tmp_path):
    raw = subprocess.check_output([sys.executable, "-I", "-B", cli.__file__, "--json"], cwd=tmp_path)
    assert raw == REPORT.read_bytes()


def test_data_checks_do_not_approve_passenger_access(result):
    assert result["status"] == "passed" and result["physical_review"] == "partial" and result["research_only"]
    assert result["trip_seconds"] is None and result["passenger_estimates_published"] == 0
    for k in ("continuous_access_verified", "step_free_access_verified", "physical_access_verified",
              "paid_access_verified", "wide_lane_identity_verified", "level_continuity_verified",
              "historical_operations_verified", "feed_levels_changed", "routing_ready",
              "eligible_for_estimates", "production_correction"):
        assert result[k] is False
    gates = result["gates"]
    assert all(gates[k] is None for k in ("wide_lane_node", "outbound_on_service_date", "gate_seconds"))
    assert not result["corridors"]["outbound_permission_verified"]


def test_same_three_different_rankings(result):
    g = result["gates"]
    assert g["marker_to_feed_mm"] == 3424
    assert g["marker_rank"] == dict(nearest_three=[G1, G2, G3], first_margin_mm=91, fourth_mm=23203,
                                    g1_g2_plan_bisector_mm=385)
    assert g["feed_rank"] == dict(nearest_three=[G2, G1, G3], first_margin_mm=87, fourth_mm=25252,
                                  g1_g2_plan_bisector_mm=586)
    assert [(r["to_marker_mm"], r["to_feed_mm"]) for r in g["candidates"]] == [
        (5498, 8862), (5589, 8775), (6129, 9021)]


def test_face_outward_and_measure_point_spacing_only(result):
    g = result["gates"]
    rows = g["candidates"]
    assert [(r["node"], r["from_previous_mm"], r["facing_exit"], r["plan_gap_to_corridor_mm"])
            for r in rows] == [(G1, None, "on_path", 0), (G2, 1305, "left", 1304), (G3, 1426, "left", 2729)]
    assert [r["highway_ways"] for r in rows] == [[1420649145], [], []]
    assert all(r["clear_width_mm"] is None for r in rows)
    assert (g["row_chord_mm"], g["row_bearing_deg"], g["deviation_from_perpendicular_deg"]) == (2729, 341.373, 0.317)
    assert (g["approach_bearing_deg"], g["exit_bearing_deg"]) == (71.056, 71.157)
    assert g["detached"] == dict(node=6738750071, fence_gap_mm=635, position_flagged=True)
    assert g["detached_to_marker_mm"] == 11250


def test_exact_component_only():
    ways = {100: dict(refs=[10, 12]), 101: dict(refs=[14, 12]), 102: dict(refs=[8, 9])}
    assert set(model.component(ways, 10)) == {100, 101}
    assert model.component(ways, 11) == {}
    assert model.component(ways, 14) == model.component(ways, 10)


def test_cycles_and_alternate_exit():
    graph = model.corridor_graph({1: dict(refs=[1, 2, 3, 4]), 2: dict(refs=[1, 3]), 3: dict(refs=[2, 4])})
    assert sorted(model.sequences(graph, 1, 4)) == [[1, 2, 3, 4], [1, 2, 4], [1, 3, 2, 4], [1, 3, 4]]
    assert list(model.sequences(graph, 1, 4, omit=2)) == [[1, 3, 4]]
    assert not list(model.sequences(graph, 1, 4, omit=4))
    assert not list(model.sequences(graph, 1, 4, omit=1))


@pytest.mark.parametrize("duplicate", [[4, 4], [4, 3], [3, 4]])
def test_parallel_or_zero_edges_cannot_silently_collapse(duplicate):
    with pytest.raises(ValueError, match="parallel"):
        model.corridor_graph({1: dict(refs=[3, 4]), 2: dict(refs=duplicate)})


def test_corridor_cut_and_coverage(result):
    c = result["corridors"]
    assert (c["ways"], c["nodes"], c["edges"], c["simple_sequences"]) == (39, 77, 84, 144)
    assert c["mandatory_nodes"] == [5856680745, 13055350562, 1964021911, G1, 13316343402]
    assert c["only_fence_intersection"] == G1
    assert c["sequences_after_node_removal"] == {str(G1): 0, str(G2): 144, str(G3): 144}
    assert len(c["ways_on_sequences"]) == 15 and not c["ways_with_explicit_level"]
    assert c["ways_tagged_wheelchair_yes"] == [185737823]
    assert 185737823 not in {leg["way"] for leg in c["legs"]}


def test_leg_distances_do_not_include_platform_or_street(result):
    c = result["corridors"]
    assert (len(c["shortest_nodes"]), c["shortest_mm"], c["next_shortest_mm"]) == (12, 80254, 112805)
    assert [(r["length_mm"], r["from_lift_mm"]) for r in c["legs"]] == [
        (8940, 8940), (47012, 55952), (18804, 74756), (5498, 80254)]
    assert sum(r["length_mm"] for r in c["legs"]) == c["shortest_mm"]


def test_feed_geometry_does_not_supply_a_gate(result):
    control = result["feed_control"]
    assert not control["chord_used_as_walk"] and not control["lane_inferred"]
    assert control["chord_crosses_fence_edge"] == [6738792188, G1]
    assert (control["plan_gap_to_gate_mm"], control["nearest_on_fence_node"]) == (13798, G1)
    link = control["walkway"]
    assert link["reverse"] and link["seconds"] == 84
    assert (link["from_level"], link["to_level"], link["grade"]) == (1, 0, None)


def test_lower_platform_proximity_is_not_a_guidance_line(result):
    t = result["tactile"]
    assert (t["window_m"], t["node_hits"], t["shared_nodes"]) == (1, 0, [])
    assert [v["name"] for v in t["platform_edges"] if v["crosses_in_plan"]] == [
        f"Platform {n}" for n in range(4, 9)]
    assert all(r["level"] == "-1" for r in t["platform_edges"])
    assert t["platform_edges"][-1]["gap_to_path_mm"] == 352
    assert not t["guidance_line_identified"]


@pytest.mark.parametrize("tag,value", [
    ("wheelchair", "yes"), ("width", "1.2"), ("direction", "exit"),
    ("oneway:foot", "yes"), ("tactile_paving", "yes"), ("level", "1"),
])
def test_adjacent_gate_changes_trigger_reassessment(inputs, tag, value):
    prior, snapshot, (sen2, raw, *rest) = inputs
    changed = deepcopy(raw)
    changed["barrier_nodes"][str(G2)]["tags"][tag] = value
    with pytest.raises(ValueError, match="tags conflict" if tag == "level" else "gate attributes"):
        cli.calculate(prior, snapshot, (sen2, changed, *rest))


@pytest.mark.parametrize("n", [G2, G3, 6738750071])
def test_new_nearby_joins_are_not_silently_used(inputs, n):
    prior, snapshot, (sen2, raw, *rest) = inputs
    changed = deepcopy(raw)
    changed["highway_memberships"]["1420649145"].append(n)
    with pytest.raises(ValueError, match="disconnected|membership"):
        cli.calculate(prior, snapshot, (sen2, changed, *rest))


@pytest.mark.parametrize("kind", ["orphan", "missing", "point", "elevator", "level", "width", "node", "tagged_way",
                                  "missing_outline", "window", "barrier", "tactile"])
def test_reject_drift_in_component_and_tactile_evidence(inputs, kind):
    prior, raw, args = inputs
    changed = deepcopy(raw)
    if kind == "orphan":
        changed["nodes"]["1"] = dict(point=[0, 0], tags={})
    elif kind == "missing":
        del changed["ways"]["1420649145"]
    elif kind == "point":
        changed["nodes"][str(model.LIFT)]["point"][1] -= .001
    elif kind == "elevator":
        changed["ways"]["1420649139"]["tags"]["highway"] = "elevator"
    elif kind in ("level", "width"):
        changed["ways"]["1420649147"]["tags"][kind] = "1"
    elif kind == "node":
        changed["tactile_nodes"]["123"] = changed["nodes"][str(G1)]
    elif kind == "tagged_way":
        changed["tactile_ways"]["123"] = changed["ways"]["1420649145"]
    elif kind == "missing_outline":
        del changed["tactile_ways"]["1476663841"]
    elif kind == "window":
        changed["window_m"] = 3
    elif kind == "barrier":
        changed["nodes"][str(G1)]["tags"]["width"] = "1.25"
    else:
        changed["nodes"][str(model.JUNCTION)]["tags"]["tactile_paving"] = "yes"
    with pytest.raises(ValueError):
        cli.calculate(prior, changed, args)


@pytest.mark.parametrize("kind", ["extra", "bidirectional", "reference", "verified"])
def test_prior_and_feed_changes(inputs, kind):
    prior, snapshot, (sen2, source, streets, stops, tables) = inputs
    status, feed, ids = deepcopy(prior), deepcopy(tables), deepcopy(stops)
    row, = [r for r in feed["pathways"] if (r["from_stop_id"], r["to_stop_id"]) == (model.NORTH, model.FSS + "LI5")]
    if kind == "extra":
        row["min_width"] = "1.3"
    elif kind == "bidirectional":
        row["is_bidirectional"] = "0"
    elif kind == "verified":
        status["wide_lane_identity_verified"] = True
    else:
        marker = snapshot["nodes"][str(model.MARKER)]["point"]
        ids[model.NORTH].update(stop_lon=str(marker[0]), stop_lat=str(marker[1]))
    with pytest.raises(ValueError):
        cli.calculate(status, snapshot, (sen2, source, streets, ids, feed))


def test_missing_and_modified_snapshots_fail_closed(tmp_path, monkeypatch, capsys):
    missing = tmp_path / "missing.json"
    monkeypatch.setattr(cli, "MAP", missing)
    assert cli.main(["--json"]) == 2
    assert json.loads(capsys.readouterr().out)["status"] == "blocked"
    missing.write_bytes(b"{}")
    assert cli.main(["--json"]) == 1
    failure = json.loads(capsys.readouterr().out)
    assert failure["status"] == "failed" and not failure["eligible_for_estimates"]
    assert failure["passenger_estimates_published"] == 0 and not failure["continuous_access_verified"]
