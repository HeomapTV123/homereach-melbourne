"""Compare two round columns and the Swanston Street façade without assigning a route."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import struct
import sys
from zipfile import BadZipFile

from numpy.linalg import LinAlgError

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "src")]

from homereach.transport.gtfs import require
import check_routing_flinders_concourse as previous
import check_routing_flinders_surface as surface
import routing_flinders_architecture as study
import routing_flinders_facade as facade

BASE = previous.BASE
PRIOR = BASE.DIR / "routing_flinders_concourse_2026-12-25.json"
PRIOR_SHA = "f594b835b0a9401564fa73f5aa06db0575a657c845ce8851e8e81f97da2ec4a6"
SOURCES = BASE.DIR / "routing_flinders_architecture_sources_2026-12-25.json"
SOURCES_SHA = "8320c20cfacd1448615425669317987ec4d58a47ab56d6afa46bb4a57dbad287"


def inputs(osm=None, gtfs=None, tour_dir=None, city_dir=None, las=None):
    read = BASE.residential.pinned
    prior, data = read(PRIOR, PRIOR_SHA), read(SOURCES, SOURCES_SHA)
    paths = read(surface.CITY, surface.CITY_SHA)
    args = previous.inputs(osm, gtfs, tour_dir)
    require(previous.calculate(*args) == prior, "The earlier concourse comparison no longer reproduces.")
    if city_dir is not None:
        require(facade.extract_city(city_dir) == data["city"], "Council records differ from the saved selection.")
    if las is not None:
        require(facade.extract_cloud(las, args[5]) == data["cloud"], "The upper-level sample changed.")
    return prior, args, data, paths


def calculate(prior, args, data, paths):
    require(prior["gate_node"] is None and prior["arch_marker"] is None and prior["new_edges"] == 0
            and prior["trip_seconds"] is None and not prior["continuous_access_verified"]
            and not prior["unpaid_connection_to_sen2_verified"] and prior["physical_review"] == "partial",
            "Reassess access evidence before comparing the historical layout.")
    details = study.review(args, data["city"], data["observations"], data["cloud"], paths)
    return dict(schema_version=1, stage="flinders_architecture", status="passed",
                service_date=prior["service_date"], timezone=prior["timezone"],
                source_gtfs_sha256=prior["source_gtfs_sha256"], source_pbf_sha256=prior["source_pbf_sha256"],
                prior_sha256=PRIOR_SHA, sources_sha256=SOURCES_SHA, footpaths_sha256=surface.CITY_SHA,
                tour_build_year=prior["tour_build_year"], capture_date=None, manual_visual_review=True,
                local_axis=prior["overlay"]["local_axis"],
                earlier_opening_to_fence_m=prior["overlay"]["sensitivity"][0]["gate_to_fence_m"], **details,
                physical_review="partial", historical_post_match="candidate", column_centres_surveyed=False,
                original_fabric_verified=False, second_physical_gate=None, gate_node=None, arch_marker=None,
                new_edges=0, clear_width_mm=None, threshold_mm=None, trip_seconds=None,
                tactile_continuity_verified=False, wide_lane_identity_verified=False,
                unpaid_connection_to_sen2_verified=False, continuous_access_verified=False,
                historical_operations_verified=False, feed_levels_changed=False,
                city_attribution=facade.CREDIT, tour_attribution=prior["tour_attribution"],
                street_attribution=prior["street_attribution"], gtfs_attribution=prior["gtfs_attribution"],
                **BASE.residential.pilot.LIMITS)


def display(result):
    match, columns, rows = result["match"], result["columns"], result["comparisons"]
    print("Flinders Street | Swanston Street architecture |", result["service_date"], result["timezone"])
    print(f'Four bollards | {match["assignments"]} assignments | best RMS {match["rms_m"]:.3f} m'
          f' | next {match["next_rms_m"]:.3f} m')
    print(f'Side arch midpoint to sEN2 feed {result["side_pair_to_feed_m"]:.2f} m'
          f' | clocks post to marker {result["clock_post_to_marker_m"]:.2f} m')
    print("Column    Approx. latitude   Longitude    Third-view difference")
    for k in "AB":
        col = columns[k]
        lon, lat = col["approximate_lon_lat"]
        print(f'  {k}           {lat:.5f}     {lon:.5f}              {col["c36_centre_error_m"]:.2f} m')
    print(f'Estimated centre spacing {columns["separation_m"]:.2f} m. No survey of either base.')
    print(f'Opening to mapped fence | earlier {result["earlier_opening_to_fence_m"]:.2f} m'
          f' | four bollards {rows[0]["opening_to_fence_m"]:.2f} m')
    pix = result["pixel_check"]
    print(f'Unpaid trace crosses mapped fence in {sum(r["unpaid_crosses_fence"] for r in rows)}/{len(rows)} fits'
          f' and {pix["crossings"]}/{pix["variants"]} pixel variations.')
    print("Research only. No second gate inferred. No lane, entrance, walking edge or time assigned.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--osm", type=Path, help="Verify the Victoria PBF with pyosmium.")
    parser.add_argument("--gtfs", type=Path, help="Verify the timetable archive.")
    parser.add_argument("--tour-dir", type=Path, help="Verify the local tour XML and cube faces.")
    parser.add_argument("--city-dir", type=Path, help="Directory with furniture.json and buildings.json.")
    parser.add_argument("--las", type=Path, help="Verify the original Tile_+016_+010.las.")
    parser.add_argument("--json", action="store_true")
    opts = parser.parse_args(argv)
    try:
        result = calculate(*inputs(opts.osm, opts.gtfs, opts.tour_dir, opts.city_dir, opts.las))
        code = 0
    except (OSError, ValueError, KeyError, TypeError, IndexError, ImportError, RuntimeError, BadZipFile,
            struct.error, LinAlgError) as exc:
        code = 2 if isinstance(exc, (FileNotFoundError, ImportError)) else 1
        result = dict(status="blocked" if code == 2 else "failed", errors=[str(exc)],
                      continuous_access_verified=False, gate_node=None, arch_marker=None, new_edges=0,
                      trip_seconds=None, **BASE.residential.pilot.LIMITS)
    if opts.json:
        sys.stdout.buffer.write((json.dumps(result, indent=2, allow_nan=False) + "\n").encode())
    elif code:
        print(result["errors"][0], file=sys.stderr)
    else:
        display(result)
    return code


if __name__ == "__main__":
    sys.exit(main())
