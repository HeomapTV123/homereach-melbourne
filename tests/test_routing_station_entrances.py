"""Station entrance hypotheses and mutually exclusive street and station coverage."""
from copy import deepcopy
import json
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import check_routing_station_entrances as cli
import routing_station_entrances as audit
from routing_station_pathways import station_graph


@pytest.fixture(scope="module")
def evidence():
    return cli.baseline()


@pytest.fixture(scope="module")
def report(evidence):
    return cli.analyse(*evidence)


def test_full_coverage_and_no_estimate(report):
    assert [(p["from_stop"], p["to_stop"], p["full_day"], p["am"]) for p in report["pairs"]] == [
        ("26508", "12205", 93, 14), ("26508", "12204", 75, 12), ("26508", "12203", 2, 0)]
    assert len(report["egress"]) == 6
    for key in ("routing_ready", "eligible_for_estimates", "production_correction", "entrance_identity_verified",
                "physical_access_verified", "paid_access_verified", "step_free_access_verified"):
        assert report[key] is False
    assert report["journeys_computed"] == report["passenger_times_computed"] == 0


def test_footscray_uses_pre_gate_vertex_and_two_platform_branches(report):
    row = report["access"]
    assert row["vertex"] == 722309
    assert row["gate_node"] == 6208159034
    assert row["gate_edge"] == 1502690
    assert row["entrances"]["stop_id"] == "vic:rail:FSY_EN9"
    assert row["entrances"]["gap_m"] == 0.493
    assert len(row["entrances"]["ranked"]) == 15
    assert row["entrances"]["ranked"][1]["gap_m"] == 8.193
    assert row["gtfs"]["pathway_ids"] == ["vic:rail:FSY_EN9_26508_fare_gate_0"]
    assert row["gtfs"]["pathway_seconds"] == 30
    assert [(b["platform"], b["turn"]) for b in row["branches"]] == [("4", "left"), ("5", "right")]
    assert row["street"]["kept_edges"] == [3593936, 3593938]
    assert row["street"]["excluded_edges"] == [1502690, 1502702, 1502704, 4759541]
    assert (row["street"]["kept_mm"], row["street"]["excluded_mm"]) == (35575, 31014)


def test_flinders_order_and_mode_agreement(report):
    assert report["exit"]["stop_id"] == "vic:rail:FSS_sEN1"
    assert report["exit"]["gap_m"] == 1.350
    assert len(report["exit"]["ranked"]) == 11
    assert report["exit"]["counts_within_radius"] == {"0.5": 0, "1": 0, "2": 1, "5": 1}
    for row in report["egress"]:
        assert row["gtfs"]["stop_ids"] == [
            row["stop_id"], "vic:rail:FSS_DP6" if row["platform"] == "10" else "vic:rail:FSS_DP5",
            "vic:rail:FSS_CN1", "vic:rail:FSS_sEN1"]
        assert row["gtfs"]["reverse"] == [False, True, True]
        assert row["gtfs"]["gate_ids"] == []
        assert row["gate_node"] == 6738750072 and row["gate_status"] == "osm_only"
        assert row["decision"]["edge"] == (1263494 if row["platform"] == "10" else 4406982)
        assert row["concourse"]["edge"] == 1263528
        assert row["concourse"]["gap_m"] == 0.322
        assert row["concourse"]["offset_on_edge_m"] == 5.111
        assert row["gate_to_lower_stair_mm"] == 22810
        assert row["street"]["kept_edges"] == [] and row["street"]["kept_mm"] == 0
        assert row["street"]["excluded_edges"][-2:] == [1263528, 531247]
    assert {(r["platform"], r["ascent"]): (r["street"]["excluded_mm"], r["gtfs"]["pathway_seconds"])
            for r in report["egress"]} == {
        ("8", "escalator"): (142094, 162), ("8", "stairs"): (142311, 186),
        ("9", "escalator"): (145123, 162), ("9", "stairs"): (142470, 186),
        ("10", "escalator"): (167733, 180), ("10", "stairs"): (167899, 204)}


def test_platform_nine_wrong_way_escalator_cannot_return(report):
    assert report["excluded_originals"] == [{"stop_id": "12204", "against_movement": [4406981]}]
    options = {r["ascent"]: r for r in report["egress"] if r["platform"] == "9"}
    assert options["stairs"]["policies"] == ["direction", "unpowered"]
    assert options["escalator"]["policies"] == ["no_added_steps"]
    assert 4406974 in options["escalator"]["street"]["excluded_edges"]
    assert all(4406981 not in r["street"]["excluded_edges"] for r in options.values())


def test_every_native_edge_accounted_for_once(evidence, report):
    worker = evidence[0]["worker"]
    raw = worker["station_walks"]["edges"] + worker["station_directions"]["extra_edges"]
    edges = {e["edge_index"]: e for e in raw}
    paths = {r["stop_key"][2:]: r for r in evidence[0]["station_directions"]["walks"]}
    for row in [report["access"], *report["egress"]]:
        part = row["street"]
        assert not set(part["kept_edges"]).intersection(part["excluded_edges"])
        for policy in row["policies"]:
            walk = paths[row["stop_id"]]
            path = walk["original"] if walk[policy]["status"] == "original_clear" else walk[policy]
            assert part["kept_edges"] + part["excluded_edges"] == path["edge_indices"]
            assert part["kept_mm"] + part["excluded_mm"] == path["distance_mm"]
        assert [i for i in part["excluded_edges"] if edges[i]["is_link"]] == [part["stop_link"]]
        for name in ("kept", "excluded"):
            assert sum(edges[i]["length_mm"] for i in part[name + "_edges"]) == part[name + "_mm"]


def test_entrance_requires_unique_declared_candidate():
    point = [145, -38]
    stop = dict(stop_lon="145", stop_lat="-38", location_type="2")
    other = dict(stop, location_type="3")
    assert audit.entrances(point, {"hall": other, "entry": stop})["stop_id"] == "entry"
    for records in ({"hall": other}, {"a": stop, "b": dict(stop, stop_lat="-38.00001")},
                    {"far": dict(stop, stop_lat="-38.00002")}):
        with pytest.raises(ValueError, match="unique entrance"):
            audit.entrances(point, records)


def scene(evidence, role):
    native, station, _ = evidence
    worker = native["worker"]
    ref = next(r for r in native["input_preparation"]["reference_points"] if r["role"] == role)
    parent = ref["gtfs_station_reference"]["parent_station_id"]
    stops = {r["source_stop_id"]: deepcopy(r["source_fields"]) for r in worker["observation"]["selected_locations"]
             if r["source_fields"]["parent_station"] == parent}
    levels = {s["level_id"]: float(s["level_index"]) for s in station["source"]["levels"]}
    graph = station_graph(stops, levels, [r for r in station["source"]["pathways"] if r["from_stop_id"] in stops])
    edges = {e["edge_index"]: e for e in worker["station_walks"]["edges"] + worker["station_directions"]["extra_edges"]}
    ways = {w["way_id"]: w for w in worker["station_directions"]["ways"]}
    rows = {r["stop_key"][2:]: r for r in native["station_directions"]["walks"]}
    return graph, ref, deepcopy(rows), deepcopy(edges), deepcopy(ways)


@pytest.mark.parametrize("change,reason", [
    ("reverse_only", "fare gate"), ("other_fork", "platform fork"), ("missing_gate", "turnstile"),
    ("multiple_gates", "turnstile"), ("bad_distance", "reconcile"), ("retained_link", "LINK")])
def test_access_requires_gate_order_branch_and_accounting(evidence, change, reason):
    graph, ref, rows, edges, ways = scene(evidence, "origin")
    if change == "reverse_only":
        # Leave the reverse exit record and the fare gate to platform 4 intact.
        key = "vic:rail:FSY_EN9"
        graph.outgoing[key] = [a for a in graph.outgoing[key] if a.target != "26508"]
    elif change == "other_fork":
        rows["15521"]["original"]["edge_indices"][3] = 1502702
    elif change == "missing_gate":
        ways[241661382]["nodes"][1]["barrier"] = None
    elif change == "multiple_gates":
        ways[241661382]["nodes"][0]["barrier"] = "turnstile"
    elif change == "bad_distance":
        rows["26508"]["original"]["distance_mm"] += 1
    else:
        edges[3593938]["is_link"] = True
    with pytest.raises(ValueError, match=reason):
        audit.access_check(graph, ref, "26508", rows, edges, ways)


@pytest.mark.parametrize("change,reason", [
    ("wrong_side", "between decision"), ("second_crossing", "turnstile"), ("reverse_stair", "descending"),
    ("wrong_mode", "levels or modes"), ("far_concourse", "projection")])
def test_exit_requires_ordered_gate_and_stairs(evidence, change, reason):
    graph, ref, rows, edges, ways = scene(evidence, "destination")
    path = rows["12205"]["original"]
    if change == "wrong_side":
        graph.stops["vic:rail:FSS_CN1"].update(stop_lon="144.967095", stop_lat="-37.817945")
    elif change == "second_crossing":
        # Visit the same gate again away from the shared endpoint.
        edges[1263522]["geometry"].insert(1, edges[1263528]["geometry"][0])
    elif change == "reverse_stair":
        edges[531247]["geometry"].reverse()
    elif change == "wrong_mode":
        graph.outgoing["12205"] = [a for a in graph.outgoing["12205"] if a.mode != "4"]
    else:
        graph.stops["vic:rail:FSS_CN1"]["stop_lat"] = "-37.816"
    with pytest.raises(ValueError, match=reason):
        audit.egress_check(graph, ref, "vic:rail:FSS_sEN1", "12205", path, ["direction"], edges, ways)


@pytest.mark.parametrize("status", ["original_clear", "no_path_within_limit", "search_cap_reached"])
def test_no_fallback_to_an_unsafe_original(evidence, status):
    row = deepcopy(next(r for r in evidence[0]["station_directions"]["walks"] if r["stop_key"] == "2:12204"))
    row["direction"] = dict(status=status)
    with pytest.raises(ValueError, match="movement|variant"):
        audit.variants(row)


def test_projection_ignores_links_and_rejects_equal_segments():
    stop = dict(stop_lon="145", stop_lat="-38")
    edge = dict(edge_index=1, geometry=[[144.9999, -38], [145.0001, -38]], is_link=False)
    with pytest.raises(ValueError, match="No close projection"):
        audit.project(stop, [dict(edge, is_link=True)])
    with pytest.raises(ValueError, match="Ambiguous"):
        audit.project(stop, [edge, dict(edge, edge_index=2)])


def test_mixed_snapshots_rejected(evidence):
    native, stations, review = evidence
    with pytest.raises(ValueError, match="snapshots"):
        cli.analyse(native, stations, dict(review, service_date="2026-10-14"))


def test_offline_cli_reproduces_archived_result(capsys):
    assert cli.main(["--json"]) == 0
    data = (ROOT / "docs/evidence/routing_station_entrances_2026-12-22.json").read_text(encoding="utf-8")
    assert capsys.readouterr().out == data


@pytest.mark.parametrize("missing", [True, False])
def test_cli_refuses_missing_or_changed_input(tmp_path, monkeypatch, capsys, missing):
    monkeypatch.setattr(cli, "EVIDENCE_DIR", tmp_path)
    if not missing:
        (tmp_path / next(iter(cli.EVIDENCE))).write_text("{}", encoding="utf-8")
    assert cli.main(["--json"]) == (2 if missing else 1)
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == ("blocked" if missing else "failed")
    assert result["eligible_for_estimates"] is False and result["journeys_computed"] == 0
