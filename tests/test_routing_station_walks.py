"""Direction, coverage and replay of bounded station walks, without starting Java."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import routing_station_walks as walks
import routing_station_walks_native as native


@pytest.fixture
def capture():
    data = json.loads((ROOT / "docs/evidence/routing_development_network_windows_2026-12-21.json").read_bytes())
    return data["worker"]["observation"], data["input_preparation"]


def test_plan_from_accepted_links_retains_every_record_and_direction(capture):
    observation, prepared = capture
    rows, shared = walks.walking_plan(observation, prepared)
    access = [r for r in rows if r["kind"] == "access"]
    egress = [r for r in rows if r["kind"] == "egress"]
    assert len(access) == 8 and {r["from_vertex"] for r in access} == {146860}
    assert len(egress) == 14 and {r["to_vertex"] for r in egress} == {282339}
    assert sum(r["active_trip_records"] > 0 for r in access) == 4
    assert sum(r["active_trip_records"] > 0 for r in egress) == 12
    [bus] = [r for r in egress if r["stop_key"] == "2:26170"]
    assert (bus["platform_code"], bus["active_trip_records"]) == ("Replacement bus", 22)
    assert len(shared) == 4
    assert [r["vertex"] for r in shared if r["different_reported_levels"]] == [1636546]
    a, b = "2:vic:rail:FSS_dDP4", "2:vic:rail:FSS_LI7"
    probes = [r for r in rows if r["kind"] == "cross_level_probe"]
    assert len(probes) == 2
    assert {(r["from_stop_key"], r["to_stop_key"]) for r in probes} == {(a, b), (b, a)}
    assert len(walks.search_targets(rows)) == 17


@pytest.mark.parametrize("change", ["missing", "offset", "interior", "geometry", "coordinate", "fraction", "unlinked"])
def test_no_nearby_endpoint_or_stop_substitution(capture, change):
    observation, prepared = capture
    point = observation["approach_points"][0]
    split = point["split"]
    if change == "missing":
        point["split"] = None
    elif change == "offset":
        split["distance_to_edge_mm"] = 1
    elif change == "interior":
        split["fixed_longitude"] -= 1
    elif change == "geometry":
        split["edge"]["geometry"][-1][0] += 0.0001
    elif change == "coordinate":
        point["latitude"] += 0.00000001
    elif change == "fraction":
        split["fraction"] = 0.99
    else:
        observation["selected_locations"][1]["native_matches"][0].update(street_vertex_index=-1,
                                                                         link_status="unlinked", link_edges=[])
    rows, _ = walks.walking_plan(observation, prepared)
    expected = {"missing": "missing_split", "unlinked": "unlinked_stop"}.get(change, "no_exact_endpoint")
    assert rows[0]["skip_reason"] == expected
    assert all(-1 not in [i, *targets] and None not in [i, *targets]
               for i, targets in walks.search_targets(rows).items())


def test_duplicate_trip_evidence_fails_closed(capture):
    rows = capture[1]["train_feed"]["stop_times"]["selected_platforms"]
    rows.append(rows[0])
    with pytest.raises(ValueError):
        walks.walking_plan(*capture)


def test_reviewed_way_and_gate_constants_follow_the_pinned_extracts():
    evidence = ROOT / "docs/evidence"
    review = json.loads((evidence / "flinders_access_review_2026-12-22.json").read_bytes())
    lines = {}
    for name, digest in review["input_sha256"].items():
        data = (evidence / name).read_bytes()
        if name.startswith("footscray_flinders"):
            data = data.replace(b"\r\n", b"\n")
        assert sha256(data).hexdigest() == digest
        if name.endswith(".opl.txt"):
            lines.update(dict(line.split(" ", 1) for line in data.decode().splitlines()))
    assert walks.REVIEWED_WAYS == {int(k[1:]) for k in lines if k.startswith("w")}
    gates = {int(k[1:]) for k, v in lines.items() if "barrier=turnstile" in v}
    assert gates == {item[0] for item in walks.GATES.values()}
    for way, (gate, coordinate) in walks.GATES.items():
        assert f"n{gate}" in lines[f"w{way}"].split(" N")[1].split(",")
        assert [float(v[1:]) for v in lines[f"n{gate}"].split()[-2:]] == coordinate


@pytest.fixture
def short_path(capture):
    # An invented two-edge path between captured vertices. No Melbourne route is asserted.
    observation, prepared = capture
    stop = observation["selected_locations"][1]
    observation["selected_locations"] = [stop]
    platforms = prepared["train_feed"]["stop_times"]["selected_platforms"]
    platforms[:] = [p for p in platforms if p["stop_key"] == stop["source_stop_key"]]
    link = deepcopy(stop["native_matches"][0]["link_edges"][1])
    link["stairs"] = False
    start = observation["approach_points"][0]["split"]["edge"]["to_vertex"]
    end = link["from_vertex"]
    edge = dict(edge_index=18, from_vertex_index=start["vertex_index"], to_vertex_index=end["vertex_index"],
                from_vertex=start, to_vertex=end, osm_way_id=123, length_mm=0, allows_pedestrian=True,
                is_link=False, linkable=True, stairs=True,
                geometry=[[v["longitude"], v["latitude"]] for v in (start, end)])
    target = dict(target_vertex=1715943, distance_mm=767, edge_indices=[18, 4758495])
    raw = dict(street_mode="WALK", reverse_search=False, quantity_to_minimize="DISTANCE_MILLIMETERS",
               distance_limit_meters=1600, graph_counts_after=dict(observation["graph_counts_after"]),
               searches=[dict(origin_vertex=146860, targets=[target])], edges=[edge, link])
    return observation, prepared, raw


def test_same_vertex_has_no_fabricated_search_or_path(short_path):
    observation, prepared, raw = short_path
    stop = observation["selected_locations"][0]["native_matches"][0]
    endpoint = observation["approach_points"][0]["split"]["edge"]["to_vertex"]
    stop.update(street_vertex_index=endpoint["vertex_index"], linked_vertex=endpoint,
                incident_edge_count=0, link_edges=[])
    raw.update(edges=[], searches=[])
    result = walks.review_walks(observation, prepared, raw)
    [row] = result["walks"]
    assert result["forward_search_count"] == 0 and row["status"] == "same_vertex"
    assert row["distance_mm"] == 0 and row["edge_indices"] == []


def test_immediate_turnaround_is_retained_for_review(short_path):
    raw = short_path[2]
    edge, link = raw["edges"]
    back = dict(edge, edge_index=19, from_vertex=edge["to_vertex"], to_vertex=edge["from_vertex"],
                from_vertex_index=edge["to_vertex_index"], to_vertex_index=edge["from_vertex_index"],
                geometry=edge["geometry"][::-1])
    raw["edges"].append(back)
    raw["searches"][0]["targets"][0].update(distance_mm=769, edge_indices=[18, 19, 18, link["edge_index"]])
    [row] = walks.review_walks(*short_path)["walks"]
    assert row["immediate_reversals"] == [[18, 19], [19, 18]]
    assert row["repeated_vertices"] == [146860, 1715944]


def test_replay_distinguishes_zero_length_cost_and_no_path(short_path):
    observation, prepared, raw = short_path
    [row] = walks.review_walks(*short_path)["walks"]
    assert row["status"] == "path_found" and row["distance_mm"] == 767
    assert row["edge_length_sum_mm"] == 766 and row["stairs_edges"] == [18]
    raw["searches"][0]["targets"][0].update(distance_mm=None, edge_indices=[])
    raw["edges"] = []
    [row] = walks.review_walks(observation, prepared, raw)["walks"]
    assert row["status"] == "no_path_within_limit" and row["distance_mm"] is None


@pytest.mark.parametrize("change", [
    "origin", "target", "distance", "missing", "duplicate", "reversed", "bool", "orphan", "edges",
    "permission", "disconnected", "geometry", "nonfinite", "binding", "link_pair", "limit", "counts",
    "stair_flag", "mode", "no_path", "cost_limit", "extra", "scope", "reverse_search",
])
def test_worker_tampering_is_rejected(short_path, change):
    raw = short_path[2]
    search = raw["searches"][0]
    target = search["targets"][0]
    edge, link = raw["edges"]
    if change == "origin": search["origin_vertex"] += 1
    elif change == "target": target["target_vertex"] -= 1
    elif change == "distance": target["distance_mm"] -= 1
    elif change == "missing": raw["searches"].clear()
    elif change == "duplicate": search["targets"].append(target)
    elif change == "reversed": target["edge_indices"].reverse()
    elif change == "bool": target["edge_indices"][0] = True
    elif change == "orphan": raw["edges"].append(dict(edge, edge_index=24))
    elif change == "edges": raw["edges"].append(edge)
    elif change == "permission": edge["allows_pedestrian"] = False
    elif change == "disconnected": edge["to_vertex_index"] += 1
    elif change == "geometry": edge["geometry"][-1][0] += 1
    elif change == "nonfinite": edge["geometry"][0][1] = float("nan")
    elif change == "binding": link["osm_way_id"] = 42
    elif change == "link_pair": edge["is_link"] = True
    elif change == "limit": raw["distance_limit_meters"] = 1601
    elif change == "counts": raw["graph_counts_after"]["vertices"] -= 1
    elif change == "stair_flag": edge["stairs"] = 1
    elif change == "mode": raw["street_mode"] = "CAR"
    elif change == "no_path": target["distance_mm"] = None
    elif change == "cost_limit":
        edge["length_mm"] = 1600000
        target["distance_mm"] = 1600766
    elif change == "extra": raw["searches"].append(search)
    elif change == "scope": raw["routing_ready"] = True
    elif change == "reverse_search": raw["reverse_search"] = 0
    with pytest.raises(ValueError):
        walks.review_walks(*short_path)


def test_gate_coordinate_requires_its_corridor_and_does_not_imply_crossing(short_path):
    edge = short_path[2]["edges"][0]
    edge["osm_way_id"] = 185737824
    [row] = walks.review_walks(*short_path)["walks"]
    assert row["reviewed_way_ids"] == [185737824] and row["turnstile_coordinate_matches"] == []
    edge["geometry"].insert(1, [144.9671097, -37.81792])
    [row] = walks.review_walks(*short_path)["walks"]
    assert row["turnstile_coordinate_matches"] == [6738750072]
    edge["osm_way_id"] = 1420649145
    assert walks.review_walks(*short_path)["walks"][0]["turnstile_coordinate_matches"] == []


def test_native_backtrace_must_end_at_requested_origin(short_path):
    edges = {e["edge_index"]: e for e in short_path[2]["edges"]}
    root = SimpleNamespace(vertex=146860, distance=0, backEdge=-1, backState=None)
    first = SimpleNamespace(vertex=1715944, distance=1, backEdge=18, backState=root)
    last = SimpleNamespace(vertex=1715943, distance=767, backEdge=4758495, backState=first)
    assert native.trace(last, 146860, 1715943, edges.__getitem__) == [18, 4758495]
    for node, field in ((root, "vertex"), (first, "distance"), (last, "vertex")):
        old = getattr(node, field)
        setattr(node, field, old + 1)
        with pytest.raises(ValueError):
            native.trace(last, 146860, 1715943, edges.__getitem__)
        setattr(node, field, old)
