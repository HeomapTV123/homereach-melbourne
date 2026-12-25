"""Review the Flinders Street historical barrier layout without creating routing edges."""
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

from homereach.transport.gtfs import require, sha256_file
import check_routing_flinders_architecture as previous
import routing_flinders_fareline as study
from routing_flinders_tour import _xml, INDEX

BASE = previous.BASE
PRIOR = BASE.DIR / "routing_flinders_architecture_2026-12-25.json"
PRIOR_SHA = "3f80dcf56e6bf1091f2f23f1c134d8905feb7a90507103700c80644cfcb71302"
SOURCES = BASE.DIR / "routing_flinders_fareline_sources_2026-12-25.json"
SOURCES_SHA = "f21528e2b3d9a25b2c76a77e7b20b321395763ddf712b191ee33839063d741b7"


def verify(data, tour_dir=None, city_dir=None, drawing_dir=None):
    if tour_dir is not None:
        root = _xml(tour_dir / "index.xml", INDEX)
        image = root.find("scene[@name='pano183']/image[@devices='desktop.or.html5']")
        face = data["extra_face"]
        require(image is not None and len(image) == 6 and image[2].get("url") == face["path"]
                and sha256_file(tour_dir / face["path"]) == face["sha256"], "Check C22 face 2.")
    if city_dir is not None:
        rows = json.loads((city_dir / "buildings.json").read_bytes())["results"]
        matching = [r for r in rows if r["objectid"] == data["city"]["objectid"]]
        require(len(matching) == 1 and matching[0]["geo_shape"]["geometry"]["coordinates"][0][1]
                == data["city"]["lon_lat"], "Clocks vertex changed.")
    if drawing_dir is not None:
        for name, record in data["originals"].items():
            require(sha256_file(drawing_dir / name) == record["sha256"], f"Changed original: {name}")


def inputs(osm=None, gtfs=None, tour_dir=None, city_dir=None, las=None, drawing_dir=None):
    read = BASE.residential.pinned
    prior, data = read(PRIOR, PRIOR_SHA), read(SOURCES, SOURCES_SHA)
    before = previous.inputs(osm, gtfs, tour_dir, city_dir, las)
    require(previous.calculate(*before) == prior, "Earlier architectural alignment changed.")
    verify(data, tour_dir, city_dir, drawing_dir)
    return prior, before[1], before[2], before[3], data


def calculate(prior, args, saved, paths, data):
    require(prior["gate_node"] is prior["arch_marker"] is prior["trip_seconds"] is None
            and prior["physical_review"] == "partial" and not prior["wide_lane_identity_verified"]
            and not prior["continuous_access_verified"] and prior["new_edges"] == 0
            and not prior["unpaid_connection_to_sen2_verified"], "Reassess the physical evidence.")
    return dict(schema_version=1, stage="flinders_fareline", status="passed",
                service_date=prior["service_date"], timezone=prior["timezone"],
                source_gtfs_sha256=prior["source_gtfs_sha256"], source_pbf_sha256=prior["source_pbf_sha256"],
                prior_sha256=PRIOR_SHA, sources_sha256=SOURCES_SHA,
                tour_build_year=prior["tour_build_year"], capture_date=None, manual_visual_review=True,
                **study.review(args, saved, paths, data), tactile_candidate="H7-H8", official_gate_id=None,
                passable_lane_count=None, physical_review="partial", second_physical_gate=None,
                gate_node=None, arch_marker=None, new_edges=0, clear_width_mm=None, threshold_mm=None,
                trip_seconds=None, tactile_continuity_verified=False, wide_lane_identity_verified=False,
                unpaid_connection_to_sen2_verified=False, continuous_access_verified=False,
                historical_operations_verified=False, feed_levels_changed=False,
                credits=data["credit"], street_attribution=prior["street_attribution"],
                gtfs_attribution=prior["gtfs_attribution"], **BASE.residential.pilot.LIMITS)


def display(r):
    print("Flinders Street | Historical fare line |", r["service_date"], r["timezone"])
    print(f'P33487: {r["index"]["listed_sheets"]} architectural sheets listed for Degraves.')
    print("Third column residuals in pixels        C36      C35")
    for name, plan in r["plans"].items():
        err = plan["third_error_px"]
        print(f'{name.capitalize():<35} {err["C36"]:7.2f}  {err["C35"]:7.2f}')
    print(f'Room dimensions imply {r["dimensions"]["ab_check_m"]:.2f} m between A and B. Approximate only.')
    print(f'{sum(r["housing_counts"].values())} housings | {list(r["intervals"].values()).count("rail")} railings'
          f' | {r["non_rail_intervals"]} other intervals. Passability unknown.')
    print("Local gap   Paid view / hotspot   Unpaid view / hotspot")
    for name, cameras in r["markers"].items():
        paid, unpaid = [f'{k} / {cameras[k]["tour_hotspot"]}' for k in study.OPPOSITE_VIEWS[name]]
        print(f'{name:<12}{paid:<22}{unpaid}')
    rows = r["comparisons"]
    hits = sum(i["unpaid_crosses_fence"] for i in rows)
    print(f'Opening to archived fence {rows[0]["opening_to_fence_m"]:.2f} m | unpaid trace crosses in {hits}/{len(rows)} fits.')
    print("H7-H8 is a historical tactile candidate. Official lane number and continuous access unverified.")
    print("Research only. No gate, entrance, walking edge or trip time assigned.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for key, help_text in (("osm", "Victoria PBF with pyosmium"), ("gtfs", "original timetable"),
                           ("tour-dir", "local Metro indexdata mirror"), ("city-dir", "municipal JSON pair"),
                           ("las", "original 2018 tile"), ("drawing-dir", "five original plan, permit and photo files")):
        parser.add_argument("--"+key, type=Path, help="Verify "+help_text+".")
    parser.add_argument("--json", action="store_true")
    opts = vars(parser.parse_args(argv))
    emit = opts.pop("json")
    try:
        result = calculate(*inputs(**opts))
        code = 0
    except (OSError, ValueError, KeyError, TypeError, IndexError, ImportError, RuntimeError, BadZipFile,
            struct.error, LinAlgError) as exc:
        code = 2 if isinstance(exc, (FileNotFoundError, ImportError)) else 1
        result = dict(status="blocked" if code == 2 else "failed", errors=[str(exc)], official_gate_id=None,
                      gate_node=None, arch_marker=None, new_edges=0, trip_seconds=None,
                      continuous_access_verified=False, **BASE.residential.pilot.LIMITS)
    if emit:
        sys.stdout.buffer.write((json.dumps(result, indent=2, allow_nan=False) + "\n").encode())
    elif code:
        print(result["errors"][0], file=sys.stderr)
    else:
        display(result)
    return code


if __name__ == "__main__":
    sys.exit(main())
