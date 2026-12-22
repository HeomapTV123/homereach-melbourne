"""Replay reviewed Melbourne walks and check possible street and station boundaries."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "src")]

import check_routing_station_pathways as pathways
from routing_development_network_validation import _require
from routing_station_directions import review_directions
from routing_station_entrances import RADIUS_M, access_check, egress_check, entrances, variants
from routing_station_pathways import station_graph
from routing_station_walks import review_walks


EVIDENCE_DIR = ROOT / "docs/evidence"
EVIDENCE = {
    "routing_station_directions_windows_2026-12-22.json": "83736154c7e47be91860d5ea9659fec465271bf192fe9d22c008afe065245f83",
    "routing_station_pathways_2026-12-22.json": "4be9aff97717316b02781398053928610c802001db4490f0b7471ea84f4ff7fc",
    "routing_station_walks_review_2026-12-22.json": "afae9620be37dd23b3279c365154dd364ca6b5ca0279b4ba73bae87690b6538c",
}
LIMITS = dict(entrance_identity_verified=False, physical_access_verified=False, paid_access_verified=False,
              step_free_access_verified=False, eligible_for_estimates=False, journeys_computed=0,
              passenger_times_computed=0, routing_ready=False, production_correction=False)


def baseline():
    reports = []
    for name, expected in EVIDENCE.items():
        raw = (EVIDENCE_DIR / name).read_bytes()
        _require(hashlib.sha256(raw).hexdigest() == expected, f"Reviewed evidence changed at {name}.")
        reports.append(json.loads(raw))
    return reports


def analyse(native, stations, review):
    worker = native["worker"]
    prep = native["input_preparation"]
    timing = review["timetable_review"]
    _require(prep["service_date"] == stations["service_date"] == review["service_date"]
             and prep["inputs"]["gtfs"]["sha256"] == stations["gtfs_sha256"]
             and prep["staged_inputs"]["gtfs"] == stations["train_member"]
             and timing["member_sha256"] == stations["train_member"]["sha256"], "Different GTFS snapshots.")
    raw = worker["station_walks"]
    extra = worker["station_directions"]
    walks = review_walks(worker["observation"], prep, raw)
    directions = review_directions(worker["observation"], walks, raw, extra)
    _require(walks == native["station_walks"] and directions == native["station_directions"],
             "Street or direction replay changed.")
    tables = stations["source"]
    _require(pathways.analyse(native, native, tables) == stations["stations"], "Station replay changed.")
    edges = {e["edge_index"]: e for e in raw["edges"] + extra["extra_edges"]}
    ways = {w["way_id"]: w for w in extra["ways"]}
    rows = {r["stop_key"].removeprefix("2:"): r for r in directions["walks"]}
    refs = {r["role"]: r for r in prep["reference_points"]}
    stops = pathways._selected_stops(native)
    levels = {s["level_id"]: float(s["level_index"]) for s in tables["levels"]}

    def graph(role):
        station = refs[role]["gtfs_station_reference"]["parent_station_id"]
        children = {k: s for k, s in stops.items() if s["parent_station"] == station}
        return station_graph(children, levels, [p for p in tables["pathways"] if p["from_stop_id"] in children])

    origin, destination = graph("origin"), graph("destination")
    pairs = timing["nonempty_ordered_pairs"]
    starts = {p["from_stop"] for p in pairs}
    ends = [p["to_stop"] for p in pairs]
    _require(len(starts) == 1 and len(set(ends)) == len(ends) == 3
             and sum(p["full_day"] for p in pairs) == timing["full_day_distinct_ordered_trips"]
             and sum(p["am"] for p in pairs) == timing["am_distinct_ordered_trips"]
             and all(origin.stops[p["from_stop"]]["platform_code"] == p["from_platform"]
                     and destination.stops[p["to_stop"]]["platform_code"] == p["to_platform"] for p in pairs),
             "Expected the three reviewed scheduled platform pairs.")
    access = access_check(origin, refs["origin"], starts.pop(), rows, edges, ways)
    ref = refs["destination"]
    exit_match = entrances([ref["longitude"], ref["latitude"]], destination.stops)
    excluded, egress = [], []
    for key in ends:
        row = rows[key]
        if row["original"]["against_movement"]:
            excluded.append(dict(stop_id=key, against_movement=row["original"]["against_movement"]))
        options = [egress_check(destination, ref, exit_match["stop_id"], key, path, policies, edges, ways)
                   for path, policies in variants(row)]
        _require(sorted(r["ascent"] for r in options) == ["escalator", "stairs"],
                 "Expected both distinct exit variants.")
        egress.extend(options)
    _require(len({r["gate_node"] for r in egress}) == 1, "Different gates on the exit variants.")
    return dict(schema_version=1, stage="station_entrances", status="passed", evidence=EVIDENCE,
                service_date=prep["service_date"], timezone=prep["timezone"],
                gtfs_sha256=stations["gtfs_sha256"], pairs=pairs, screening_radius_m=RADIUS_M,
                entrance_status="candidates_only", overlap_status="conditional_partition_only",
                reference_nodes={k: r["osm_node_id"] for k, r in refs.items()},
                access=access, exit=exit_match, egress=egress, excluded_originals=excluded,
                gtfs_attribution=stations["gtfs_attribution"], street_attribution=stations["street_attribution"],
                **LIMITS)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        report, code = analyse(*baseline()), 0
    except (OSError, ValueError, KeyError, IndexError, TypeError) as error:
        code = 2 if isinstance(error, FileNotFoundError) else 1
        report = dict(status="blocked" if code == 2 else "failed", errors=[str(error)], **LIMITS)
    if args.json:
        print(json.dumps(report, indent=2, allow_nan=False))
    else:
        print("Entrance check", report["status"])
        if not code:
            print("Candidate entrances", report["access"]["entrances"]["stop_id"], report["exit"]["stop_id"])
            print("Street approach retained (mm)", report["access"]["street"]["kept_mm"])
            print("Exit variants with an unresolved gate", len(report["egress"]))
        print("Passenger estimates enabled", report["eligible_for_estimates"])
        for message in report.get("errors", []):
            print(message, file=sys.stderr)
    return code


if __name__ == "__main__":
    sys.exit(main())
