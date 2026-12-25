"""Review dated Flinders Street gate photographs without assigning an operator lane."""
from __future__ import annotations

import argparse
from datetime import datetime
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
import check_routing_flinders_fareline as previous
import check_routing_flinders_tactile as tactile
import routing_flinders_labels as study

BASE = previous.BASE
PRIOR = BASE.DIR / "routing_flinders_fareline_2026-12-25.json"
PRIOR_SHA = "fb1a1a3e6b306b5fe632641c0b628046530fc5a7ba18cb6c83a3fed261198f11"
SOURCES = BASE.DIR / "routing_flinders_labels_sources_2026-12-25.json"
SOURCES_SHA = "abb365218906e953345bba6709b18f57a5fafdad24a66834785361ab8ade3a28"


def verify_photos(data, folder):
    """Check only fixed filenames. Never fetch or update originals."""
    from PIL import Image

    for name in study.PHOTOS:
        record = data["photos"][name]
        path = folder / (name + ".jpg")
        require(sha256_file(path) == record["sha256"], f"Changed photo: {name}")
        with Image.open(path) as im:
            when = im.getexif().get_ifd(34665).get(36867)  # ExifIFD, DateTimeOriginal
            expected = datetime.fromisoformat(record["exif_local"]).strftime("%Y:%m:%d %H:%M:%S")
            require(im.format == "JPEG" and list(im.size) == record["size"] and when == expected,
                    f"Check dimensions and EXIF: {name}")


def verify_controls(controls):
    tour = BASE.residential.pinned(tactile.TOUR, tactile.TOUR_SHA)
    require(set(controls) == {"C24", "C27", "C28"}, "Check southern tour controls.")
    for name, control in controls.items():
        scene = tour["scenes"][name]
        face = str(control["face"])
        require(scene["faces"][face] == control["sha256"]
                and control["url"] == f'{tour["base"]}{scene["directory"]}/html5/{face}.jpg',
                "Check historical photo source.")


def inputs(photo_dir=None):
    read = BASE.residential.pinned
    prior, data = read(PRIOR, PRIOR_SHA), read(SOURCES, SOURCES_SHA)
    verify_controls(data["tour_controls"])
    if photo_dir is not None:
        verify_photos(data, photo_dir)
    require(previous.calculate(*previous.inputs()) == prior, "Historical fare line changed.")
    return prior, data


def calculate(prior, data):
    require(prior["stage"] == "flinders_fareline" and prior["physical_review"] == "partial"
            and prior["official_gate_id"] is prior["gate_node"] is prior["arch_marker"] is prior["trip_seconds"] is None
            and not prior["wide_lane_identity_verified"] and not prior["historical_operations_verified"]
            and not prior["continuous_access_verified"] and not prior["unpaid_connection_to_sen2_verified"]
            and prior["new_edges"] == 0 and not prior["eligible_for_estimates"], "Reassess prior access claims.")
    return dict(schema_version=1, stage="flinders_labels", status="passed",
                service_date=prior["service_date"], timezone=prior["timezone"],
                source_gtfs_sha256=prior["source_gtfs_sha256"], source_pbf_sha256=prior["source_pbf_sha256"],
                prior_sha256=PRIOR_SHA, sources_sha256=SOURCES_SHA,
                tour_build_year=prior["tour_build_year"], tour_capture_date=prior["capture_date"],
                manual_visual_review=True, **study.review(prior, data),
                official_gate_id=None, passable_lane_count=None, physical_review="partial", second_physical_gate=None,
                gate_node=None, arch_marker=None, new_edges=0, clear_width_mm=None, threshold_mm=None,
                trip_seconds=None, tactile_continuity_verified=False, wide_lane_identity_verified=False,
                unpaid_connection_to_sen2_verified=False, continuous_access_verified=False,
                historical_operations_verified=False, feed_levels_changed=False,
                credits=data["credit"], street_attribution=prior["street_attribution"],
                gtfs_attribution=prior["gtfs_attribution"], **BASE.residential.pilot.LIMITS)


def display(r):
    print("Flinders Street | H7-H8 equipment review |", r["service_date"], r["timezone"])
    print(f'{len(r["photographs"])} dated photos | {r["service_date_photos"]} on the service date')
    print("ATM to rail | one hidden front assumed | RMS over nine visible fronts")
    print("Tour   Hidden   RMS px    Predicted x    Swapped x")
    for name, fit in r["long_row"].items():
        label = fit["omitted"]
        rms = fit["rms_px_by_omission"][label]
        print(f'{name:<7}{label:<9}{rms:6.2f}{fit["historical_x_px"]:14.1f}{fit["swapped_x_px"]:13.1f}')
    print("Swapping the two gaps beside the hidden front leaves the same visible fit.")
    for name, readings in r["complete_readings"].items():
        for code, positions in readings.items():
            print(f'{name} | {r["photographs"][name]["gallery_day"]} | {code} | {", ".join(positions)}')
    print("No complete H7-H8 label. Operator lane and dated outbound access unverified.")
    print("Research only. No gate, entrance, walking edge or passenger time assigned.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--photo-dir", type=Path, help="Verify the seven original JPEGs in a local folder.")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        result = calculate(*inputs(args.photo_dir))
        code = 0
    except (OSError, ValueError, KeyError, TypeError, IndexError, ImportError, RuntimeError, BadZipFile,
            struct.error, LinAlgError) as exc:
        code = 2 if isinstance(exc, (FileNotFoundError, ImportError)) else 1
        result = dict(status="blocked" if code == 2 else "failed", errors=[str(exc)], official_gate_id=None,
                      gate_node=None, arch_marker=None, new_edges=0, trip_seconds=None,
                      continuous_access_verified=False, **BASE.residential.pilot.LIMITS)
    if args.json:
        sys.stdout.buffer.write((json.dumps(result, indent=2, allow_nan=False) + "\n").encode())
    elif code:
        print(result["errors"][0], file=sys.stderr)
    else:
        display(result)
    return code


if __name__ == "__main__":
    sys.exit(main())
