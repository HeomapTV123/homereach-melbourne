"""Small complete train feeds for the development-input boundary tests.

``write_train_feed(path, transform=None)`` writes one inner ZIP and returns a
copy of the real snapshot with feed-2 counts replaced by the fixed fictional
counts. ``transform`` may mutate its ``dict[str, bytes]`` before writing; it
does not silently update the expected counts. ``development_references()``
returns the two declared point/station identities with their source coordinates.
"""
from __future__ import annotations

import csv
import io
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile


ROOT = Path(__file__).resolve().parents[1]
FSY, FSS = "vic:rail:FSY", "vic:rail:FSS"


def csv_bytes(fields, rows=()):
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(fields)
    writer.writerows(rows)
    return stream.getvalue().encode("utf-8")


def rewrite_table(tables, name, transform):
    """Apply a row/header edit without discarding unmodified CSV fields."""
    rows = list(csv.reader(io.StringIO(tables[name].decode("utf-8"))))
    transform(rows)
    tables[name] = csv_bytes(rows[0], rows[1:])


def development_references():
    manifest = json.loads((ROOT / "config/routing_development_references.json").read_text())
    return manifest["points"]


def train_tables():
    days = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
    stops = [
        (FSY, "Fictional Footscray", "-37.8016000", "144.9020000", "1", "", ""),
        (FSY + ":1", "Footscray platform 1", "-37.8016100", "144.9021000", "0", FSY, "1"),
        (FSY + ":2", "Footscray platform 2", "-37.8016200", "144.9022000", "", FSY, ""),
        (FSS, "Fictional Flinders Street", "-37.8180000", "144.9671000", "1", "", ""),
        (FSS + ":1", "Flinders platform 1", "-37.8180100", "144.9672000", "0", FSS, ""),
        ("outside", "Outside study area", "-38.0000000", "145.1000000", "0", "", ""),
        (FSY + ":entry", "Footscray entrance", "-37.8019700", "144.9018700", "2", FSY, ""),
        (FSS + ":node", "Flinders generic node", "", "", "3", FSS, ""),
        (FSY + ":boarding", "Boarding area", "", "", "4", FSY + ":1", ""),
    ]
    # Deliberately interleaved and out of sequence: this is an inventory reader,
    # not another chronology validator or a source-row rewriting operation.
    times = [
        ("rail_inactive_late", "27:49:00", "27:49:00", FSS + ":1", "20", "1", "0", "2.0", ""),
        ("rail_removed", "07:20:00", "07:20:00", FSY + ":2", "10", "0", "0", "0", ""),
        ("rail_early", "07:10:00", "07:10:00", FSS + ":1", "30", "1", "0", "2.0", ""),
        ("rail_early", "06:55:00", "06:55:00", "outside", "10", "0", "1", "0", ""),
        ("replacement", "08:45:00", "08:45:00", FSS + ":1", "20", "1", "0", "", ""),
        ("rail_added", "08:00:00", "08:00:00", FSY + ":1", "10", "0", "1", "0", ""),
        ("rail_inactive_late", "27:35:00", "27:35:00", FSY + ":2", "10", "0", "1", "0", ""),
        ("rail_early", "07:00:00", "07:00:30", FSY + ":1", "20", "", "0", "1.0", ""),
        ("rail_removed", "07:30:00", "07:30:00", FSS + ":1", "20", "1", "0", "2.0", ""),
        ("replacement", "08:15:00", "08:15:00", FSY + ":1", "10", "3", "1", "", ""),
        ("rail_added", "08:10:00", "08:10:00", FSS + ":1", "20", "1", "0", "2.0", ""),
    ]
    return {
        "agency.txt": csv_bytes(("agency_id", "agency_timezone"), [("train", "Australia/Melbourne")]),
        "routes.txt": csv_bytes(("route_id", "agency_id", "route_short_name", "route_long_name", "route_type", "continuous_pickup"), [
            ("rail", "train", "Test rail", "Fictional rail", "2", "1"),
            ("bus", "train", "Replacement Bus", "Fictional replacement", "3", ""),
        ]),
        "trips.txt": csv_bytes(("route_id", "service_id", "trip_id", "shape_id", "block_id"), [
            ("rail", "weekday", "rail_early", "rail_shape", ""),
            ("rail", "exception_only", "rail_added", "rail_shape", ""),
            ("rail", "removed", "rail_removed", "rail_shape", ""),
            ("bus", "weekday", "replacement", "", "replacement_block"),
            ("rail", "off", "rail_inactive_late", "rail_shape", ""),
        ]),
        "calendar.txt": csv_bytes(("service_id", *days, "start_date", "end_date"), [
            ("weekday", "0", "1", "0", "0", "0", "0", "0", "20261001", "20261031"),
            ("removed", "0", "1", "0", "0", "0", "0", "0", "20261001", "20261031"),
            ("off", "0", "0", "0", "0", "0", "0", "0", "20261001", "20261031"),
        ]),
        "calendar_dates.txt": csv_bytes(("service_id", "date", "exception_type"), [
            ("removed", "20261013", "2"), ("exception_only", "20261013", "1"),
        ]),
        "stops.txt": csv_bytes(("stop_id", "stop_name", "stop_lat", "stop_lon", "location_type", "parent_station", "wheelchair_boarding"), stops),
        "stop_times.txt": csv_bytes(("trip_id", "arrival_time", "departure_time", "stop_id", "stop_sequence", "pickup_type", "drop_off_type", "shape_dist_traveled", "location_id"), times),
        "shapes.txt": csv_bytes(("shape_id", "shape_pt_lat", "shape_pt_lon", "shape_pt_sequence"), [
            ("rail_shape", "-38.0000000", "145.1000000", "10"),
            ("rail_shape", "-37.8016100", "144.9021000", "20"),
            ("rail_shape", "-37.8180100", "144.9672000", "30"),
        ]),
        "transfers.txt": csv_bytes(("from_stop_id", "to_stop_id", "transfer_type", "min_transfer_time"), [(FSY + ":1", FSY + ":2", "2", "120")]),
        "pathways.txt": csv_bytes(("pathway_id", "from_stop_id", "to_stop_id", "pathway_mode", "is_bidirectional"), [("stairs", FSY + ":entry", FSY + ":1", "2", "1")]),
        "levels.txt": csv_bytes(("level_id", "level_index"), [("street", "0")]),
        "feed_info.txt": csv_bytes(("feed_publisher_name", "feed_publisher_url", "feed_lang"), [("Synthetic", "https://example.invalid", "en")]),
        "vendor/notes.bin": b"\x00\xffpreserve unknown original bytes\n",
    }


def write_train_feed(path, transform=None):
    tables = train_tables()
    if transform is not None:
        transform(tables)
    with ZipFile(path, "w", compression=ZIP_DEFLATED) as archive:
        for name, value in tables.items():
            archive.writestr(name, value)
    snapshot = json.loads((ROOT / "config/gtfs_snapshot.json").read_text())
    for name, expected in (("location_counts", 9), ("platform_counts", 4),
                           ("active_trip_counts", 3), ("replacement_trip_counts", 1),
                           ("scan_rows", 11)):
        snapshot[name]["2"] = expected
    return snapshot
