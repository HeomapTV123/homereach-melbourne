"""Directed station pathway diagnostics use GTFS records, never a fare or access decision."""
import json
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import routing_station_pathways as audit
import check_routing_station_pathways as cli


def link(name, start, end, mode, time, both="1"):
    return dict(pathway_id=name, from_stop_id=start, to_stop_id=end, pathway_mode=str(mode),
                traversal_time=str(time), is_bidirectional=both)


@pytest.fixture
def source():
    levels = {"street": 0, "upper": 1}
    stops = {k: dict(stop_id=k, level_id=level, parent_station="rail:west", location_type=kind)
             for k, level, kind in [("entry", "street", "2"), ("hall", "upper", "3"),
                                    ("gate", "upper", "3"), ("1", "upper", "")]}
    paths = [link("stairs", "entry", "hall", 2, 25), link("escalator", "entry", "hall", 4, 15),
             link("corridor", "gate", "hall", 1, 9), link("in", "gate", "1", 6, 4, "0"),
             link("out", "1", "gate", 7, 6, "0")]
    return stops, levels, paths


def test_reverse_directions_and_parallel_stairs_are_preserved(source):
    graph = audit.station_graph(*source)
    access = audit.shortest(graph, "entry", "1")
    assert access["pathway_ids"] == ["escalator", "corridor", "in"]
    assert access["reverse"] == [False, True, False]
    assert access["level_indices"] == [0, 1, 1, 1]
    assert access["gate_ids"] == ["in"] and access["pathway_seconds"] == 28
    egress = audit.shortest(graph, "1", "entry")
    assert egress["pathway_ids"] == ["out", "corridor", "escalator"]
    assert egress["pathway_seconds"] == 30
    fixed = audit.shortest(graph, "entry", "1", "unpowered")
    assert fixed["pathway_ids"] == ["stairs", "corridor", "in"]
    assert fixed["pathway_seconds"] == 38
    assert audit.shortest(graph, "entry", "1", "same_level") is None
    assert audit.shortest(graph, "entry", "1", "without_gates") is None


def test_no_invented_return_through_one_way_gate(source):
    source[2].pop()
    assert audit.shortest(audit.station_graph(*source), "1", "entry") is None


def test_cross_level_walkway_does_not_pass_same_level_screen(source):
    source[2].append(link("grade", "entry", "gate", 1, 2))
    graph = audit.station_graph(*source)
    route = audit.shortest(graph, "entry", "1")
    assert route["pathway_seconds"] == 6
    assert route["level_changes_without_vertical_mode"] == ["grade"]
    assert audit.shortest(graph, "entry", "1", "same_level") is None
    assert audit.shortest(graph, "gate", "1", "same_level")["gate_ids"] == ["in"]


def test_internal_platforms_stay_visible_and_no_gate_is_not_a_paid_access_claim(source):
    stops, _, paths = source
    stops["2"] = dict(stops["1"], stop_id="2")
    paths.extend([link("transfer", "gate", "2", 1, 11), link("second", "2", "1", 1, 12)])
    route = audit.shortest(audit.station_graph(*source), "entry", "1", "without_gates")
    assert route["intermediate_platforms"] == ["2"]
    assert not route["gate_ids"]
    graph = audit.station_graph(*source)
    assert audit.shortest(graph, "entry", "1", "without_gates", allow_other_platforms=False) is None
    assert audit.shortest(graph, "entry", "1", allow_other_platforms=False)["gate_ids"] == ["in"]


@pytest.mark.parametrize("profile,start,end", [
    ("unknown", "entry", "1"), ("recorded", "other", "1"), ("recorded", "1", "1")])
def test_invalid_requests_never_turn_into_empty_paths(source, profile, start, end):
    with pytest.raises(ValueError):
        audit.shortest(audit.station_graph(*source), start, end, profile)


def test_different_ids_with_equal_level_index_remain_on_one_level(source):
    source[0]["1"]["level_id"] = "also_upper"
    source[1]["also_upper"] = 1.0
    route = audit.shortest(audit.station_graph(*source), "gate", "1", "same_level")
    assert route["pathway_ids"] == ["in"]


def test_deterministic_ties_and_positive_cost_cycles(source):
    stops, levels, paths = source
    paths.extend([link("lift", "entry", "hall", 5, 15), link("cycle", "hall", "entry", 2, 25)])
    a = audit.shortest(audit.station_graph(stops, levels, paths), "entry", "1")
    b = audit.shortest(audit.station_graph(stops, levels, paths[::-1]), "entry", "1")
    assert a == b and a["pathway_ids"][0] == "escalator"


@pytest.mark.parametrize("key,value", [
    ("is_bidirectional", "2"), ("is_bidirectional", True), ("pathway_mode", "8"),
    ("pathway_id", "stairs"), ("pathway_id", ""), ("from_stop_id", "unknown"),
    ("to_stop_id", "entry"), ("traversal_time", ""), ("traversal_time", "-1"),
    ("traversal_time", "0"), ("traversal_time", "1.5"), ("traversal_time", " 12"),
])
def test_bad_pathway_inputs_are_never_treated_as_free_edges(source, key, value):
    source[2][1][key] = value
    with pytest.raises(ValueError):
        audit.station_graph(*source)


@pytest.mark.parametrize("change", ["foreign", "no_level", "unknown_level", "two_way_exit", "bad_index"])
def test_invalid_station_boundaries_and_levels(source, change):
    if change == "foreign":
        source[0]["gate"]["parent_station"] = "other"
    elif change == "no_level":
        source[0]["gate"]["level_id"] = ""
    elif change == "unknown_level":
        source[0]["gate"]["level_id"] = "basement"
    elif change == "two_way_exit":
        source[2][-1]["is_bidirectional"] = "1"
    else:
        source[1]["street"] = float("nan")
    with pytest.raises(ValueError):
        audit.station_graph(*source)


@pytest.mark.parametrize("missing", [True, False])
def test_cli_rejects_missing_or_unreviewed_archive(tmp_path, capsys, missing):
    path = tmp_path / "gtfs.zip"
    if not missing:
        path.write_bytes(b"not the approved archive")
    before = set(tmp_path.iterdir())
    code = cli.main(["--gtfs", str(path), "--json"])
    result = json.loads(capsys.readouterr().out)
    assert (code, result["status"]) == ((2, "blocked") if missing else (1, "failed"))
    assert result["errors"] and not result["routing_ready"] and not result["eligible_for_estimates"]
    assert not result["journeys_computed"] and set(tmp_path.iterdir()) == before


def test_changed_baseline_fails_before_loading_archive(monkeypatch):
    monkeypatch.setitem(cli.EVIDENCE, next(iter(cli.EVIDENCE)), "0" * 64)
    with pytest.raises(ValueError, match="Reviewed evidence changed"):
        cli.baseline()


def evidence():
    return json.loads((ROOT / "docs/evidence/routing_station_pathways_2026-12-22.json").read_bytes())


@pytest.mark.parametrize("change", ["cross", "unknown", "duplicate", "level"])
def test_source_scope_cannot_lose_or_borrow_a_path(change):
    data = evidence()["source"]
    if change == "cross":
        data["pathways"][0]["to_stop_id"] = "12204"
        data["pathways"][0]["from_stop_id"] = "26508"
    elif change == "unknown":
        data["pathways"][0]["from_stop_id"] = "missing"
    elif change == "duplicate":
        data["pathways"].append(data["pathways"][0])
    else:
        data["levels"].append(data["levels"][0])
    with pytest.raises(ValueError):
        cli.analyse(*cli.baseline(), data)


def test_offline_replay_all_boarding_rows_and_level_probes():
    report = evidence()
    assert report["status"] == "passed" and report["selected_stop_count"] == 98
    assert report["evidence"] == cli.EVIDENCE
    assert len(report["source"]["pathways"]) == 220
    assert not any(report[k] for k in ("routing_ready", "production_correction", "paid_access_verified",
                                      "step_free_access_verified", "physical_access_verified", "journeys_computed",
                                      "eligible_for_estimates", "entrance_identity_verified"))
    stations = cli.analyse(*cli.baseline(), report["source"])
    assert stations == report["stations"]
    assert [(s["pathway_records"], s["directed_arcs"], len(s["boarding_records"]), len(s["entrances"]))
            for s in stations] == [(63, 113, 8, 15), (157, 314, 14, 11)]
    for station in stations:
        assert all(set(r["pathway_seconds_by_entrance"]) == {e["stop_id"] for e in station["entrances"]}
                   for r in station["boarding_records"])
    forward, backward = stations[1]["cross_level_probes"]
    assert forward["from_stop_id"] == backward["to_stop_id"] == "vic:rail:FSS_dDP4"
    assert forward["to_stop_id"] == backward["from_stop_id"] == "vic:rail:FSS_LI7"
    for item in (forward, backward):
        assert item["paths"]["recorded"]["pathway_seconds"] == 96
        assert item["paths"]["recorded"]["intermediate_platforms"] == ["11212"]
        assert item["paths"]["same_level"] is None


def test_nearest_footscray_entrance_and_nearest_gate_are_distinct():
    station = evidence()["stations"][0]
    assert station["nearest_entrance_id"] == "vic:rail:FSY_EN6"
    assert station["entrances"][0]["separation_m"] == 8.023
    [gate] = station["turnstiles"]
    assert gate["osm_node_id"] == 6208159034
    assert gate["nearest_entrance"]["stop_id"] == "vic:rail:FSY_EN9"
    assert gate["nearest_entrance"]["separation_m"] == 4.664
    [row] = [r for r in station["boarding_records"] if r["stop_key"] == "2:26508"]
    paths = row["nearest_entrance_paths"]
    assert row["nearest_gate_evidence"] == "both"
    assert paths["recorded"]["pathway_seconds"] == 180 + 30 + 12 + 30
    assert paths["recorded"]["level_indices"] == [0, 1, 0, 0, 0]
    assert paths["recorded"]["gate_ids"] == ["vic:rail:FSY_EN9_26508_fare_gate_0"]
    assert paths["same_level"] is None
    assert row["pathway_seconds_by_entrance"]["vic:rail:FSY_EN9"]["same_level"] == 30
    assert paths["without_gates"]["intermediate_platforms"] == ["15519", "22240"]
    assert row["nearest_seconds_without_other_platforms"]["without_gates"] is None


def test_flinders_stairs_and_no_gate_record_stay_distinct():
    station = evidence()["stations"][1]
    assert station["nearest_entrance_id"] == "vic:rail:FSS_sEN1"
    assert not {"6", "7"}.intersection(station["mode_counts"])
    stops = {r["stop_key"]: r for r in station["boarding_records"]}
    assert sum(r["nearest_gate_evidence"] == "osm_only" for r in stops.values()) == 12
    for key, seconds in (("2:12205", 84), ("2:12204", 84), ("2:12203", 102)):
        row = stops[key]
        assert row["osm_turnstile_nodes"] == [6738750072]
        paths = row["nearest_entrance_paths"]
        assert paths["recorded"]["pathway_seconds"] == 66 + seconds + 12
        assert paths["unpowered"]["pathway_seconds"] == 90 + seconds + 12
        assert paths["recorded"]["level_indices"] == [0, 1, 1, 0]
        assert paths["recorded"]["stop_ids"][-1] == "vic:rail:FSS_sEN1"
        assert paths["same_level"] is None
    assert stops["2:11212"]["nearest_entrance_paths"]["same_level"]["intermediate_platforms"] == ["26170"]
    assert stops["2:11212"]["nearest_seconds_without_other_platforms"]["same_level"] is None
