"""Inventory the complete metropolitan-train source feed for development.

The caller binds the original outer archive and historical timetable audit.
This reader retains replacement services and all dates, stops and source bytes.
It does not repeat the ordered timetable audit or interpret transfer, pathway,
shape, frequency or other optional routing semantics. Nothing is extracted,
rewritten, filtered or passed to a native routing engine here.
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Callable
import csv
from datetime import date
import hashlib
import io
import json
import math
from pathlib import Path, PurePosixPath
import re
import stat
from zipfile import ZipFile
import zlib

from homereach.transport.gtfs import (
    TABLE_NAMES, active_service_ids, build_active_trips, require,
)
from .timetable_audit import _identity_context, _read_small_tables


OPTIONAL_TABLES = (
    "shapes.txt", "transfers.txt", "pathways.txt", "levels.txt",
    "frequencies.txt", "feed_info.txt", "booking_rules.txt",
    "location_groups.txt", "location_group_stops.txt",
)
CSV_TABLES = (*TABLE_NAMES, "stop_times.txt", *OPTIONAL_TABLES)
STOP_TIME_FIELDS = {"trip_id", "arrival_time", "departure_time", "stop_id", "stop_sequence"}
_CLOCK = re.compile(r"[0-9]{1,6}:[0-5][0-9]:[0-5][0-9]\Z")
_DEVICE = re.compile(r"(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?\Z", re.I)


def _inventory_members(archive: ZipFile) -> list[dict]:
    entries, folded = archive.infolist(), set()
    for item in entries:
        name = item.filename
        path = name[:-1] if item.is_dir() else name
        parts = PurePosixPath(path).parts
        require(bool(parts) and item.orig_filename == name and not path.startswith("/") and str(PurePosixPath(path)) == path
                and all(part not in (".", "..") and not part.endswith((".", " "))
                        and not _DEVICE.fullmatch(part) for part in parts)
                and not any(ord(char) < 32 or char in '\\<>:"|?*' for char in path),
                f"ZIP member is not a portable relative name: {name!r}.")
        require(path.casefold() not in folded, f"Duplicate or ambiguous ZIP member: {name!r}.")
        folded.add(path.casefold())
        kind = stat.S_IFMT(item.external_attr >> 16)
        require(kind in (0, stat.S_IFREG, stat.S_IFDIR), f"Unsupported ZIP member kind: {name!r}.")
        require((kind != stat.S_IFDIR or item.is_dir()) and (kind != stat.S_IFREG or not item.is_dir()),
                f"Contradictory file/directory ZIP member kind: {name!r}.")
        require(not item.flag_bits & 1, f"Encrypted ZIP member is unsupported: {name!r}.")
    files = {item.filename.casefold() for item in entries if not item.is_dir()}
    for item in entries:
        require(not any(str(parent).casefold() in files for parent in PurePosixPath(item.filename).parents
                        if str(parent) != "."), f"Ambiguous file/directory ZIP member: {item.filename!r}.")
    result = []
    for item in entries:
        digest, checksum, size = hashlib.sha256(), 0, 0
        with archive.open(item) as handle:
            while block := handle.read(1024 * 1024):
                digest.update(block)
                checksum = zlib.crc32(block, checksum)
                size += len(block)
        require(size == item.file_size and checksum == item.CRC,
                f"ZIP member length or CRC differs: {item.filename!r}.")
        require(not item.is_dir() or size == 0, f"Directory ZIP member has content: {item.filename!r}.")
        result.append(dict(name=item.filename, bytes=size, sha256=digest.hexdigest(),
                           crc32=f"{checksum:08x}", compressed_bytes=item.compress_size,
                           compression=item.compress_type, directory=item.is_dir()))
    return result


def _scan_csv(archive: ZipFile, name: str, consume=None) -> dict:
    with archive.open(name) as binary, io.TextIOWrapper(binary, encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        header = next(reader, None)
        require(bool(header) and len(header) == len(set(header))
                and all(field and field == field.strip() and not any(ord(c) < 32 for c in field)
                        for field in header), f"{name}: missing, duplicate or invalid header.")
        if name == "stop_times.txt":
            require(STOP_TIME_FIELDS <= set(header), "stop_times.txt: missing inventory header fields.")
        counts, rows, blank = dict.fromkeys(header, 0), 0, 0
        for values in reader:
            if not values:
                blank += 1
                continue
            require(len(values) == len(header), f"{name}: wrong field count at physical line {reader.line_num}.")
            rows += 1
            row = dict(zip(header, values))
            for key, value in row.items():
                counts[key] += int(value != "")
            if consume is not None:
                consume(row)
    return dict(columns=header, rows=rows, blank_records_ignored=blank, nonempty_fields=counts)


def _expect_count(snapshot: dict, field: str, actual: int) -> None:
    expected = snapshot.get(field, {}).get("2")
    label = {"location_counts": "location count", "platform_counts": "platform count",
             "active_trip_counts": "active-trip count", "replacement_trip_counts": "replacement-trip count",
             "scan_rows": "stop-time row count"}[field]
    require(type(expected) is int and actual == expected,
            f"Train-feed {label} differs from the snapshot: expected {expected}, observed {actual}.")


def _coordinates(row: dict) -> tuple[float | None, float | None]:
    lat, lon = row["stop_lat"], row["stop_lon"]
    if not lat and not lon and row["location_type"] in {"3", "4"}:
        return None, None
    try:
        latitude, longitude = float(lat), float(lon)
    except (TypeError, ValueError) as error:
        raise ValueError(f"Stop {row['stop_id']!r} has incomplete coordinates.") from error
    require(math.isfinite(latitude) and math.isfinite(longitude)
            and -90 <= latitude <= 90 and -180 <= longitude <= 180,
            f"Stop {row['stop_id']!r} has invalid coordinates.")
    return latitude, longitude


def _stops(tables: dict, references: list[dict], snapshot: dict) -> tuple[dict, list[dict], dict]:
    # The accepted helper checks keys, location codes, agency links and route
    # continuous-service code values. It performs no native routing work.
    _identity_context(tables)
    rows = tables["stops.txt"].to_dict("records")
    indexed = {row["stop_id"]: row for row in rows}
    points = {}
    for row in rows:
        identifier, kind, parent = row["stop_id"], row["location_type"], row["parent_station"]
        require(parent == parent.strip(), f"Stop {identifier!r} has a padded parent reference.")
        if kind == "1":
            require(not parent, f"Station {identifier!r} must not have a parent.")
        elif parent:
            allowed = {"", "0"} if kind == "4" else {"1"}
            require(parent in indexed and indexed[parent]["location_type"] in allowed,
                    f"Stop {identifier!r} has an unknown or invalid parent type.")
        else:
            require(kind in {"", "0"}, f"Stop {identifier!r} requires a station/platform parent.")
        latitude, longitude = _coordinates(row)
        points[identifier] = dict(stop_key="2:" + identifier, fields=dict(row),
                                  latitude=latitude, longitude=longitude)
    _expect_count(snapshot, "location_counts", len(rows))
    platforms = sum(row["location_type"] in {"", "0"} for row in rows)
    _expect_count(snapshot, "platform_counts", platforms)
    require(type(references) is list and len(references) == 2
            and {item.get("role") for item in references} == {"origin", "destination"},
            "Exactly one origin and destination station reference is required.")
    result, station_ids, reference_ids = [], set(), set()
    for reference in references:
        binding = reference.get("gtfs_station_reference", {})
        require(binding.get("feed_id") == "2", "Development station references must use source feed 2.")
        identifier, point_id = binding.get("parent_station_id"), reference.get("id")
        require(isinstance(point_id, str) and bool(point_id) and point_id not in reference_ids,
                "Development reference IDs must be distinct nonempty strings.")
        require(identifier in indexed and indexed[identifier]["location_type"] == "1"
                and identifier not in station_ids, "Development reference must identify a distinct declared station.")
        station_ids.add(identifier)
        reference_ids.add(point_id)
        children = [row for row in rows if row["parent_station"] == identifier]
        child_ids = {row["stop_id"] for row in children}
        boarding = [row for row in children if row["location_type"] in {"", "0"}]
        require(bool(boarding), f"Selected station {identifier!r} has no direct boarding platform children.")
        other = [row for row in rows if (row["parent_station"] == identifier
                 and row["location_type"] not in {"", "0"}) or row["parent_station"] in child_ids]
        result.append(dict(reference_id=point_id, role=reference["role"], station=points[identifier],
                           boarding_platforms=[points[row["stop_id"]] for row in boarding],
                           other_descendants=[points[row["stop_id"]] for row in other]))
    return indexed, result, dict(location_records=len(rows), boarding_platform_records=platforms,
                                 location_type_counts=dict(sorted(Counter(row["location_type"] for row in rows).items())))


def _service(tables: dict, snapshot: dict) -> tuple[dict, dict, set[str]]:
    require(snapshot.get("timezone") == "Australia/Melbourne", "Unexpected development snapshot timezone.")
    service_day = date.fromisoformat(snapshot["service_date"])
    require(service_day.isoformat() == snapshot["service_date"], "Service date must use YYYY-MM-DD.")
    active, summary = build_active_trips({"2": tables}, service_day)
    _expect_count(snapshot, "active_trip_counts", int(summary.iloc[0]["active_trip_records"]))
    _expect_count(snapshot, "replacement_trip_counts", int(summary.iloc[0]["labelled_replacement_trip_records"]))
    routes = {row["route_id"]: row for row in tables["routes.txt"].to_dict("records")}
    require(all(re.fullmatch(r"[0-9]+", row["route_type"]) for row in routes.values()),
            "Route types must retain nonnegative integer source codes.")
    trips = {row["trip_id"]: row for row in tables["trips.txt"].to_dict("records")}
    active_ids = set(active["trip_id"])

    def by_type(values):
        return dict(sorted(Counter(routes[item["route_id"]]["route_type"] for item in values).items()))

    def replacements(values):
        return sum(routes[item["route_id"]]["route_short_name"].casefold() == "replacement bus" for item in values)

    chosen = [item for key, item in trips.items() if key in active_ids]
    all_counts = Counter(item["route_id"] for item in trips.values())
    active_counts = Counter(item["route_id"] for item in chosen)
    # Preserve unused declarations separately from routes used only on other dates.
    route_inventory = [
        dict(route_id=key, route_type=routes[key]["route_type"],
             source_trip_records=all_counts[key], active_trip_records=active_counts[key])
        for key in sorted(routes)
    ]
    result = dict(source_trip_records=len(trips), active_trip_records=len(chosen),
                  source_route_records=len(routes), active_route_records=len(active_counts),
                  route_inventory=route_inventory,
                  source_route_types=dict(sorted(Counter(item["route_type"] for item in routes.values()).items())),
                  active_route_types=dict(sorted(Counter(routes[key]["route_type"] for key in active_counts).items())),
                  source_trip_route_types=by_type(trips.values()), active_trip_route_types=by_type(chosen),
                  source_labelled_replacement_trip_records=replacements(trips.values()),
                  active_labelled_replacement_trip_records=replacements(chosen),
                  active_service_ids=sorted(active_service_ids(tables["calendar.txt"], tables["calendar_dates.txt"], service_day)),
                  replacement_definition="route_short_name casefold equals 'replacement bus'; not a route-mode classification")
    return result, trips, active_ids


def _seconds(value: str) -> int | None:
    if value == "":
        return None
    require(bool(_CLOCK.fullmatch(value)), f"Invalid inventory clock: {value!r}.")
    hours, minutes, seconds = map(int, value.split(":"))
    result = hours * 3600 + minutes * 60 + seconds
    require(result <= 2_147_483_647, "Inventory clock exceeds the supported signed-second range.")
    return result


def _trip_set_digest(values: set[str]) -> str:
    data = json.dumps(sorted("2:" + value for value in values), ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def _stop_times(archive: ZipFile, trips: dict, active: set[str], stops: dict,
                stations: list[dict], snapshot: dict) -> tuple[dict, dict]:
    counters = {name: Counter() for name in ("pickup_type", "drop_off_type", "active_pickup_type", "active_drop_off_type")}
    groups = [dict(rows=0, extended=0, unresolved=0, minimum=None, maximum=None) for _ in range(2)]
    selected = {point["fields"]["stop_id"]: dict(source=set(), active=set(), rows=0, active_rows=0)
                for station in stations for point in station["boarding_platforms"]}
    seen = set()

    def consume(row):
        trip, stop = row["trip_id"], row["stop_id"]
        require(trip in trips, "Stop-time row names an unknown trip.")
        require(stop in stops, "Stop-time row names an unknown stop.")
        require(stops[stop]["location_type"] in {"", "0"}, "Stop-time row must reference a boarding stop.")
        seen.add(trip)
        current = trip in active
        clocks = [_seconds(row[key]) for key in ("arrival_time", "departure_time")]
        present = [value for value in clocks if value is not None]
        for group in groups[:1 + int(current)]:
            group["rows"] += 1
            group["extended"] += int(any(value >= 86400 for value in present))
            group["unresolved"] += int(len(present) != 2)
            if present:
                group["minimum"] = min([value for value in (group["minimum"], *present) if value is not None])
                group["maximum"] = max([value for value in (group["maximum"], *present) if value is not None])
        for action in ("pickup_type", "drop_off_type"):
            if action in row:
                require(row[action] in {"", "0", "1", "2", "3"}, f"Invalid {action} source code.")
                counters[action][row[action]] += 1
                if current:
                    counters["active_" + action][row[action]] += 1
        if stop in selected:
            group = selected[stop]
            group["source"].add(trip)
            group["rows"] += 1
            if current:
                group["active"].add(trip)
                group["active_rows"] += 1

    table = _scan_csv(archive, "stop_times.txt", consume)
    _expect_count(snapshot, "scan_rows", table["rows"])
    require(seen == set(trips), "The complete train source must retain stop-time rows for every declared trip.")
    all_rows, active_rows = groups
    result = dict(rows_scanned=all_rows["rows"], active_rows_scanned=active_rows["rows"],
                  known_trips_with_rows=len(seen), active_trips_with_rows=len(seen & active),
                  minimum_time_seconds=all_rows["minimum"], maximum_time_seconds=all_rows["maximum"],
                  active_minimum_time_seconds=active_rows["minimum"], active_maximum_time_seconds=active_rows["maximum"],
                  rows_with_extended_times=all_rows["extended"], active_rows_with_extended_times=active_rows["extended"],
                  rows_with_unresolved_times=all_rows["unresolved"], active_rows_with_unresolved_times=active_rows["unresolved"],
                  **{name + "_counts": dict(sorted(values.items())) for name, values in counters.items()},
                  passenger_action_columns_present=[name for name in ("pickup_type", "drop_off_type") if name in table["columns"]],
                  selected_platforms=[dict(stop_id=key, stop_key="2:" + key, source_row_records=value["rows"],
                      active_row_records=value["active_rows"], source_trip_records=len(value["source"]),
                      active_trip_records=len(value["active"]), source_trip_ids_sha256=_trip_set_digest(value["source"]),
                      active_trip_ids_sha256=_trip_set_digest(value["active"])) for key, value in selected.items()],
                  trip_id_set_encoding="SHA256 of compact UTF-8 JSON array of sorted feed-scoped trip IDs; ensure_ascii=false")
    return result, table


def inspect_train_feed(path: Path, *, snapshot: dict, references: list[dict],
                       progress: Callable[[str], None] | None = None) -> dict:
    """Read one complete staged feed-2 ZIP; return inventory, never readiness.

    ``snapshot`` supplies the accepted service date, timezone and feed-2 counts.
    ``references`` is the development manifest's two point records. The caller
    verifies source/provenance pins before entry and staged-byte preservation
    afterwards. Optional tables are inventoried, not semantically certified.
    """
    emit = progress if progress is not None else lambda message: None
    with ZipFile(path) as archive:
        emit("Inventorying every complete metropolitan-train feed member.")
        members = _inventory_members(archive)
        names = {item["name"] for item in members if not item["directory"]}
        require("stop_times.txt" in names, "Missing stop_times.txt member.")
        tables = _read_small_tables(archive)
        service, trips, active = _service(tables, snapshot)
        stops, stations, stop_inventory = _stops(tables, references, snapshot)
        emit("Scanning all train stop-time rows for source and active-service inventories.")
        stop_times, stop_time_table = _stop_times(archive, trips, active, stops, stations, snapshot)
        table_inventory = {name: _scan_csv(archive, name) for name in CSV_TABLES
                           if name in names and name != "stop_times.txt"}
        table_inventory["stop_times.txt"] = stop_time_table
    return dict(feed_id="2", service_date=snapshot["service_date"], timezone=snapshot["timezone"],
                complete_timetable_revalidated=False, source_filtered=False, members=members,
                tables=table_inventory, stations=stations, stops=stop_inventory, service=service,
                stop_times=stop_times, uninterpreted_members=[item["name"] for item in members
                    if item["name"] not in CSV_TABLES],
                review_required=dict(semantics_validated=False,
                    present_tables=[name for name in OPTIONAL_TABLES if name in names],
                    other_present_features=[name for name in ("locations.geojson",) if name in names],
                    explanation="Transfer rules, pathways, shapes, frequency/flexible service, passenger rules, mode selection and native network linkage require separate interpretation."))
