"""Check the LI5 level discrepancy and Swanston Street fare lane without changing routing."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from zipfile import BadZipFile

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "src")]

import check_routing_station_sen2 as previous
import routing_flinders_levels as review
from homereach.transport.gtfs import require

BASE = previous.study.bridge
PRIOR = BASE.DIR / "routing_station_sen2_2026-12-24.json"
PRIOR_SHA = "e1ad014d862d702c0d2a4a33f08cdece052a87568a10655c68148abba3025c14"
MAP = BASE.DIR / "routing_flinders_levels_osm_2026-12-24.json"
MAP_SHA = "c9f2ae8278e13189f42ec40d604708c68acc99c6319007581ad3eead975a49a3"


def inputs(osm=None, gtfs=None):
    prior = BASE.residential.pinned(PRIOR, PRIOR_SHA)
    source = BASE.residential.pinned(MAP, MAP_SHA)
    args = previous.inputs(osm, gtfs)
    require(previous.calculate(*args) == prior, "sEN2 review no longer reproduces.")
    _, _, streets, _, stops, tables = args
    if osm is not None:
        require(review.extract(osm, streets) == source, "Level or lane records differ from the original PBF.")
    return prior, source, streets, stops, tables


def calculate(prior, source, streets, stops, tables):
    require(prior["physical_review"] == "partial" and not prior["continuous_access_verified"]
            and prior["north_exit"]["confirmed_wide_lane"] is None and prior["trip_seconds"] is None,
            "Review changed operating or physical evidence.")
    graph = review.graph_for(stops, tables, review.FSS)
    levels = review.level_review(graph, tables)
    ways, nodes = review.reconcile(source, streets)
    lifts = review.lift_review(graph, ways, nodes)
    gates = review.gate_review(source, ways, nodes)
    return dict(schema_version=1, stage="flinders_li5_levels", status="passed",
                service_date=prior["service_date"], timezone=prior["timezone"],
                source_gtfs_sha256=prior["source_gtfs_sha256"], source_pbf_sha256=prior["source_pbf_sha256"],
                prior_sha256=PRIOR_SHA, supplement_sha256=MAP_SHA, feed=levels, lifts=lifts, fare_boundary=gates,
                physical_review="partial", level_continuity_verified=False, continuous_access_verified=False,
                wide_lane_identity_verified=False, historical_operations_verified=False, feed_levels_changed=False,
                trip_seconds=None, gtfs_attribution=prior["gtfs_attribution"], street_attribution=prior["street_attribution"],
                **BASE.residential.pilot.LIMITS)


def display(result):
    data = result["feed"]
    print("Flinders Street | LI5 to sEN2 |", result["service_date"], result["timezone"])
    print("Research only. Level and gate checks passed. Continuous step-free access remains unverified.")
    print(f'{data["changing_walkways"]}/{data["walkway_rows"]} walkways change feed level, '
          f'including {data["swanston_changing_walkways"]} at the two Swanston Street entrances.')
    print("From    CN1 + stairs    sEN2    sEN3    (feed seconds to different endpoints)")
    for label in result["lifts"]:
        row = data["peers"][label]
        print(f'{label:5}   {row["CN1_s"]:3} + {row["clocks_stairs_s"]:<3}      {row["sEN2_s"]:3}     {row["sEN3_s"]:3}')
    print("All eight platform points fit the named outlines. OSM identifiers conflict on platforms 3 and 8.")
    gates = result["fare_boundary"]
    print(f'{len(gates["on_fence"])} turnstiles on the fence, {len(gates["corridor_gates"])} on mapped corridors, '
          f'{len(gates["detached"])} nearby detached point.')
    print("Wide lane unknown. No level override or trip time applied.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--osm", type=Path, help="Verify the original street file using pyosmium.")
    parser.add_argument("--gtfs", type=Path, help="Check the original schedule archive.")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        report = calculate(*inputs(args.osm, args.gtfs))
        code = 0
    except (OSError, ValueError, KeyError, TypeError, IndexError, ImportError, RuntimeError, BadZipFile) as exc:
        code = 2 if isinstance(exc, (FileNotFoundError, ImportError)) else 1
        report = dict(status="blocked" if code == 2 else "failed", errors=[str(exc)],
                      continuous_access_verified=False, **BASE.residential.pilot.LIMITS)
    if args.json:
        sys.stdout.buffer.write((json.dumps(report, indent=2, allow_nan=False) + "\n").encode())
    elif code:
        print(report["errors"][0], file=sys.stderr)
    else:
        display(report)
    return code


if __name__ == "__main__":
    sys.exit(main())
