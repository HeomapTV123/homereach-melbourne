"""Check Flinders Street lift, photo and entrance references without certifying access."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from zipfile import BadZipFile

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "src")]

import check_routing_flinders_turnstiles as previous
import routing_flinders_landmarks as review
from homereach.transport.gtfs import require

BASE = previous.BASE
PRIOR = BASE.DIR / "routing_flinders_turnstiles_2026-12-24.json"
PRIOR_SHA = "abd6fba8249d5311ab2ebb8ff317d8de374b8dc5a4eb02afecbb68d68657dc89"
MAP = BASE.DIR / "routing_flinders_landmarks_osm_2026-12-25.json"
MAP_SHA = "604beff30631389c28dab32d291f4b3edb14c65d785c5b88930ee03f3040574a"
SOURCES = BASE.DIR / "routing_flinders_landmarks_sources_2026-12-25.json"
SOURCES_SHA = "860d3815e94992af1eabd2a045bfa21ff27740bad67e81c6c59bd72bb5bed21a"


def inputs(osm=None, gtfs=None):
    prior = BASE.residential.pinned(PRIOR, PRIOR_SHA)
    extra = BASE.residential.pinned(MAP, MAP_SHA)
    sources = BASE.residential.pinned(SOURCES, SOURCES_SHA)
    args = previous.inputs(osm, gtfs)
    require(previous.calculate(*args) == prior, "Turnstile review no longer reproduces.")
    if osm is not None:
        require(review.extract(osm) == extra, "Landmarks differ from the original PBF.")
    return prior, extra, sources, args


def calculate(prior, extra, sources, args):
    require(prior["physical_review"] == "partial" and prior["gates"]["wide_lane_node"] is None
            and not prior["wide_lane_identity_verified"] and not prior["continuous_access_verified"]
            and not prior["tactile"]["guidance_line_identified"] and prior["trip_seconds"] is None,
            "Reassess the turnstile evidence.")
    levels, _, (sen2, _, _, stops, tables) = args
    ways, nodes = review.merged_map(extra, args)
    inventory = review.source_review(sources, prior["service_date"])
    lifts = review.lifts(prior, levels, ways, nodes, stops, tables)
    entrances = review.entrances(sen2, stops, nodes)
    order = review.gate_order(nodes)
    control = review.order_sensitivity(order, sources["historical_bank"]["visible_reader_fronts"])
    return dict(schema_version=1, stage="flinders_landmarks", status="passed",
                service_date=prior["service_date"], timezone=prior["timezone"],
                source_gtfs_sha256=prior["source_gtfs_sha256"], source_pbf_sha256=prior["source_pbf_sha256"],
                prior_sha256=PRIOR_SHA, supplement_sha256=MAP_SHA, sources_sha256=SOURCES_SHA,
                sources=inventory, lifts=lifts, entrances=entrances, gate_order=order, order_test=control,
                physical_review="partial", li5_upper_landing_verified=False, tactile_continuity_verified=False,
                level_continuity_verified=False, continuous_access_verified=False, wide_lane_identity_verified=False,
                historical_operations_verified=False, feed_levels_changed=False, trip_seconds=None,
                gtfs_attribution=prior["gtfs_attribution"], street_attribution=prior["street_attribution"],
                **BASE.residential.pilot.LIMITS)


def display(report):
    lifts, sources, control = report["lifts"], report["sources"], report["order_test"]
    print("Flinders Street | LI5 landing and Swanston Street |", report["service_date"], report["timezone"])
    print(f'{sources["checked_sources"]} manually reviewed sources including {sources["dated_photos"]} dated photos.')
    print(f'Platforms 8/9 | LI5 to concourse and dDP8 to subway | mapped lifts {lifts["node_separation_mm"]/1000:.3f} m apart')
    print("Entrance  OSM marker   Ref    To police    To Rozzis")
    for r in report["entrances"]:
        print(f'{r["feed"]:6}   {r["marker"]:11}   {r["osm_ref"]}      {r["police_mm"]/1000:6.3f} m    '
              f'{r["rozzis_mm"]/1000:6.3f} m')
    print(f'From the police booth: G3, G2, G1. Historical comparison: {len(control["possible_assignments"])} '
          'possible ordered matches.')
    print("Research only. LI5 upper doors, tactile continuity, wide lane and dated operation remain unverified.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--osm", type=Path, help="Rebuild the map evidence using pyosmium and the original PBF.")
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
