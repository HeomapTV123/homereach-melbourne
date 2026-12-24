"""Reproduce the sEN2 fare-boundary review. This check does not certify a step-free route."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from zipfile import BadZipFile

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "src")]

import check_routing_station_equipment as study
import routing_station_sen2 as review
from homereach.transport.gtfs import require


EQUIPMENT = study.bridge.DIR / "routing_station_equipment_2026-12-24.json"
EQUIPMENT_SHA = "0601dafe55aa3194a0205d255caef3b865d49fdbeb36187077f222a5d9e20860"
MAP = study.bridge.DIR / "routing_station_sen2_osm_2026-12-24.json"
MAP_SHA = "78df24ab2611c4f9fcb0a5b4157cf92cca9d0e81dee00722505fa1e9f8490943"


def inputs(osm=None, gtfs=None):
    base = study.bridge
    read = base.residential.pinned
    old = read(EQUIPMENT, EQUIPMENT_SHA)
    ref, _, access, evidence = study.inputs(gtfs=gtfs)
    require(old["evidence"] == evidence and old["access"] == access and old["research_only"]
            and old["source_gtfs_sha256"] == ref["schedule"]["source_sha256"]
            and old["fixed_finish_node"] == review.FINISH, "Equipment verification changed.")
    ways, nodes = study.mapping.combine(read(base.OSM, base.OSM_SHA), read(study.MAP, study.MAP_SHA))
    traces = review.walks(evidence, ways)
    source = read(MAP, MAP_SHA)
    if osm is not None:
        require(review.extract(osm, traces, nodes) == source, "Barrier audit differs from the PBF.")
    streets = review.checked_map(source, ways, nodes, traces)
    stops = base.station._selected_stops(base.station.baseline()[0])
    tables = read(base.PATHS, base.PATHS_SHA)["source"]
    return old, traces, streets, source["barriers"], stops, tables


def calculate(old, traces, streets, barriers, stops, tables):
    evidence = old["evidence"]
    require(old["physical_review"] == "partial" and not old["step_free_access_verified"]
            and evidence["lifts_open_on_date"] is None and not old["access"]["historical_operations_verified"],
            "Reassess historical access before changing the decision.")
    ways, nodes = streets
    comparisons = review.compare_exits(traces, ways, nodes, barriers, stops)
    detail = review.entrance_detail(traces[review.MARKER], ways, nodes, stops)
    pathways = review.feed_review(stops, tables, evidence)
    return dict(schema_version=1, stage="swanston_sen2_boundary", status="passed",
                service_date=old["service_date"], timezone=old["timezone"], source_gtfs_sha256=old["source_gtfs_sha256"],
                source_pbf_sha256=old["source_pbf_sha256"], previous_sha256=EQUIPMENT_SHA,
                osm_supplement_sha256=MAP_SHA, station_paths_sha256=old["station_paths_sha256"],
                fixed_finish_node=review.FINISH, comparisons=comparisons, north_exit=detail, feed=pathways,
                layout="candidate_supported", physical_review="partial", continuous_access_verified=False,
                equipment_operation_verified=False, trip_seconds=None, gtfs_attribution=old["gtfs_attribution"],
                street_attribution=old["street_attribution"], **study.bridge.residential.pilot.LIMITS)


def display(result):
    print("Flinders Street | Swanston Street sEN2 |", result["service_date"], result["timezone"])
    print("Map and feed checks passed. Continuous step-free access remains unverified.")
    north = result["north_exit"]
    print("Platforms 8/9 lift -> mapped Myki gate -> exit marker -> lower clocks reference")
    for key in (north["turnstile"], north["marker"], result["fixed_finish_node"]):
        print(f"  Node {key:11}   {north['position_mm'][str(key)] / 1000:7.3f} m from lift")
    print(f"Possible overlap at sEN2: {north['projected_overlap_mm'] / 1000:.3f} m. No time assigned.")
    print("sEN3 has two fence crossings without shared gate nodes. Neither is treated as open.")
    print("Wide lane, direction, operating status and level continuity need verification.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--osm", type=Path, help="Rebuild the barrier and access records with pyosmium.")
    parser.add_argument("--gtfs", type=Path, help="Re-read the reviewed train archive.")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        result = calculate(*inputs(args.osm, args.gtfs))
        code = 0
    except (OSError, ValueError, KeyError, TypeError, IndexError, ImportError, RuntimeError, BadZipFile) as exc:
        code = 2 if isinstance(exc, (FileNotFoundError, ImportError)) else 1
        result = dict(status="blocked" if code == 2 else "failed", errors=[str(exc)],
                      continuous_access_verified=False, **study.bridge.residential.pilot.LIMITS)
    if args.json:
        sys.stdout.buffer.write((json.dumps(result, indent=2, allow_nan=False) + "\n").encode())
    elif code:
        print(result["errors"][0], file=sys.stderr)
    else:
        display(result)
    return code


if __name__ == "__main__":
    sys.exit(main())
