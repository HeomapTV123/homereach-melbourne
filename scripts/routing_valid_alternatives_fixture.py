"""Eight synthetic timetables with two physically reachable onward buses.

Both feeders can make the 01:22:08 departure. Only the terminal clock
of the 01:23:07 bus varies, testing a full minute saved and both sides
of an arrival tie. Each timetable carries a distinct feed version.
"""
from __future__ import annotations

from pathlib import Path

from routing_competing_arrivals_fixture import _version
import routing_interstop_transfer_fixture as interstop
import routing_mixed_feasibility_fixture as mixed
import routing_service_day_projection as projection


FIXTURE_ID = "homereach_valid_alternatives_v1"
PROJECTION_ID = "homereach_valid_alternatives_projection_v1"
FIXTURE_KIND = "valid_alternatives"
SIDECAR_NAME = "valid-alternatives-projections.json"
CIVIL_DEPARTURE = mixed.CIVIL_DEPARTURE
sidecar_bytes = interstop.sidecar_bytes
_require = interstop._require

# The first bus takes 300 seconds to reach C at 01:27:08. The next
# leaves 59 seconds later. A 241-second ride therefore ties at C.
_RIDES = (("express", 181), ("faster", 240), ("tied", 241), ("slower", 242))
_CASES = {f"{family}_{label}": (family + "_valid", duration)
          for family in ("mixed", "same_day") for label, duration in _RIDES}
SOURCE_ZIP_SHA256 = {
    "mixed_express": "eb382e4f2092e9a8f3ec4cead69f862c20c1bfc1d83f01279ec2fd12e8956621",
    "mixed_faster": "c0d2c66c8a525e79547d79333a962b641d076e9c9ca01445b73ec3db58eb7e11",
    "mixed_tied": "e0b32b46d936a0b337ab62cae1fe60738dc0447164314b6bb6546220195d4882",
    "mixed_slower": "b9a37e853934babd62542045008e902603b2095497a434757b6902c4b16efea4",
    "same_day_express": "c7dc671e0ad7a2e5cc6b8b2360e3d8c303ba1c1f7902a3c10e6858530fb3b3cb",
    "same_day_faster": "26b87c89b9acce01bac80f9bca5a138cc2a9325f6a80494520222105f15fd89c",
    "same_day_tied": "79e127a36bd5445c13df5f09cdbea71f8aae6763a56b3ca15d9a9a6019e784fc",
    "same_day_slower": "1bd09dda9f2530dffee631fc359b888b0385592eb0f943805b91d4426a9b73be",
}


def _case(key):
    return {"id": key, "family": FIXTURE_KIND, "civil_departure": CIVIL_DEPARTURE, "projection_key": key}


def _files(key):
    return {"key": key, "fixture_kind": FIXTURE_KIND, "case_id": key,
            "source_name": f"source-{key}.gtfs.zip", "projected_name": f"projected-{key}.gtfs.zip"}


CASES = tuple(_case(key) for key in _CASES)
SOURCE_FIXTURES = tuple(_files(key) for key in _CASES)


def _source(key):
    _require(type(key) is str and key in _CASES, "Unknown valid alternatives case.")
    template, duration = _CASES[key]
    tables = mixed.gtfs_tables(mixed._case(template))
    mixed._source_bytes(tables, template)  # Verify the untouched template against its own pin.
    times = projection._rows(tables["stop_times.txt"])
    boarding, terminal = [row for row in times if row["trip_id"] == "INTERSTOP_BC_120"]
    arrival = projection._clock(projection._seconds(boarding["departure_time"]) + duration)
    terminal.update(arrival_time=arrival, departure_time=arrival)
    tables["stop_times.txt"] = projection._csv_like(tables["stop_times.txt"], times)
    _version(tables, FIXTURE_ID + "-" + key)
    return tables


def _archives(key):
    tables = _source(key)
    original = interstop.projected_zip_bytes(tables)
    _require(interstop._digest(original) == SOURCE_ZIP_SHA256[key],
             "Valid alternatives generator differs from its reviewed source ZIP.")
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
    _require(work.is_dir() and not work.is_symlink(), "Expected a regular valid alternatives workspace.")
    _require(tuple(_CASES) == tuple(SOURCE_ZIP_SHA256)
             and CASES == tuple(_case(key) for key in _CASES)
             and SOURCE_FIXTURES == tuple(_files(key) for key in _CASES),
             "Changed valid alternatives input inventory.")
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
            _require(handle.read(len(expected) + 1) == expected, "Changed valid alternatives input: " + name)
    return ledgers
