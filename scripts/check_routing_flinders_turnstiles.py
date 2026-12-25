"""Check Swanston gate geometry and LI5 corridor continuity. Research only."""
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
import routing_flinders_turnstiles as review
from homereach.transport.gtfs import require

BASE = previous.BASE
PRIOR = BASE.DIR / "routing_flinders_levels_2026-12-24.json"
PRIOR_SHA = "8acea71bad3265e03e7ab25616e880bee0ccdc4c3faaef41829965d85f709387"
MAP = BASE.DIR / "routing_flinders_turnstiles_osm_2026-12-24.json"
MAP_SHA = "7957e9d71d00f72f1b0ff13300935330e7643d609c231bfbabcc8d690e5a45d1"


def inputs(osm=None, gtfs=None):
    prior = BASE.residential.pinned(PRIOR, PRIOR_SHA)
    snapshot = BASE.residential.pinned(MAP, MAP_SHA)
    args = previous.inputs(osm, gtfs)
    require(previous.calculate(*args) == prior, "Lift and fare boundary review no longer reproduces.")
    if osm is not None:
        require(review.extract(osm, review.baseline(args[0])) == snapshot,
                "Corridor or tactile records differ from the original PBF.")
    return prior, snapshot, args


def calculate(prior, snapshot, args):
    sen2, source, streets, stops, tables = args
    require(prior["physical_review"] == "partial" and not prior["continuous_access_verified"]
            and not prior["wide_lane_identity_verified"] and prior["trip_seconds"] is None
            and prior["fare_boundary"]["wheelchair_lane_node"] is None,
            "Reassess physical evidence before using this study.")
    full, ways, nodes = review.index(snapshot, source, streets)
    boundary = review.geometry(nodes, ways[review.FENCE]["refs"])
    graph = review.connectivity(full, nodes, boundary, prior, sen2)
    route = graph["shortest_nodes"]
    gates = review.gate_geometry(source, ways, nodes, stops, boundary, route, prior)
    control = review.feed_control(prior, stops, tables, boundary, nodes, ways)
    tactile = review.screen_tactile(snapshot, ways, nodes, route)
    return dict(schema_version=1, stage="flinders_turnstiles", status="passed",
                service_date=prior["service_date"], timezone=prior["timezone"],
                source_gtfs_sha256=prior["source_gtfs_sha256"], source_pbf_sha256=prior["source_pbf_sha256"],
                prior_sha256=PRIOR_SHA, supplement_sha256=MAP_SHA, gates=gates, corridors=graph,
                feed_control=control, tactile=tactile, physical_review="partial",
                level_continuity_verified=False, continuous_access_verified=False,
                wide_lane_identity_verified=False, historical_operations_verified=False, feed_levels_changed=False,
                trip_seconds=None, gtfs_attribution=prior["gtfs_attribution"], street_attribution=prior["street_attribution"],
                **BASE.residential.pilot.LIMITS)


def display(report):
    gates, graph = report["gates"], report["corridors"]
    print("Flinders Street | LI5 to Swanston Street sEN2 |", report["service_date"], report["timezone"])
    print("Research only. Distances in metres. Point spacing does not measure lane width.")
    print("       OSM node      To marker   To GTFS    Corridor gap    Highway way")
    for g in gates["candidates"]:
        way = g["highway_ways"][0] if g["highway_ways"] else "-"
        print(f'{g["label"]}   {g["node"]:>11}      {g["to_marker_mm"]/1000:6.3f}     {g["to_feed_mm"]/1000:6.3f}'
              f'        {g["plan_gap_to_corridor_mm"]/1000:6.3f}       {way}')
    spacing = [f'{g["from_previous_mm"]/1000:.3f}' for g in gates["candidates"][1:]]
    print(f"G1 to G2 {spacing[0]} m | G2 to G3 {spacing[1]} m")
    print(f'All {graph["simple_sequences"]} simple corridor sequences use G1. '
          f'Shortest trace to the marker {graph["shortest_mm"]/1000:.3f} m.')
    print(f'Tactile screen found {len(report["tactile"]["platform_edges"])} lower platform outlines only.')
    print("Wide gate, outbound operation and continuous step-free access remain unverified. No trip time.")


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
