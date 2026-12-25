"""Equipment-specific map, pathway, timetable and reporting regressions."""
import csv
import hashlib
import io
import json
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import check_routing_station_equipment as cli
import routing_equipment_map as model
import routing_station_equipment as paths
from routing_research_commute import Scenario

BASE = ROOT / "docs/evidence/routing_station_equipment_2026-12-24"


@pytest.fixture(scope="module")
def inputs():
    return cli.inputs()


@pytest.fixture(scope="module")
def result(inputs):
    report, data = cli.calculate(*inputs)
    assert report == json.loads(BASE.with_suffix(".json").read_bytes())
    assert data.encode() == BASE.with_suffix(".csv").read_bytes()
    assert hashlib.sha256(data.encode()).hexdigest() == report["csv_sha256"]
    return report, list(csv.DictReader(io.StringIO(data)))


@pytest.fixture
def street():
    a = cli.bridge
    base = a.residential.pinned(a.OSM, a.OSM_SHA)
    extra = a.residential.pinned(cli.MAP, cli.MAP_SHA)
    features = a.residential.pinned(a.residential.WALKS, a.residential.WALKS_SHA)["features"]
    return (*model.combine(base, extra), [f for f in features if f["properties"]["distance_only"]])


@pytest.fixture
def source():
    a = cli.bridge
    return a.station._selected_stops(a.station.baseline()[0]), a.residential.pinned(a.PATHS, a.PATHS_SHA)["source"]


@pytest.mark.parametrize("way,key,value", [
    (51335779, "conveying", "backward"), (1392028869, "incline", "down"),
    (1392282720, "level", "0;1"), (1392282720, "conveying", "forward"),
    (1420649122, "conveying", "backward"), (1420636906, "conveying", "yes"),
    (1392282723, "access", "private"), (1412090320, "foot", "no"),
    (1424726647, "level", "0"), (51335811, "oneway:foot", "-1"),
    (1166108781, "access", "no"), (113689449, "name", "Platform 9"),
])
def test_changed_direction_level_or_permission_requires_review(street, way, key, value):
    street[0][way]["tags"][key] = value
    with pytest.raises(ValueError):
        model.inspect(*street)


@pytest.mark.parametrize("node", [12888161643, 12885987585, 12888161638, 5856680745, 12856944708])
def test_elevator_is_a_required_vertical_link(street, node):
    street[1][node]["tags"]["highway"] = "footway"
    with pytest.raises(ValueError, match="lift"):
        model.inspect(*street)


def test_disconnected_irving_lift_fails_even_when_coordinates_match(street):
    ways, nodes, _ = street
    nodes[1] = nodes[12885987585]
    ways[1529942855]["refs"][-1] = 1
    with pytest.raises(ValueError, match="Disconnected"):
        model.inspect(*street)


def test_exclude_unmarked_service_roads_and_count_lift_approaches_once(inputs):
    data = inputs[-1]["mapped"]
    assert data["excluded_intersections"] == [10209020947, 12908836153]
    for street, base, lift, spur, extra in ((model.HYDE, 467184, 501591, 34407, 7471),
                                           (model.IRVING, 641998, 649439, 17913, 6134)):
        up = data["approaches"][street]
        assert up["stairs"]["street_mm"] == up["escalator"]["street_mm"] == base
        assert up["escalator"]["connection"]["mm"] == extra
        assert up["lift"]["street_mm"] == lift and up["lift"]["connection"]["mm"] == spur
        assert not set(data["excluded_intersections"]).intersection(up["lift"]["connection"]["nodes"])
        assert up["escalator"]["equipment"]["conveying"] == "yes"
        assert up["lift"]["equipment"]["node"] == up["lift"]["connection"]["nodes"][-1]
        for method in model.MODES:
            for choice in model.MODES:
                route = up[method]["deck"][choice]
                assert route["nodes"][0] == up[method]["equipment"]["end"]
                assert route["nodes"][-1] == data["descents"][choice]["equipment"]["start"]


@pytest.mark.parametrize("label,mode,down", [("LI3", "5", "lift"), ("EN8", "4", "escalator")])
def test_missing_down_direction_cannot_substitute_stairs_or_other_platforms(source, label, mode, down):
    stops, tables = source
    link, = [r for r in tables["pathways"] if r["from_stop_id"] == paths.FSY + label and r["pathway_mode"] == mode]
    link["is_bidirectional"] = "0"
    graph = paths.graph_for(stops, tables, paths.FSY)
    assert paths.search(graph, paths.FSY + "EN11", "26508", "escalator", down) is None


def test_wrong_gate_does_not_allow_platform_entry(source):
    graph = paths.graph_for(*source, paths.FSY)
    with pytest.raises(ValueError, match="enter"):
        paths.access(graph, model.IRVING, "lift", "lift", "wrong-gate")


def test_exits_preserve_directions_and_distinct_references(inputs):
    evidence = inputs[-1]
    for p in ("8", "9", "10"):
        mapped = evidence["mapped"]["exits"][p]
        assert mapped["escalator"]["equipment"]["conveying"] == "forward"
        assert mapped["escalator"]["equipment"]["way"] == (1420636906 if p == "10" else 1420649122)
        assert mapped["lift"]["concourse"]["nodes"][-1] == 1964021911
        exits = evidence["routes"]["exits"][p]
        assert [exits[k]["seconds"] for k in model.MODES] == ([204, 180, 234] if p == "10" else [186, 162, 204])
        for key, route in exits.items():
            assert [a["mode"] for a in route["arcs"]] == [paths.MODE[key], "1", "2"]
            assert route["stops"][-1] == paths.CLOCKS
            assert route["arcs"][-1]["reverse"] and route["arcs"][-1]["seconds"] == 12
        screen = evidence["routes"]["lift_exit_screen"][p]
        assert screen["sEN1"]["diagnostic_only"] is None
        for key in ("sEN2", "sEN3"):
            assert not screen[key]["used_for_commute"] and screen[key]["strict_path"] is None
            assert len(screen[key]["diagnostic_only"]["unresolved_level_walks"]) == 1


def test_lift_is_scoped_to_the_new_scenario():
    with pytest.raises(ValueError):
        Scenario("original", ascent="lift")
    assert cli.EquipmentScenario("equipment", ascent="lift").ascent == "lift"
    with pytest.raises(ValueError):
        cli.EquipmentScenario("bad", ascent="lift", speed_mm_s=0)
    with pytest.raises(ValueError):
        cli.Plan("stairs", "lift", "lift", to_escalator_base=True)
    with pytest.raises(ValueError):
        cli.Plan("lift", "lift", "lift", extra_per_lift_s=-1)


@pytest.mark.parametrize("key", ["lifts_open_on_date", "escalators_in_required_direction_on_date"])
def test_changed_operating_evidence_is_not_silently_accepted(inputs, key):
    with pytest.raises(ValueError, match="operating"):
        cli.calculate(*inputs[:-1], dict(inputs[-1], **{key: False}))


def test_all_combinations_preserve_the_fixed_finish_and_uncertainty(result):
    report, _ = result
    assert report["final_stairs_required"] and report["fixed_finish_node"] == 591431019
    assert report["physical_review"] == "partial" and report["observed_lift_wait_s"] is None
    assert report["research_only"] and report["assumed_equipment_available"]
    assert report["passenger_estimates_published"] == 0
    assert not any(report[k] for k in ("step_free_access_verified", "routing_ready", "paid_access_verified",
                                      "physical_access_verified", "eligible_for_estimates",
                                      "footscray_escalator_direction_verified", "equipment_operation_verified"))
    for profiles in report["results"].values():
        assert len(profiles) == len({p.key for p in cli.PLANS}) == 30
        for item in profiles.values():
            assert item["summary"]["served"] == 7200
            assert sum(item["vs_control"][k] for k in ("earlier", "tied", "later")) == 7200


def test_save_six_seconds_only_if_the_entrance_includes_the_landing(result):
    for street, profiles in result[0]["results"].items():
        baseline = profiles[cli.CONTROL]
        mixed = profiles["escalator_stairs_escalator"]
        assert mixed["to_platform_s"] == baseline["to_platform_s"] - 6
        assert mixed["vs_control"]["earlier"] == 156
        extra = profiles["escalator_stairs_escalator_mapped_base"]
        assert extra["to_platform_s"] == baseline["to_platform_s"] + 1
        assert extra["vs_control"]["later"] == 26
        both = profiles["escalator_escalator_escalator"]
        assert both["vs_control"]["later"] == (0 if street == model.HYDE else 1248)
        lifts = profiles["lift_lift_lift"]
        assert lifts["summary"]["median_s"] == (1936 if street == model.HYDE else 2078)
        delay = profiles["lift_lift_lift_plus_30s_each"]
        assert delay["extra_before_boarding_s"] == 60 and delay["extra_after_train_s"] == 30


def test_csv_resolves_the_boarding_cutoff_and_the_later_train(result):
    rows = result[1]
    lookup = {(r["street"], r["start"], r["bridge_up"], r["bridge_down"], r["flinders_up"]): r for r in rows}
    assert len(lookup) == len(rows) == 1440
    assert all(int(r["platform_wait_s"]) > 60 and r["final_stairs"] == "true" for r in rows)
    sample = lookup[model.IRVING, "08:00:00", "lift", "lift", "lift"]
    assert sample["platform_ready"] == "08:14:32" and sample["train_departure"] == "08:18:00"
    assert sample["finish"] == "08:34:24"
    assert lookup[model.IRVING, "08:00:00", "escalator", "escalator", "escalator"]["finish"] == "08:31:42"


@pytest.mark.parametrize("option", ["--osm", "--gtfs"])
@pytest.mark.parametrize("missing", [True, False])
def test_reject_missing_or_changed_inputs(option, missing, tmp_path, capsys):
    path = tmp_path / "changed"
    if not missing:
        path.write_bytes(b"other")
    assert cli.main([option, str(path), "--json"]) == (2 if missing else 1)
    report = json.loads(capsys.readouterr().out)
    assert report["status"] == ("blocked" if missing else "failed")
    assert not report["eligible_for_estimates"] and "results" not in report


def test_swanston_links_stop_at_same_reference_without_a_timed_access_claim(inputs):
    diagnostics = inputs[-1]["swanston_diagnostics"]
    assert [(r["exit"], r["turnstile_on_trace"], r["to_original_finish"]["mm"]) for r in diagnostics] == [
        ("sEN2", 6738695240, 43152), ("sEN3", None, 95463), ("sEN3", None, 86776)]
    for r in diagnostics:
        before, after = r["from_lift"]["nodes"], r["to_original_finish"]["nodes"]
        assert before[0] == 5856680745 and before[-1] == r["marker"] == after[0]
        assert after[-1] == 591431019 and 46325052 not in r["to_original_finish"]["ways"]
        assert not r["used_for_commute"] and not r["level_continuity_verified"]
        assert not r["gate_operation_verified"]


@pytest.mark.parametrize("change", ["gate", "fence", "steps", "private"])
def test_swanston_diagnostic_cannot_ignore_a_changed_exit(street, source, change):
    ways, nodes, _ = street
    if change == "gate":
        nodes[6738695240]["tags"].pop("barrier")
    elif change == "fence":
        ways[717565131]["refs"].remove(6738695240)
    elif change == "steps":
        ways[46324976]["tags"]["highway"] = "steps"
    else:
        ways[1420649157]["tags"]["access"] = "private"
    with pytest.raises(ValueError):
        model.swanston_links(ways, nodes, source[0])
