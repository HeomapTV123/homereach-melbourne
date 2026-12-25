"""Check historical tactile evidence at Flinders Street. No route or gate assignment."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from zipfile import BadZipFile

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "src")]

import check_routing_flinders_landmarks as previous
import routing_flinders_tactile as study
import routing_flinders_tour as tour
from homereach.transport.gtfs import require

BASE = previous.BASE
PRIOR = BASE.DIR / "routing_flinders_landmarks_2026-12-25.json"
PRIOR_SHA = "22b1740aa3bfb7f8df25be0910c0bb6e7c37e4354d1357f90f7ad57ddc5ea52f"
TOUR = BASE.DIR / "routing_flinders_tactile_tour_2026-12-25.json"
TOUR_SHA = "ff122a1d1f45849affc63822d35379da1474cac8ed729b400ac1fcff5e82d0fa"


def inputs(osm=None, gtfs=None, tour_dir=None):
    prior = BASE.residential.pinned(PRIOR, PRIOR_SHA)
    source = BASE.residential.pinned(TOUR, TOUR_SHA)
    if tour_dir is not None:
        require(tour.extract(tour_dir) == source, "Tour scenes, images or lamp samples changed.")
    replay = previous.inputs(osm, gtfs)
    require(previous.calculate(*replay) == prior, "Landmark check no longer reproduces.")
    _, extra, _, args = replay
    full = {int(k): v for k, v in args[1]["ways"].items()}
    ways, nodes = previous.review.merged_map(extra, args)
    return prior, source, full, ways, nodes, args[0]["lifts"]


def calculate(prior, source, full, ways, nodes, lifts):
    require(prior["physical_review"] == "partial" and not prior["continuous_access_verified"]
            and prior["order_test"]["confirmed_assignment"] is None and prior["trip_seconds"] is None,
            "Review the scope of the landmark evidence.")
    inventory = study.inventory(source)
    gates = study.gate_review(source, inventory)
    paths = study.branches(full, ways, nodes, lifts)
    return dict(schema_version=1, stage="flinders_tactile", status="passed",
                service_date=prior["service_date"], timezone=prior["timezone"],
                source_gtfs_sha256=prior["source_gtfs_sha256"], source_pbf_sha256=prior["source_pbf_sha256"],
                prior_sha256=PRIOR_SHA, tour_sha256=TOUR_SHA, tour=inventory, gate=gates, corridors=paths,
                unpaid_connection_to_sen2=False, connection_scope="archived_indoor_corridors_after_clocks_gate",
                li5_upper_doors_visible_in_tour=True, upper_clearance_mm=None,
                manual_visual_review=True, physical_review="partial", gate_node=None, clear_width_mm=None,
                arch_marker=None, outbound_on_service_date=None, li5_upper_landing_verified=False,
                tactile_continuity_verified=False, wide_lane_identity_verified=False, level_continuity_verified=False,
                historical_operations_verified=False, continuous_access_verified=False,
                feed_levels_changed=False, trip_seconds=None,
                gtfs_attribution=prior["gtfs_attribution"], street_attribution=prior["street_attribution"],
                tour_attribution=source["publisher"], **BASE.residential.pilot.LIMITS)


def display(report):
    data, gates = report["tour"], report["gate"]
    print("Flinders Street | LI5 tactile guidance |", report["service_date"], report["timezone"])
    print(f'Tour built in {data["build_year"]}, capture date unknown. {data["scene_count"]} scenes reviewed.')
    print("C14 shows the upper lift doors for 8/9 and a tactile branch.")
    rank = gates["gap_from_atms"]
    print(f'Historical candidate between housings {rank} and {rank + 1} from the ATM end of the long row.')
    print("View   Wide marker    Unique spacing minimum at +/-1 px    At +/-2 px")
    for r in gates["views"]:
        s = r["stress"]
        print(f'{r["scene"]}     {r["marker"]}                  {s["unique_wins_1px"]}/{s["trials_per_shift"]}'
              f'                  {s["unique_wins_2px"]}/{s["trials_per_shift"]}')
    for end, r in zip(("sEN2", "Clocks"), report["corridors"]):
        print(f'{end}: {r["sequences"]} corridor sequences through node {r["shared_gate"]}.')
    print("No mapped indoor link from the unpaid clocks corridor to sEN2 without recrossing the fence.")
    print("Research only. Lane ID, clear width, tactile continuity and dated operation unverified. No time.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--osm", type=Path, help="Check the original PBF using pyosmium.")
    parser.add_argument("--gtfs", type=Path, help="Check the schedule archive.")
    parser.add_argument("--tour-dir", type=Path, help="Recheck original local XML and desktop faces.")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        result = calculate(*inputs(args.osm, args.gtfs, args.tour_dir))
        code = 0
    except (OSError, ValueError, KeyError, TypeError, IndexError, ImportError, RuntimeError, BadZipFile) as exc:
        code = 2 if isinstance(exc, (FileNotFoundError, ImportError)) else 1
        result = dict(status="blocked" if code == 2 else "failed", errors=[str(exc)], trip_seconds=None,
                      gate_node=None, continuous_access_verified=False, **BASE.residential.pilot.LIMITS)
    if args.json:
        sys.stdout.buffer.write((json.dumps(result, indent=2, allow_nan=False) + "\n").encode())
    elif code:
        print(result["errors"][0], file=sys.stderr)
    else:
        display(result)
    return code


if __name__ == "__main__":
    sys.exit(main())
