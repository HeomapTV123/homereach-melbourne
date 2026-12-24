"""Research comparison of William Cooper Bridge with two Footscray sidewalk walks."""
from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
import hashlib
import io
import json
from pathlib import Path
from statistics import median
import sys
from zipfile import BadZipFile

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "src")]

import check_routing_footscray_residential as residential
import check_routing_station_pathways as station
import routing_cooper_bridge as bridge
from homereach.transport.gtfs import require
from routing_research_commute import Scenario, choose, clock, summarise


DIR = ROOT / "docs/evidence"
OSM = DIR / "routing_cooper_bridge_osm_2026-12-24.json"
OSM_SHA = "e9203cce15da9b99d2f5676e6f8557672aee34c4eecaf43c2b0355979451a20e"
PATHS = DIR / "routing_station_pathways_2026-12-22.json"
PATHS_SHA = "4be9aff97717316b02781398053928610c802001db4490f0b7471ea84f4ff7fc"
EARLIER = DIR / "routing_footscray_residential_2026-12-23.json"
EARLIER_SHA = "5239b03ea2753aac3a492165879e306a4e126678126f62694786dd834e4b7f9b"
BUDGET_S = 1800


@dataclass(frozen=True)
class Case:
    name: str
    speed: int = 1000
    extra_per_stair_s: int = 0
    signal_s: int = 0
    geometry: bool = False


CASES = (Case("baseline"), Case("slow", speed=800), Case("fast", speed=1400),
         Case("signals", signal_s=20), Case("double_stair_time", extra_per_stair_s=30),
         Case("mapped_flat_sections", geometry=True))


def inputs(osm=None, gtfs=None):
    reference, approaches = residential.inputs(osm, gtfs)
    previous = residential.pinned(EARLIER, EARLIER_SHA)
    source = residential.pinned(OSM, OSM_SHA)
    geo = residential.pinned(residential.WALKS, residential.WALKS_SHA)
    features = [f for f in geo["features"] if f["properties"]["distance_only"]]
    if osm is not None:
        require(bridge.extract(osm, features) == source, "Street audit differs from the source PBF.")
    paths = residential.pinned(PATHS, PATHS_SHA)
    if gtfs is not None:
        require(station.inspect(gtfs) == paths, "Station records differ from the original feed.")
    gates = bridge.check_boundaries(source, json.loads(residential.pilot.BOUNDARIES.read_bytes()))
    graph = bridge.footscray_graph(station._selected_stops(station.baseline()[0]), paths["source"])
    controls = {r["street"]: r for r in approaches}
    routes = []
    for feature in features:
        r = bridge.reconcile(feature, source, graph, gates)
        control = controls[r["street"]]
        require(r["start_node"] == control["start_node"] and r["full_mm"] == control["shorter_bridge_mm"]
                and r["gate_path_s"] == reference["station"]["access_s"], "Wrong origin or gate time.")
        routes.append(dict(**r, control_mm=control["street_mm"], control_signals=control["signal_nodes"]))
    require([r["street"] for r in routes] == list(bridge.CORRIDORS), "Missing or repeated comparison.")
    return reference, previous, gates, routes


def components(route, case, use_bridge):
    """Each segment gets exactly one cost. Signal delay precedes platform readiness."""
    distance = route["control_mm"]
    stairs, walkway = 0, 0
    if use_bridge:
        stairs = route["stair_s"] + 2 * case.extra_per_stair_s
        if case.geometry:
            # Independent treatment of overlap. Only the steps use GTFS costs.
            distance = route["full_mm"] - route["stairs_mm"]
        else:
            distance = route["prefix_mm"]
            walkway = route["walkway_s"]
    signals = route["signal_nodes" if use_bridge else "control_signals"] * case.signal_s
    street_s = (distance + case.speed - 1) // case.speed
    return dict(walk_mm=distance, street_s=street_s, signal_s=signals, station_walkway_s=walkway,
                stair_s=stairs, gate_path_s=route["gate_path_s"],
                to_platform_s=street_s + signals + stairs + walkway + route["gate_path_s"])


def simulate(ref, parts, case):
    access = parts["station_walkway_s"] + parts["stair_s"] + parts["gate_path_s"]
    station_data = dict(ref["station"], street_mm=parts["walk_mm"], access_s=access)
    assumptions = Scenario(case.name, speed_mm_s=case.speed, entry_delay_s=parts["signal_s"])
    return [choose(t, ref["schedule"]["trains"], station_data, assumptions)
            for t in range(*ref["start_window_seconds"])]


def stats(rows):
    return dict(**summarise(rows), within_30_min=sum(
        row["status"] == "modelled" and row["total_s"] <= BUDGET_S for row in rows))


def paired(street, via):
    """Compare like-for-like starts. Unserved pairs do not become zero savings."""
    gains, same_train = [], 0
    for a, b in zip(street, via, strict=True):
        require(a["start"] == b["start"], "Departure grids differ.")
        if a["status"] == b["status"] == "modelled":
            gains.append(a["total_s"] - b["total_s"])
            same_train += a["trip_id"] == b["trip_id"]
    return dict(both_served=len(gains), same_train=same_train, earlier=sum(x > 0 for x in gains),
                tied=gains.count(0), later=sum(x < 0 for x in gains),
                median_saved_s=median(gains) if gains else None)


def comparison_row(street, a, b):
    return dict(research_only="true", street=street, start=a["start"],
                footway_status=a["status"], footway_train=a.get("train_departure"),
                footway_trip_id=a.get("trip_id"), footway_finish=a.get("finish"), footway_total_s=a.get("total_s"),
                bridge_status=b["status"], bridge_ready=b["platform_ready"], bridge_wait_s=b.get("platform_wait_s"),
                bridge_train=b.get("train_departure"), bridge_trip_id=b.get("trip_id"),
                bridge_arrival=b.get("train_arrival"), bridge_platform=b.get("arrival_platform"),
                bridge_finish=b.get("finish"), bridge_total_s=b.get("total_s"),
                saved_s=a["total_s"] - b["total_s"] if "total_s" in a and "total_s" in b else None)


def calculate(ref, previous, gates, routes):
    require(gates["entry"]["open_on_service_date"] is None and gates["exit"]["open_on_service_date"] is None
            and gates["bridge_stairs_open_on_service_date"] is None and gates["gate_operation_assumed"],
            "Review access conditions before running a different operating scenario.")
    anchors = {row["start"] for row in ref["baseline_anchors"]}
    output, comparisons = [], []
    for route in routes:
        name = route["street"]
        control = next(o for o in previous["origins"] if o["street"] == name)
        scenarios = {}
        for case in CASES:
            standard = components(route, case, False)
            alternative = components(route, case, True)
            street = simulate(ref, standard, case)
            via = simulate(ref, alternative, case)
            item = dict(speed_mm_s=case.speed, footway=dict(**standard, **stats(street)),
                        bridge=dict(**alternative, **stats(via)), paired=paired(street, via))
            if case.name == "baseline":
                earlier = control["scenarios"]["baseline"]
                require([row for row in street if row["start"] in anchors] == control["anchors"]
                        and all(earlier[key] == value for key, value in summarise(street).items())
                        and earlier["within_minutes"]["30"] == item["footway"]["within_30_min"],
                        "Earlier residential results changed.")
                rows = [comparison_row(name, a, b) for a, b in zip(street[::60], via[::60], strict=True)]
                comparisons.extend(rows)
                item["anchors"] = [r for r in rows if r["start"] in anchors]
            scenarios[case.name] = item
        output.append(dict(route=route, scenarios=scenarios))
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=list(comparisons[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(comparisons)
    data = stream.getvalue()
    report = dict(schema_version=1, stage="william_cooper_bridge", status="passed",
                  service_date=ref["service_date"], timezone=ref["timezone"], mode=ref["mode"],
                  start_window_seconds=ref["start_window_seconds"], interval_s=1, csv_interval_s=60,
                  duration_limit_s=ref["duration_limit_s"], boarding=ref["boarding"], p90=ref["p90"],
                  access=gates, comparisons=output, source_pbf_sha256=bridge.OSM_HASH,
                  source_gtfs_sha256=ref["schedule"]["source_sha256"], osm_evidence_sha256=OSM_SHA,
                  previous_sha256=EARLIER_SHA, csv_sha256=hashlib.sha256(data.encode()).hexdigest(),
                  gtfs_attribution=ref["gtfs_attribution"], street_attribution=ref["street_attribution"],
                  physical_review="partial", **residential.pilot.LIMITS)
    return report, data


def display(report):
    print("William Cooper Bridge |", report["service_date"], report["timezone"])
    print("Research only. Layout supported. Gate and stair availability on the service date is unverified.")
    print("Median trip in HH:MM:SS. Earlier and tied counts compare identical start times.")
    print("Origin             Footway    Bridge     Earlier   Tied    Bridge within 30 min")
    for item in report["comparisons"]:
        base = item["scenarios"]["baseline"]
        ground, via, both = base["footway"], base["bridge"], base["paired"]
        print(f"{item['route']['street']:18} {clock(int(ground['median_s']))}   {clock(int(via['median_s']))} "
              f"{both['earlier']:8} {both['tied']:7} {via['within_30_min'] / via['starts']:13.1%}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--osm", type=Path, help="Rebuild the reviewed paths and source tags using pyosmium.")
    parser.add_argument("--gtfs", type=Path, help="Re-read the archived train feed and station paths.")
    formats = parser.add_mutually_exclusive_group()
    formats.add_argument("--json", action="store_true")
    formats.add_argument("--csv", action="store_true", help="Paired whole-minute baseline departures.")
    args = parser.parse_args(argv)
    try:
        report, data = calculate(*inputs(args.osm, args.gtfs))
        code = 0
    except (OSError, ValueError, KeyError, TypeError, IndexError, ImportError, RuntimeError, BadZipFile) as exc:
        code = 2 if isinstance(exc, (FileNotFoundError, ImportError)) else 1
        report = dict(status="blocked" if code == 2 else "failed", errors=[str(exc)], **residential.pilot.LIMITS)
    if args.json:
        sys.stdout.buffer.write((json.dumps(report, indent=2, allow_nan=False) + "\n").encode())
    elif code:
        print(report["errors"][0], file=sys.stderr)
    elif args.csv:
        sys.stdout.buffer.write(data.encode())
    else:
        display(report)
    return code


if __name__ == "__main__":
    sys.exit(main())
