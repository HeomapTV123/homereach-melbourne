"""Independently check the mixed transfer clocks, eligibility and input provenance."""
from __future__ import annotations

import csv
import hashlib
import importlib
from io import StringIO
from pathlib import Path
from zipfile import ZipFile

import pytest


FAMILIES = {"mixed": ("2026-10-13", "25"), "same_day": ("2026-10-14", "01")}
SCENARIOS = {"recover": (60, 120, 150), "exhausted": (58, 60), "valid": (61, 120)}
DEPARTURES = {
    58: ("01:22:05", "01:27:05", 91325),
    60: ("01:22:07", "01:27:07", 91327),
    61: ("01:22:08", "01:27:08", 91328),
    120: ("01:23:07", "01:28:07", 91387),
    150: ("01:23:37", "01:28:37", 91417),
}


@pytest.fixture
def fixture(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    return importlib.import_module("routing_mixed_feasibility_fixture")


def _rows(raw):
    return list(csv.DictReader(StringIO(raw.decode("utf-8"))))


def _digest(raw):
    return hashlib.sha256(raw).hexdigest()


@pytest.mark.parametrize("family", FAMILIES)
@pytest.mark.parametrize("scenario", SCENARIOS)
def test_source_and_projected_service_clocks(fixture, tmp_path, family, scenario):
    key = f"{family}_{scenario}"
    day, hour = FAMILIES[family]
    gaps = SCENARIOS[scenario]
    case = next(case for case in fixture.CASES if case["id"] == key)
    source = tmp_path / "source.zip"
    fixture.write_gtfs(source, case)
    original = source.read_bytes()
    projected, ledger = fixture.prepare_projection(source, case_id=key)
    assert original == source.read_bytes()
    assert ledger == fixture.expected_ledger(key)
    assert ledger["source_sha256"] == _digest(original) == fixture.SOURCE_ZIP_SHA256[key]
    assert ledger["original_source_unchanged"] is True and ledger["production_ready"] is False
    assert ledger["coverage"]["queries"][0]["required_service_dates"] == ["2026-10-13", "2026-10-14"]
    assert ledger["anchor_date"] == "2026-10-13" and ledger["timezone"] == "Australia/Melbourne"
    assert ledger["max_source_seconds"] == (90600 if family == "mixed" else DEPARTURES[gaps[-1]][2] + 300 - 86400)

    with ZipFile(source) as archive:
        assert len(archive.namelist()) == len(projected) == 8
        assert set(archive.namelist()) == set(projected) and "transfers.txt" not in projected
        source_trips = _rows(archive.read("trips.txt"))
        source_times = _rows(archive.read("stop_times.txt"))
        for table in ("agency.txt", "routes.txt", "stops.txt", "shapes.txt"):
            assert archive.read(table) == projected[table]
    ids = ["INTERSTOP_AB_EARLY", "INTERSTOP_AB_LATE", *(f"INTERSTOP_BC_{n}" for n in gaps)]
    assert [row["trip_id"] for row in source_trips] == ids
    assert [row["service_id"] for row in source_trips] == ["INTERSTOP_FIRST"] * 2 + ["INTERSTOP_SECOND"] * len(gaps)
    assert [row["route_id"] for row in source_trips] == ["INTERSTOP_ROUTE_AB"] * 2 + ["INTERSTOP_ROUTE_BC"] * len(gaps)
    assert [row["trip_id"] for row in source_times] == [name for name in ids for _ in range(2)]
    clocks = [hour + t for t in (":04:00", ":09:59", ":05:00", ":10:00")]
    clocks.extend(t for n in gaps for t in DEPARTURES[n][:2])
    for column in ("arrival_time", "departure_time"):
        assert [r[column] for r in source_times] == clocks
        assert [r[column] for r in _rows(projected["stop_times.txt"])] == ["25" + t[2:] for t in clocks]

    active = [row for row in ledger["instances"] if row["active"]]
    assert len(ledger["instances"]) == 4 * len(ids)
    assert [r["original_trip_id"] for r in active] == ids
    assert [r["original_service_date"] for r in active] == [day] * 2 + ["2026-10-14"] * len(gaps)
    assert [r["projected_trip_id"] for r in active] == [
        f'HRP_{d.replace("-", "")}_{name}' for d, name in zip([day] * 2 + ["2026-10-14"] * len(gaps), ids, strict=True)]
    assert [r["projected_trip_id"] for r in active] == [r["trip_id"] for r in _rows(projected["trips.txt"])]
    assert all(row["projected_trip_id"] is None for row in ledger["instances"] if not row["active"])
    scheduled = [[90240, 90599], [90300, 90600]]
    scheduled.extend([DEPARTURES[n][2], DEPARTURES[n][2] + 300] for n in gaps)
    for i, (row, times) in enumerate(zip(active, scheduled, strict=True)):
        assert row["projected_arrivals"] == row["projected_departures"] == times
        stops = ["INTERSTOP_A", "INTERSTOP_B_IN"] if i < 2 else ["INTERSTOP_B_OUT", "INTERSTOP_C"]
        assert row["original_stop_ids"] == stops
        assert row["civil_departures"] == ["2026-10-14T01" + t[2:] for t in clocks[2*i:2*i+2]]


@pytest.mark.parametrize("family", FAMILIES)
@pytest.mark.parametrize("scenario,first,early,late", [
    ("recover", 60, [60, 120, 150], [120, 150]),
    ("exhausted", 60, [60], []),
    ("valid", 61, [61, 120], [61, 120]),
])
def test_same_native_bus_but_distinct_physical_choices(fixture, family, scenario, first, early, late):
    rows = fixture.expected_ledger(f"{family}_{scenario}")["instances"]
    first_bus, next_bus, *onward = [r for r in rows if r["active"]]

    def feasible(ride, seconds):
        arrival = ride["projected_arrivals"][1]
        return [int(r["original_trip_id"].split("_")[-1]) for r in onward
                if r["projected_departures"][0] > arrival + seconds + 60]

    assert feasible(first_bus, 666)[0] == feasible(next_bus, 666)[0] == first
    assert feasible(first_bus, 667) == early
    assert feasible(next_bus, 667) == late


def test_stages_originals_only_and_reproduces_exact_archives_and_ledger(fixture, tmp_path):
    keys = [f"{f}_{s}" for f in FAMILIES for s in SCENARIOS]
    assert fixture.CASES == tuple({"id": k, "family": "mixed_feasibility", "projection_key": k,
                                   "civil_departure": "2026-10-14T01:00:00"} for k in keys)
    assert list(fixture.SOURCE_ZIP_SHA256) == keys
    names = tuple(f"{role}-{k}.gtfs.zip" for k in keys for role in ("source", "projected"))
    sidecar = "mixed-feasibility-projections.json"
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    assert fixture.write_fixtures(a) == fixture.write_fixtures(b) == (*names, sidecar)
    assert {p.name for p in a.iterdir()} == {*names, sidecar}
    assert {p.name: p.read_bytes() for p in a.iterdir()} == {p.name: p.read_bytes() for p in b.iterdir()}
    raw = (a / sidecar).read_bytes()
    assert _digest(raw) == "b4db8f8744dc67d4832b076b80c7e71e0d09e92e779d3d195e5c87d447ee11ec"
    ledgers = fixture.read_sidecar(a)
    assert fixture.sidecar_bytes(ledgers) == raw
    for key in keys:
        for role in ("source", "projected"):
            archive = a / f"{role}-{key}.gtfs.zip"
            assert _digest(archive.read_bytes()) == ledgers[key][role + "_sha256"]
            with ZipFile(archive) as z:
                assert {k: _digest(z.read(k)) for k in z.namelist()} == ledgers[key][role + "_table_sha256"]


@pytest.mark.parametrize("field,value", [("id", "mixed_tight"), ("id", True), ("family", "alternatives"),
                                         ("projection_key", "same_day_valid"), ("civil_departure", "01:00:00")])
def test_bad_case_fails_before_writing(fixture, tmp_path, field, value):
    with pytest.raises(ValueError):
        fixture.write_gtfs(tmp_path / "x.zip", {**fixture.CASES[0], field: value})
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("mutation", ["clock", "swap", "wrong_family", "container", "oversize", "truncate"])
def test_unreviewed_input_cannot_generate_a_projection(fixture, tmp_path, mutation):
    source, output = tmp_path / "s.zip", tmp_path / "p.zip"
    fixture.write_gtfs(source, fixture.CASES[0])
    key, kind = "mixed_recover", "mixed_feasibility"
    if mutation == "clock":
        tables = fixture.gtfs_tables(fixture.CASES[0])
        tables["stop_times.txt"] = tables["stop_times.txt"].replace(b"25:09:59", b"25:10:00")
        source.write_bytes(fixture.projected_zip_bytes(tables))
    elif mutation == "swap":
        key = "mixed_exhausted"
    elif mutation == "wrong_family":
        kind = "alternatives"
    elif mutation == "container":
        with ZipFile(source, "a") as archive:
            archive.comment = b"changed"
    elif mutation == "oversize":
        source.write_bytes(b"0" * 1_000_001)
    else:
        source.write_bytes(source.read_bytes()[:-1])
    with pytest.raises(ValueError):
        fixture.project_fixture(source, output, case_id=key, fixture_kind=kind)
    assert not output.exists()


def test_changed_generator_cannot_repin_its_own_schedule(fixture, monkeypatch):
    monkeypatch.setitem(fixture._CASES, "mixed_recover", ("mixed", (61, 120, 150)))
    with pytest.raises(ValueError, match="generator differs"):
        fixture.expected_ledger("mixed_recover")


@pytest.mark.parametrize("field", ["source_name", "projected_name", "case_id", "key", "fixture_kind"])
def test_cannot_redirect_output(fixture, tmp_path, monkeypatch, field):
    monkeypatch.setitem(fixture.SOURCE_FIXTURES[0], field, "../elsewhere")
    with pytest.raises(ValueError, match="inventory"):
        fixture.write_fixtures(tmp_path)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("name", ["source-mixed_recover.gtfs.zip", "projected-same_day_valid.gtfs.zip",
                                  "mixed-feasibility-projections.json"])
def test_no_overwrite(fixture, tmp_path, name):
    path = tmp_path / name
    path.write_bytes(b"original")
    with pytest.raises(FileExistsError):
        fixture.write_fixtures(tmp_path)
    assert path.read_bytes() == b"original"


@pytest.mark.parametrize("mutation", ["append", "truncate", "clock", "duplicate"])
def test_canonical_sidecar_only(fixture, tmp_path, mutation):
    fixture.write_fixtures(tmp_path)
    path = tmp_path / fixture.SIDECAR_NAME
    raw = path.read_bytes()
    invalid = {"append": raw + b" ", "truncate": raw[:-1], "clock": raw.replace(b"90599", b"90600"),
               "duplicate": b'{"mixed_recover": {},' + raw[1:]}
    assert raw != invalid[mutation]
    path.write_bytes(invalid[mutation])
    with pytest.raises(ValueError, match="sidecar"):
        fixture.read_sidecar(tmp_path)
