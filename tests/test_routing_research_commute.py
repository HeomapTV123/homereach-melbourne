"""Direct-train research calculations. All starts are local service-day seconds."""
import csv
import hashlib
import io
import json
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import routing_research_commute as model
import check_routing_research_commute as cli


def train(departure, arrival, key="trip", stop="12205"):
    return dict(trip_id=key, route="test", departure=departure, arrival=arrival, to_stop=stop)


@pytest.fixture
def station():
    return dict(street_mm=35575, access_s=30, exits={
        "12205": {"platform": "8", "escalator": 162, "stairs": 186},
        "12204": {"platform": "9", "escalator": 162, "stairs": 186}})


def test_one_second_can_change_boarding(station):
    choices = [train(126, 410, "early"), train(127, 468, "later")]
    result = model.choose(0, choices, station, model.Scenario("baseline"))
    assert result["trip_id"] == "later"
    assert result["street_s"] == 36 and result["platform_wait_s"] == 61
    assert result["ride_s"] == 341 and result["total_s"] == 630
    assert result["finish"] == "00:10:30"


def test_model_minimises_finish_time_including_exit(station):
    station["exits"]["12205"]["escalator"] = 220
    trains = [train(300, 700, "first"), train(330, 731, "second", "12204")]
    for options in (trains, trains[::-1]):
        result = model.choose(0, options, station, model.Scenario("test"))
        assert result["trip_id"] == "second" and result["total_s"] == 893


def test_deterministic_ties(station):
    options = [train(250, 500, k) for k in ["B", "A"]] + [train(260, 500, "0")]
    assert model.choose(0, options, station, model.Scenario("test"))["trip_id"] == "A"


def test_wait_includes_margin_and_absorbs_early_access(station):
    trains = [train(180, 920), train(400, 1100, "next")]
    def solve(**kwargs):
        return model.choose(0, trains, station, model.Scenario("test", **kwargs))
    assert solve()["total_s"] == solve(speed_mm_s=1400)["total_s"] == 1082
    assert solve(entry_delay_s=53)["platform_wait_s"] == 61
    assert solve(entry_delay_s=54)["trip_id"] == "next"
    assert solve(exit_delay_s=60)["total_s"] == 1142
    assert solve(ascent="stairs")["total_s"] == 1106


@pytest.mark.parametrize("trains", [[], [train(126, 600)], [train(200, 3439)]])
def test_unreachable_starts_are_preserved(station, trains):
    result = model.choose(0, trains, station, model.Scenario("test"))
    assert result["start"] == "00:00:00" and result["status"] == "no_feasible_train"
    assert result.get("total_s") is None
    summary = model.summarise([result])
    assert summary["served"] == 0 and summary["median_s"] is None


def test_limit_inclusive_and_service_seconds_do_not_wrap(station):
    row = model.choose(0, [train(180, 3438)], station, model.Scenario("test"))
    assert row["total_s"] == model.LIMIT_S == 3600
    assert model.clock(86820) == "24:07:00"


@pytest.mark.parametrize("bad", [dict(speed_mm_s=0), dict(entry_delay_s=-1), dict(ascent="lift"),
                                 dict(margin_s=-60), dict(exit_delay_s=-1)])
def test_invalid_scenario_never_changes_the_schedule(bad):
    with pytest.raises(ValueError):
        model.Scenario("bad", **bad)


def test_0800_boundary_under_timing_assumptions(station):
    choices = [train(120, 840, "08:02"), train(420, 1260, "08:07")]
    baseline = model.choose(0, choices, station, model.Scenario("base"))
    quicker = model.choose(0, choices, station, model.Scenario("fast", speed_mm_s=1400))
    assert (baseline["trip_id"], baseline["platform_wait_s"], baseline["total_s"]) == ("08:07", 354, 1422)
    assert (quicker["trip_id"], quicker["platform_wait_s"], quicker["total_s"]) == ("08:02", 64, 1002)
    assert model.choose(0, choices, station, model.Scenario("fast", speed_mm_s=1400,
                                                         entry_delay_s=4))["trip_id"] == "08:07"


def test_choose_rejects_invalid_chronology(station):
    with pytest.raises(ValueError):
        model.choose(0, [train(240, 239)], station, model.Scenario("test"))


def test_summary_nearest_rank_and_nulls():
    rows = [dict(total_s=t, status="modelled", trip_id=str(t)) for t in reversed(range(1, 11))]
    rows.append(dict(status="no_feasible_train"))
    summary = model.summarise(rows)
    assert summary["served"] == 10 and summary["median_s"] == 5.5 and summary["p90_s"] == 9


@pytest.fixture
def calls():
    return [dict(stop_id="E", stop_sequence="11", arrival_time="07:19:00", departure_time="07:20:00",
                 pickup_type="1", drop_off_type="0"),
            dict(stop_id="S", stop_sequence="8", arrival_time="07:04:00", departure_time="07:05:00",
                 pickup_type="", drop_off_type="1")]


def direct(calls):
    return cli.direct_train(calls, "T", {"route_type": "400", "route_short_name": "Werribee"}, {"S"}, {"E"})


def test_source_order_is_numeric_and_excludes_station_dwell(calls):
    assert direct(calls) == dict(trip_id="T", route="Werribee", from_stop="S", to_stop="E",
                                 from_sequence=8, to_sequence=11, departure=25500, arrival=26340)
    calls[0]["stop_sequence"] = "4"
    assert direct(calls) is None


@pytest.mark.parametrize("field,position,value", [
    ("pickup_type", 1, "1"), ("pickup_type", 1, "2"), ("drop_off_type", 0, "3"),
    ("arrival_time", 0, ""), ("arrival_time", 0, "07:04:59"), ("departure_time", 1, "")])
def test_action_or_time_failure_cannot_become_an_available_train(calls, field, position, value):
    calls[position][field] = value
    with pytest.raises(ValueError):
        direct(calls)


def test_repeated_origin_is_not_silently_paired(calls):
    with pytest.raises(ValueError, match="Repeated"):
        direct(calls + [dict(calls[1], stop_sequence="9")])


def test_bus_and_mismatched_modes_cannot_fill_train_gaps(calls):
    for label, mode in (("Replacement Bus", "400"), ("Train", "700")):
        with pytest.raises(ValueError, match="mode"):
            cli.direct_train(calls, "T", dict(route_type=mode, route_short_name=label), {"S"}, {"E"})


def test_selection_windows_do_not_bridge_missing_starts():
    rows = [dict(start=str(t), status="modelled", trip_id=k) if k else dict(start=str(t), status="no_feasible_train")
            for t, k in enumerate(("A", "A", None, "A"))]
    assert [(r["first_start"], r["last_start_inclusive"], r["trip_id"])
            for r in cli.selection_windows(rows)] == [("0", "1", "A"), ("2", "2", None), ("3", "3", "A")]


@pytest.fixture(scope="module")
def evidence():
    base = ROOT / "docs/evidence/routing_research_commute_2026-12-23"
    expected = json.loads(base.with_suffix(".json").read_bytes())
    pilot, snapshot, _, prior, station = cli.reviewed_inputs()
    actual, table = cli.calculate(pilot, snapshot, prior, station, expected["schedule"])
    assert actual == expected
    assert table.encode("utf-8") == base.with_suffix(".csv").read_bytes()
    assert hashlib.sha256(table.encode("utf-8")).hexdigest() == actual["csv_sha256"]
    return actual, list(csv.DictReader(io.StringIO(table)))


def test_research_outputs_cannot_enable_estimates(evidence):
    r, rows = evidence
    assert r["research_only"] is True and r["physical_review"] == "partial"
    assert r["station"]["additional_gate_time_s"] is None and r["station"]["gate_operation_assumed"] is True
    assert all(r[k] is False for k in ("eligible_for_estimates", "routing_ready", "production_correction",
               "entrance_identity_verified", "paid_access_verified", "physical_access_verified",
               "step_free_access_verified"))
    assert r["passenger_estimates_published"] == 0 and all(row["research_only"] == "true" for row in rows)
    assert r["station"]["street_mm"] == 35575 and r["station"]["access_s"] == 30
    assert r["station"]["unresolved_gaps_m"] == [0.493, 1.35]


def test_all_reviewed_departures_and_lookahead(evidence):
    r, rows = evidence
    schedule = r["schedule"]
    assert schedule["day_trains"] == 170 and schedule["morning_trains"] == 26
    assert schedule["active_trips"] == 2828 and schedule["stop_time_rows"] == 688380
    assert len(schedule["trains"]) == 38
    am = {t["trip_id"] for t in schedule["trains"] if t["departure"] < 9*3600}
    base = [x for x in rows if x["scenario"] == "baseline"]
    assert len(am) == 26 and am == {row["trip_id"] for row in base[:-4]}
    assert [x["train_departure"] for x in base[-4:]] == ["09:05:00"] * 4
    assert base[-1]["finish"] == "09:21:42" and base[-1]["start"] == "08:59:00"
    assert [(a["start"], a["train_departure"], a["finish"]) for a in r["baseline_anchors"]] == [
        ("07:00:00", "07:05:00", "07:21:42"), ("07:30:00", "07:35:00", "07:51:42"),
        ("08:00:00", "08:07:00", "08:23:42"), ("08:30:00", "08:35:00", "08:51:42")]


def test_component_accounting_and_start_uniqueness(evidence):
    r, rows = evidence
    assert len(rows) == len({(row["start"], row["scenario"]) for row in rows}) == 840
    for row in rows:
        assert row["status"] == "modelled"
        assert int(row["platform_wait_s"]) > int(row["margin_s"])
        assert int(row["total_s"]) == sum(int(row[k]) for k in ("street_s", "access_s", "entry_delay_s",
                                           "platform_wait_s", "ride_s", "egress_s", "exit_delay_s"))
        assert int(row["egress_s"]) == (186 if row["scenario"] == "stairs" else 162)
    scenarios = r["scenarios"]
    assert scenarios["baseline"]["every_second"]["median_s"] == 1230
    assert scenarios["baseline"]["every_second"]["p90_s"] == 1458
    assert scenarios["baseline"]["every_minute"]["median_s"] == 1242
    assert scenarios["quicker_walk"]["every_second"]["changed_train_or_status"] == 260
    assert scenarios["quicker_walk"]["every_minute"]["changed_train_or_status"] == 26
    assert scenarios["entry_delay"]["every_second"]["changed_train_or_status"] == 1560
    assert scenarios["exit_delay"]["every_second"]["changed_train_or_status"] == 0


def test_second_by_second_coverage_at_the_cutoff(evidence):
    slots = evidence[0]["baseline_selection_windows"]
    assert slots[0]["first_start"] == "07:00:00" and slots[-1]["last_start_inclusive"] == "08:59:59"
    assert len(slots) == 27
    for before, after in zip(slots, slots[1:]):
        assert cli._seconds(before["last_start_inclusive"]) + 1 == cli._seconds(after["first_start"])
    assert next(s for s in slots if s["departure"] == "08:02:00")["last_start_inclusive"] == "07:59:53"


@pytest.mark.parametrize("missing", [True, False])
def test_cli_rejects_missing_and_wrong_data(tmp_path, capsys, missing):
    path = tmp_path / "gtfs.zip"
    if not missing:
        path.write_bytes(b"unreviewed")
    assert cli.main(["--gtfs", str(path), "--json"]) == (2 if missing else 1)
    r = json.loads(capsys.readouterr().out)
    assert r["status"] == ("blocked" if missing else "failed")
    assert r["eligible_for_estimates"] is False and "scenarios" not in r


def test_changed_paid_boundary_report_stops_the_research(tmp_path, monkeypatch):
    path = tmp_path / "unverified.json"
    path.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(cli, "BOUNDARIES", path)
    with pytest.raises(ValueError, match="Changed station"):
        cli.reviewed_inputs()


def test_console_labels_research_and_separates_arrival_from_finish(evidence, capsys):
    cli.print_summary(evidence[0])
    text = capsys.readouterr().out
    assert "Research only" in text and "assumed gate access" in text
    assert "08:00:00  08:01:06  08:07:00  08:21:00  08:23:42  00:23:42" in text
    assert "7200/7200 feasible | median 00:20:30 | 90th percentile 00:24:18" in text
