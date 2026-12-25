"""Regression tests for the Footscray residential research comparison."""
from __future__ import annotations

import csv
import hashlib
import io
import json
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import check_routing_footscray_residential as cli
import routing_footscray_walks as geo


@pytest.mark.parametrize("tags", [
    {"access": "private"}, {"foot": "no"}, {"foot:conditional": "yes @ (Mo-Fr)"},
    {"barrier": "turnstile"}, {"barrier": "gate"}, {"oneway:foot": "-1"},
    {"conveying": "forward"}, {"railway": "tram_crossing"}, {"level": "0;1"},
    {"highway": "elevator"}, {"crossing": "no"}, {"area": "yes"},
])
def test_unsupported_links_are_never_assumed_open(tags):
    assert not geo.allowed(tags)


def test_network_has_no_carriageway_or_implicit_cycleway_shortcuts():
    points = {i: (144.90 + i * 0.0001, -37.8) for i in range(7)}
    ways = {
        11: ([0, 1, 2, 3], {"highway": "footway", "footway": "sidewalk"}),
        12: ([1, 4], {"highway": "residential"}),
        13: ([0, 5], {"highway": "cycleway"}),
        14: ([1, 6], {"highway": "steps", "level": "0;1"}),
        15: ([0, 3], {"highway": "cycleway", "foot": "designated"}),
    }
    tags = {2: {"barrier": "turnstile"}}
    graph, roads, _ = geo.network(ways, points, tags)
    assert roads == {1, 4}
    assert set(geo.shortest(graph, 0, 100000)[0]) == {0, 1}
    other, _, _ = geo.network(ways, points, tags, bridge=True)
    assert set(geo.shortest(other, 0, 100000)[0]) == {0, 1, 3, 6}


def test_path_reconstruction_minimises_walk_and_respects_inclusive_limit():
    gate = geo.BEFORE_GATE
    graph = {gate: [(5, 10, 31), (6, 11, 20)], 6: [(5, 12, 10)], 5: [(7, 13, 1)]}
    cost, towards = geo.shortest(graph, gate, 30)
    assert cost == {gate: 0, 6: 20, 5: 30}
    assert geo.route(5, towards) == ([5, 6, gate], [12, 11])


def test_synthetic_sidewalk_must_stay_in_suburb_and_cross_at_a_mapped_node(monkeypatch):
    monkeypatch.setattr(geo, "TARGETS", (400,))
    base = 144.90
    coords = {geo.BEFORE_GATE: (base, -37.8), 1: (base, -37.8036), 2: (base, -37.802),
              3: (base + .001, -37.802), 4: (base, -37.805)}
    coords.update({5: (144.89, -37.81), 6: (144.91, -37.81), 7: (144.91, -37.79), 8: (144.89, -37.79)})
    ways = {1: ([1, 2, geo.BEFORE_GATE], {"highway": "footway", "footway": "sidewalk"}),
            2: ([2, 4], {"highway": "residential", "name": "Example Street"}),
            3: ([5, 6, 7, 8, 5], {"landuse": "residential"}), 4: ([5, 6, 7, 8, 5], {})}
    tags = {2: {"highway": "crossing"}}
    assert geo.select(ways, coords, tags, [4])[0]["start_node"] == 1
    with pytest.raises(ValueError, match="No screened"):
        geo.select(ways, coords, {}, [4])
    ways[4] = ([2, 3, 7, 8, 2], {})
    with pytest.raises(ValueError, match="No screened"):
        geo.select(ways, coords, tags, [4])


@pytest.mark.parametrize("field,value", [("distance_mm", 400000), ("start_node", 123),
                                        ("residential_gap_mm", 25001), ("road_gap_mm", 12001)])
def test_wrong_street_inputs_fail_before_timing(field, value):
    data = json.loads(cli.WALKS.read_bytes())
    data["features"][0]["properties"][field] = value
    with pytest.raises(ValueError):
        geo.measures(data)


def test_substituting_or_timing_a_bridge_alternative_fails():
    data = json.loads(cli.WALKS.read_bytes())
    data["features"][-1]["properties"]["distance_only"] = False
    with pytest.raises(ValueError, match="three walks"):
        geo.measures(data)


@pytest.fixture(scope="module")
def replay():
    source, approaches = cli.inputs()
    result, text = cli.calculate(source, approaches)
    base = ROOT / "docs/evidence/routing_footscray_residential_2026-12-23"
    assert result == json.loads(base.with_suffix(".json").read_bytes())
    assert text.encode() == base.with_suffix(".csv").read_bytes()
    assert hashlib.sha256(text.encode()).hexdigest() == result["csv_sha256"]
    return source, result, list(csv.DictReader(io.StringIO(text)))


def test_control_and_research_boundary(replay):
    source, result, _ = replay
    assert result["origins"][0]["anchors"] == source["baseline_anchors"]
    assert result["research_only"] and result["gate_operation_assumed"] and result["gate_delay_s"] is None
    assert result["residential_addresses_used"] == result["passenger_estimates_published"] == 0
    assert all(result[k] is False for k in ("representative_sample", "stair_alternatives_timed",
        "routing_ready", "eligible_for_estimates", "paid_access_verified", "physical_access_verified",
        "entrance_identity_verified", "production_correction", "step_free_access_verified"))


def test_replaces_mcnab_walk_once_and_keeps_shortcuts_separate(replay):
    origins = replay[1]["origins"]
    assert [r["street_mm"] for r in origins] == [35575, 430058, 791520, 1204406]
    assert [r["shorter_bridge_mm"] for r in origins] == [None, None, 569574, 735472]
    assert [r["scenarios"]["baseline"]["street_s"] for r in origins] == [36, 431, 792, 1205]
    assert [r["scenarios"]["baseline"]["within_minutes"]["30"] for r in origins] == [7200, 5964, 72, 0]
    assert [r["anchors"][2]["finish"] for r in origins] == ["08:23:42", "08:25:42", "08:31:42", "08:36:42"]


def test_whole_minutes_reconcile_and_late_trains_are_retained(replay):
    rows = replay[2]
    assert len(rows) == len({(r["street"], r["start"]) for r in rows}) == 480
    for row in rows:
        assert row["research_only"] == "true" and row["status"] == "modelled"
        assert row["access_s"] == "30" and int(row["platform_wait_s"]) > 60
        assert int(row["total_s"]) == sum(int(row[k]) for k in (
            "street_s", "access_s", "platform_wait_s", "ride_s", "egress_s"))
    assert rows[-1]["start"] == "08:59:00" and rows[-1]["train_departure"] > "09:00:00"


def test_signal_cost_can_change_train_but_is_not_a_second_boarding_charge(replay):
    origins = replay[1]["origins"][1:]
    assert [o["signal_nodes"] for o in origins] == [0, 4, 4]
    assert [o["scenarios"]["signals"]["signal_delay_s"] for o in origins] == [0, 80, 80]
    assert [o["scenarios"]["signals"]["changed_from_own_baseline"] for o in origins] == [0, 2080, 2080]
    assert origins[1]["scenarios"]["signals"]["within_minutes"]["30"] == 0
    for o in origins:
        for case in o["scenarios"].values():
            assert case["served"] == case["starts"] == 7200
            counts = list(case["within_minutes"].values())
            assert sum(counts) <= 4 * 7200 and counts == sorted(counts)


def test_budget_includes_exact_cutoff_and_unserved_starts_in_denominator():
    rows = [dict(status="modelled", trip_id="t", total_s=n) for n in (1800, 1801)]
    rows.append(dict(status="no_feasible_train"))
    summary = cli.summary(rows, rows, rows)
    assert (summary["starts"], summary["served"], summary["within_minutes"]["30"]) == (3, 2, 1)


@pytest.mark.parametrize("flag", ["--gtfs", "--osm"])
@pytest.mark.parametrize("missing", [True, False])
def test_cli_blocks_missing_or_different_sources(flag, missing, tmp_path, capsys):
    path = tmp_path / "other"
    if not missing:
        path.write_bytes(b"wrong")
    assert cli.main([flag, str(path), "--json"]) == (2 if missing else 1)
    report = json.loads(capsys.readouterr().out)
    assert not report["routing_ready"] and "origins" not in report


def test_cli_rejects_altered_geojson(tmp_path, monkeypatch, capsys):
    missing = tmp_path / "wrong.geojson"
    missing.write_text("{}")
    monkeypatch.setattr(cli, "WALKS", missing)
    assert cli.main(["--csv"]) == 1
    result = capsys.readouterr()
    assert result.out == "" and "Changed evidence" in result.err
