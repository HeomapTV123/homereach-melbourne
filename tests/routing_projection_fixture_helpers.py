"""Shared archive assertions for the bounded timetable-projection fixtures."""
from copy import deepcopy
import csv
import hashlib
from io import StringIO
from zipfile import ZipFile


def _rows(raw):
    return list(csv.DictReader(StringIO(raw.decode("utf-8"))))


def _digest(raw):
    return hashlib.sha256(raw).hexdigest()


def service_seconds(clock):
    """Parse ordinary or extended-hour fixture clocks without importing runtime code."""
    hours, minutes, seconds = map(int, clock.split(":"))
    return 3600 * hours + 60 * minutes + seconds


def read_fixture_tables(path, *, members):
    """Check exact ZIP order and stable metadata, then retain raw and parsed tables."""
    with ZipFile(path) as archive:
        assert tuple(archive.namelist()) == members
        assert all(item.date_time == (2026, 1, 1, 0, 0, 0) and item.compress_type == 0
                   for item in archive.infolist())
        raw = {name: archive.read(name) for name in members}
    return raw, {name: _rows(content) for name, content in raw.items()}


def assert_projection_archives(fixture, root, key, ledger, tables, previous, *,
                               feed_prefix, source_clocks):
    """Check both ZIPs against the original tables and independently declared clocks."""
    for role in ("source", "projected"):
        archive = root / f"{role}-{key}.gtfs.zip"
        assert _digest(archive.read_bytes()) == ledger[role + "_sha256"]
        with ZipFile(archive) as zipped:
            names = zipped.namelist()
            assert len(names) == len(tables) and set(names) == set(tables)
            hashes = {name: _digest(zipped.read(name)) for name in names}
            assert hashes == ledger[role + "_table_sha256"]
            assert {name for name in hashes if hashes[name] != previous[role + "_table_sha256"][name]} == {
                "feed_info.txt", "stop_times.txt"}
            feed, = _rows(zipped.read("feed_info.txt"))
            expected_prefix = feed_prefix + ("_projection" if role == "projected" else "")
            assert feed["feed_version"] == f"{expected_prefix}_v1-{key}"
            times = _rows(zipped.read("stop_times.txt"))
            if role == "source":
                assert ledger["source_sha256"] == fixture.SOURCE_ZIP_SHA256[key]
                unchanged = _rows(tables["stop_times.txt"])
                unchanged[-1].update(arrival_time=source_clocks[-1], departure_time=source_clocks[-1])
                assert times == unchanged
            clocks = ["25" + clock[2:] for clock in source_clocks] if role == "projected" else source_clocks
            for field in ("arrival_time", "departure_time"):
                assert [row[field] for row in times] == clocks


def assert_terminal_clock_update(instances, previous_instances, *, trip_id, final_clock, projected_seconds):
    """Require every instance to match its original except the declared terminal clock."""
    for current, original in zip(instances, previous_instances, strict=True):
        expected = deepcopy(original)
        if expected["original_trip_id"] == trip_id:
            for name in ("arrivals", "departures"):
                original_clocks = expected["original_" + name]
                civil_clocks = expected["civil_" + name]
                original_clocks[1] = projected_seconds - 86400
                civil_clocks[1] = expected["original_service_date"] + "T" + final_clock
                if expected["active"]:
                    expected["projected_" + name][1] = projected_seconds
        assert current == expected


def assert_reproducible_inventory(fixture, root, *, family, keys, filenames, sidecar, source_count,
                                 sidecar_sha256):
    """Preserve exact case order, all output bytes, and the independently pinned sidecar."""
    assert fixture.CASES == tuple({"id": key, "family": family, "projection_key": key,
                                   "civil_departure": "2026-10-14T01:00:00"} for key in keys)
    assert tuple(fixture.SOURCE_ZIP_SHA256) == keys
    assert len(set(fixture.SOURCE_ZIP_SHA256.values())) == source_count
    first, second = root / "one", root / "two"
    first.mkdir()
    second.mkdir()
    assert fixture.write_fixtures(first) == fixture.write_fixtures(second) == filenames
    assert {path.name for path in first.iterdir()} == set(filenames)
    assert all((first / name).read_bytes() == (second / name).read_bytes() for name in filenames)
    ledgers = fixture.verify_inputs(first)
    assert tuple(ledgers) == keys
    raw = (first / sidecar).read_bytes()
    assert fixture.sidecar_bytes(ledgers) == raw
    assert _digest(raw) == sidecar_sha256
