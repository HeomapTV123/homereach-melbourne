"""Complete fictional source for an explicit native network inspection probe.

This uses the existing, unchanged grid near (0, 0). It never substitutes for
the original Melbourne input pins in the public development command. Source
IDs deliberately contain colons; an unserved selected boarding location lies
far outside the grid. Every source location has explicit coordinates.
"""
from __future__ import annotations

import csv
import hashlib
from io import StringIO
from pathlib import Path
from zipfile import ZIP_STORED, ZipFile, ZipInfo


ROOT = Path(__file__).resolve().parents[1]
STREET_SOURCE = ROOT / "tests/fixtures/routing_smoke/streets.osm.pbf"
STREET_SHA256 = "5d8eee5ad473e362142887d9ea41f135d804b6d1fba42576e9a66fc56cf12879"
ZIP_TIMESTAMP = (2026, 1, 1, 0, 0, 0)
WEST = "test:station:west"
EAST = "test:station:east"
WEST_SERVED = "test:west:platform:1"
WEST_UNUSED = "test:west:platform:unused"
WEST_FAR = "test:west:platform:far"
EAST_SERVED = "test:east:platform:1"
WEST_ENTRANCE = "test:west:entry"
WEST_GENERIC = "test:west:hall"
EAST_ENTRANCE = "test:east:entry"
EAST_GENERIC = "test:east:hall"
STOP_FIELDS = (
    "stop_id", "stop_name", "stop_lat", "stop_lon", "location_type",
    "parent_station", "wheelchair_boarding", "level_id", "platform_code",
)
STOP_ROWS = (
    (WEST, "Fictional West station", "0.01800000", "0.00600000", "1", "", "", "", ""),
    (WEST_SERVED, "West boarding 1", "0.01800009", "0.00600009", "0", WEST, "1", "test:level:1", "1"),
    (WEST_UNUSED, "West unserved boarding", "0.01800009", "0.01200009", "", WEST, "1", "test:level:1", "2"),
    (WEST_FAR, "West unlinked boarding", "1.25000009", "-1.25000009", "0", WEST, "", "test:level:1", "far"),
    (WEST_ENTRANCE, "West entrance", "0.01800000", "0.00610000", "2", WEST, "2", "test:level:0", ""),
    (WEST_GENERIC, "West hall", "0.01800009", "0.00620000", "3", WEST, "", "test:level:0", ""),
    (EAST, "Fictional East station", "0.01800000", "0.03000000", "1", "", "", "", ""),
    (EAST_SERVED, "East boarding 1", "0.01800009", "0.03000009", "0", EAST, "1", "test:level:1", "1"),
    (EAST_ENTRANCE, "East entrance", "0.01800000", "0.02990000", "2", EAST, "1", "test:level:0", ""),
    (EAST_GENERIC, "East hall", "0.01800009", "0.02980000", "3", EAST, "", "test:level:0", ""),
)


def _csv(fields, rows) -> bytes:
    stream = StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(fields)
    writer.writerows(rows)
    return stream.getvalue().encode("utf-8")


def fixture_tables() -> dict[str, bytes]:
    """Return complete source tables, without a feed_info namespace override."""
    trips = (
        ("test:route:rail", "test:service:tuesday", "test:trip:rail", "East", "0", "test:shape:east"),
        ("test:route:replacement", "test:service:tuesday", "test:trip:replacement", "East", "0", "test:shape:east"),
        ("test:route:rail", "test:service:wednesday", "test:trip:inactive", "East", "0", "test:shape:east"),
    )
    stop_times = (
        ("test:trip:rail", "08:05:00", "08:05:00", WEST_SERVED, "1", "0", "0", "1"),
        ("test:trip:rail", "08:10:00", "08:10:00", EAST_SERVED, "2", "0", "0", "1"),
        ("test:trip:replacement", "08:15:00", "08:15:00", WEST_SERVED, "1", "0", "0", "1"),
        ("test:trip:replacement", "08:20:00", "08:20:00", EAST_SERVED, "2", "0", "0", "1"),
        ("test:trip:inactive", "25:05:00", "25:05:00", WEST_SERVED, "1", "0", "0", "1"),
        ("test:trip:inactive", "25:10:00", "25:10:00", EAST_SERVED, "2", "0", "0", "1"),
    )
    return {
        "agency.txt": _csv(
            ("agency_id", "agency_name", "agency_url", "agency_timezone", "agency_lang"),
            [("test:agency", "HomeReach fictional network inspection", "https://example.invalid/homereach-network",
              "Australia/Melbourne", "en")],
        ),
        "stops.txt": _csv(STOP_FIELDS, STOP_ROWS),
        "routes.txt": _csv(
            ("route_id", "agency_id", "route_short_name", "route_long_name", "route_type"),
            [("test:route:rail", "test:agency", "Test rail", "Fictional rail service", "400"),
             ("test:route:replacement", "test:agency", "Replacement Bus", "Fictional replacement label", "400")],
        ),
        "trips.txt": _csv(
            ("route_id", "service_id", "trip_id", "trip_headsign", "direction_id", "shape_id"), trips,
        ),
        "stop_times.txt": _csv(
            ("trip_id", "arrival_time", "departure_time", "stop_id", "stop_sequence",
             "pickup_type", "drop_off_type", "timepoint"), stop_times,
        ),
        "calendar.txt": _csv(
            ("service_id", "monday", "tuesday", "wednesday", "thursday", "friday",
             "saturday", "sunday", "start_date", "end_date"),
            [("test:service:tuesday", "0", "1", "0", "0", "0", "0", "0", "20261012", "20261018"),
             ("test:service:wednesday", "0", "0", "1", "0", "0", "0", "0", "20261012", "20261018")],
        ),
        "calendar_dates.txt": _csv(
            ("service_id", "date", "exception_type"),
            [("test:service:tuesday", "20261012", "1")],
        ),
        "shapes.txt": _csv(
            ("shape_id", "shape_pt_lat", "shape_pt_lon", "shape_pt_sequence"),
            [("test:shape:east", "0.01800000", longitude, str(index))
             for index, longitude in enumerate(("0.00600000", "0.01200000", "0.01800000", "0.02400000", "0.03000000"), 1)],
        ),
        "transfers.txt": _csv(
            ("from_stop_id", "to_stop_id", "transfer_type", "min_transfer_time"),
            [(WEST_SERVED, WEST_UNUSED, "2", "120")],
        ),
        "pathways.txt": _csv(
            ("pathway_id", "from_stop_id", "to_stop_id", "pathway_mode", "is_bidirectional", "traversal_time"),
            [("test:path:west:entry", WEST_ENTRANCE, WEST_GENERIC, "1", "1", "15"),
             ("test:path:west:stairs", WEST_GENERIC, WEST_SERVED, "2", "1", "8"),
             ("test:path:east:entry", EAST_ENTRANCE, EAST_SERVED, "1", "1", "10")],
        ),
        "levels.txt": _csv(
            ("level_id", "level_index", "level_name"),
            [("test:level:0", "0", "Ground"), ("test:level:1", "1", "Platform")],
        ),
    }


def reference_points() -> list[dict]:
    return [
        {"id": "test:approach:west", "role": "origin", "latitude": 0.01800009,
         "longitude": 0.00610009, "gtfs_station_reference": {"feed_id": "2", "parent_station_id": WEST}},
        {"id": "test:approach:east", "role": "destination", "latitude": 1.25000009,
         "longitude": -1.25000009, "gtfs_station_reference": {"feed_id": "2", "parent_station_id": EAST},
         "fixture_reason": "Deliberately off-grid to retain an absent native split; station binding is inventory-only."},
    ]


def expected_facts() -> dict:
    """Fixed source expectations, independent of native observation outputs."""
    return {
        "source_stop_ids": [row[0] for row in STOP_ROWS],
        "native_stop_ids": ["train.gtfs:" + row[0] for row in STOP_ROWS],
        "source_rows": [dict(zip(STOP_FIELDS, row)) for row in STOP_ROWS],
        "source_stops": 10,
        "boarding_locations": 4,
        "parent_stations": 2,
        "entrances": 2,
        "generic_nodes": 2,
        "routes": 2,
        "route_type_counts": {"400": 2},
        "source_trips": 3,
        "active_trips": 2,
        "source_stop_time_rows": 6,
        "active_stop_time_rows": 4,
        "active_replacement_labelled_trips": 1,
        "unserved_boarding_stop_ids": [WEST_UNUSED, WEST_FAR],
        "expected_unlinked_stop_ids": [WEST_FAR],
        "approach_split_found": {"test:approach:west": True, "test:approach:east": False},
        "optional_table_rows": {"shapes.txt": 5, "transfers.txt": 1, "pathways.txt": 3, "levels.txt": 2},
        "native_fixed_coordinates": {
            WEST: [60000, 180000], WEST_SERVED: [60000, 180000],
            WEST_UNUSED: [120000, 180000], WEST_FAR: [-12500000, 12500000],
            WEST_ENTRANCE: [61000, 180000], WEST_GENERIC: [62000, 180000],
            EAST: [300000, 180000], EAST_SERVED: [300000, 180000],
            EAST_ENTRANCE: [299000, 180000], EAST_GENERIC: [298000, 180000],
        },
        "coordinate_order": "longitude, latitude; native fixed units are 1e-7 degrees",
    }


def build_fixture(work: Path) -> dict:
    """Write exclusive staged fixture files and return their honest inventory."""
    from homereach.routing.development_gtfs import inspect_train_feed

    work = Path(work).resolve()
    if not work.is_dir() or work.is_relative_to(ROOT):
        raise ValueError("The explicit fictional probe requires an existing directory outside the checkout.")
    street_bytes = STREET_SOURCE.read_bytes()
    if hashlib.sha256(street_bytes).hexdigest() != STREET_SHA256:
        raise ValueError("The unchanged fictional grid no longer matches its reviewed identity.")
    street = work / "victoria-261001.osm.pbf"
    with street.open("xb") as stream:
        stream.write(street_bytes)
    feed = work / "train.gtfs.zip"
    with ZipFile(feed, "x", compression=ZIP_STORED) as archive:
        for name, data in fixture_tables().items():
            member = ZipInfo(name, date_time=ZIP_TIMESTAMP)
            member.create_system = 3
            member.external_attr = 0o100644 << 16
            member.compress_type = ZIP_STORED
            archive.writestr(member, data)
    snapshot = {
        "service_date": "2026-10-13", "timezone": "Australia/Melbourne",
        "feed_ids": ["2"], "location_counts": {"2": 10}, "platform_counts": {"2": 4},
        "active_trip_counts": {"2": 2}, "replacement_trip_counts": {"2": 1}, "scan_rows": {"2": 6},
    }
    references = reference_points()
    inventory = inspect_train_feed(feed, snapshot=snapshot, references=references)
    return {
        "schema_version": 1, "stage": "synthetic_development_network_probe",
        "synthetic_fixture_only": True, "real_project_datasets_read": 0,
        "preparation_complete": True, "development_inputs_verified": False,
        "routing_ready": False, "journeys_computed": 0,
        "service_date": snapshot["service_date"], "timezone": snapshot["timezone"],
        "feed_ids": ["2"], "reference_points": references, "train_feed": inventory,
        "staged_inputs": {
            "osm": {"filename": street.name, "size_bytes": len(street_bytes), "sha256": STREET_SHA256,
                    "source": "tests/fixtures/routing_smoke/streets.osm.pbf", "complete_source_copy": True},
            "gtfs": {"filename": feed.name, "size_bytes": feed.stat().st_size,
                     "sha256": hashlib.sha256(feed.read_bytes()).hexdigest(),
                     "source": "deterministic complete fictional tables", "complete_source_copy": True},
        },
        "source_transformations": [],
    }
