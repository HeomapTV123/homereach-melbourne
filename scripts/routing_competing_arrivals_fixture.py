"""Six fictional timetables isolating a one-second difference in final arrival.

Each uses the two-feeder recovery timetable. Only the terminal time on
INTERSTOP_BC_150 varies, leaving all departure and transfer times unchanged.
"""
from __future__ import annotations

from pathlib import Path

import routing_interstop_transfer_fixture as interstop
import routing_mixed_feasibility_fixture as mixed
import routing_service_day_projection as projection


FIXTURE_ID = "homereach_competing_arrivals_v1"
PROJECTION_ID = "homereach_competing_arrivals_projection_v1"
FIXTURE_KIND = "competing_arrivals"
SIDECAR_NAME = "competing-arrivals-projections.json"
CIVIL_DEPARTURE = mixed.CIVIL_DEPARTURE
sidecar_bytes = interstop.sidecar_bytes
_require = interstop._require

# The 01:23:07 bus reaches C at 01:28:07. The 01:23:37 bus takes
# 269, 270 or 271 seconds to test both sides of an arrival tie.
_CASES = {f"{family}_{label}": (family + "_recover", duration)
          for family in ("mixed", "same_day")
          for label, duration in (("faster", 269), ("tied", 270), ("slower", 271))}
SOURCE_ZIP_SHA256 = {
    "mixed_faster": "54a747d04c86e5d9149bdcd5259d19d8728d6f92a0e54806d24f52960a40e37b",
    "mixed_tied": "5caa7e41349e95a5f87e39520eee6381d3145a141822bc3db75b16fb47b10d52",
    "mixed_slower": "64d2235d05bd2e124d1828f134268d762208f0655f885c15cb419ecdae9232f7",
    "same_day_faster": "5f8c9ac26ba3a5720754c808f6e256d356d64f17e6a91d9021148ba98a106ae5",
    "same_day_tied": "a7fe2cfd182f3ea91a2dca4b22c64a696ac4eeb63df7e95095cd32dbd39a21c9",
    "same_day_slower": "8e69234201b5693a3becb47954ffe85a993436084c2a2cf91274362305b017c5",
}


def _case(key):
    return {"id": key, "family": FIXTURE_KIND, "civil_departure": CIVIL_DEPARTURE, "projection_key": key}


def _files(key):
    return {"key": key, "fixture_kind": FIXTURE_KIND, "case_id": key,
            "source_name": f"source-{key}.gtfs.zip", "projected_name": f"projected-{key}.gtfs.zip"}


CASES = tuple(_case(key) for key in _CASES)
SOURCE_FIXTURES = tuple(_files(key) for key in _CASES)


def _version(tables, version):
    feed, = projection._rows(tables["feed_info.txt"])
    feed["feed_version"] = version
    tables["feed_info.txt"] = projection._csv_like(tables["feed_info.txt"], [feed])


def _source(key):
    _require(type(key) is str and key in _CASES, "Unknown competing arrivals case.")
    template, duration = _CASES[key]
    tables = mixed.gtfs_tables(mixed._case(template))
    mixed._source_bytes(tables, template)  # Verify the untouched template against its own pin.
    times = projection._rows(tables["stop_times.txt"])
    boarding, terminal = [row for row in times if row["trip_id"] == "INTERSTOP_BC_150"]
    arrival = projection._clock(projection._seconds(boarding["departure_time"]) + duration)
    terminal.update(arrival_time=arrival, departure_time=arrival)
    tables["stop_times.txt"] = projection._csv_like(tables["stop_times.txt"], times)
    _version(tables, FIXTURE_ID + "-" + key)
    return tables


def _archives(key):
    tables = _source(key)
    original = interstop.projected_zip_bytes(tables)
    _require(interstop._digest(original) == SOURCE_ZIP_SHA256[key],
             "Competing arrivals generator differs from its reviewed source ZIP.")
    # The frozen projector checks the template's trip count and date axis.
    # Replace its template metadata and bind the resulting feed to this case.
    template, _ = _CASES[key]
    projected, ledger = mixed._project(template, tables, original)
    _version(projected, PROJECTION_ID + "-" + key)
    derived = interstop.projected_zip_bytes(projected)
    ledger.update(case_id=key, projection_id=PROJECTION_ID, fixture_kind=FIXTURE_KIND,
                  coverage=interstop._coverage(key), projected_sha256=interstop._digest(derived),
                  projected_table_sha256=interstop._table_hashes(projected))
    return original, derived, ledger


def expected_ledger(key: str) -> dict:
    """Reconstruct the service-date ledger independently of the staged files."""
    return _archives(key)[2]


def _inventory(work):
    _require(work.is_dir() and not work.is_symlink(), "Expected a regular competing arrivals workspace.")
    _require(CASES == tuple(_case(key) for key in _CASES)
             and SOURCE_FIXTURES == tuple(_files(key) for key in _CASES),
             "Changed competing arrivals input inventory.")
    files, ledgers = {}, {}
    for item in SOURCE_FIXTURES:
        key = item["key"]
        source, projected, ledgers[key] = _archives(key)
        files[item["source_name"]] = source
        files[item["projected_name"]] = projected
    files[SIDECAR_NAME] = sidecar_bytes(ledgers)
    return files, ledgers


def write_fixtures(work: Path) -> tuple[str, ...]:
    """Stage the original and projected feeds and their shared ledger exactly once."""
    work = Path(work)
    files, _ = _inventory(work)
    for name, raw in files.items():
        with (work / name).open("xb") as handle:
            handle.write(raw)
    return tuple(files)


def verify_inputs(work: Path) -> dict:
    """Check every archive and the complete sidecar byte for byte before loading R5."""
    work = Path(work)
    files, ledgers = _inventory(work)
    for name, expected in files.items():
        path = work / name
        _require(path.is_file() and not path.is_symlink(), "Missing or irregular fixture: " + name)
        with path.open("rb") as handle:
            _require(handle.read(len(expected) + 1) == expected, "Changed competing arrivals input: " + name)
    return ledgers
