"""The train-feed boundary inventories complete bytes and declared identities."""
from __future__ import annotations

import builtins
import hashlib
import json
import socket
import stat
import warnings
from zipfile import BadZipFile, ZIP_STORED, ZipFile, ZipInfo

import pytest

from development_feed_helpers import (
    FSY, FSS, csv_bytes, development_references, rewrite_table, train_tables,
    write_train_feed,
)
from homereach.routing.development_gtfs import inspect_train_feed


@pytest.fixture(autouse=True)
def no_engine_network_or_extraction(monkeypatch):
    original = builtins.__import__

    def imports(name, *args, **kwargs):
        if name.split(".")[0] in {"r5py", "jpype", "geopandas", "pyogrio"}:
            raise AssertionError("Development input inventory must not initialize an engine.")
        return original(name, *args, **kwargs)

    def forbidden(*args, **kwargs):
        raise AssertionError("No network or internal member extraction is needed.")

    monkeypatch.setattr(builtins, "__import__", imports)
    monkeypatch.setattr(socket, "create_connection", forbidden)
    monkeypatch.setattr(ZipFile, "extract", forbidden)
    monkeypatch.setattr(ZipFile, "extractall", forbidden)


def inspect(path, snapshot, references=None):
    before = path.read_bytes()
    report = inspect_train_feed(path, snapshot=snapshot,
                                references=references or development_references())
    assert path.read_bytes() == before
    json.dumps(report, allow_nan=False)
    assert report["complete_timetable_revalidated"] is False
    return report


def test_full_feed_inventory_keeps_inactive_extended_outside_and_original_members(tmp_path):
    path = tmp_path / "train.zip"
    snapshot = write_train_feed(path)
    result = inspect(path, snapshot)
    expected = train_tables()
    assert [item["name"] for item in result["members"]] == list(expected)
    for member in result["members"]:
        assert member["bytes"] == len(expected[member["name"]])
        assert member["sha256"] == hashlib.sha256(expected[member["name"]]).hexdigest()
    assert result["service"]["source_trip_records"] == 5
    assert result["service"]["active_trip_records"] == 3
    assert result["service"]["source_trip_route_types"] == {"2": 4, "3": 1}
    assert result["service"]["active_trip_route_types"] == {"2": 2, "3": 1}
    assert result["service"]["source_labelled_replacement_trip_records"] == 1
    assert result["service"]["active_labelled_replacement_trip_records"] == 1
    counts = result["stop_times"]
    assert counts["rows_scanned"] == 11
    assert counts["active_rows_scanned"] == 7
    assert counts["known_trips_with_rows"] == 5
    assert counts["active_trips_with_rows"] == 3
    assert counts["minimum_time_seconds"] == 24900
    assert counts["maximum_time_seconds"] == 100140
    assert counts["active_maximum_time_seconds"] == 31500
    assert counts["rows_with_extended_times"] == 2
    assert counts["active_rows_with_extended_times"] == 0
    assert counts["pickup_type_counts"] == {"": 1, "0": 4, "1": 5, "3": 1}
    assert counts["active_pickup_type_counts"] == {"": 1, "0": 2, "1": 3, "3": 1}
    assert result["tables"]["stop_times.txt"]["nonempty_fields"]["location_id"] == 0
    assert "vendor/notes.bin" in result["uninterpreted_members"]
    assert {"transfers.txt", "pathways.txt", "shapes.txt"} <= set(result["review_required"]["present_tables"])


def test_routes_distinguish_unreferenced_and_inactive_only_trips(tmp_path):
    def transform(tables):
        tables["routes.txt"] += (b"other:day,train,Wednesday,Off date,2,1\n"
                                 b"unused,train,Unused,No trips,400,1\n")
        tables["trips.txt"] = tables["trips.txt"].replace(
            b"rail,off,rail_inactive_late", b"other:day,off,rail_inactive_late")

    path = tmp_path / "train.zip"
    service = inspect(path, write_train_feed(path, transform))["service"]
    assert service["source_route_records"] == 4
    assert service["active_route_records"] == 2
    assert service["source_route_types"] == {"2": 2, "3": 1, "400": 1}
    assert service["route_inventory"] == [
        dict(route_id="bus", route_type="3", source_trip_records=1, active_trip_records=1),
        dict(route_id="other:day", route_type="2", source_trip_records=1, active_trip_records=0),
        dict(route_id="rail", route_type="2", source_trip_records=3, active_trip_records=2),
        dict(route_id="unused", route_type="400", source_trip_records=0, active_trip_records=0),
    ]


def test_exact_station_binding_keeps_children_and_optional_coordinate_descendants(tmp_path):
    path = tmp_path / "train.zip"
    snapshot = write_train_feed(path)
    result = inspect(path, snapshot)
    first, second = result["stations"]
    assert first["reference_id"] == "orig_footscray_approach"
    assert first["station"]["fields"]["stop_id"] == FSY
    assert first["station"]["fields"]["stop_lat"] == "-37.8016000"
    assert first["station"]["latitude"] == -37.8016
    assert [value["fields"]["stop_id"] for value in first["boarding_platforms"]] == [FSY + ":1", FSY + ":2"]
    assert [value["fields"]["stop_id"] for value in first["other_descendants"]] == [FSY + ":entry", FSY + ":boarding"]
    assert second["other_descendants"][0]["latitude"] is None
    assert second["station"]["stop_key"] == "2:" + FSS
    platforms = {value["stop_id"]: value for value in result["stop_times"]["selected_platforms"]}
    assert platforms[FSY + ":1"]["source_trip_records"] == 3
    assert platforms[FSY + ":2"]["active_trip_records"] == 0
    expected = json.dumps(["2:rail_inactive_late", "2:rail_removed"], separators=(",", ":")).encode()
    assert platforms[FSY + ":2"]["source_trip_ids_sha256"] == hashlib.sha256(expected).hexdigest()


def test_optional_frequency_and_flex_fields_are_reported_without_claiming_support(tmp_path):
    def transform(tables):
        tables["frequencies.txt"] = csv_bytes(("trip_id", "start_time", "end_time", "headway_secs"), [("rail_early", "07:00:00", "08:00:00", "600")])
        rewrite_table(tables, "stop_times.txt", lambda rows: rows[1].__setitem__(-1, "location_example"))

    path = tmp_path / "train.zip"
    snapshot = write_train_feed(path, transform)
    result = inspect(path, snapshot)
    assert result["tables"]["frequencies.txt"]["rows"] == 1
    assert result["tables"]["stop_times.txt"]["nonempty_fields"]["location_id"] == 1
    assert "frequencies.txt" in result["review_required"]["present_tables"]
    assert result["review_required"]["semantics_validated"] is False


@pytest.mark.parametrize("name", ["../outside.txt", "folder\\escape.txt", "NUL.txt", "vendor/notes.bin.", "stops.TXT", "."])
def test_nonportable_or_ambiguous_member_names_are_refused(tmp_path, name):
    path = tmp_path / "train.zip"
    snapshot = write_train_feed(path, lambda tables: tables.__setitem__(name, b"unreviewed"))
    with pytest.raises(ValueError, match="member|portable|ambiguous"):
        inspect_train_feed(path, snapshot=snapshot, references=development_references())


def test_duplicate_members_are_refused(tmp_path):
    path = tmp_path / "train.zip"
    snapshot = write_train_feed(path)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        with ZipFile(path, "a") as archive:
            archive.writestr("stops.txt", train_tables()["stops.txt"])
    with pytest.raises(ValueError, match="Duplicate|ambiguous"):
        inspect_train_feed(path, snapshot=snapshot, references=development_references())


def test_unknown_binary_members_are_read_and_crc_checked(tmp_path):
    path = tmp_path / "train.zip"
    snapshot = write_train_feed(path)
    with ZipFile(path, "a") as archive:
        archive.writestr("unknown.bin", b"unique-uncompressed-original", compress_type=ZIP_STORED)
    path.write_bytes(path.read_bytes().replace(b"unique-uncompressed-original", b"unique-uncompressed-modified"))
    with pytest.raises(BadZipFile, match="CRC"):
        inspect_train_feed(path, snapshot=snapshot, references=development_references())


def test_member_links_and_file_directory_collisions_are_refused(tmp_path):
    path = tmp_path / "train.zip"
    snapshot = write_train_feed(path)
    link = ZipInfo("link.txt")
    link.create_system = 3
    link.external_attr = (stat.S_IFLNK | 0o777) << 16
    with ZipFile(path, "a") as archive:
        archive.writestr(link, "stops.txt")
    with pytest.raises(ValueError, match="kind"):
        inspect_train_feed(path, snapshot=snapshot, references=development_references())
    write_train_feed(path, lambda tables: tables.__setitem__("vendor", b"cannot also be a directory"))
    with pytest.raises(ValueError, match="file/directory"):
        inspect_train_feed(path, snapshot=snapshot, references=development_references())


@pytest.mark.parametrize("edit, message", [
    (lambda rows: rows[2].__setitem__(5, "unknown"), "parent"),
    (lambda rows: rows[2].__setitem__(5, FSS + ":1"), "parent"),
    (lambda rows: rows[1].__setitem__(4, "0"), "parent|station"),
    (lambda rows: rows[2].__setitem__(2, "NaN"), "coordinate"),
    (lambda rows: rows[2].__setitem__(3, "181"), "coordinate"),
    (lambda rows: rows[2].__setitem__(2, ""), "coordinate"),
    (lambda rows: rows[2].__setitem__(0, FSY), "duplicate"),
])
def test_station_hierarchy_and_coordinates_fail_closed(tmp_path, edit, message):
    path = tmp_path / "train.zip"
    snapshot = write_train_feed(path, lambda tables: rewrite_table(tables, "stops.txt", edit))
    with pytest.raises(ValueError, match=message):
        inspect_train_feed(path, snapshot=snapshot, references=development_references())


def test_reference_id_cannot_select_a_platform_or_another_feed(tmp_path):
    path = tmp_path / "train.zip"
    snapshot = write_train_feed(path)
    refs = development_references()
    refs[0]["gtfs_station_reference"]["parent_station_id"] = FSY + ":1"
    with pytest.raises(ValueError, match="station"):
        inspect_train_feed(path, snapshot=snapshot, references=refs)
    refs = development_references()
    refs[0]["gtfs_station_reference"]["feed_id"] = "3"
    with pytest.raises(ValueError, match="feed"):
        inspect_train_feed(path, snapshot=snapshot, references=refs)


def test_changed_calendar_counts_are_rejected_against_snapshot(tmp_path):
    path = tmp_path / "train.zip"
    snapshot = write_train_feed(path, lambda tables: rewrite_table(tables, "calendar_dates.txt", lambda rows: rows.pop()))
    with pytest.raises(ValueError, match="service ID|active.trip count"):
        inspect_train_feed(path, snapshot=snapshot, references=development_references())


@pytest.mark.parametrize("edit, message", [
    (lambda rows: rows[1].__setitem__(0, "unknown"), "trip"),
    (lambda rows: rows[1].__setitem__(3, "unknown"), "stop"),
    (lambda rows: rows[1].__setitem__(3, FSS), "boarding"),
    (lambda rows: rows[1].__setitem__(1, "27:99:00"), "clock"),
    (lambda rows: rows.pop(), "row count"),
    (lambda rows: rows[0].append(rows[0][0]), "header"),
    (lambda rows: rows[1].append("extra"), "field count"),
])
def test_stop_time_inventory_rejects_unbound_or_unreadable_rows(tmp_path, edit, message):
    path = tmp_path / "train.zip"
    snapshot = write_train_feed(path, lambda tables: rewrite_table(tables, "stop_times.txt", edit))
    with pytest.raises(ValueError, match=message):
        inspect_train_feed(path, snapshot=snapshot, references=development_references())


def test_source_not_rewritten_and_calendar_only_service_preserved(tmp_path):
    path = tmp_path / "train.zip"
    snapshot = write_train_feed(path)
    files_before = {item.name: item.read_bytes() for item in tmp_path.iterdir()}
    result = inspect(path, snapshot)
    assert result["service"]["active_service_ids"] == ["exception_only", "weekday"]
    assert result["tables"]["calendar_dates.txt"]["rows"] == 2
    assert {item.name: item.read_bytes() for item in tmp_path.iterdir()} == files_before


def test_unserved_platform_is_kept_with_explicit_empty_membership(tmp_path):
    def transform(tables):
        rewrite_table(tables, "stops.txt", lambda rows: rows.append(
            [FSY + ":unused", "Unused platform", "-37.80163", "144.9023", "0", FSY, ""]))

    path = tmp_path / "train.zip"
    snapshot = write_train_feed(path, transform)
    snapshot["location_counts"]["2"] += 1
    snapshot["platform_counts"]["2"] += 1
    result = inspect(path, snapshot)
    assert result["stations"][0]["boarding_platforms"][-1]["fields"]["stop_id"] == FSY + ":unused"
    unused = next(item for item in result["stop_times"]["selected_platforms"] if item["stop_id"].endswith(":unused"))
    assert unused["source_trip_records"] == unused["active_trip_records"] == 0
    assert unused["source_trip_ids_sha256"] == hashlib.sha256(b"[]").hexdigest()


def test_absent_passenger_columns_are_not_reported_as_explicit_blanks(tmp_path):
    def transform(tables):
        rewrite_table(tables, "stop_times.txt", lambda rows: [row.__delitem__(slice(5, 7)) for row in rows])

    path = tmp_path / "train.zip"
    snapshot = write_train_feed(path, transform)
    result = inspect(path, snapshot)
    assert result["stop_times"]["passenger_action_columns_present"] == []
    assert result["stop_times"]["pickup_type_counts"] == {}
    assert result["stop_times"]["active_drop_off_type_counts"] == {}


def test_unresolved_clocks_are_reported_without_timetable_certification(tmp_path):
    path = tmp_path / "train.zip"
    snapshot = write_train_feed(path, lambda tables: rewrite_table(
        tables, "stop_times.txt", lambda rows: rows[3].__setitem__(1, "")))
    result = inspect(path, snapshot)
    assert result["stop_times"]["rows_with_unresolved_times"] == 1
    assert result["stop_times"]["active_rows_with_unresolved_times"] == 1
    assert result["review_required"]["semantics_validated"] is False
