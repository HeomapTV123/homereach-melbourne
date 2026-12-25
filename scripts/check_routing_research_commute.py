"""Research only. Compare scheduled direct trains between two provisional station references."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
from dataclasses import asdict
import hashlib
import io
from itertools import groupby
import json
from pathlib import Path
import sys
from zipfile import BadZipFile

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "src")]

import check_routing_station_boundaries as boundaries
from routing_research_commute import LIMIT_S, SCENARIOS, choose, clock, summarise
from homereach.routing.development_gtfs import _scan_csv, _seconds, _service
from homereach.routing.preflight import _load_inputs
from homereach.routing.timetable_audit import _read_small_tables
from homereach.transport.gtfs import open_feed, require, sha256_file


BOUNDARIES = ROOT / "docs/evidence/routing_station_boundaries_2026-12-23.json"
BOUNDARY_HASH = "75b0f77753fe0e8a5101dab7d4beb41a7d4b5f7fe15a7c486aed8309d57d4c55"
FIELD_NAMES = ("research_only", "scenario", "start", "status", "street_s", "access_s", "entry_delay_s", "platform_ready",
               "margin_s", "platform_wait_s", "trip_id", "route", "train_departure", "ride_s", "train_arrival",
               "arrival_platform", "ascent", "egress_s", "exit_delay_s", "finish", "total_s")
LIMITS = dict(research_only=True, eligible_for_estimates=False, routing_ready=False, production_correction=False,
              entrance_identity_verified=False, physical_access_verified=False, paid_access_verified=False,
              step_free_access_verified=False, passenger_estimates_published=0)


def reviewed_inputs():
    """Only the reviewed prefix and GTFS station paths contribute to the clock."""
    _, pilot, snapshot, _ = _load_inputs(ROOT)
    raw = BOUNDARIES.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == BOUNDARY_HASH, "Changed station boundary evidence.")
    inputs = boundaries.baseline()
    native, _, prior, _, _ = inputs
    evidence = boundaries.analyse(*inputs)
    require(evidence == json.loads(raw) and evidence["physical_review"] == "partial"
            and prior["gtfs_sha256"] == snapshot["sha256"] and pilot["service_date"] == prior["service_date"]
            and pilot["timezone"] == prior["timezone"], "Incompatible station or timetable evidence.")
    access = prior["access"]
    exits = {}
    for row in prior["egress"]:
        require(row["street"]["kept_mm"] == 0 and row["gate_status"] == "osm_only"
                and row["gate_node"] == evidence["flinders_street"]["corridors"][0]["gate"],
                "Unexpected exit coverage.")
        item = exits.setdefault(row["stop_id"], dict(platform=row["platform"]))
        item[row["ascent"]] = row["gtfs"]["pathway_seconds"]
    station = dict(street_mm=access["street"]["kept_mm"], access_s=access["gtfs"]["pathway_seconds"],
                   exits=exits, from_stop=access["stop_id"], entrance=access["entrances"]["stop_id"],
                   exit=prior["exit"]["stop_id"], reference_nodes=prior["reference_nodes"],
                   unresolved_gaps_m=[access["entrances"]["gap_m"], prior["exit"]["gap_m"]],
                   additional_gate_time_s=None, gate_operation_assumed=True)
    return pilot, snapshot, native["input_preparation"], prior, station


def direct_train(calls, key, route, origins, destinations):
    """Pair source calls within one active trip, independently of file order."""
    pairs = [(a, b) for a in calls if a["stop_id"] in origins
             for b in calls if b["stop_id"] in destinations
             and int(a["stop_sequence"]) < int(b["stop_sequence"])]
    if not pairs:
        return None
    require(len(pairs) == 1, "Repeated station visits require an explicit pairing rule.")
    a, b = pairs[0]
    require(a["pickup_type"] in ("", "0") and b["drop_off_type"] in ("", "0"),
            "Expected regular pickup and drop-off on each reviewed trip.")
    require(route["route_type"] == "400" and route["route_short_name"].casefold() != "replacement bus",
            "Unexpected mode for a direct train.")
    dep, arr = _seconds(a["departure_time"]), _seconds(b["arrival_time"])
    require(dep is not None and arr is not None and dep < arr, "Invalid direct-train times.")
    return dict(trip_id=key, route=route["route_short_name"], from_stop=a["stop_id"], to_stop=b["stop_id"],
                from_sequence=int(a["stop_sequence"]), to_sequence=int(b["stop_sequence"]),
                departure=dep, arrival=arr)


def read_schedule(path, snapshot, prep, prior):
    """Audit the complete day before restricting train departures to the search horizon."""
    require(sha256_file(path) == snapshot["sha256"], "Expected the original reviewed GTFS ZIP.")
    times = defaultdict(list)
    with open_feed(path, "2") as archive:
        tables = _read_small_tables(archive)
        _, trips, active = _service(tables, snapshot)
        routes = {r["route_id"]: r for r in tables["routes.txt"].to_dict("records")}
        stops = tables["stops.txt"].to_dict("records")

        def platforms(parent):
            return {s["stop_id"] for s in stops if s["parent_station"] == parent
                    and s["location_type"] in ("", "0")}

        origin, destination = platforms("vic:rail:FSY"), platforms("vic:rail:FSS")
        selected = origin | destination

        def collect(row):
            if row["trip_id"] in active and row["stop_id"] in selected:
                times[row["trip_id"]].append(row)

        inventory = _scan_csv(archive, "stop_times.txt", collect)
    require(inventory == prep["train_feed"]["tables"]["stop_times.txt"]
            and sha256_file(path) == snapshot["sha256"], "Timetable inventory changed.")
    trains = []
    for key, calls in times.items():
        route = routes[trips[key]["route_id"]]
        train = direct_train(calls, key, route, origin, destination)
        if train is not None:
            trains.append(train)
    start, end = snapshot["windows"]["am_peak_0700_0900"]
    morning = [t for t in trains if start <= t["departure"] < end]
    for rows, k in ((trains, "day_route_labels"), (morning, "am_route_labels")):
        counts = Counter((t["from_stop"], t["to_stop"], t["route"]) for t in rows)
        expected = {(p["from_stop"], p["to_stop"], route): count
                    for p in prior["pairs"] for route, count in p[k].items()}
        require(counts == expected, "Direct train inventory differs from the station review.")
    # A late street start can catch a train after 09:00. No departure at
    # or after end + LIMIT_S can finish within the duration limit.
    candidates = [t for t in trains if start <= t["departure"] < end + LIMIT_S]
    candidates.sort(key=lambda t: (t["departure"], t["trip_id"]))
    return dict(feed_id="2", source_sha256=snapshot["sha256"], stop_time_rows=inventory["rows"],
                active_trips=len(active), day_trains=len(trains), morning_trains=len(morning),
                departure_seconds_range=[start, end + LIMIT_S], trains=candidates)


def csv_text(rows):
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=FIELD_NAMES, lineterminator="\n")
    writer.writeheader()
    writer.writerows(dict(research_only="true", **r) for r in rows)
    return buffer.getvalue()


def selection_windows(rows):
    """Summarise contiguous starts choosing the same train, retaining gaps."""
    result = []
    for key, group in groupby(rows, key=lambda r: r.get("trip_id")):
        window = list(group)
        first, last = window[0], window[-1]
        result.append(dict(first_start=first["start"], last_start_inclusive=last["start"],
                           status=first["status"], trip_id=key, departure=first.get("train_departure"),
                           arrival=first.get("train_arrival"), finish=first.get("finish")))
    return result


def compare(rows, baseline):
    changes = sum(a.get("trip_id") != b.get("trip_id") for a, b in zip(baseline, rows, strict=True))
    return dict(**summarise(rows), changed_train_or_status=changes)


def calculate(pilot, snapshot, prior, station, schedule):
    start, end = snapshot["windows"]["am_peak_0700_0900"]
    anchors = pilot["departure_times"]
    require(set(anchors) <= {clock(t) for t in range(start, end, 60)}, "Pilot anchors must lie on the minute grid.")
    trains = schedule["trains"]
    require(schedule["source_sha256"] == snapshot["sha256"]
            and len({t["trip_id"] for t in trains}) == len(trains)
            and all(t["from_stop"] == station["from_stop"] and t["to_stop"] in station["exits"]
                    and start <= t["departure"] < end + LIMIT_S for t in trains),
            "Unexpected train set for this pilot.")
    # Whole-minute starts can amplify a small walking change when the
    # timetable also uses whole minutes. Compare every second of the window.
    baseline = [choose(t, trains, station, SCENARIOS[0]) for t in range(start, end)]
    samples, summaries = [], {}
    for case in SCENARIOS:
        rows = baseline if case.name == "baseline" else [choose(t, trains, station, case) for t in range(start, end)]
        samples.extend(rows[::60])
        summaries[case.name] = dict(parameters=asdict(case), every_second=compare(rows, baseline),
                                    every_minute=compare(rows[::60], baseline[::60]))
    csv_data = csv_text(samples)
    report = dict(schema_version=1, stage="research_direct_commute", status="passed",
                  service_date=pilot["service_date"], timezone=pilot["timezone"],
                  start_window_seconds=[start, end], csv_start_interval_s=60, duration_limit_s=LIMIT_S,
                  selection="earliest_finish_then_departure_then_trip_id", boarding="platform_wait_s > margin_s",
                  walk_rounding="ceil_seconds", p90="nearest_rank", boundary_sha256=BOUNDARY_HASH,
                  mode="direct_train_only", physical_review="partial", station=station, schedule=schedule,
                  baseline_anchors=[row for row in baseline if row["start"] in anchors], scenarios=summaries,
                  baseline_selection_windows=selection_windows(baseline),
                  csv_sha256=hashlib.sha256(csv_data.encode("utf-8")).hexdigest(),
                  gtfs_attribution=prior["gtfs_attribution"], street_attribution=prior["street_attribution"],
                  **LIMITS)
    return report, csv_data


def print_summary(report):
    print("Footscray to Flinders Street |", report["service_date"], report["timezone"])
    print("Research only. Direct trains with assumed gate access. Durations in HH:MM:SS.")
    print("Start     Platform  Depart    Arrive    Finish    Duration")
    for row in report["baseline_anchors"]:
        if row["status"] == "modelled":
            print(row["start"], row["platform_ready"], row["train_departure"], row["train_arrival"],
                  row["finish"], clock(row["total_s"]), sep="  ")
        else:
            print(row["start"], row["status"])
    for interval in ("every_second", "every_minute"):
        base = report["scenarios"]["baseline"][interval]
        print(f"Starting {interval.replace('_', ' ')} | {base['served']}/{base['starts']} feasible", end="")
        if base["served"]:
            seconds = base["median_s"]
            midpoint = clock(int(seconds)) + (".5" if seconds % 1 else "")
            print(f" | median {midpoint} | 90th percentile {clock(base['p90_s'])}", end="")
        print()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gtfs", type=Path, default=ROOT / "data/raw/transport/gtfs.zip")
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--json", action="store_true")
    output.add_argument("--csv", action="store_true", help="One row per scenario and whole-minute street start.")
    args = parser.parse_args(argv)
    try:
        pilot, snapshot, prep, prior, station = reviewed_inputs()
        schedule = read_schedule(args.gtfs, snapshot, prep, prior)
        report, table = calculate(pilot, snapshot, prior, station, schedule)
        code = 0
    except (OSError, ValueError, KeyError, TypeError, BadZipFile, csv.Error) as error:
        code = 2 if isinstance(error, FileNotFoundError) else 1
        report = dict(status="blocked" if code == 2 else "failed", errors=[str(error)], **LIMITS)
    if args.json:
        sys.stdout.buffer.write((json.dumps(report, indent=2, allow_nan=False) + "\n").encode("utf-8"))
    elif code:
        print(report["errors"][0], file=sys.stderr)
    elif args.csv:
        # Preserve canonical LF for redirected Windows output as well.
        sys.stdout.buffer.write(table.encode("utf-8"))
    else:
        print_summary(report)
    return code


if __name__ == "__main__":
    sys.exit(main())
