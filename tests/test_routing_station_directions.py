"""Offline movement, replay and fail-closed tests for the optional station check."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import routing_station_directions as directions
from routing_station_walks import review_walks


def node(index, x, *, highway=None, barrier=None):
    return dict(node_id=index, lon_e7=x, lat_e7=0, highway=highway, barrier=barrier)


def way(index, x, y, conveying="forward"):
    return dict(way_id=index, highway="steps", conveying=conveying, nodes=[node(x, x), node(y, y)])


def edge(index, x, y, *, link=False, length=1000):
    def vertex(k):
        return dict(vertex_index=k, fixed_longitude=k, fixed_latitude=0, longitude=k / 1e7, latitude=0.0)
    return dict(edge_index=index, from_vertex_index=x, to_vertex_index=y, from_vertex=vertex(x),
                to_vertex=vertex(y), geometry=[[x / 1e7, 0], [y / 1e7, 0]],
                is_link=link, osm_way_id=-1 if link else index, stairs=not link, length_mm=length,
                allows_pedestrian=True, linkable=not link)


@pytest.mark.parametrize("movement,reverse,expected", [
    ("forward", False, "with_movement"), ("backward", True, "with_movement"),
    ("forward", True, "against_movement"), ("backward", False, "against_movement"),
    ("yes", False, "unknown_direction"), ("reversible", True, "unknown_direction"),
    ("unexpected", False, "unknown_direction"), ("no", True, "fixed"), (None, True, "fixed"),
])
def test_motion_is_relative_to_osm_order(movement, reverse, expected):
    e = edge(12, 20, 10) if reverse else edge(12, 10, 20)
    assert directions.movement(e, way(12, 10, 20, movement)) == expected


def test_endpoint_precision_and_ambiguous_order():
    e = edge(10, 10, 30)
    source = way(10, 11, 31)
    assert directions.movement(e, source) == "with_movement"
    source["nodes"][0] = node(12, 12)
    assert directions.movement(e, source) == "ambiguous_geometry"
    source["nodes"] = [node(10, 10), node(30, 30), node(10, 10)]
    assert directions.movement(e, source) == "ambiguous_geometry"
    source["nodes"] = [node(10, 10), node(20, 20), node(30, 30)]
    e["geometry"].insert(1, [20 / 1e7, 0])
    assert directions.movement(e, source) == "with_movement"
    e["geometry"].insert(1, [30 / 1e7, 0])
    assert directions.movement(e, source) == "ambiguous_geometry"


@pytest.fixture
def trial():
    # The first route uses the wrong direction. The detour via 5 has
    # a forward conveyor and a new flight of stairs. A longer route
    # uses static stairs only. Neither detour avoids new stairs.
    edges = [edge(10, 1, 2, link=True), edge(12, 2, 3), edge(14, 3, 4)]
    extras = [edge(16, 2, 5), edge(18, 5, 4, length=1200), edge(20, 2, 4, length=3000)]
    ways = [way(12, 3, 2), way(14, 3, 4, None), way(16, 2, 5),
            way(18, 5, 4, None), way(20, 2, 4, None)]
    # Leave space between adjacent vertices for one-unit coordinate truncation.
    for e in edges + extras:
        for side, pos in (("from_vertex", 0), ("to_vertex", 1)):
            e[side]["fixed_longitude"] *= 10
            e[side]["longitude"] = e[side]["fixed_longitude"] / 1e7
            e["geometry"][pos][0] = e[side]["longitude"]
    for source in ways:
        for item in source["nodes"]:
            item["lon_e7"] *= 10
    ways[2]["nodes"][1]["barrier"] = ways[3]["nodes"][0]["barrier"] = "turnstile"
    row = dict(kind="egress", stop_key="2:stop", from_vertex=1, to_vertex=4, status="path_found",
               link_edges=[10], distance_mm=3000, edge_indices=[10, 12, 14])
    review = dict(walks=[row], shared_street_vertices=[])
    graph = dict(vertices=20, directed_edges=40)
    obs = dict(graph_counts_after=graph, selected_locations=[], approach_points=[])
    def search(policy, excluded, distance, ids):
        return dict(policy=policy, stop_key="2:stop", from_vertex=1, to_vertex=4,
                    excluded_edges=excluded, distance_mm=distance, edge_indices=ids)
    searches = [search("direction", [12], 3200, [10, 16, 18]),
                search("unpowered", [12], 3200, [10, 16, 18]),
                search("unpowered", [12, 16], 4000, [10, 20]),
                search("no_added_steps", [12, 18], 4000, [10, 20]),
                search("no_added_steps", [12, 18, 20], None, [])]
    raw = dict(ways=ways, extra_edges=extras, searches=searches, graph_counts_after=dict(graph),
               base_adjacency_unchanged=True)
    return obs, review, dict(edges=edges), raw


def test_keeps_stop_link_rechecks_every_attempt_and_preserves_original(trial):
    copy = deepcopy(trial)
    report = directions.review_directions(*trial)
    assert trial == copy
    [result] = report["walks"]
    assert result["original"]["against_movement"] == [12]
    assert result["direction"]["edge_indices"] == [10, 16, 18]
    assert result["direction"]["turnstile_nodes"] == [5]
    assert result["unpowered"]["edge_indices"] == [10, 20]
    assert result["unpowered"]["fixed_steps"] == [20]
    assert result["no_added_steps"] == dict(status="no_path_within_limit", attempts=2)
    assert report["eligible_for_estimates"] is False
    assert report["passenger_times_computed"] == 0


@pytest.mark.parametrize("bad", ["partial", "reordered", "extra", "origin", "goal", "way", "missing_node",
                                 "missing_way", "reused", "cost", "duplicate", "adjacency", "graph",
                                 "bool", "moved", "forbidden", "stairs", "unreached", "unused", "scope"])
def test_invalid_direction_evidence_fails_closed(trial, bad):
    raw = trial[-1]
    results, ways = raw["searches"], raw["ways"]
    if bad == "partial": results.pop()
    elif bad == "reordered": results.reverse()
    elif bad == "extra": results.append(results[0])
    elif bad == "origin": results[0]["from_vertex"] = 2
    elif bad == "goal": results[0]["to_vertex"] = 5
    elif bad == "way": ways[0]["way_id"] = True
    elif bad == "missing_node": ways[0]["nodes"].clear()
    elif bad == "missing_way": ways.pop()
    elif bad == "reused": results[0].update(edge_indices=[10, 12, 14], distance_mm=3000)
    elif bad == "cost": results[0]["distance_mm"] -= 1
    elif bad == "duplicate": ways.append(ways[1])
    elif bad == "adjacency": raw["base_adjacency_unchanged"] = False
    elif bad == "graph": raw["graph_counts_after"]["vertices"] += 1
    elif bad == "bool": results[0]["from_vertex"] = True
    elif bad == "moved": ways[1]["nodes"][0]["lon_e7"] += 1
    elif bad == "forbidden": raw["extra_edges"][0]["allows_pedestrian"] = False
    elif bad == "stairs": raw["extra_edges"][0]["stairs"] = False
    elif bad == "unreached": results[0]["distance_mm"] = None
    elif bad == "unused": raw["extra_edges"].append(edge(22, 3, 6))
    elif bad == "scope": raw["routing_ready"] = True
    with pytest.raises(ValueError):
        directions.review_directions(*trial)


def test_no_route_keeps_diagnostic_without_approving_a_walk(trial):
    raw = trial[-1]
    raw["ways"] = raw["ways"][:2]
    raw["extra_edges"] = []
    raw["searches"] = raw["searches"][:2]
    for result in raw["searches"]:
        result.update(distance_mm=None, edge_indices=[])
    [row] = directions.review_directions(*trial)["walks"]
    assert row["direction"]["status"] == row["unpowered"]["status"] == "no_path_within_limit"
    assert row["original"]["edge_indices"] == [10, 12, 14]


def test_unknown_movement_is_never_silently_accepted(trial):
    trial[-1]["ways"][0]["conveying"] = "yes"
    trial[-1]["searches"] = trial[-1]["searches"][:3]
    [row] = directions.review_directions(*trial)["walks"]
    assert row["original"]["unknown_direction"] == [12]
    assert row["direction"]["status"] == "candidate"
    assert "no_added_steps" not in row


def test_added_steps_can_be_avoided_using_a_forward_conveyor(trial):
    raw = trial[-1]
    raw["ways"].append(way(22, 20, 40))
    raw["ways"][-1]["nodes"] = [node(2, 20), node(4, 40)]
    raw["extra_edges"].append(dict(raw["extra_edges"][-1], edge_index=22, osm_way_id=22))
    raw["searches"][-1].update(distance_mm=4000, edge_indices=[10, 22])
    [row] = directions.review_directions(*trial)["walks"]
    assert row["no_added_steps"]["with_movement"] == [22]
    assert not row["no_added_steps"]["fixed_steps"]


def test_bounded_search_never_accepts_an_unscreened_route(trial, monkeypatch):
    monkeypatch.setattr(directions, "MAX_RETRIES", 1)
    trial[-1]["searches"].pop()
    trial[-1]["searches"].pop(2)
    [row] = directions.review_directions(*trial)["walks"]
    for key in ("unpowered", "no_added_steps"):
        assert row[key] == dict(status="search_cap_reached", attempts=1)


def test_reroute_cannot_use_a_different_stop_link(trial):
    trial[-1]["extra_edges"].append(dict(trial[2]["edges"][0], edge_index=22))
    trial[-1]["searches"][0]["edge_indices"][0] = 22
    with pytest.raises(ValueError, match="changed the stop link"):
        directions.review_directions(*trial)


def test_repeated_baseline_vertex_never_yields_a_candidate(trial):
    _, baseline, _, raw = trial
    baseline["walks"][0]["repeated_vertices"] = [2]
    raw.update(searches=[], extra_edges=[], ways=raw["ways"][:2])
    [row] = directions.review_directions(*trial)["walks"]
    assert row["direction"] == row["unpowered"] == dict(status="repeated_vertex", attempts=0)


def test_lift_at_an_interior_node_triggers_a_separate_screen(trial):
    _, _, walks, raw = trial
    raw["ways"][0]["conveying"] = None
    raw["ways"][0]["nodes"].insert(1, node(7, 25, highway="elevator"))
    walks["edges"][1]["geometry"].insert(1, [25 / 1e7, 0])
    raw["searches"] = raw["searches"][1:3]
    [row] = directions.review_directions(*trial)["walks"]
    assert row["original"]["lift_edges"] == [12]
    assert row["direction"] == dict(status="original_clear", attempts=0)
    assert row["unpowered"]["edge_indices"] == [10, 20]


def test_windows_platform_nine_uses_exact_reverse_of_mapped_way():
    report = json.loads((ROOT / "docs/evidence/routing_station_walks_windows_2026-12-22.json").read_bytes())
    worker = report["worker"]
    baseline = review_walks(worker["observation"], report["input_preparation"], worker["station_walks"])
    [row] = [r for r in baseline["walks"] if r["stop_key"] == "2:12204"]
    [escalator] = [e for e in worker["station_walks"]["edges"] if e["edge_index"] == row["stairs_edges"][0]]
    assert escalator["osm_way_id"] == 1420649124
    source = way(1420649124, 1449670793, 1449669163)
    source["nodes"][0]["lat_e7"] = -378185433
    source["nodes"][1]["lat_e7"] = -378185859
    assert directions.movement(escalator, source) == "against_movement"


@pytest.fixture(scope="module")
def melbourne():
    folder = ROOT / "docs/evidence"
    evidence = json.loads((folder / "routing_station_directions_linux_2026-12-22.json").read_bytes())
    data = (folder / "routing_station_walks_windows_2026-12-22.json").read_bytes()
    assert hashlib.sha256(data).hexdigest() == evidence["baseline"]["sha256"]
    baseline = json.loads(data)
    obs = baseline["worker"]["observation"]
    walks = baseline["worker"]["station_walks"]
    original = review_walks(obs, baseline["input_preparation"], walks)
    assert original == baseline["station_walks"]
    raw = evidence["worker"]["station_directions"]
    result = directions.review_directions(obs, original, walks, raw)
    assert result == evidence["station_directions"]
    assert [r["edge_indices"] for r in original["walks"]] == [r["original"]["edge_indices"] for r in result["walks"]]
    return {r["stop_key"]: r for r in result["walks"]}


def test_both_platform_nine_alternatives_keep_original_stop_and_exit(melbourne):
    row = melbourne["2:12204"]
    baseline = row["original"]
    assert baseline["distance_mm"] == 142448 and baseline["against_movement"] == [4406981]
    assert baseline["edge_indices"][:3] == [4757596, 4406981, 4406979]
    suffix = baseline["edge_indices"][3:]
    stairs = row["direction"]
    assert stairs == row["unpowered"]
    assert stairs["distance_mm"] == 142470 and stairs["fixed_steps"] == [1263484, 531247]
    assert stairs["edge_indices"] == [4757596, 3584545, 1263484] + suffix
    escalator = row["no_added_steps"]
    assert escalator["distance_mm"] == 145123 and escalator["with_movement"] == [4406974]
    assert escalator["edge_indices"] == [4757596, 3584545, 3584543, 4406974, 4406976] + suffix
    assert stairs["turnstile_nodes"] == escalator["turnstile_nodes"] == [6738750072]
    assert escalator["fixed_steps"] == baseline["fixed_steps"] == [531247]


def test_all_boarding_rows_have_distinct_direction_and_lift_results(melbourne):
    assert len(melbourne) == 22
    assert melbourne["2:26508"]["original"]["turnstile_nodes"] == [6208159034]
    assert {k for k, r in melbourne.items() if r["original"]["unknown_direction"]} == {
        "2:15519", "2:15520", "2:22240", "2:12202"}
    assert {k for k, r in melbourne.items() if r["direction"]["status"] == "candidate"} == {
        "2:15519", "2:15520", "2:22240", "2:12202", "2:12204"}
    assert {k for k, r in melbourne.items() if r["unpowered"]["status"] == "no_path_within_limit"} == {
        "2:11213", "2:11215"}
    for row in melbourne.values():
        for policy in ("direction", "unpowered"):
            candidate = row[policy]
            if candidate["status"] == "no_path_within_limit":
                assert policy == "unpowered"
                continue
            if candidate["status"] == "original_clear":
                candidate = row["original"]
            assert not (candidate["unknown_direction"] or candidate["against_movement"]
                        or candidate["ambiguous_geometry"])
            if policy == "unpowered":
                assert not (candidate["with_movement"] or candidate["lift_edges"])


def test_windows_directions_match_linux_and_replay_station_pathways():
    import check_routing_station_pathways as pathways
    from routing_development_network_runtime import read_json_object

    folder = ROOT / "docs/evidence"
    baseline, linux = pathways.baseline()
    comparison = read_json_object(folder / "routing_station_directions_comparison_2026-12-22.json")
    upload = folder / "routing_station_directions_windows_2026-12-22.json"
    assert hashlib.sha256(upload.read_bytes()).hexdigest() == comparison["windows"]["report_sha256"]
    windows = read_json_object(upload)
    assert windows["status"] == "passed" and windows["station_directions_complete"] is True
    assert windows["execution_source_sha256"] == linux["linux_run"]["execution_source_sha256"]
    worker = windows["worker"]
    assert worker["observation"] == baseline["worker"]["observation"]
    assert worker["station_walks"] == baseline["worker"]["station_walks"]
    assert worker["station_directions"] == linux["worker"]["station_directions"]
    walks = review_walks(worker["observation"], windows["input_preparation"], worker["station_walks"])
    assert walks == windows["station_walks"] == baseline["station_walks"]
    result = directions.review_directions(worker["observation"], walks, worker["station_walks"],
                                          worker["station_directions"])
    assert result == windows["station_directions"] == linux["station_directions"]
    report = read_json_object(folder / "routing_station_pathways_2026-12-22.json")
    assert pathways.analyse(windows, windows, report["source"]) == report["stations"]
