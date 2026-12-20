"""Keep every frozen schedule while varying only explicit GTFS stop permissions."""
from __future__ import annotations

from copy import deepcopy
import csv
from datetime import datetime, timedelta
import hashlib
import importlib
from io import BytesIO, StringIO
import json
from pathlib import Path

import pytest


pytest.register_assert_rewrite("routing_projection_fixture_helpers")
from routing_projection_fixture_helpers import read_fixture_tables


FAMILIES = ("mixed", "same_day")
VARIANTS = ("open", "no_first_pickup", "no_first_dropoff", "no_onward_pickup",
            "no_D_alight", "no_C_alight", "no_final_alight", "unrelated_rules")
KEYS = tuple(f"{family}_{variant}" for family in FAMILIES for variant in VARIANTS)
LONGITUDES = (.027270, .027270, .027270, .027270, .027266, .027275, .027270, .027270)
PERMISSION_ROWS = {
    "open": ("0000", "0000", "0000", "0000"),
    "no_first_pickup": ("0100", "0000", "0000", "0000"),
    "no_first_dropoff": ("0000", "0010", "0000", "0000"),
    "no_onward_pickup": ("0000", "0000", "0100", "0000"),
    "no_D_alight": ("0000", "0000", "0010", "0010"),
    "no_C_alight": ("0000", "0000", "0000", "0001"),
    "no_final_alight": ("0000", "0000", "0000", "0011"),
    "unrelated_rules": ("1011", "1101", "1011", "1100"),
}
TRIPS = ("INTERSTOP_POSITION_FEEDER_EARLY", "INTERSTOP_POSITION_FEEDER_LATE",
         "INTERSTOP_POSITION_ONWARD")
DATES = ("2026-10-12", "2026-10-13", "2026-10-14", "2026-10-15")
ARRIVALS = ((3300, 3810, 4199, 6600), (3360, 3870, 4259, 6660), (3300, 4920, 5228, 5288))
DEPARTURES = ((3300, 3840, 4229, 6600), (3360, 3900, 4289, 6660), (3300, 4987, 5258, 5288))
MEMBERS = ("agency.txt", "stops.txt", "routes.txt", "trips.txt", "stop_times.txt",
           "calendar.txt", "shapes.txt", "feed_info.txt")
SIDECAR = "stop-permissions-projections.json"
FILENAMES = tuple(f"stop-permissions-{role}-{key}.gtfs.zip"
                  for key in KEYS for role in ("source", "projected")) + (SIDECAR,)
# Independent review checked every CSV against the frozen source/projected feeds
# and the permission matrix before accepting these complete archive fingerprints.
ARCHIVE_SHA256 = {
    "mixed_open": ("fc5156e15fecf76d1a5173faea658aac03db9883683639e1d30da9eb098b92af",
                   "2fd0d803a0503fbb2521a1187f125a906b1c72bc114ec270638954ab21098257"),
    "mixed_no_first_pickup": ("581bcb70495785db3fee744c7889598962ad28c5d63fe30fa06993f5c51f27a3",
                              "4436a8a15891e71e13cfacd2034e674f7cc285f9d42b34bd7ce39bc6565d2cc0"),
    "mixed_no_first_dropoff": ("aa73c7b45463986868e7c89b72de337d9d56381de9b6853c58dd2b810b29e51d",
                               "1d27c8d279d3447fcdc9c5fe01c8295b835c87760c96bfba32aad92803dde8f7"),
    "mixed_no_onward_pickup": ("9a015f6e8fa6d2c16ee27f3fc39a04f4469d7223378774d5a9607cf836a25e4a",
                               "c5ec0132259d41643b8a5d019253ec938de8681a4aef3b1f37df5a4e3ea5acc8"),
    "mixed_no_D_alight": ("9de5fd91c68475682438028042fe7edc33b5f23f1b34ecd3a80150ecb24d0551",
                          "55cce445338a2b097dadf244687350fa12fc8599382b7c7150e25df721677399"),
    "mixed_no_C_alight": ("de59eb1ace42c38d83c12ab8de5ed287bcd539cca441373892baa9baa3940b1e",
                          "2c964c514717540f9147f4b780efe07d2562505c49907fed3851e56a2304c156"),
    "mixed_no_final_alight": ("df7033e182e688b2a00382a1da4bd9a6f8f6edd72c6071ac02426dff5308e15e",
                              "92fd77c330e2a221f8ca7ed45c08104a3e20a1180e8dce82a32612c7da967568"),
    "mixed_unrelated_rules": ("cd2add7643336a66851dee49e888f6e71264786d60055291985d86a52f047166",
                              "3bdf1036451544857d5daf9cb32f1b4bf15cf0dc97105a8681d8aaed3693735c"),
    "same_day_open": ("0cdd2f64d133b218679477fd6531b65e6c07afd8486623197eeab61f058939c6",
                      "31fd1c3c674fdb0c1fb344f7e228f4fd4f5c02cf8b6a0082beb7e75ba817a090"),
    "same_day_no_first_pickup": ("3dff43331cfa39b66a0f11c5caa9b5c2b04de3e12dbe78d954438007b159e832",
                                 "62ae5a7477312b58626e6f6da026d1eb3cb4120c0356d6b7d20fa5d75d7d5fcf"),
    "same_day_no_first_dropoff": ("a5403bc2d96eb9bcd6c92319bbdd0be19f5470cd12ae2f6192c6446c5d3b6821",
                                  "afcf01dbc4296c71d2bb3c1527268fd83e60b284432252290ae51f2b0f20b8ba"),
    "same_day_no_onward_pickup": ("e97cec577b04685f6090ba3b6fe174f79b4c6a033b40f5464cd700f6f67d0719",
                                  "a57541ab391d7baef2ef8fe38555025034fe4b4605391598ebc93d2dd56655e8"),
    "same_day_no_D_alight": ("c8bdc3a600fddf616e44a132f4a3d48ec7dd8355134016174ce0bbd762875692",
                             "717654ad0de6297e148bd8c1c8942eb3a6c53e2ca829b7d9da7ee1634d6e5f70"),
    "same_day_no_C_alight": ("550d759bbdfede04fb31cc1da2f8ef3c3c1dfec028750b0912e3d16a2aff38ca",
                             "b15e574f208e0b86036d33cd4a0cd483e23227ec186425e39defe78421e069ca"),
    "same_day_no_final_alight": ("f8b5225da5c86732fc5265873cbc492f67bf0bcd83b061aa6c0b86498dd0db30",
                                 "759d1416a21c2f4213e280e08cc184872ebe52a89dc6322f1198d77ee435d03c"),
    "same_day_unrelated_rules": ("f1c933a151b4a53d964b0b7252e846855f17d853ed982177de2a07b4d7a449ec",
                                 "2e56f4cb6d0e73709984d789aa37306c6d59cb40b3809905d1a1b750c01f379e"),
}
SIDECAR_SHA256 = "963b08a69688952b599cb7af4d4a72ab8e8a7f09719eb4a2322529e6e357587c"


@pytest.fixture
def fixture(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    return importlib.import_module("routing_stop_permissions_fixture")


@pytest.fixture(scope="module")
def pristine_inputs(tmp_path_factory):
    # Generate once; individual tampering tests receive fresh byte copies.
    with pytest.MonkeyPatch.context() as patch:
        patch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
        fixture = importlib.import_module("routing_stop_permissions_fixture")
        directory = tmp_path_factory.mktemp("stop-permission-inputs")
        assert fixture.write_fixtures(directory) == FILENAMES
    return {name: (directory / name).read_bytes() for name in FILENAMES}


@pytest.fixture
def staged(tmp_path, pristine_inputs):
    for name, raw in pristine_inputs.items():
        (tmp_path / name).write_bytes(raw)
    return tmp_path


def _replace_permission(table, row_index, field, value):
    rows = list(csv.DictReader(StringIO(table.decode("utf-8"))))
    rows[row_index][field] = value
    stream = StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue().encode("utf-8")


def test_sixteen_queries_have_the_exact_bounded_permission_contract(fixture):
    assert fixture.FAMILIES == FAMILIES and fixture.VARIANTS == VARIANTS
    assert fixture.CASE_IDS == KEYS
    assert fixture.QUERY_CASES == tuple(
        dict(id=f"{family}_{variant}", projection_key=f"{family}_{variant}", family=family,
             permission_variant=variant, civil_departure="2026-10-14T01:00:00",
             destination_lon=longitude)
        for family in FAMILIES for variant, longitude in zip(VARIANTS, LONGITUDES, strict=True))
    assert fixture.ORIGIN == (.0061, .018)
    assert (fixture.QUERY_WINDOW_SECONDS, fixture.MAX_TRIP_DURATION_MINUTES,
            fixture.MAX_WALKING_SECONDS, fixture.MAX_PUBLIC_TRANSPORT_RIDES,
            fixture.ACCESS_SEARCH_SECONDS, fixture.EGRESS_SEARCH_SECONDS,
            fixture.MAX_SOURCE_SECONDS) == (360, 40, 1200, 2, 300, 420, 93060)
    assert fixture.request_spec("2026-10-14T01:00:00") == {
        "native_date": "2026-10-13", "from_time": 90000, "to_time": 90360}


@pytest.mark.parametrize("family", FAMILIES)
@pytest.mark.parametrize("variant", VARIANTS)
def test_source_and_projected_flags_preserve_every_other_csv_value(fixture, pristine_inputs, family, variant):
    key = f"{family}_{variant}"
    baseline = fixture.prior._archives(family)
    ledger = fixture.expected_ledger(key)
    for role_index, role in enumerate(("source", "projected")):
        raw = pristine_inputs[f"stop-permissions-{role}-{key}.gtfs.zip"]
        members, tables = read_fixture_tables(BytesIO(raw), members=MEMBERS)
        old_members, old_tables = read_fixture_tables(BytesIO(baseline[role_index]), members=MEMBERS)
        assert hashlib.sha256(raw).hexdigest() == ARCHIVE_SHA256[key][role_index]
        assert ledger[role + "_sha256"] == ARCHIVE_SHA256[key][role_index]
        assert ledger[role + "_table_sha256"] == {
            name: hashlib.sha256(value).hexdigest() for name, value in members.items()}
        for name in MEMBERS:
            if name not in ("stop_times.txt", "feed_info.txt"):
                assert members[name] == old_members[name]
        assert members["stop_times.txt"].splitlines()[0] == (
            b"trip_id,arrival_time,departure_time,stop_id,stop_sequence,pickup_type,drop_off_type,timepoint,shape_dist_traveled")
        assert len(tables["stop_times.txt"]) == 12
        for row_index, (observed, original) in enumerate(zip(
                tables["stop_times.txt"], old_tables["stop_times.txt"], strict=True)):
            pattern = 0 if row_index < 8 else 2
            position = row_index % 4
            expected = dict(original, pickup_type=PERMISSION_ROWS[variant][pattern][position],
                            drop_off_type=PERMISSION_ROWS[variant][pattern + 1][position])
            assert observed == expected
        for field in ("pickup_type", "drop_off_type"):
            assert [r[field] for r in tables["stop_times.txt"][:4]] == [
                r[field] for r in tables["stop_times.txt"][4:8]]
        suffix = "_projection" if role == "projected" else ""
        assert tables["feed_info.txt"] == [dict(old_tables["feed_info.txt"][0],
            feed_version=f"homereach_stop_permissions{suffix}_v1-{key}")]


def test_source_basis_mapping_and_bytes_are_not_modified(fixture, monkeypatch):
    basis = fixture.prior._source("mixed")
    before = deepcopy(basis)
    monkeypatch.setattr(fixture.prior, "_source", lambda family: basis)
    changed = fixture._source("mixed_unrelated_rules")
    assert basis == before and changed is not basis
    assert {name for name in basis if changed[name] != basis[name]} == {"stop_times.txt", "feed_info.txt"}


@pytest.mark.parametrize("family", FAMILIES)
@pytest.mark.parametrize("variant", VARIANTS)
def test_full_original_date_ledgers_and_coverage_stay_unchanged(fixture, family, variant):
    key = f"{family}_{variant}"
    ledger, old = fixture.expected_ledger(key), fixture.prior.expected_ledger(family)
    assert ledger.keys() == old.keys()
    assert ledger["instances"] == old["instances"] and ledger["calendar_decisions"] == old["calendar_decisions"]
    assert len(ledger["instances"]) == 12 and sum(row["active"] for row in ledger["instances"]) == 3
    assert len(ledger["calendar_decisions"]) == 8
    for row in ledger["instances"]:
        trip_index = TRIPS.index(row["original_trip_id"])
        active_day = "2026-10-13" if family == "mixed" and trip_index < 2 else "2026-10-14"
        assert row["original_service_date"] in DATES
        assert row["active"] is (row["original_service_date"] == active_day)
        assert row["projected_trip_id"] == (
            "HRP_" + active_day.replace("-", "") + "_" + TRIPS[trip_index] if row["active"] else None)
        shift = 86400 if family == "mixed" and trip_index < 2 else 0
        for field, clocks in (("arrivals", ARRIVALS), ("departures", DEPARTURES)):
            seconds = [clock + shift for clock in clocks[trip_index]]
            assert row["original_" + field] == seconds
            assert row["projected_" + field] == (
                [clock + 86400 for clock in clocks[trip_index]] if row["active"] else None)
            epoch = datetime.fromisoformat(row["original_service_date"])
            assert row["civil_" + field] == [(epoch + timedelta(seconds=clock)).isoformat() for clock in seconds]
    assert (ledger["case_id"], ledger["fixture_kind"], ledger["projection_id"]) == (
        key, "stop_permissions", "homereach_stop_permissions_projection_v1")
    assert ledger["max_source_seconds"] == (93060 if family == "mixed" else 6660)
    assert ledger["original_source_unchanged"] is True and ledger["production_ready"] is False
    assert ledger["coverage"] == dict(old["coverage"], queries=[dict(old["coverage"]["queries"][0], id=key)])
    assert ledger["coverage"]["queries"] == [{
        "id": key, "civil_departure": "2026-10-14T01:00:00", "latest_arrival": "2026-10-14T01:46:00",
        "earliest_service_date": "2026-10-13", "latest_service_date": "2026-10-14",
        "required_service_dates": ["2026-10-13", "2026-10-14"], "covered": True}]


def test_all_33_outputs_and_sidecar_are_pinned_and_reproducible(fixture, pristine_inputs, tmp_path):
    assert len(pristine_inputs) == 33 and tuple(pristine_inputs) == FILENAMES
    assert tuple(fixture.SOURCE_ZIP_SHA256) == KEYS
    assert fixture.SOURCE_ZIP_SHA256 == {key: pins[0] for key, pins in ARCHIVE_SHA256.items()}
    assert len(set(fixture.SOURCE_ZIP_SHA256.values())) == 16
    assert fixture.SOURCE_FIXTURES == tuple(dict(key=key, fixture_kind="stop_permissions", case_id=key,
        source_name=f"stop-permissions-source-{key}.gtfs.zip",
        projected_name=f"stop-permissions-projected-{key}.gtfs.zip") for key in KEYS)
    assert fixture.write_fixtures(tmp_path) == FILENAMES
    assert {p.name: p.read_bytes() for p in tmp_path.iterdir()} == pristine_inputs
    ledgers = fixture.verify_inputs(tmp_path)
    assert tuple(ledgers) == KEYS and json.loads(pristine_inputs[SIDECAR]) == ledgers
    assert fixture.sidecar_bytes(ledgers) == pristine_inputs[SIDECAR]
    assert hashlib.sha256(pristine_inputs[SIDECAR]).hexdigest() == SIDECAR_SHA256
    assert sum(len(l["instances"]) for l in ledgers.values()) == 192
    assert sum(r["active"] for l in ledgers.values() for r in l["instances"]) == 48
    assert sum(len(l["calendar_decisions"]) for l in ledgers.values()) == 128


@pytest.mark.parametrize("filename", FILENAMES)
@pytest.mark.parametrize("damage", ("missing", "appended", "same_size", "symlink"))
def test_every_staged_input_requires_exact_regular_bytes(fixture, staged, filename, damage):
    path = staged / filename
    if damage == "missing":
        path.unlink()
    elif damage == "appended":
        path.write_bytes(path.read_bytes() + b" ")
    elif damage == "same_size":
        raw = path.read_bytes()
        path.write_bytes(bytes([raw[0] ^ 1]) + raw[1:])
    else:
        target = staged / "target"
        path.rename(target)
        try:
            path.symlink_to(target)
        except OSError:
            pytest.skip("Filesystem does not permit this symlink test")
    with pytest.raises(ValueError, match="Missing or irregular|Changed stop-permissions input"):
        fixture.verify_inputs(staged)


@pytest.mark.parametrize("filename", FILENAMES)
def test_staging_never_overwrites_an_existing_output(fixture, tmp_path, filename):
    path = tmp_path / filename
    path.write_bytes(b"pre-existing output")
    with pytest.raises(FileExistsError):
        fixture.write_fixtures(tmp_path)
    assert path.read_bytes() == b"pre-existing output"


@pytest.mark.parametrize("key", ("mixed", "same_day", "mixed_tied", "mixed_no_d_alight", "../mixed_open", "", None, False, 0))
def test_only_the_sixteen_explicit_case_keys_are_accepted(fixture, key):
    with pytest.raises(ValueError, match="Unknown stop-permissions case"):
        fixture.expected_ledger(key)


@pytest.mark.parametrize("value", (None, True, False, 0, 1, 0.0, 1.0, "", "00", "01", "2", "3", "-1", " 0", "0 ", "0.0", "unknown"))
def test_permission_configuration_rejects_noncanonical_types_and_values(fixture, monkeypatch, tmp_path, value):
    vectors = [list(vector) for vector in fixture.PERMISSIONS["open"]]
    vectors[0][0] = value  # An unused prefix is still required to have a supported value.
    monkeypatch.setitem(fixture.PERMISSIONS, "open", tuple(tuple(vector) for vector in vectors))
    with pytest.raises(ValueError, match="canonical GTFS strings 0 or 1"):
        fixture.write_fixtures(tmp_path)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("row_index", range(12))
@pytest.mark.parametrize("field", ("pickup_type", "drop_off_type"))
def test_source_permissions_reject_conditional_values_at_every_position(fixture, monkeypatch, tmp_path, row_index, field):
    original = fixture._source
    def changed(key):
        tables = original(key)
        tables["stop_times.txt"] = _replace_permission(tables["stop_times.txt"], row_index, field, "2")
        return tables
    monkeypatch.setattr(fixture, "_source", changed)
    with pytest.raises(ValueError, match="canonical GTFS strings 0 or 1"):
        fixture.write_fixtures(tmp_path)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("value", ("", "3", "00", "01", "0.0", " 1", "1 ", "unknown"))
def test_raw_source_csv_rejects_blank_and_noncanonical_permissions(fixture, monkeypatch, tmp_path, value):
    original = fixture._source
    def changed(key):
        tables = original(key)
        tables["stop_times.txt"] = _replace_permission(tables["stop_times.txt"], 11, "pickup_type", value)
        return tables
    monkeypatch.setattr(fixture, "_source", changed)
    with pytest.raises(ValueError, match="canonical GTFS strings 0 or 1"):
        fixture.write_fixtures(tmp_path)
    assert not list(tmp_path.iterdir())


def test_even_a_canonical_source_permission_change_requires_pin_review(fixture, monkeypatch, tmp_path):
    original = fixture._source
    def changed(key):
        tables = original(key)
        tables["stop_times.txt"] = _replace_permission(tables["stop_times.txt"], 0, "pickup_type", "1")
        return tables
    monkeypatch.setattr(fixture, "_source", changed)
    with pytest.raises(ValueError, match="reviewed source ZIP"):
        fixture.write_fixtures(tmp_path)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("value", ("2", "3", "", None, False, 1, "1"))
def test_projection_must_preserve_source_permissions_without_coercion(fixture, monkeypatch, tmp_path, value):
    original = fixture.projection._trip_projection
    def changed(tables, decisions):
        instances, trips, times = original(tables, decisions)
        times[-1]["pickup_type"] = value
        return instances, trips, times
    monkeypatch.setattr(fixture.projection, "_trip_projection", changed)
    with pytest.raises(ValueError, match="canonical GTFS|projected stop permissions"):
        fixture.write_fixtures(tmp_path)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("attribute,value", (
    ("FAMILIES", ("mixed",)), ("VARIANTS", VARIANTS[:-1]), ("CASE_IDS", KEYS[:-1]),
    ("DESTINATION_LONGITUDES", (.027270,) * 8), ("ORIGIN", (.0062, .018)),
    ("QUERY_WINDOW_SECONDS", 359), ("MAX_TRIP_DURATION_MINUTES", 41),
    ("MAX_WALKING_SECONDS", 1199), ("MAX_PUBLIC_TRANSPORT_RIDES", 3),
    ("ACCESS_SEARCH_SECONDS", 301), ("EGRESS_SEARCH_SECONDS", 419), ("MAX_SOURCE_SECONDS", 93059),
    ("CIVIL_DEPARTURE", "2026-10-14T01:01:00"), ("ANCHOR_DATE", "2026-10-14"),
    ("TIMEZONE", "UTC"), ("SOURCE_DATES", DATES[:-1]),
    ("FIXTURE_ID", "other"), ("PROJECTION_ID", "other"), ("FIXTURE_KIND", "other"),
    ("SIDECAR_NAME", "../other.json"),
))
def test_changed_fixture_identity_bounds_or_case_inventory_fail_before_writing(fixture, monkeypatch, tmp_path, attribute, value):
    monkeypatch.setattr(fixture, attribute, value)
    with pytest.raises(ValueError, match="input inventory"):
        fixture.write_fixtures(tmp_path)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("field,value", (("source_name", "../elsewhere.zip"), ("projected_name", "/elsewhere.zip"), ("fixture_kind", "other")))
def test_redirected_or_mislabelled_archive_inventory_is_rejected(fixture, monkeypatch, tmp_path, field, value):
    monkeypatch.setitem(fixture.SOURCE_FIXTURES[-1], field, value)
    with pytest.raises(ValueError, match="input inventory"):
        fixture.write_fixtures(tmp_path)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("field,value", (("id", "other"), ("projection_key", "mixed_open"),
                                        ("family", "mixed"), ("permission_variant", "open"),
                                        ("destination_lon", .027266)))
def test_changed_query_metadata_is_rejected(fixture, monkeypatch, tmp_path, field, value):
    monkeypatch.setitem(fixture.QUERY_CASES[-1], field, value)
    with pytest.raises(ValueError, match="input inventory"):
        fixture.write_fixtures(tmp_path)
    assert not list(tmp_path.iterdir())


def test_missing_source_pin_or_permission_variant_is_rejected(fixture, monkeypatch, tmp_path):
    for mapping, key in ((fixture.SOURCE_ZIP_SHA256, KEYS[-1]), (fixture.PERMISSIONS, VARIANTS[-1])):
        with monkeypatch.context() as patch:
            patch.delitem(mapping, key)
            with pytest.raises(ValueError, match="input inventory"):
                fixture.write_fixtures(tmp_path)
            assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("attribute,value", (("ANCHOR_DATE", "2026-10-14"), ("TIMEZONE", "UTC"),
                                           ("SOURCE_DATES", DATES[:-1]), ("MAX_SOURCE_SECONDS", 118019)))
def test_changed_frozen_projection_axis_fails_before_writing(fixture, monkeypatch, tmp_path, attribute, value):
    monkeypatch.setattr(fixture.projection, attribute, value)
    with pytest.raises(ValueError, match="frozen calendar projection axis"):
        fixture.write_fixtures(tmp_path)
    assert not list(tmp_path.iterdir())


def test_changed_predecessor_source_basis_fails_before_writing(fixture, monkeypatch, tmp_path):
    original = fixture.prior._source
    def changed(family):
        tables = original(family)
        tables["shapes.txt"] = tables["shapes.txt"].replace(b",2000.397\n", b",2000.396\n")
        return tables
    monkeypatch.setattr(fixture.prior, "_source", changed)
    with pytest.raises(ValueError, match="frozen transfer-positions source basis"):
        fixture.write_fixtures(tmp_path)
    assert not list(tmp_path.iterdir())


def test_symlink_or_missing_workspace_is_rejected(fixture, tmp_path):
    with pytest.raises(ValueError, match="regular stop-permissions workspace"):
        fixture.write_fixtures(tmp_path / "absent")
    target, link = tmp_path / "target", tmp_path / "link"
    target.mkdir()
    try:
        link.symlink_to(target, target_is_directory=True)
    except OSError:
        pytest.skip("Filesystem does not permit this symlink test")
    with pytest.raises(ValueError, match="regular stop-permissions workspace"):
        fixture.write_fixtures(link)
    assert not list(target.iterdir())
