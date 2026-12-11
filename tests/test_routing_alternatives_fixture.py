"""Synthetic alternatives must vary the offered trips without moving their clocks."""
from __future__ import annotations

import csv
import hashlib
import importlib
from io import StringIO
from pathlib import Path
from zipfile import ZipFile

import pytest


SCENARIOS = {
    "tight": (60, 120, 150),
    "tight_retry": (120, 150),
    "valid": (61, 120),
    "none": (59, 60),
    "none_retry": (59,),
    "native_skip": (59, 120),
}
FAMILIES = {"mixed": ("2026-10-13", "25"), "same_day": ("2026-10-14", "01")}
CLOCKS = {
    59: ("01:22:06", "01:27:06", 91326),
    60: ("01:22:07", "01:27:07", 91327),
    61: ("01:22:08", "01:27:08", 91328),
    120: ("01:23:07", "01:28:07", 91387),
    150: ("01:23:37", "01:28:37", 91417),
}


@pytest.fixture
def fixture(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    return importlib.import_module("routing_alternatives_fixture")


def rows(raw):
    return list(csv.DictReader(StringIO(raw.decode("utf-8"))))


def case(fixture, name):
    return next(c for c in fixture.CASES if c["id"] == name)


@pytest.mark.parametrize("family", FAMILIES)
@pytest.mark.parametrize("scenario", SCENARIOS)
def test_clocks_and_service_identities(fixture, tmp_path, family, scenario):
    day, hour = FAMILIES[family]
    key = f"{family}_{scenario}"
    gaps = SCENARIOS[scenario]
    source = tmp_path / "source.zip"
    fixture.write_gtfs(source, case(fixture, key))
    original = source.read_bytes()
    projected, ledger = fixture.prepare_projection(source, case_id=key)
    assert source.read_bytes() == original
    assert ledger == fixture.expected_ledger(key)
    assert ledger["original_source_unchanged"] is True and ledger["production_ready"] is False
    assert ledger["source_sha256"] == hashlib.sha256(original).hexdigest()
    assert ledger["anchor_date"] == "2026-10-13" and ledger["timezone"] == "Australia/Melbourne"
    assert ledger["coverage"]["queries"][0]["required_service_dates"] == ["2026-10-13", "2026-10-14"]
    with ZipFile(source) as archive:
        source_trips = rows(archive.read("trips.txt"))
        times = rows(archive.read("stop_times.txt"))
        assert set(archive.namelist()) == set(projected) and "transfers.txt" not in projected
    assert [row["trip_id"] for row in source_trips] == ["INTERSTOP_AB", *(f"INTERSTOP_BC_{g}" for g in gaps)]
    assert {row["route_id"] for row in source_trips[1:]} == {"INTERSTOP_ROUTE_BC"}
    assert {row["service_id"] for row in source_trips[1:]} == {"INTERSTOP_SECOND"}
    expected = [f"{hour}:05:00", f"{hour}:10:00", *(t for g in gaps for t in CLOCKS[g][:2])]
    for field in ("arrival_time", "departure_time"):
        assert [r[field] for r in times] == expected
        assert [r[field] for r in rows(projected["stop_times.txt"])] == ["25" + t[2:] for t in expected]
    first, *rides = [r for r in ledger["instances"] if r["active"]]
    assert first["original_service_date"] == day
    assert first["projected_departures"] == [90300, 90600]
    assert len(ledger["instances"]) == 4 * (1 + len(gaps))
    for ride, gap in zip(rides, gaps, strict=True):
        departure, arrival, seconds = CLOCKS[gap]
        assert ride["projected_trip_id"] == f"HRP_20261014_INTERSTOP_BC_{gap}"
        assert ride["original_service_date"] == "2026-10-14"
        assert ride["original_stop_ids"] == ["INTERSTOP_B_OUT", "INTERSTOP_C"]
        assert ride["civil_departures"] == ["2026-10-14T" + departure, "2026-10-14T" + arrival]
        assert ride["projected_departures"] == ride["projected_arrivals"] == [seconds, seconds + 300]
        assert seconds - first["projected_arrivals"][1] - 667 == gap


@pytest.mark.parametrize("family", FAMILIES)
@pytest.mark.parametrize("name", ["tight", "none"])
def test_retry_only_removes_the_refused_departure(fixture, tmp_path, family, name):
    key = f"{family}_{name}"
    before, after = [], []
    for target, label in ((before, key), (after, key + "_retry")):
        source = tmp_path / (label + ".zip")
        fixture.write_gtfs(source, case(fixture, label))
        target.append(fixture.gtfs_tables(case(fixture, label)))
        target.append(fixture.prepare_projection(source, case_id=label)[0])
    for full, retry in zip(before, after, strict=True):
        for table in full:
            if table in ("trips.txt", "stop_times.txt"):
                kept = [row for row in rows(full[table]) if not row["trip_id"].endswith("_BC_60")]
                assert len(rows(full[table])) - len(kept) == (1 if table == "trips.txt" else 2)
                assert kept == rows(retry[table])
            elif table == "feed_info.txt":
                assert retry[table] == full[table].replace(key.encode(), (key + "_retry").encode())
            else:
                assert retry[table] == full[table]


def test_complete_inventory_is_reproducible(fixture, tmp_path):
    keys = [f"{family}_{scenario}" for family in FAMILIES for scenario in SCENARIOS]
    assert fixture.CASES == tuple({"id": key, "family": "alternatives", "projection_key": key,
                                  "civil_departure": "2026-10-14T01:00:00"} for key in keys)
    assert list(fixture.SOURCE_ZIP_SHA256) == keys
    names = tuple(f"{kind}-{key}.gtfs.zip" for key in keys for kind in ("source", "projected"))
    sidecar = "alternatives-projections.json"
    first, second = tmp_path / "a", tmp_path / "b"
    first.mkdir()
    second.mkdir()
    assert fixture.write_fixtures(first) == fixture.write_fixtures(second) == (*names, sidecar)
    assert {p.name: p.read_bytes() for p in first.iterdir()} == {p.name: p.read_bytes() for p in second.iterdir()}
    raw = (first / sidecar).read_bytes()
    assert hashlib.sha256(raw).hexdigest() == "2c73b501791986bf7c754b5b851975a43f54dcbc81fa7578cf14cf37c49e6d95"
    ledger = fixture.read_sidecar(first)
    assert fixture.sidecar_bytes(ledger) == raw
    for key in keys:
        for kind in ("source", "projected"):
            archive = first / f"{kind}-{key}.gtfs.zip"
            assert hashlib.sha256(archive.read_bytes()).hexdigest() == ledger[key][kind + "_sha256"]
            with ZipFile(archive) as z:
                tables = {name: hashlib.sha256(z.read(name)).hexdigest() for name in z.namelist()}
                assert tables == ledger[key][kind + "_table_sha256"]


@pytest.mark.parametrize("field,value", [
    ("id", "mixed_gap_60"), ("id", True), ("family", "boarding_boundary"),
    ("projection_key", "mixed_none"), ("civil_departure", "2026-10-14T01:01:00"),
])
def test_invalid_case_cannot_write_archive(fixture, tmp_path, field, value):
    with pytest.raises(ValueError):
        fixture.write_gtfs(tmp_path / "unknown.zip", {**fixture.CASES[0], field: value})
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("mutation", ["swap", "wrong_family", "clock", "container", "truncate", "oversize"])
def test_unreviewed_archive_rejected_before_projection(fixture, tmp_path, mutation):
    source, output = tmp_path / "source.zip", tmp_path / "projected.zip"
    fixture.write_gtfs(source, fixture.CASES[0])
    key, kind = "mixed_tight", "alternatives"
    if mutation == "swap":
        key = "mixed_tight_retry"
    elif mutation == "wrong_family":
        kind = "boarding_boundary"
    elif mutation == "clock":
        tables = fixture.gtfs_tables(fixture.CASES[0])
        tables["stop_times.txt"] = tables["stop_times.txt"].replace(b"01:23:37", b"01:23:36")
        source.write_bytes(fixture.projected_zip_bytes(tables))
    elif mutation == "container":
        with ZipFile(source, "a") as archive:
            archive.comment = b"unexpected"
    elif mutation == "truncate":
        source.write_bytes(source.read_bytes()[:-1])
    else:
        source.write_bytes(b"0" * 1_000_001)
    with pytest.raises(ValueError):
        fixture.project_fixture(source, output, case_id=key, fixture_kind=kind)
    assert not output.exists()


def test_changed_generator_cannot_repin_its_own_trips(fixture, monkeypatch):
    monkeypatch.setitem(fixture._CASES, "mixed_tight", ("mixed", (60, 150)))
    with pytest.raises(ValueError, match="generator differs"):
        fixture.expected_ledger("mixed_tight")


@pytest.mark.parametrize("field", ["source_name", "projected_name", "case_id", "key"])
def test_cannot_redirect_output(fixture, tmp_path, monkeypatch, field):
    monkeypatch.setitem(fixture.SOURCE_FIXTURES[0], field, "../other")
    with pytest.raises(ValueError, match="inventory"):
        fixture.write_fixtures(tmp_path)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("name", ["source-mixed_tight.gtfs.zip", "projected-same_day_native_skip.gtfs.zip",
                                  "alternatives-projections.json"])
def test_no_overwrite(fixture, tmp_path, name):
    path = tmp_path / name
    path.write_bytes(b"keep")
    with pytest.raises(FileExistsError):
        fixture.write_fixtures(tmp_path)
    assert path.read_bytes() == b"keep"


@pytest.mark.parametrize("mutation", ["append", "truncate", "change", "duplicate"])
def test_sidecar_accepts_only_canonical_bytes(fixture, tmp_path, mutation):
    fixture.write_fixtures(tmp_path)
    path = tmp_path / fixture.SIDECAR_NAME
    raw = path.read_bytes()
    invalid = {
        "append": raw + b" ",
        "truncate": raw[:-1],
        "change": raw.replace(b"91387", b"91388"),
        "duplicate": b'{"mixed_tight": {},' + raw[1:],
    }
    path.write_bytes(invalid[mutation])
    with pytest.raises(ValueError, match="sidecar"):
        fixture.read_sidecar(tmp_path)
