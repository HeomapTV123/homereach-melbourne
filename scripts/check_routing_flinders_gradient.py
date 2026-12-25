"""Test whether the reported 8.37% section can be located on the sEN2 walk."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from subprocess import CalledProcessError
import sys
from zipfile import BadZipFile

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "src")]

import check_routing_flinders_surface as previous
import routing_flinders_gradient as review
from homereach.transport.gtfs import require

BASE = previous.BASE
PRIOR = BASE.DIR / "routing_flinders_surface_2026-12-24.json"
PRIOR_SHA = "5c6fc85d1bfd3e54bd8582c21e1f4f22c7f4627acaacde894389a230e91ee0e6"
CITY = BASE.DIR / "routing_flinders_gradient_city_2026-12-24.json"
CITY_SHA = "8981d4e3873d100247180be69ba3392c896e57371568a5ebab0748c75a0410cf"


def inputs(osm=None, gtfs=None, city_dir=None, asset=None, dsm=None, las=None):
    read = BASE.residential.pinned
    prior, evidence = read(PRIOR, PRIOR_SHA), read(CITY, CITY_SHA)
    args = previous.inputs(osm, gtfs, city_dir)
    require(previous.calculate(*args) == prior, "Surface review no longer reproduces.")
    nodes, city = args[2][1], args[3]
    if asset is not None:
        require(review.asset_extract(asset, city) == evidence["asset"], "Changed city asset response.")
    if dsm is not None:
        require(review.raster_extract(dsm, prior, nodes) == evidence["raster"], "Changed raster sample.")
    if las is not None:
        require(review.cloud_extract(las, prior, nodes) == evidence["las"], "Changed point sample.")
    return prior, nodes, city, evidence


def calculate(prior, nodes, city, evidence):
    require(prior["physical_review"] == "partial" and prior["municipal"]["walk_grade_percent"] is None
            and not prior["continuous_access_verified"] and prior["trip_seconds"] is None,
            "Review new physical evidence.")
    require(evidence["dsm_sha256"] == review.DSM_SHA and evidence["las_sha256"] == review.LAS_SHA,
            "Review source tile identity.")
    asset = review.asset_review(prior, city, evidence["asset"])
    groups = review.placements(prior, nodes)
    raster = review.raster_values(evidence["raster"], prior, nodes)
    return dict(schema_version=1, stage="flinders_sen2_gradient", status="passed",
                service_date=prior["service_date"], timezone=prior["timezone"], fixed_finish_node=prior["fixed_finish_node"],
                prior_sha256=PRIOR_SHA, city_sha256=CITY_SHA, asset=asset, capture_month="2018-05",
                sweep=review.sweep(groups, raster, asset),
                terminal=review.terminal_check(prior, nodes, raster, groups[-1]),
                samples=review.profile(prior, nodes, raster, evidence["las"]),
                las_height_reference_conflict=True, ground_surface_identified=False,
                section_endpoints=None, walk_grade_percent=None, crossfall_percent=None, threshold_height_mm=None,
                physical_review="partial", level_continuity_verified=False, wide_lane_identity_verified=False,
                continuous_access_verified=False, historical_operations_verified=False, trip_seconds=None,
                gtfs_attribution=prior["gtfs_attribution"], street_attribution=prior["street_attribution"],
                city_attribution=evidence["credit"], **BASE.residential.pilot.LIMITS)


def display(result):
    scan, last = result["sweep"], result["terminal"]
    print("Flinders Street | sEN2 grade review |", result["service_date"], result["timezone"])
    print("City asset 1388660 | 1.68 m / 20.08 m = 8.37% rounded | May 2018 surface data")
    print(f'{scan["placements"]} starts, {scan["distinct_cell_pairs"]} distinct pairs of raster cells.')
    print("Pixel window     Pairs matching 8.37%    Pairs matching both heights")
    for row in scan["windows"]:
        print(f'{row["width_px"]:2} x {row["width_px"]:2}           '
              f'{len(row["matching_pairs"]):7}                    {row["numeric_level_pair_matches"]:7}')
    print(f'Ending at the clocks would put the start {last["start_mm"]/1000:.3f} m from the gate.')
    print("Surface returns include structures. Point-cloud height references disagree.")
    print("Research only. No verified pavement grade, step-free journey or passenger time.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--osm", type=Path, help="Original Victoria file, requires pyosmium.")
    parser.add_argument("--gtfs", type=Path, help="Original timetable archive.")
    parser.add_argument("--city-dir", type=Path, help="Three saved municipal responses from the surface study.")
    parser.add_argument("--asset", type=Path, help="Full city response for mcc_id=1388660.")
    parser.add_argument("--dsm", type=Path, help="COM_E7.tif, requires gdal_translate.")
    parser.add_argument("--las", type=Path, help="Tile_+016_+010.las.")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        report = calculate(*inputs(args.osm, args.gtfs, args.city_dir, args.asset, args.dsm, args.las))
        code = 0
    except (OSError, ValueError, KeyError, TypeError, IndexError, ImportError, RuntimeError,
            BadZipFile, CalledProcessError) as exc:
        code = 2 if isinstance(exc, (FileNotFoundError, ImportError)) else 1
        report = dict(status="blocked" if code == 2 else "failed", errors=[str(exc)],
                      walk_grade_percent=None, continuous_access_verified=False, **BASE.residential.pilot.LIMITS)
    if args.json:
        sys.stdout.buffer.write((json.dumps(report, indent=2, allow_nan=False) + "\n").encode())
    elif code:
        print(report["errors"][0], file=sys.stderr)
    else:
        display(report)
    return code


if __name__ == "__main__":
    sys.exit(main())
