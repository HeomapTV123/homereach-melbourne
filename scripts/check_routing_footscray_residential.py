"""Compare three public Footscray sidewalk starts with the McNab Avenue control."""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
from pathlib import Path
import sys
from zipfile import BadZipFile

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "src")]

import check_routing_research_commute as pilot
import routing_footscray_walks as walks
from homereach.transport.gtfs import require
from routing_research_commute import LIMIT_S, Scenario, choose, summarise

EVIDENCE = ROOT / "docs/evidence"
WALKS = EVIDENCE / "routing_footscray_walks_2026-12-23.geojson"
RESEARCH = EVIDENCE / "routing_research_commute_2026-12-23.json"
WALKS_SHA = "f0c6ee0044e1112d691b86131997faf4e6948a395bba897405854e49175ca71f"
RESEARCH_SHA = "bf1677323f2eaa34977b25bf90fb878c4dbd66bf46a54716689ba5e6893bff00"
BUDGETS_MIN = (30, 35, 40, 45)
CSV_FIELDS = ("research_only", "street", "start_node", "street_mm", "start", "status",
              "street_s", "access_s", "platform_ready", "platform_wait_s", "train_departure",
              "route", "trip_id", "ride_s", "train_arrival", "arrival_platform", "egress_s", "finish", "total_s")


def pinned(path, expected):
    data = path.read_bytes()
    require(hashlib.sha256(data).hexdigest() == expected, f"Changed evidence in {path.name}")
    return json.loads(data)


def inputs(osm=None, gtfs=None):
    evidence = pinned(WALKS, WALKS_SHA)
    reference = pinned(RESEARCH, RESEARCH_SHA)
    config, snapshot, prep, prior, station = pilot.reviewed_inputs()
    entry = json.loads(pilot.BOUNDARIES.read_bytes())["footscray"]
    require(entry["approach_nodes"][2] == walks.BEFORE_GATE and station["entrance"] == "vic:rail:FSY_EN9"
            and station["from_stop"] == "26508" and station["access_s"] == 30, "Unexpected platform access.")
    if osm is not None:
        require(walks.build(osm) == evidence, "Rebuilt footways differ from the archived walks.")
    schedule = reference["schedule"] if gtfs is None else pilot.read_schedule(gtfs, snapshot, prep, prior)
    replay, _ = pilot.calculate(config, snapshot, prior, station, schedule)
    require(replay == reference, "Earlier station calculation did not reproduce.")
    return reference, walks.measures(evidence)


def summary(rows, baseline, control):
    """Count every start in the denominator, including any unserved starts."""
    def changes(other):
        return sum(a.get("trip_id") != b.get("trip_id") for a, b in zip(rows, other, strict=True))

    totals = {str(m): sum(r["status"] == "modelled" and r["total_s"] <= m * 60 for r in rows)
              for m in BUDGETS_MIN}
    return dict(**summarise(rows), within_minutes=totals, changed_from_own_baseline=changes(baseline),
                changed_from_mcnab_baseline=changes(control))


def simulate(reference, origin, case):
    # Each walk already ends at the EN9 split. Replace the McNab prefix
    # entirely and retain only the earlier GTFS access, boarding and exit rules.
    station = dict(reference["station"], street_mm=origin["street_mm"])
    trains = reference["schedule"]["trains"]
    return [choose(t, trains, station, case) for t in range(*reference["start_window_seconds"])]


def calculate(reference, approaches):
    control = dict(street="McNab Avenue", start_node=reference["station"]["reference_nodes"]["origin"],
                   street_mm=reference["station"]["street_mm"], signal_nodes=0, crossing_nodes=0,
                   direct_mm=None, shorter_bridge_mm=None)
    anchors = {r["start"] for r in reference["baseline_anchors"]}
    origins = []
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=CSV_FIELDS, extrasaction="ignore", lineterminator="\n")
    writer.writeheader()
    control_rows = simulate(reference, control, Scenario("baseline"))
    require([r for r in control_rows if r["start"] in anchors] == reference["baseline_anchors"],
            "Departure anchors no longer match the station control.")
    for origin in [control, *approaches]:
        # Apply signal waits before platform readiness. They use the same
        # preboarding delay parameter as the earlier gate sensitivity test.
        wait = 20 * origin["signal_nodes"]
        cases = (Scenario("baseline"), Scenario("slower", speed_mm_s=800),
                 Scenario("faster", speed_mm_s=1400), Scenario("signals", entry_delay_s=wait))
        base = control_rows if origin is control else simulate(reference, origin, cases[0])
        results = {}
        for case in cases:
            rows = base if case.name == "baseline" else simulate(reference, origin, case)
            results[case.name] = dict(speed_mm_s=case.speed_mm_s, signal_delay_s=case.entry_delay_s,
                                      street_s=rows[0]["street_s"], **summary(rows, base, control_rows))
        examples = [r for r in base if r["start"] in anchors]
        origins.append(dict(**origin, is_control=origin is control, scenarios=results, anchors=examples))
        for row in base[::60]:
            writer.writerow(dict(research_only="true", **origin, **row))
    table = buffer.getvalue()
    report = dict(schema_version=1, stage="footscray_residential_walks", status="passed",
                  service_date=reference["service_date"], timezone=reference["timezone"],
                  start_window_seconds=reference["start_window_seconds"], start_interval_s=1,
                  baseline_csv_interval_s=60, duration_limit_s=LIMIT_S, boarding=reference["boarding"],
                  p90=reference["p90"], mode="direct_train_only", entrance=reference["station"]["entrance"],
                  gate_operation_assumed=True, gate_delay_s=None, physical_review="partial",
                  residential_addresses_used=0, representative_sample=False, stair_alternatives_timed=False,
                  approach_end_node=walks.BEFORE_GATE, source_osm_sha256=walks.OSM_HASH,
                  walks_sha256=WALKS_SHA, station_report_sha256=RESEARCH_SHA,
                  gtfs_sha256=reference["schedule"]["source_sha256"],
                  csv_sha256=hashlib.sha256(table.encode()).hexdigest(), origins=origins,
                  gtfs_attribution=reference["gtfs_attribution"], street_attribution=reference["street_attribution"],
                  **pilot.LIMITS)
    return report, table


def display(report):
    print("Footscray to Flinders Street |", report["service_date"], report["timezone"])
    print("Research only. Assumed gates. Bridge stairs excluded from the timed street walks.")
    print("Street            Walk (m)   Median       P90      <=30 min    <=40 min")
    for r in report["origins"]:
        base = r["scenarios"]["baseline"]

        def duration(seconds):
            if seconds is None:
                return "-"
            return f"{int(seconds // 60):02}:{int(seconds % 60):02}" + (".5" if seconds % 1 else "")

        def share(budget):
            return f"{base['within_minutes'][str(budget)] / base['starts']:.1%}"

        print(f"{r['street']:17} {r['street_mm'] / 1000:8.1f} {duration(base['median_s']):>8} "
              f"{duration(base['p90_s']):>9} {share(30):>12} {share(40):>11}")
    print("Times in minutes and seconds. Shares use all 7,200 starts per origin.")
    print("McNab Avenue is the station control. Each other row represents one public sidewalk.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--osm", type=Path, help="Rebuild the map from the pinned PBF with optional pyosmium.")
    parser.add_argument("--gtfs", type=Path, help="Recheck the archived schedule against the original ZIP.")
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--json", action="store_true")
    output.add_argument("--csv", action="store_true", help="Baseline rows at whole-minute starts.")
    args = parser.parse_args(argv)
    try:
        report, table = calculate(*inputs(args.osm, args.gtfs))
        code = 0
    except (OSError, ValueError, KeyError, TypeError, IndexError, ImportError, RuntimeError, BadZipFile) as exc:
        code = 2 if isinstance(exc, (FileNotFoundError, ImportError)) else 1
        report = dict(status="blocked" if code == 2 else "failed", errors=[str(exc)], **pilot.LIMITS)
    if args.json:
        sys.stdout.buffer.write((json.dumps(report, indent=2, allow_nan=False) + "\n").encode())
    elif code:
        print(report["errors"][0], file=sys.stderr)
    elif args.csv:
        sys.stdout.buffer.write(table.encode())
    else:
        display(report)
    return code


if __name__ == "__main__":
    sys.exit(main())
