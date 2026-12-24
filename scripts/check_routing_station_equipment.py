"""Research only. Compare directed stair, escalator and lift choices at fixed endpoints."""
from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
import hashlib
import io
from itertools import product
import json
from pathlib import Path
import sys
from zipfile import BadZipFile

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "src")]

import check_routing_cooper_bridge as bridge
import routing_equipment_map as mapping
import routing_station_equipment as equipment
from homereach.transport.gtfs import require
from routing_research_commute import Scenario, choose, clock


MAP = bridge.DIR / "routing_station_equipment_osm_2026-12-24.json"
MAP_SHA = "41830ee39961c781b535c5c5ada10787d56629d0889ed9f8f4f099526b6e0e57"
PREVIOUS = bridge.DIR / "routing_cooper_bridge_2026-12-24.json"
PREVIOUS_SHA = "c822ea0b94285c08356ba35e3de804200497456b7fc8e814cf2fd56d400421f3"
CONTROL = "stairs_stairs_escalator"
SAMPLES = (CONTROL, "escalator_stairs_escalator", "escalator_escalator_escalator",
           "lift_lift_escalator", "lift_lift_lift", "stairs_stairs_stairs")


class EquipmentScenario(Scenario):
    """Only the new study has separately validated lift timings for every arrival."""
    allowed_ascents = mapping.MODES


@dataclass(frozen=True)
class Plan:
    up: str
    down: str
    exit_up: str
    to_escalator_base: bool = False
    extra_per_lift_s: int = 0

    def __post_init__(self):
        require(all(mode in mapping.MODES for mode in (self.up, self.down, self.exit_up)),
                "Expected stairs, escalator or lift.")
        require(type(self.extra_per_lift_s) is int and self.extra_per_lift_s >= 0,
                "Lift delay must be nonnegative whole seconds.")
        require(not self.to_escalator_base or self.up == "escalator", "Only time a mapped escalator approach.")

    @property
    def key(self):
        suffix = "_mapped_base" if self.to_escalator_base else ""
        if self.extra_per_lift_s:
            suffix += f"_plus_{self.extra_per_lift_s}s_each"
        return "_".join((self.up, self.down, self.exit_up)) + suffix


PLANS = tuple(Plan(*p) for p in product(mapping.MODES, repeat=3)) + (
    Plan("escalator", "stairs", "escalator", to_escalator_base=True),
    Plan("escalator", "escalator", "escalator", to_escalator_base=True),
    Plan("lift", "lift", "lift", extra_per_lift_s=30),
)


def inputs(osm=None, gtfs=None):
    ref, _, access, original = bridge.inputs(osm, gtfs)
    read = bridge.residential.pinned
    control = read(PREVIOUS, PREVIOUS_SHA)
    supplement = read(MAP, MAP_SHA)
    if osm is not None:
        require(mapping.extract(osm) == supplement, "Equipment extract differs from the original PBF.")
    ways, nodes = mapping.combine(read(bridge.OSM, bridge.OSM_SHA), supplement)
    walks = read(bridge.residential.WALKS, bridge.residential.WALKS_SHA)
    mapped = mapping.inspect(ways, nodes, [f for f in walks["features"] if f["properties"]["distance_only"]])
    stops = bridge.station._selected_stops(bridge.station.baseline()[0])
    tables = read(bridge.PATHS, bridge.PATHS_SHA)["source"]
    paths = equipment.paths(stops, tables, access["entry"]["gtfs_gate"])
    for r in original:
        street = r["street"]
        require(mapped["approaches"][street]["stairs"]["street_mm"] == r["prefix_mm"]
                and paths["approaches"][street]["stairs_stairs"]["arcs"] == r["pathways"],
                "Bridge control path changed.")
    for p, stop in equipment.ARRIVALS.items():
        for up in ("escalator", "stairs"):
            require(paths["exits"][p][up]["seconds"] == ref["station"]["exits"][stop][up],
                    "Exit does not match the original pilot.")
    evidence = dict(mapped=mapped, routes=paths, reference_gaps=equipment.offsets(stops, nodes, mapped, paths),
                    swanston_diagnostics=mapping.swanston_links(ways, nodes, stops),
                    lifts_open_on_date=None, escalators_in_required_direction_on_date=None)
    return ref, control, access, evidence


def timing(street, plan, evidence):
    """Keep street, station and exit costs disjoint. Recalculate each arrival platform."""
    walk = evidence["mapped"]["approaches"][street][plan.up]
    routes = evidence["routes"]
    distance = walk["street_mm"]
    if plan.to_escalator_base:
        distance += walk["connection"]["mm"]
    path = routes["approaches"][street][plan.up + "_" + plan.down]
    entry_extra = (plan.up, plan.down).count("lift") * plan.extra_per_lift_s
    exit_extra = int(plan.exit_up == "lift") * plan.extra_per_lift_s
    exits = {stop: dict(platform=p, **{key: item["seconds"] for key, item in routes["exits"][p].items()})
             for p, stop in equipment.ARRIVALS.items()}
    options = EquipmentScenario(plan.key, ascent=plan.exit_up, entry_delay_s=entry_extra, exit_delay_s=exit_extra)
    station = dict(street_mm=distance, access_s=path["seconds"], exits=exits)
    return station, options


def simulate(ref, evidence, street, plan):
    station, options = timing(street, plan, evidence)
    rows = [choose(t, ref["schedule"]["trains"], station, options) for t in range(*ref["start_window_seconds"])]
    return rows


def trace_digest(rows):
    """Bind the complete every-second series, including unserved starts, without storing every row."""
    digest = hashlib.sha256()
    for row in rows:
        values = [row["start"], row["status"], row.get("trip_id", ""), str(row.get("total_s", ""))]
        digest.update((",".join(values) + "\n").encode())
    return digest.hexdigest()


def compare(ref, control, evidence, street):
    baseline = simulate(ref, evidence, street, Plan("stairs", "stairs", "escalator"))
    old = next(row for row in control["comparisons"] if row["route"]["street"] == street)["scenarios"]["baseline"]
    require(all(old["bridge"][k] == v for k, v in bridge.stats(baseline).items()), "Bridge results changed.")
    samples, summaries = [], {}
    for plan in PLANS:
        rows = baseline if plan.key == CONTROL else simulate(ref, evidence, street, plan)
        first = rows[0]
        summaries[plan.key] = dict(
            street_s=first["street_s"], access_s=first["access_s"], extra_before_boarding_s=first["entry_delay_s"],
            to_platform_s=first["street_s"] + first["access_s"] + first["entry_delay_s"],
            extra_after_train_s=first["exit_delay_s"], summary=bridge.stats(rows),
            vs_control=bridge.paired(baseline, rows), selections_sha256=trace_digest(rows))
        if plan.key in SAMPLES:
            for row in rows[::60]:
                samples.append(dict(research_only="true", street=street, bridge_up=plan.up, bridge_down=plan.down,
                                    flinders_up=plan.exit_up, final_stairs="true",
                                    **{k: row.get(k) for k in ("start", "status", "platform_ready", "platform_wait_s",
                                        "trip_id", "train_departure", "train_arrival", "arrival_platform",
                                        "egress_s", "finish", "total_s")}))
    return summaries, samples


def calculate(ref, control, access, evidence):
    require(evidence["lifts_open_on_date"] is None and evidence["escalators_in_required_direction_on_date"] is None
            and access == control["access"] and access["gate_operation_assumed"]
            and access["historical_operations_verified"] is False
            and access["entry"]["open_on_service_date"] is None and access["exit"]["open_on_service_date"] is None
            and access["bridge_stairs_open_on_service_date"] is None, "Reassess operating conditions.")
    output, samples = {}, []
    for street in mapping.APPROACH:
        output[street], rows = compare(ref, control, evidence, street)
        samples.extend(rows)
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=list(samples[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(samples)
    data = stream.getvalue()
    report = dict(schema_version=1, stage="station_equipment", status="passed",
                  service_date=ref["service_date"], timezone=ref["timezone"], mode=ref["mode"],
                  start_window_seconds=ref["start_window_seconds"], interval_s=1, csv_interval_s=60,
                  duration_limit_s=ref["duration_limit_s"], boarding=ref["boarding"], margin_s=60,
                  p90=ref["p90"], street_speed_mm_s=1000, comparison_order=["bridge_up", "bridge_down", "flinders_up"],
                  control=CONTROL, csv_profiles=list(SAMPLES), results=output, evidence=evidence, access=access,
                  equipment_operation_verified=False, footscray_escalator_direction_verified=False,
                  assumed_equipment_available=True, observed_lift_wait_s=None,
                  fixed_finish_node=ref["station"]["reference_nodes"]["destination"], final_stairs_required=True,
                  previous_sha256=PREVIOUS_SHA, source_pbf_sha256=control["source_pbf_sha256"],
                  source_gtfs_sha256=control["source_gtfs_sha256"], osm_supplement_sha256=MAP_SHA,
                  station_paths_sha256=bridge.PATHS_SHA, csv_sha256=hashlib.sha256(data.encode()).hexdigest(),
                  gtfs_attribution=ref["gtfs_attribution"], street_attribution=ref["street_attribution"],
                  physical_review="partial", **bridge.residential.pilot.LIMITS)
    return report, data


def display(report):
    print("Footscray to Flinders Street |", report["service_date"], report["timezone"])
    print("Research only. Assumes operating gates and equipment. Every route ends with nine stairs.")
    print("Times in HH:MM:SS. Earlier and later compare matching starts against the first row per origin.")
    for street, results in report["results"].items():
        print("\n" + street)
        print("Bridge up  Down       Flinders up  Platform   Median     Earlier  Tied  Later")
        for key in SAMPLES:
            item = results[key]
            up, down, exit_up = key.split("_")
            paired = item["vs_control"]
            median = item["summary"]["median_s"]
            value = clock(int(median)) if median is not None else "unserved"
            print(f"{up:10} {down:10} {exit_up:12} {clock(item['to_platform_s'])}   {value:8}   "
                  f"{paired['earlier']:7}  {paired['tied']:4}  {paired['later']:5}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--osm", type=Path, help="Verify the original street snapshot using pyosmium.")
    parser.add_argument("--gtfs", type=Path, help="Verify station links and the original timetable.")
    fmt = parser.add_mutually_exclusive_group()
    fmt.add_argument("--json", action="store_true")
    fmt.add_argument("--csv", action="store_true", help="Whole-minute pairs for the six displayed profiles.")
    args = parser.parse_args(argv)
    try:
        report, data = calculate(*inputs(args.osm, args.gtfs))
        code = 0
    except (OSError, ValueError, KeyError, TypeError, IndexError, ImportError, RuntimeError, BadZipFile) as exc:
        code = 2 if isinstance(exc, (FileNotFoundError, ImportError)) else 1
        report = dict(status="blocked" if code == 2 else "failed", errors=[str(exc)],
                      **bridge.residential.pilot.LIMITS)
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
