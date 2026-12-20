"""Explicit regular/no-service stop permissions on the frozen transfer schedules.

Only pickup/drop-off fields and feed-version labels differ from the accepted
transfer-position fixtures. All dates, clocks, stop/trip identities and complete
shapes are retained. Conditional GTFS permissions are outside this checkpoint.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

import routing_transfer_positions_fixture as prior


FIXTURE_ID = "homereach_stop_permissions_v1"
PROJECTION_ID = "homereach_stop_permissions_projection_v1"
FIXTURE_KIND = "stop_permissions"
SIDECAR_NAME = "stop-permissions-projections.json"
ANCHOR_DATE, TIMEZONE = "2026-10-13", "Australia/Melbourne"
SOURCE_DATES = ("2026-10-12", "2026-10-13", "2026-10-14", "2026-10-15")
CIVIL_DEPARTURE = "2026-10-14T01:00:00"
ORIGIN = (.0061, .018)
QUERY_WINDOW_SECONDS, MAX_TRIP_DURATION_MINUTES = 360, 40
MAX_WALKING_SECONDS, MAX_PUBLIC_TRANSPORT_RIDES = 1200, 2
ACCESS_SEARCH_SECONDS, EGRESS_SEARCH_SECONDS = 300, 420
MAX_SOURCE_SECONDS = 93_060
FAMILIES = ("mixed", "same_day")
VARIANTS = ("open", "no_first_pickup", "no_first_dropoff", "no_onward_pickup",
            "no_D_alight", "no_C_alight", "no_final_alight", "unrelated_rules")
DESTINATION_LONGITUDES = (.027270, .027270, .027270, .027270, .027266, .027275, .027270, .027270)
CASE_IDS = tuple(f"{family}_{variant}" for family in FAMILIES for variant in VARIANTS)
# Complete position vectors: feeder pickup/drop-off, onward pickup/drop-off.
PERMISSIONS = {
    "open": (("0", "0", "0", "0"), ("0", "0", "0", "0"), ("0", "0", "0", "0"), ("0", "0", "0", "0")),
    "no_first_pickup": (("0", "1", "0", "0"), ("0", "0", "0", "0"), ("0", "0", "0", "0"), ("0", "0", "0", "0")),
    "no_first_dropoff": (("0", "0", "0", "0"), ("0", "0", "1", "0"), ("0", "0", "0", "0"), ("0", "0", "0", "0")),
    "no_onward_pickup": (("0", "0", "0", "0"), ("0", "0", "0", "0"), ("0", "1", "0", "0"), ("0", "0", "0", "0")),
    "no_D_alight": (("0", "0", "0", "0"), ("0", "0", "0", "0"), ("0", "0", "1", "0"), ("0", "0", "1", "0")),
    "no_C_alight": (("0", "0", "0", "0"), ("0", "0", "0", "0"), ("0", "0", "0", "0"), ("0", "0", "0", "1")),
    "no_final_alight": (("0", "0", "0", "0"), ("0", "0", "0", "0"), ("0", "0", "0", "0"), ("0", "0", "1", "1")),
    "unrelated_rules": (("1", "0", "1", "1"), ("1", "1", "0", "1"), ("1", "0", "1", "1"), ("1", "1", "0", "0")),
}
SOURCE_ZIP_SHA256 = {
    "mixed_open": "fc5156e15fecf76d1a5173faea658aac03db9883683639e1d30da9eb098b92af",
    "mixed_no_first_pickup": "581bcb70495785db3fee744c7889598962ad28c5d63fe30fa06993f5c51f27a3",
    "mixed_no_first_dropoff": "aa73c7b45463986868e7c89b72de337d9d56381de9b6853c58dd2b810b29e51d",
    "mixed_no_onward_pickup": "9a015f6e8fa6d2c16ee27f3fc39a04f4469d7223378774d5a9607cf836a25e4a",
    "mixed_no_D_alight": "9de5fd91c68475682438028042fe7edc33b5f23f1b34ecd3a80150ecb24d0551",
    "mixed_no_C_alight": "de59eb1ace42c38d83c12ab8de5ed287bcd539cca441373892baa9baa3940b1e",
    "mixed_no_final_alight": "df7033e182e688b2a00382a1da4bd9a6f8f6edd72c6071ac02426dff5308e15e",
    "mixed_unrelated_rules": "cd2add7643336a66851dee49e888f6e71264786d60055291985d86a52f047166",
    "same_day_open": "0cdd2f64d133b218679477fd6531b65e6c07afd8486623197eeab61f058939c6",
    "same_day_no_first_pickup": "3dff43331cfa39b66a0f11c5caa9b5c2b04de3e12dbe78d954438007b159e832",
    "same_day_no_first_dropoff": "a5403bc2d96eb9bcd6c92319bbdd0be19f5470cd12ae2f6192c6446c5d3b6821",
    "same_day_no_onward_pickup": "e97cec577b04685f6090ba3b6fe174f79b4c6a033b40f5464cd700f6f67d0719",
    "same_day_no_D_alight": "c8bdc3a600fddf616e44a132f4a3d48ec7dd8355134016174ce0bbd762875692",
    "same_day_no_C_alight": "550d759bbdfede04fb31cc1da2f8ef3c3c1dfec028750b0912e3d16a2aff38ca",
    "same_day_no_final_alight": "f8b5225da5c86732fc5265873cbc492f67bf0bcd83b061aa6c0b86498dd0db30",
    "same_day_unrelated_rules": "f1c933a151b4a53d964b0b7252e846855f17d853ed982177de2a07b4d7a449ec",
}
sidecar_bytes, request_spec, _require = prior.sidecar_bytes, prior.request_spec, prior._require
projection, interstop = prior.projection, prior.interstop


def _case(key):
    _require(type(key) is str and key in CASE_IDS, "Unknown stop-permissions case.")
    family = next(family for family in FAMILIES if key.startswith(family + "_"))
    variant = key[len(family) + 1:]
    return dict(id=key, family=family, permission_variant=variant,
                civil_departure=CIVIL_DEPARTURE, projection_key=key)


def _files(key):
    return dict(key=key, fixture_kind=FIXTURE_KIND, case_id=key,
                source_name=f"stop-permissions-source-{key}.gtfs.zip",
                projected_name=f"stop-permissions-projected-{key}.gtfs.zip")


def _query_cases():
    destinations = dict(zip(VARIANTS, DESTINATION_LONGITUDES, strict=True))
    return tuple(dict(_case(key), destination_lon=destinations[_case(key)["permission_variant"]])
                 for key in CASE_IDS)


CASES = tuple(_case(key) for key in CASE_IDS)
SOURCE_FIXTURES = tuple(_files(key) for key in CASE_IDS)
QUERY_CASES = _query_cases()


def _permission_vectors(variant):
    vectors = PERMISSIONS[variant]
    _require(type(vectors) is tuple and len(vectors) == 4,
             "Expected four complete stop-permission vectors.")
    for vector in vectors:
        _require(type(vector) is tuple and len(vector) == 4,
                 "Expected four positions in every stop-permission vector.")
        _require(all(type(value) is str and value in ("0", "1") for value in vector),
                 "Stop permissions must be explicit canonical GTFS strings 0 or 1.")
    return vectors


def _validate_permissions(rows):
    _require(bool(rows), "Expected nonempty stop-permission rows.")
    for row in rows:
        for field in ("pickup_type", "drop_off_type"):
            value = row.get(field)
            _require(type(value) is str and value in ("0", "1"),
                     "Stop permissions must be explicit canonical GTFS strings 0 or 1.")


def _source(key):
    case = _case(key)
    # Bytes are immutable, and the mapping is copied before replacing any table.
    tables = prior._source(case["family"]).copy()
    original = interstop.projected_zip_bytes(tables)
    _require(hashlib.sha256(original).hexdigest() == prior.SOURCE_ZIP_SHA256[case["family"]],
             "The frozen transfer-positions source basis changed.")
    feeder_pickup, feeder_dropoff, onward_pickup, onward_dropoff = _permission_vectors(case["permission_variant"])
    times = projection._rows(tables["stop_times.txt"])
    for row in times:
        position = int(row["stop_sequence"]) - 1
        onward = row["trip_id"] == "INTERSTOP_POSITION_ONWARD"
        row["pickup_type"] = (onward_pickup if onward else feeder_pickup)[position]
        row["drop_off_type"] = (onward_dropoff if onward else feeder_dropoff)[position]
    _validate_permissions(times)
    header = tables["stop_times.txt"].split(b"\n", 1)[0].split(b",")
    header.extend(field for field in (b"pickup_type", b"drop_off_type") if field not in header)
    tables["stop_times.txt"] = projection._csv_like(b",".join(header) + b"\n", times)
    feed, = projection._rows(tables["feed_info.txt"])
    tables["feed_info.txt"] = projection._csv_like(tables["feed_info.txt"], [dict(feed, feed_version=FIXTURE_ID + "-" + key)])
    return tables


def _verify_projected_permissions(source_rows, instances, projected_rows):
    expected = {
        (instance["projected_trip_id"], row["stop_sequence"]): (row["pickup_type"], row["drop_off_type"])
        for instance in instances if instance["active"]
        for row in source_rows if row["trip_id"] == instance["original_trip_id"]
    }
    observed = {(row.get("trip_id"), row.get("stop_sequence")): (row["pickup_type"], row["drop_off_type"])
                for row in projected_rows}
    _require(len(projected_rows) == len(observed) == len(expected) and observed == expected,
             "Changed projected stop permissions or their trip/position bindings.")


def _archives(key):
    case = _case(key)
    _require((projection.ANCHOR_DATE, projection.TIMEZONE, projection.SOURCE_DATES,
              projection.MAX_SOURCE_SECONDS) == (ANCHOR_DATE, TIMEZONE, SOURCE_DATES, 118_020),
             "The frozen calendar projection axis changed.")
    tables = _source(key)
    source_rows = projection._rows(tables["stop_times.txt"])
    _validate_permissions(source_rows)
    original = interstop.projected_zip_bytes(tables)
    _require(hashlib.sha256(original).hexdigest() == SOURCE_ZIP_SHA256[key],
             "Stop-permissions generator differs from its reviewed source ZIP.")
    decisions, calendars = projection._calendar_projection(tables)
    instances, trips, times = projection._trip_projection(tables, decisions)
    _validate_permissions(times)
    _verify_projected_permissions(source_rows, instances, times)
    projected = tables.copy()
    feed, = projection._rows(tables["feed_info.txt"])
    replacements = {"calendar.txt": calendars, "trips.txt": trips, "stop_times.txt": times,
                    "feed_info.txt": [dict(feed, feed_start_date="20261013", feed_end_date="20261013",
                                           feed_version=PROJECTION_ID + "-" + key)]}
    projected.update({name: projection._csv_like(tables[name], rows) for name, rows in replacements.items()})
    derived = interstop.projected_zip_bytes(projected)
    ledger = prior.expected_ledger(case["family"])
    _require(ledger["calendar_decisions"] == decisions and ledger["instances"] == instances,
             "Stop permissions changed the frozen calendar or trip-instance ledger.")
    coverage = ledger["coverage"]
    coverage["queries"] = [dict(coverage["queries"][0], id=key)]
    ledger.update(projection_id=PROJECTION_ID, fixture_kind=FIXTURE_KIND, case_id=key)
    for role, raw, members in (("source", original, tables), ("projected", derived, projected)):
        ledger[role + "_sha256"] = hashlib.sha256(raw).hexdigest()
        ledger[role + "_table_sha256"] = interstop._table_hashes(members)
    return original, derived, ledger


def _validate_inventory():
    _require(FAMILIES == ("mixed", "same_day") and VARIANTS == (
        "open", "no_first_pickup", "no_first_dropoff", "no_onward_pickup",
        "no_D_alight", "no_C_alight", "no_final_alight", "unrelated_rules")
        and CASE_IDS == tuple(f"{family}_{variant}" for family in FAMILIES for variant in VARIANTS)
        and tuple(PERMISSIONS) == VARIANTS and tuple(SOURCE_ZIP_SHA256) == CASE_IDS
        and CASES == tuple(_case(key) for key in CASE_IDS)
        and SOURCE_FIXTURES == tuple(_files(key) for key in CASE_IDS)
        and DESTINATION_LONGITUDES == (.027270, .027270, .027270, .027270, .027266, .027275, .027270, .027270)
        and QUERY_CASES == _query_cases() and ORIGIN == (.0061, .018)
        and (ANCHOR_DATE, TIMEZONE, SOURCE_DATES, CIVIL_DEPARTURE) == (
            "2026-10-13", "Australia/Melbourne", ("2026-10-12", "2026-10-13", "2026-10-14", "2026-10-15"),
            "2026-10-14T01:00:00")
        and (FIXTURE_ID, PROJECTION_ID, FIXTURE_KIND, SIDECAR_NAME) == (
            "homereach_stop_permissions_v1", "homereach_stop_permissions_projection_v1",
            "stop_permissions", "stop-permissions-projections.json")
        and (QUERY_WINDOW_SECONDS, MAX_TRIP_DURATION_MINUTES, MAX_WALKING_SECONDS,
             MAX_PUBLIC_TRANSPORT_RIDES, ACCESS_SEARCH_SECONDS, EGRESS_SEARCH_SECONDS,
             MAX_SOURCE_SECONDS) == (360, 40, 1200, 2, 300, 420, 93060),
        "Changed stop-permissions input inventory.")


def expected_ledger(key):
    """Retain every active and inactive original dated trip in the new ledger."""
    _validate_inventory()
    return _archives(key)[2]


def _inventory(work):
    _require(work.is_dir() and not work.is_symlink(), "Expected a regular stop-permissions workspace.")
    _validate_inventory()
    files, ledgers = {}, {}
    for item in SOURCE_FIXTURES:
        original, projected, ledgers[item["key"]] = _archives(item["key"])
        files[item["source_name"]], files[item["projected_name"]] = original, projected
    files[SIDECAR_NAME] = sidecar_bytes(ledgers)
    return files, ledgers


def write_fixtures(work: Path):
    """Validate all 33 outputs before creating any archive or sidecar exclusively."""
    files, _ = _inventory(Path(work))
    for name, raw in files.items():
        with (Path(work) / name).open("xb") as handle:
            handle.write(raw)
    return tuple(files)


def verify_inputs(work: Path):
    """Require exact regular source/projected archives and the full date ledger."""
    work = Path(work)
    files, ledgers = _inventory(work)
    for name, expected in files.items():
        path = work / name
        _require(path.is_file() and not path.is_symlink(), "Missing or irregular stop-permissions input: " + name)
        with path.open("rb") as handle:
            _require(handle.read(len(expected) + 1) == expected, "Changed stop-permissions input: " + name)
    return ledgers
