"""Three one-week GTFS feeds for comparing westbound buses with different final walks.

Only the calendars and feed versions differ. Even in each single-service
control the unused trip remains in the catalog and runs on Wednesday.
"""
from __future__ import annotations

from pathlib import Path

import routing_interstop_transfer_fixture as interstop


CASE_IDS = ("both", "local_only", "express_only")
SOURCE_ZIP_SHA256 = {
    "both": "607081ba72afa70fe6036dfe4bfcefadff8d26e14a37efcdb9d6fb6792a5fabd",
    "local_only": "4f27cf802d3f172d691a38e20b4945253a342d3b533ed86170e7bc6db317fa9e",
    "express_only": "35ce2ab19cce3a5eda9e1ffb52400902ab05179e5b1787d2ea0b603970b93979",
}
_TIMES = {
    "LOCAL": (("C", "08:04:00"), ("B_OUT", "08:07:00"), ("B_IN", "08:10:00")),
    "EXPRESS": (("C", "08:05:00"), ("A", "08:09:00")),
}
_LONGITUDES = ("0.0300000", "0.0240000", "0.0180000", "0.0120000", "0.0060000")


def _tables(key):
    """Reuse the four reviewed transit connectors and deterministic GTFS headers."""
    interstop._require(type(key) is str and key in CASE_IDS, "Unknown final walk case.")
    tables = interstop.gtfs_tables(interstop.CASES[0])

    def replace(name, rows):
        header = tables[name].decode("utf-8").splitlines()[0].split(",")
        tables[name] = interstop._csv(header, rows)

    replace("routes.txt", [(trip, "INTERSTOP", trip, "Fictional westbound bus", 3) for trip in _TIMES])
    replace("trips.txt", [(trip, trip, trip, "Fictional West", 0, trip) for trip in _TIMES])
    replace("stop_times.txt", [
        (trip, clock, clock, "INTERSTOP_" + stop, i, 0, 0, 1)
        for trip, times in _TIMES.items() for i, (stop, clock) in enumerate(times, 1)
    ])
    replace("shapes.txt", [
        (trip, "0.0180000", lon, i)
        for trip, shape in (("LOCAL", _LONGITUDES[:-1]), ("EXPRESS", _LONGITUDES))
        for i, lon in enumerate(shape, 1)
    ])
    calendar = []
    for trip in _TIMES:
        active = key in ("both", trip.lower() + "_only")
        calendar.append((trip, 0, int(active), int(not active), 0, 0, 0, 0, "20261012", "20261018"))
    replace("calendar.txt", calendar)
    replace("feed_info.txt", [("HomeReach fictional final walks", "https://example.invalid/final-walk",
                              "en", "20261012", "20261018", "homereach_final_walk_v1-" + key)])
    return tables


def archive(key: str) -> bytes:
    """Return only a byte-identical copy of one of the three reviewed feeds."""
    raw = interstop.projected_zip_bytes(_tables(key))
    interstop._require(interstop._digest(raw) == SOURCE_ZIP_SHA256[key],
                       "Final walk fixture differs from its reviewed archive.")
    return raw


def _inventory(work):
    interstop._require(work.is_dir() and not work.is_symlink(), "Expected a regular final walk workspace.")
    interstop._require(CASE_IDS == tuple(SOURCE_ZIP_SHA256), "Changed final walk inventory.")
    return {key + ".gtfs.zip": archive(key) for key in CASE_IDS}


def write_fixtures(work: Path) -> tuple[str, ...]:
    """Stage the original and both controls without overwriting existing paths."""
    work = Path(work)
    feeds = _inventory(work)
    for name, raw in feeds.items():
        with (work / name).open("xb") as handle:
            handle.write(raw)
    return tuple(feeds)


def verify_inputs(work: Path) -> None:
    """Check every byte before passing the timetables to R5."""
    work = Path(work)
    for name, expected in _inventory(work).items():
        path = work / name
        interstop._require(path.is_file() and not path.is_symlink(), "Missing or irregular feed: " + name)
        with path.open("rb") as handle:
            interstop._require(handle.read(len(expected) + 1) == expected, "Changed final walk feed: " + name)
