"""Direction, access and timetable checks for the two conditional bridge alternatives."""
import csv
import hashlib
import io
import json
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import check_routing_cooper_bridge as cli
import routing_cooper_bridge as model


@pytest.fixture
def source():
    return cli.residential.pinned(cli.OSM, cli.OSM_SHA)


@pytest.fixture
def features():
    evidence = cli.residential.pinned(cli.residential.WALKS, cli.residential.WALKS_SHA)
    return [f for f in evidence["features"] if f["properties"]["distance_only"]]


@pytest.fixture
def gates():
    return json.loads(cli.residential.pilot.BOUNDARIES.read_bytes())


@pytest.fixture(scope="module")
def replay():
    args = cli.inputs()
    report, table = cli.calculate(*args)
    base = ROOT / "docs/evidence/routing_cooper_bridge_2026-12-24"
    assert report == json.loads(base.with_suffix(".json").read_bytes())
    assert table.encode() == base.with_suffix(".csv").read_bytes()
    assert hashlib.sha256(table.encode()).hexdigest() == report["csv_sha256"]
    return report, list(csv.DictReader(io.StringIO(table))), args


@pytest.mark.parametrize("way,key,value", [
    ("1032787630", "incline", "down"), ("51335781", "level", "0;1"),
    ("1032787628", "foot", "no"), ("229676858", "access", "private"),
    ("229676858", "bridge", "no"), ("51335781", "conveying", "forward"),
    ("1032787630", "oneway:foot", "-1"), ("1032787630", "ramp", "yes"),
])
def test_direction_and_permission_fail_closed(source, features, way, key, value):
    source["ways"][way]["tags"][key] = value
    with pytest.raises(ValueError):
        model.check_geometry(features[0], source)


def test_irving_shared_path_requires_explicit_foot_permission(source, features):
    del source["ways"]["90957995"]["tags"]["foot"]
    with pytest.raises(ValueError, match="permission"):
        model.check_geometry(features[1], source)


def test_irving_landing_must_join_the_deck(source, features):
    source["ways"]["1415089841"]["refs"].insert(1, 999)
    with pytest.raises(ValueError, match="disconnected"):
        model.check_geometry(features[1], source)


def test_barrier_before_the_unpaid_split_is_not_permitted(source, features):
    source["nodes"]["655123860"]["tags"]["barrier"] = "turnstile"
    with pytest.raises(ValueError, match="restricted"):
        model.check_geometry(features[0], source)


@pytest.mark.parametrize("node", ["6208159034", "6738750072"])
def test_a_missing_gate_cannot_be_treated_as_free_access(node, source, gates):
    del source["nodes"][node]["tags"]["barrier"]
    with pytest.raises(ValueError, match="turnstile"):
        model.check_boundaries(source, gates)


@pytest.mark.parametrize("end", ["footscray", "flinders_street"])
def test_new_gate_evidence_must_be_reviewed(source, gates, end):
    gates[end]["operating_direction_on_service_date"] = "closed"
    with pytest.raises(ValueError, match="operating"):
        model.check_boundaries(source, gates)


def test_reversing_the_exit_stairs_fails(source, gates):
    source["ways"]["46325052"]["refs"].reverse()
    with pytest.raises(ValueError, match="Flinders"):
        model.check_boundaries(source, gates)


@pytest.mark.parametrize("change", ["stairs", "gate", "level"])
def test_gtfs_does_not_substitute_a_parallel_escalator_or_exit(change):
    data = cli.residential.pinned(cli.PATHS, cli.PATHS_SHA)["source"]
    stops = cli.station._selected_stops(cli.station.baseline()[0])
    if change == "level":
        stops["vic:rail:FSY_DP5"]["level_id"] = "Level 0"
    for r in data["pathways"]:
        if change == "stairs" and r["pathway_id"] == "vic:rail:FSY_EN7_vic:rail:FSY_DP5_stairs_1":
            r["is_bidirectional"] = "0"
        if change == "gate" and r["pathway_id"] == "vic:rail:FSY_EN9_26508_fare_gate_0":
            r["pathway_mode"] = "7"
    graph = model.footscray_graph(stops, data)
    with pytest.raises(ValueError):
        model.stair_path(graph, "Railway Place")


def test_research_checks_do_not_certify_physical_operation(replay):
    r, _, _ = replay
    assert r["research_only"] and r["physical_review"] == "partial"
    assert r["access"]["layout_review"] == "supported"
    assert r["access"]["entry"]["open_on_service_date"] is None
    assert r["access"]["exit"]["gtfs_gate"] is None
    assert r["access"]["exit"]["extra_gate_s"] is None
    assert r["access"]["bridge_stairs_open_on_service_date"] is None
    assert r["access"]["measured_stair_times_s"] is None
    assert r["passenger_estimates_published"] == 0
    assert all(r[key] is False for key in ("routing_ready", "eligible_for_estimates", "production_correction",
        "paid_access_verified", "physical_access_verified", "entrance_identity_verified", "step_free_access_verified"))


def test_each_access_section_is_charged_once(replay):
    routes = replay[2][3]
    assert [r["prefix_mm"] for r in routes] == [467184, 641998]
    for r, prefix, horizontal, total, alternate in zip(routes, (468, 642), (54, 48), (612, 780), (616, 787)):
        assert r["prefix_mm"] + r["replaced_mm"] == r["full_mm"]
        assert r["pathways"][3]["reverse"] and r["pathways"][3]["mode"] == "2"
        assert [p["seconds"] for p in r["pathways"] if p["mode"] == "2"] == [30, 30]
        parts = cli.components(r, cli.Case("baseline"), True)
        assert parts["street_s"] == prefix
        assert parts["to_platform_s"] == prefix + 60 + horizontal + 30 == total
        check = cli.components(r, cli.Case("geometry", geometry=True), True)
        assert check["walk_mm"] + r["stairs_mm"] == r["full_mm"]
        assert check["station_walkway_s"] == 0 and check["to_platform_s"] == alternate


def test_actual_compare_and_departure_sampling(replay):
    first, second = [r["scenarios"]["baseline"] for r in replay[0]["comparisons"]]
    assert [first["bridge"]["median_s"], second["bridge"]["median_s"]] == [1776, 1944]
    assert [first["bridge"]["within_30_min"], second["bridge"]["within_30_min"]] == [4152, 372]
    assert first["paired"]["earlier"] == 5100 and first["paired"]["tied"] == 2100
    assert all(row["saved_s"] == 0 for row in first["anchors"])
    assert second["paired"]["earlier"] == 7200 and second["paired"]["median_saved_s"] == 480
    assert second["anchors"][2]["bridge_train"] == "08:15:00"
    assert second["anchors"][2]["saved_s"] == 300


def test_sensitivities_are_independent(replay):
    for c in replay[0]["comparisons"]:
        cases = c["scenarios"]
        assert cases["signals"]["bridge"]["signal_s"] == 40
        assert cases["signals"]["footway"]["signal_s"] == 80
        assert cases["double_stair_time"]["bridge"]["to_platform_s"] == cases["baseline"]["bridge"]["to_platform_s"] + 60
        assert cases["double_stair_time"]["footway"] == cases["baseline"]["footway"]
        for item in cases.values():
            assert sum(item["paired"][k] for k in ("earlier", "tied", "later")) == 7200
            assert item["bridge"]["served"] == item["footway"]["served"] == 7200


def test_csv_pairs_late_starts_as_well(replay):
    rows = replay[1]
    assert len(rows) == len({(r["street"], r["start"]) for r in rows}) == 240
    assert rows[-1]["start"] == "08:59:00" and rows[-1]["bridge_train"] > "09:00:00"
    for row in rows:
        assert row["research_only"] == "true" and int(row["bridge_wait_s"]) > 60
        assert int(row["saved_s"]) == int(row["footway_total_s"]) - int(row["bridge_total_s"])


def test_comparison_does_not_impute_trips_or_match_different_starts():
    absent = dict(start="08:00:00", status="no_feasible_train")
    row = dict(start="08:00:00", status="modelled", trip_id="example", total_s=1500)
    assert cli.paired([row], [absent])["median_saved_s"] is None
    with pytest.raises(ValueError, match="grids"):
        cli.paired([row], [dict(row, start="08:00:01")])


@pytest.mark.parametrize("flag", ["--gtfs", "--osm"])
@pytest.mark.parametrize("missing", [True, False])
def test_cli_blocks_missing_inputs_or_changes(tmp_path, flag, missing, capsys):
    path = tmp_path / "other"
    if not missing:
        path.write_bytes(b"unreviewed")
    assert cli.main([flag, str(path), "--json"]) == (2 if missing else 1)
    report = json.loads(capsys.readouterr().out)
    assert not report["routing_ready"] and "comparisons" not in report


def test_reported_stair_closure_blocks_assumed_access(replay):
    ref, previous, gates, routes = replay[2]
    with pytest.raises(ValueError, match="conditions"):
        cli.calculate(ref, previous, dict(gates, bridge_stairs_open_on_service_date=False), routes)
