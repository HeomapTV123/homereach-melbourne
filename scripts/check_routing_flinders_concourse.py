"""Test an approximate historical concourse overlay without changing passenger routing."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from zipfile import BadZipFile

from numpy.linalg import LinAlgError

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "src")]

import check_routing_flinders_tactile as previous
import routing_flinders_concourse as study
import routing_flinders_floor as floor
from homereach.transport.gtfs import require

BASE = previous.BASE
PRIOR = BASE.DIR / "routing_flinders_tactile_2026-12-25.json"
PRIOR_SHA = "4a7ce7a8cb7765e1867ef343668d9a46091bae96670a653f5a010df714ca9619"
MAP = BASE.DIR / "routing_flinders_concourse_osm_2026-12-25.json"
MAP_SHA = "9e31325b32bc33f6377c01cd9a027ebaff418e17211f9b09f83b12f4aa2c156a"
VIEWS = BASE.DIR / "routing_flinders_concourse_views_2026-12-25.json"
VIEWS_SHA = "5305b3780d3119c9829a8be8855f20de5c3cc1895be8d51ddda269d3d203f470"


def inputs(osm=None, gtfs=None, tour_dir=None):
    read = BASE.residential.pinned
    prior, extra, views = read(PRIOR, PRIOR_SHA), read(MAP, MAP_SHA), read(VIEWS, VIEWS_SHA)
    args = previous.inputs(osm, gtfs, tour_dir)
    require(previous.calculate(*args) == prior, "The historical gate review no longer reproduces.")
    _, tour, full, ways, nodes, lifts = args
    require(lifts["LI2"]["elevator"] == study.LI2, "Check the platforms 2/3 lift.")
    if osm is not None:
        require(study.extract(osm) == extra, "Station landmarks differ from original street file.")
    if tour_dir is not None:
        floor.check_views(views, tour, tour_dir)
    stops = BASE.station._selected_stops(BASE.station.baseline()[0])
    return prior, views, tour, extra, full, nodes, ways[study.FENCE]["refs"], stops


def calculate(prior, views, tour, extra, full, nodes, fence, stops):
    require(prior["gate_node"] is None and prior["arch_marker"] is None and prior["trip_seconds"] is None
            and not prior["unpaid_connection_to_sen2"] and not prior["continuous_access_verified"]
            and prior["physical_review"] == "partial" and extra["sha256"] == prior["source_pbf_sha256"],
            "Reassess historical evidence before using this comparison.")
    count = floor.check_views(views, tour)
    details, points = floor.floor_review(views, prior)
    landmarks = study.landmarks(extra, nodes)
    return dict(schema_version=1, stage="flinders_concourse", status="passed",
                service_date=prior["service_date"], timezone=prior["timezone"],
                source_gtfs_sha256=prior["source_gtfs_sha256"], source_pbf_sha256=prior["source_pbf_sha256"],
                prior_sha256=PRIOR_SHA, views_sha256=VIEWS_SHA, supplement_sha256=MAP_SHA,
                tour_build_year=prior["tour"]["build_year"], capture_date=None, manual_visual_review=True,
                scenes=len(views["scenes"]), faces=count, floor=details, phase=study.check_offset(points),
                cluster=study.map_review(landmarks, fence, full),
                overlay=study.compare_grid(points, landmarks, stops, fence),
                historical_unpaid_approach="overlapping_views_to_arch", second_physical_gate=None,
                new_edges=0, gate_node=None, arch_marker=None, clear_width_mm=None, threshold_mm=None,
                physical_review="partial", tactile_continuity_verified=False, wide_lane_identity_verified=False,
                unpaid_connection_to_sen2_verified=False, continuous_access_verified=False,
                historical_operations_verified=False, feed_levels_changed=False, trip_seconds=None,
                gtfs_attribution=prior["gtfs_attribution"], street_attribution=prior["street_attribution"],
                tour_attribution=prior["tour_attribution"], **BASE.residential.pilot.LIMITS)


def display(result):
    cluster, overlay = result["cluster"], result["overlay"]
    fits = overlay["sensitivity"]
    hits = sum(r["unpaid_intersects_fence"] for r in fits)
    print("Flinders Street | ANZ to Swanston arch |", result["service_date"], result["timezone"])
    print("Historical views: 14 housings to the divider. Tactile approach between 7 and 8 from ANZ.")
    print("C37, C35 and C36 overlap from the unpaid side to the turn. Two bollards at the arch.")
    print(f'Map: 13 turnstile points span {cluster["chord_mm"]/1000:.3f} m. No match by rank.')
    print("Approximate photo overlay in metres. Each row omits at most one landmark.")
    print("Omit       Gate to fence    Arch to sEN2 feed    Unpaid line meets fence")
    for r in fits:
        print(f'{r["omit"] or "-":<9} {r["gate_to_fence_m"]:>10.2f} {r["arch_to_sen2_feed_m"]:>18.2f}'
              f'              {"yes" if r["unpaid_intersects_fence"] else "no"}')
    print(f'{hits}/{len(fits)} overlays intersect the fence. A second physical gate remains unverified.')
    print("Research only. No gate, entrance, walking link or trip time assigned.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--osm", type=Path, help="Check the Victoria PBF with pyosmium.")
    parser.add_argument("--gtfs", type=Path, help="Check the original timetable archive.")
    parser.add_argument("--tour-dir", type=Path, help="Check local Metro tour XML and original cube faces.")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        result = calculate(*inputs(args.osm, args.gtfs, args.tour_dir))
        code = 0
    except (OSError, ValueError, KeyError, TypeError, IndexError, ImportError, RuntimeError, BadZipFile,
            LinAlgError) as exc:
        code = 2 if isinstance(exc, (FileNotFoundError, ImportError)) else 1
        result = dict(status="blocked" if code == 2 else "failed", errors=[str(exc)],
                      continuous_access_verified=False, trip_seconds=None, gate_node=None, **BASE.residential.pilot.LIMITS)
    if args.json:
        sys.stdout.buffer.write((json.dumps(result, indent=2, allow_nan=False) + "\n").encode())
    elif code:
        print(result["errors"][0], file=sys.stderr)
    else:
        display(result)
    return code


if __name__ == "__main__":
    sys.exit(main())
