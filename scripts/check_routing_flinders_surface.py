"""Check sEN2 threshold and surface evidence without assigning an accessible trip."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from zipfile import BadZipFile

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "src")]

import check_routing_flinders_levels as previous
import routing_flinders_surface as review
from homereach.transport.gtfs import require

BASE = previous.BASE
PRIOR = BASE.DIR / "routing_flinders_levels_2026-12-24.json"
PRIOR_SHA = "8acea71bad3265e03e7ab25616e880bee0ccdc4c3faaef41829965d85f709387"
MAP = BASE.DIR / "routing_flinders_surface_osm_2026-12-24.json"
MAP_SHA = "b2eb0c067ae24a0c5ed04c2bedbc663f7deb7a9d17aaa5bc93ad33a2bf16f13a"
CITY = BASE.DIR / "routing_flinders_surface_city_2026-12-24.json"
CITY_SHA = "1beaa64c0dba962cff1038194685837f79eb38a0caa1cf14c02c09df1a8f4dc1"


def inputs(osm=None, gtfs=None, city_dir=None):
    read = BASE.residential.pinned
    levels, source, city = read(PRIOR, PRIOR_SHA), read(MAP, MAP_SHA), read(CITY, CITY_SHA)
    args = previous.inputs(osm, gtfs)
    require(previous.calculate(*args) == levels, "LI5 review no longer reproduces.")
    if osm is not None:
        require(review.extract(osm) == source, "Surface evidence differs from the Victoria file.")
    if city_dir is not None:
        require(review.city_extract(city_dir) == city, "Municipal records differ from the reviewed versions.")
    return levels, args[0]["north_exit"], review.reconcile(source, args[2]), city


def calculate(levels, north, streets, city):
    require(levels["physical_review"] == "partial" and not levels["wide_lane_identity_verified"]
            and not levels["continuous_access_verified"] and not levels["level_continuity_verified"]
            and levels["trip_seconds"] is None and not north["permitted_for_timing"],
            "Review the new physical or operating evidence.")
    walk = review.walk_review(*streets, north)
    ids = walk["nodes"]
    adjacent = review.adjacent(*streets, ids)
    fence = review.rail_review(*streets, ids)
    municipal = review.municipal_review(city, streets[1], ids)
    return dict(schema_version=1, stage="flinders_sen2_surface", status="passed",
                service_date=levels["service_date"], timezone=levels["timezone"],
                source_gtfs_sha256=levels["source_gtfs_sha256"], source_pbf_sha256=levels["source_pbf_sha256"],
                prior_sha256=PRIOR_SHA, supplement_sha256=MAP_SHA, city_sha256=CITY_SHA,
                fixed_finish_node=review.FINISH, walk=walk, adjacent=adjacent, rail_context=fence, municipal=municipal,
                li5_to_sen2_feed_s=levels["feed"]["peers"]["LI5"]["sEN2_s"], physical_review="partial",
                threshold_height_mm=None, minimum_width_mm=None, crossfall_percent=None, kerb_height_mm=None,
                level_continuity_verified=False, wide_lane_identity_verified=False, continuous_access_verified=False,
                historical_operations_verified=False, gate_extra_seconds=None, trip_seconds=None,
                gtfs_attribution=levels["gtfs_attribution"], street_attribution=levels["street_attribution"],
                city_attribution=city["credit"], **BASE.residential.pilot.LIMITS)


def display(result):
    walk, city = result["walk"], result["municipal"]
    print("Flinders Street | sEN2 to the foot of the clocks steps |", result["service_date"], result["timezone"])
    print("Research only. Threshold, gradient and continuous step-free access remain unverified.")
    print(f'From the gate: {walk["total_mm"]/1000:.3f} m including {walk["indoor_surface_unknown_mm"]/1000:.3f} m '
          f'of corridor and {walk["paved_mm"]/1000:.3f} m tagged paving stones.')
    print(f'City asset {city["asset"]}: {city["coverage_mm"]/1000:.3f} m overlap. '
          f'The {city["record_grade_percent"]}% record covers {city["record_distance_m"]} m. No route grade assigned.')
    print(f'Fence at {result["rail_context"]["fence_from_gate_mm"]/1000:.3f} m joins lower platform edges. '
          'The flush kerb is beyond the finish.')
    print(f'Possible overlap with the {result["li5_to_sen2_feed_s"]} s walkway: '
          f'{walk["possible_overlap_mm"]/1000:.3f} m. No correction or trip time applied.')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--osm", type=Path, help="Verify the original street file using pyosmium.")
    parser.add_argument("--gtfs", type=Path, help="Check the original schedule archive.")
    parser.add_argument("--city-dir", type=Path, help="Compare three saved City of Melbourne API responses.")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        report = calculate(*inputs(args.osm, args.gtfs, args.city_dir))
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
