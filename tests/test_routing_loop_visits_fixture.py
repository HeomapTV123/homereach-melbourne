"""Literal six-visit timetables, permissions, geometry and complete date ledgers."""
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
from routing_projection_fixture_helpers import read_fixture_tables, service_seconds


FAMILIES = ("mixed", "same_day")
VARIANTS = ("open", "late_pickup", "late_dropoff", "stay_aboard", "no_pickup")
KEYS = tuple(f"{family}_{variant}" for family in FAMILIES for variant in VARIANTS)
TRIPS = ("INTERSTOP_POSITION_FEEDER_EARLY", "INTERSTOP_POSITION_FEEDER_LATE", "INTERSTOP_POSITION_ONWARD")
DATES = ("2026-10-12", "2026-10-13", "2026-10-14", "2026-10-15")
STOPS = ("INTERSTOP_B_IN", "INTERSTOP_B_OUT", "INTERSTOP_D", "INTERSTOP_B_OUT", "INTERSTOP_D", "INTERSTOP_C")
SEQUENCES = ("10", "20", "30", "40", "50", "60")
DISTANCES = ("0.000", "666.799", "1333.598", "2000.397", "2667.196", "3333.995")
LONGITUDES = ("0.0120000", "0.0180000", "0.0240000", "0.0180000", "0.0240000", "0.0300000")
ARRIVALS = ((3300, 3810, 4199, 6600), (3360, 3870, 4259, 6660), (3300, 4920, 5228, 5328, 5448, 5538))
DEPARTURES = ((3300, 3840, 4229, 6600), (3360, 3900, 4289, 6660), (3300, 4987, 5258, 5388, 5478, 5538))
RULES = {"open": ("000000", "000000"), "late_pickup": ("010000", "000000"),
         "late_dropoff": ("000000", "001000"), "stay_aboard": ("000100", "001001"),
         "no_pickup": ("010100", "000000")}
MEMBERS = ("agency.txt", "stops.txt", "routes.txt", "trips.txt", "stop_times.txt", "calendar.txt", "shapes.txt", "feed_info.txt")
SIDECAR = "loop-visits-projections.json"
FILENAMES = tuple(f"loop-visits-{role}-{key}.gtfs.zip" for key in KEYS for role in ("source", "projected")) + (SIDECAR,)
# Adopt only after the complete CSV/ledger review, independently of this generator.
ARCHIVE_SHA256 = {
    "mixed_open": ("6a18f2cb972dd9292bdb062f91a71077f8064929ce6a810048655a5ca50fdc7d",
        "9459fe743899040f1a964c89dfedb313ea68daca69861cd2cf78be711a5c0d6c"),
    "mixed_late_pickup": ("897562cd8d107128bedaf53e997bdbb61181543d29bbefb2a21cd29eaad71ed2",
        "6fabdb40ea28531c957c5ec89143d731b255445e05489981745744e60ec0b050"),
    "mixed_late_dropoff": ("3a86fada05ef1e4f8bb1717f5012cd38c5c3f013dee29362a6c1b976449b9ce3",
        "cb5a81bb0c32b8fe496c4963412298cf8357714d4b63b963a81f00473c853717"),
    "mixed_stay_aboard": ("d39e3157896caf3e89b7c36165233c546ccb6148ecf309b0aea2ed61719eecf1",
        "7a64b039089f0bc8beccf380a4b9ead3e3dfe27192723c5635e9b15092046257"),
    "mixed_no_pickup": ("20b13c45ad6ed917b7c031533324a7cc76832dc82ee63243dd763851896682a0",
        "9d578dddcb48fb60e9f962af02f5bbc88ecd3fe9d5db5e479d7d32ee1d544766"),
    "same_day_open": ("5a5566c10f7b381e7acbe27188333975a3a09c216958291223a1785c70c41e17",
        "6314609924f760eebe06a93c49845cbc55e883c22d6ab0e13ebabd2fd414b114"),
    "same_day_late_pickup": ("58105b25b198fc4fa07b924d8a3109729572fab663678a80e162812284a3443c",
        "555eb42df61b49f2fa371d8825054f504aa772697f5009fec72a9c1e75b13987"),
    "same_day_late_dropoff": ("1d571d63b9ad6a6e565d91c1ffcd8b48e5130ca3c228925001e9d3d52c6839e6",
        "9710a216f89d1d5294c39f9b00d2942e88fcc08150f4dec398a7d5c7af118ccc"),
    "same_day_stay_aboard": ("ad4de79e116cd9bef275d690b4e57343fc49741770d4a6fa82b1b61186282d24",
        "10d79ea9e44569f591afe4ea277c2db3e66d0b458ac99acd5075c88a196f0e23"),
    "same_day_no_pickup": ("3698cdfa1c3e45bbcee7d2ed164a716fc31fe641452a335fba2d8b840adbd23e",
        "322d978475e1787118648b5f5ab845f5df5d29148a6d159349af81b69b3e4c48"),
}
LEDGER_SHA256 = {
    "mixed_open": "a5a420552918a89518abbd8fc3132b0616549d589986798f21a0238afd8c8cc9",
    "mixed_late_pickup": "b3dad5c37343a6d1ccec4a694d7d207203986b4152cf0e8cd18ea1d5a63aec3d",
    "mixed_late_dropoff": "f1f1df4e1e280b09979081f83ddc366761f5b6c97e60c1452d00913330849f8f",
    "mixed_stay_aboard": "7a89c0ecf814c7e7fd4b3b3c148a2ded558a412c9c8249697b092dfd7d07df5a",
    "mixed_no_pickup": "2409d3ca156a39f21cf5980ff1ab2a45efce5cc9bf4f5b6bfa24007b58ce31d9",
    "same_day_open": "061ffd5c502df9b8f30e2c50cc9c32913a9e8c02bef206386715d619429bb3c1",
    "same_day_late_pickup": "359f7bd181066a27654c1461c8e71a73110cc56fe5ec7fcdd6214ab14143530c",
    "same_day_late_dropoff": "8de5a8e3a7a4725d07972c819ea339040e6b6fd0e5bc4113fcb9641a7813ca76",
    "same_day_stay_aboard": "804c448a272bce48ae8aca3d44e8f490ade302a9e53994f591bc4fd056a96b4f",
    "same_day_no_pickup": "0b8448b4df7ee2ca352a9ec3b4e485f795b7fefdce88f0a4d6c043c45ab70ef7"
}
SIDECAR_SHA256 = "dce3e33afedcf78ffe3f9462b8b0579963f1ea74ad33f16e8724d19467b5b95f"


@pytest.fixture
def fixture(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    return importlib.import_module("routing_loop_visits_fixture")


@pytest.fixture(scope="module")
def pristine_inputs(tmp_path_factory):
    with pytest.MonkeyPatch.context() as patch:
        patch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
        fixture = importlib.import_module("routing_loop_visits_fixture")
        directory = tmp_path_factory.mktemp("loop-visit-inputs")
        assert fixture.write_fixtures(directory) == FILENAMES
    return {name: (directory / name).read_bytes() for name in FILENAMES}


@pytest.fixture
def staged(tmp_path, pristine_inputs):
    for name, raw in pristine_inputs.items():
        (tmp_path / name).write_bytes(raw)
    return tmp_path


def _replace_field(raw, index, field, value):
    rows = list(csv.DictReader(StringIO(raw.decode())))
    rows[index][field] = value
    result = StringIO(newline="")
    writer = csv.DictWriter(result, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return result.getvalue().encode()


def _clock(seconds):
    hours, remainder = divmod(seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    return f"{hours:02}:{minutes:02}:{seconds:02}"


def test_ten_cases_keep_one_destination_and_the_accepted_bounds(fixture):
    assert fixture.FAMILIES == FAMILIES and fixture.VARIANTS == VARIANTS and fixture.CASE_IDS == KEYS
    assert fixture.QUERY_CASES == tuple(dict(id=key, projection_key=key, family=family,
        permission_variant=variant, civil_departure="2026-10-14T01:00:00", destination_lon=.027270)
        for family in FAMILIES for variant in VARIANTS for key in (f"{family}_{variant}",))
    assert fixture.ORIGIN == (.0061, .018)
    assert (fixture.QUERY_WINDOW_SECONDS, fixture.MAX_TRIP_DURATION_MINUTES, fixture.MAX_WALKING_SECONDS,
            fixture.MAX_PUBLIC_TRANSPORT_RIDES, fixture.ACCESS_SEARCH_SECONDS, fixture.EGRESS_SEARCH_SECONDS,
            fixture.MAX_SOURCE_SECONDS) == (360, 40, 1200, 2, 300, 420, 93060)
    assert fixture.request_spec("2026-10-14T01:00:00") == {
        "native_date": "2026-10-13", "from_time": 90000, "to_time": 90360}


@pytest.mark.parametrize("family", FAMILIES)
@pytest.mark.parametrize("variant", VARIANTS)
def test_all_source_and_projected_csv_fields_follow_the_literal_contract(fixture, pristine_inputs, family, variant):
    key = f"{family}_{variant}"
    old = fixture.prior._archives(family)
    ledger = fixture.expected_ledger(key)
    for number, role in enumerate(("source", "projected")):
        raw = pristine_inputs[f"loop-visits-{role}-{key}.gtfs.zip"]
        members, tables = read_fixture_tables(BytesIO(raw), members=MEMBERS)
        old_members, old_tables = read_fixture_tables(BytesIO(old[number]), members=MEMBERS)
        assert hashlib.sha256(raw).hexdigest() == ARCHIVE_SHA256[key][number] == ledger[role + "_sha256"]
        assert ledger[role + "_table_sha256"] == {name: hashlib.sha256(value).hexdigest() for name, value in members.items()}
        assert {name for name in MEMBERS if members[name] != old_members[name]} == {
            "stop_times.txt", "shapes.txt", "feed_info.txt"}
        times = tables["stop_times.txt"]
        assert len(times) == 14 and times[:8] == old_tables["stop_times.txt"][:8]
        assert members["stop_times.txt"].splitlines()[0] == (
            b"trip_id,arrival_time,departure_time,stop_id,stop_sequence,pickup_type,drop_off_type,timepoint,shape_dist_traveled")
        shift = 86400 if role == "projected" else 0
        expected = []
        for position in range(6):
            expected.append(dict(old_tables["stop_times.txt"][8], stop_id=STOPS[position],
                stop_sequence=SEQUENCES[position], shape_dist_traveled=DISTANCES[position],
                arrival_time=_clock(ARRIVALS[2][position] + shift),
                departure_time=_clock(DEPARTURES[2][position] + shift),
                pickup_type=RULES[variant][0][position], drop_off_type=RULES[variant][1][position]))
        assert times[8:] == expected
        assert [service_seconds(row["arrival_time"]) - shift for row in times[8:]] == list(ARRIVALS[2])
        assert [service_seconds(row["departure_time"]) - shift for row in times[8:]] == list(DEPARTURES[2])
        assert times[9]["stop_id"] == times[11]["stop_id"] and times[9]["stop_sequence"] != times[11]["stop_sequence"]
        assert times[10]["stop_id"] == times[12]["stop_id"] and times[10]["arrival_time"] != times[12]["arrival_time"]
        assert all(row[field] == "0" for row in times[:8] for field in ("pickup_type", "drop_off_type"))
        shapes = tables["shapes.txt"]
        assert len(shapes) == 10 and shapes[:4] == old_tables["shapes.txt"][:4]
        assert shapes[4:] == [dict(old_tables["shapes.txt"][4], shape_pt_sequence=str(position + 1),
            shape_pt_lat="0.0180000", shape_pt_lon=LONGITUDES[position], shape_dist_traveled=DISTANCES[position])
            for position in range(6)]
        assert all(float(a) < float(b) for a, b in zip(DISTANCES, DISTANCES[1:]))
        version = "homereach_loop_visits" + ("_projection" if role == "projected" else "") + "_v1-" + key
        assert tables["feed_info.txt"] == [dict(old_tables["feed_info.txt"][0], feed_version=version)]


@pytest.mark.parametrize("family", FAMILIES)
@pytest.mark.parametrize("variant", VARIANTS)
def test_every_original_date_including_inactive_visits_is_retained(fixture, family, variant):
    key = f"{family}_{variant}"
    ledger = fixture.expected_ledger(key)
    baseline = fixture.prior.expected_ledger(family)
    assert ledger.keys() == baseline.keys()
    assert ledger["calendar_decisions"] == baseline["calendar_decisions"]
    assert len(ledger["calendar_decisions"]) == 8 and len(ledger["instances"]) == 12
    assert sum(item["active"] for item in ledger["instances"]) == 3
    for observed, original in zip(ledger["instances"], baseline["instances"], strict=True):
        expected = deepcopy(original)
        trip = TRIPS.index(original["original_trip_id"])
        assert original["original_service_date"] in DATES
        active_date = "2026-10-13" if family == "mixed" and trip < 2 else "2026-10-14"
        assert type(observed["active"]) is bool
        assert observed["active"] is (observed["original_service_date"] == active_date)
        source_shift = 86400 if family == "mixed" and trip < 2 else 0
        if trip == 2:
            expected["original_stop_ids"] = list(STOPS)
        for field, clocks in (("arrivals", ARRIVALS[trip]), ("departures", DEPARTURES[trip])):
            source_seconds = [value + source_shift for value in clocks]
            expected["original_" + field] = source_seconds
            expected["projected_" + field] = [value + 86400 for value in clocks] if expected["active"] else None
            epoch = datetime.fromisoformat(expected["original_service_date"])
            expected["civil_" + field] = [(epoch + timedelta(seconds=value)).isoformat() for value in source_seconds]
        assert observed == expected
    assert (ledger["case_id"], ledger["fixture_kind"], ledger["projection_id"]) == (
        key, "loop_visits", "homereach_loop_visits_projection_v1")
    assert ledger["max_source_seconds"] == (93060 if family == "mixed" else 6660)
    assert ledger["original_source_unchanged"] is True and ledger["production_ready"] is False
    assert ledger["coverage"] == dict(baseline["coverage"], queries=[dict(baseline["coverage"]["queries"][0], id=key)])
    assert ledger["coverage"]["queries"] == [{"id": key, "civil_departure": "2026-10-14T01:00:00",
        "latest_arrival": "2026-10-14T01:46:00", "earliest_service_date": "2026-10-13",
        "latest_service_date": "2026-10-14", "required_service_dates": ["2026-10-13", "2026-10-14"], "covered": True}]


def test_constructor_preserves_the_frozen_basis_mapping_and_unchanged_members(fixture, monkeypatch):
    basis = fixture.prior._source("mixed")
    before = deepcopy(basis)
    monkeypatch.setattr(fixture.prior, "_source", lambda family: basis)
    result = fixture._source("mixed_stay_aboard")
    assert basis == before and result is not basis
    assert {name for name in result if result[name] != basis[name]} == {"stop_times.txt", "shapes.txt", "feed_info.txt"}


def test_all_21_outputs_are_reviewed_reproducible_and_non_destructive(fixture, pristine_inputs, tmp_path):
    assert len(pristine_inputs) == 21 and tuple(pristine_inputs) == FILENAMES
    assert fixture.SOURCE_ZIP_SHA256 == {key: pins[0] for key, pins in ARCHIVE_SHA256.items()}
    assert fixture.PROJECTED_ZIP_SHA256 == {key: pins[1] for key, pins in ARCHIVE_SHA256.items()}
    assert fixture.LEDGER_SHA256 == LEDGER_SHA256
    assert fixture.SIDECAR_SHA256 == SIDECAR_SHA256
    assert fixture.SOURCE_FIXTURES == tuple(dict(key=key, fixture_kind="loop_visits", case_id=key,
        source_name=f"loop-visits-source-{key}.gtfs.zip", projected_name=f"loop-visits-projected-{key}.gtfs.zip") for key in KEYS)
    marker = tmp_path / "keep-this-file"
    marker.write_bytes(b"unrelated pre-existing bytes")
    assert fixture.write_fixtures(tmp_path) == FILENAMES
    assert {name: (tmp_path / name).read_bytes() for name in FILENAMES} == pristine_inputs
    ledgers = fixture.verify_inputs(tmp_path)
    assert tuple(ledgers) == KEYS and json.loads(pristine_inputs[SIDECAR]) == ledgers
    assert hashlib.sha256(pristine_inputs[SIDECAR]).hexdigest() == SIDECAR_SHA256
    assert fixture.sidecar_bytes(ledgers) == pristine_inputs[SIDECAR]
    assert sum(len(item["instances"]) for item in ledgers.values()) == 120
    assert sum(sum(row["active"] for row in item["instances"]) for item in ledgers.values()) == 30
    assert sum(len(item["calendar_decisions"]) for item in ledgers.values()) == 80
    assert marker.read_bytes() == b"unrelated pre-existing bytes"


@pytest.mark.parametrize("name", FILENAMES)
@pytest.mark.parametrize("damage", ("missing", "appended", "same_size", "symlink"))
def test_all_staged_inputs_require_exact_regular_bytes(fixture, staged, name, damage):
    path = staged / name
    if damage == "missing":
        path.unlink()
    elif damage == "appended":
        path.write_bytes(path.read_bytes() + b" ")
    elif damage == "same_size":
        raw = path.read_bytes()
        path.write_bytes(bytes([raw[0] ^ 1]) + raw[1:])
    else:
        target = staged / "unchanged-target"
        path.rename(target)
        try:
            path.symlink_to(target)
        except OSError:
            pytest.skip("Filesystem does not permit this symlink test")
    with pytest.raises(ValueError, match="Missing or irregular|Changed loop-visits input"):
        fixture.verify_inputs(staged)


@pytest.mark.parametrize("name", FILENAMES)
def test_existing_outputs_are_never_replaced(fixture, tmp_path, name):
    output = tmp_path / name
    output.write_bytes(b"existing protected output")
    with pytest.raises(FileExistsError):
        fixture.write_fixtures(tmp_path)
    assert output.read_bytes() == b"existing protected output"


@pytest.mark.parametrize("key", ("mixed", "same_day", "mixed_tied", "../mixed_open", "mixed_no_D_alight", "", None, False, 0))
def test_only_declared_case_keys_are_accepted(fixture, key):
    with pytest.raises(ValueError, match="Unknown loop-visits case"):
        fixture.expected_ledger(key)


@pytest.mark.parametrize("value", (None, True, False, 0, 1, 0.0, 1.0, "", "00", "01", "2", "3", "-1", " 0", "0 ", "unknown"))
def test_configuration_rejects_unsupported_permission_values_before_any_write(fixture, monkeypatch, tmp_path, value):
    vectors = [list(vector) for vector in fixture.PERMISSIONS["open"]]
    vectors[0][0] = value
    monkeypatch.setitem(fixture.PERMISSIONS, "open", tuple(tuple(vector) for vector in vectors))
    with pytest.raises(ValueError, match="canonical GTFS strings 0 or 1"):
        fixture.write_fixtures(tmp_path)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("vectors", ((tuple("000000"),), (tuple("00000"), tuple("000000")),
                                    (tuple("0000000"), tuple("000000")), [tuple("000000"), tuple("000000")]))
def test_permission_inventory_requires_two_complete_six_visit_vectors(fixture, monkeypatch, tmp_path, vectors):
    monkeypatch.setitem(fixture.PERMISSIONS, "open", vectors)
    with pytest.raises(ValueError, match="six onward visits|all six visits"):
        fixture.write_fixtures(tmp_path)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("position", range(14))
@pytest.mark.parametrize("field", ("pickup_type", "drop_off_type"))
def test_conditional_source_permissions_fail_even_at_unused_visits(fixture, monkeypatch, tmp_path, position, field):
    source = fixture._source
    def changed(key):
        tables = source(key)
        tables["stop_times.txt"] = _replace_field(tables["stop_times.txt"], position, field, "2")
        return tables
    monkeypatch.setattr(fixture, "_source", changed)
    with pytest.raises(ValueError, match="canonical GTFS strings 0 or 1"):
        fixture.write_fixtures(tmp_path)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("field,value", (("pickup_type", "1"), ("shape_dist_traveled", "3333.996"),
                                        ("stop_sequence", "61"), ("timepoint", "0")))
def test_a_canonical_source_change_still_requires_independent_pin_review(fixture, monkeypatch, tmp_path, field, value):
    source = fixture._source
    def changed(key):
        tables = source(key)
        tables["stop_times.txt"] = _replace_field(tables["stop_times.txt"], 13, field, value)
        return tables
    monkeypatch.setattr(fixture, "_source", changed)
    with pytest.raises(ValueError, match="reviewed source ZIP"):
        fixture.write_fixtures(tmp_path)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("field,value", (("pickup_type", "2"), ("drop_off_type", "3"),
                                        ("pickup_type", ""), ("drop_off_type", None),
                                        ("pickup_type", False), ("drop_off_type", 1), ("pickup_type", "1")))
def test_projection_cannot_coerce_or_change_a_visit_permission(fixture, monkeypatch, tmp_path, field, value):
    project = fixture.projection._trip_projection
    def changed(tables, decisions):
        instances, trips, times = project(tables, decisions)
        times[-1][field] = value
        return instances, trips, times
    monkeypatch.setattr(fixture.projection, "_trip_projection", changed)
    with pytest.raises(ValueError, match="canonical GTFS|projected stop permissions"):
        fixture.write_fixtures(tmp_path)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("field,value", (("arrival_time", "25:32:19"), ("shape_dist_traveled", "3333.996"),
                                        ("timepoint", "0"), ("stop_id", "INTERSTOP_D")))
def test_projection_of_non_permission_fields_is_also_pinned(fixture, monkeypatch, tmp_path, field, value):
    project = fixture.projection._trip_projection
    def changed(tables, decisions):
        instances, trips, times = project(tables, decisions)
        times[-1][field] = value
        return instances, trips, times
    monkeypatch.setattr(fixture.projection, "_trip_projection", changed)
    with pytest.raises(ValueError, match="reviewed projected ZIP"):
        fixture.write_fixtures(tmp_path)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("fault", ("missing_inactive", "inactive_visit", "active_type", "calendar_type"))
def test_complete_dated_ledgers_are_type_strict_and_include_inactive_instances(fixture, monkeypatch, tmp_path, fault):
    project = fixture.projection._trip_projection
    def changed(tables, decisions):
        instances, trips, times = project(tables, decisions)
        if fault == "missing_inactive":
            instances.pop(2)
        elif fault == "inactive_visit":
            instances[2]["original_stop_ids"][3] = "INTERSTOP_D"
        elif fault == "active_type":
            instances[2]["active"] = 0
        else:
            decisions[0]["active"] = 0
        return instances, trips, times
    monkeypatch.setattr(fixture.projection, "_trip_projection", changed)
    with pytest.raises(ValueError, match="complete original dated instances|reviewed date ledger"):
        fixture.expected_ledger("mixed_open")
    with pytest.raises(ValueError, match="complete original dated instances|reviewed date ledger"):
        fixture.write_fixtures(tmp_path)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("name", ("SOURCE_ZIP_SHA256", "PROJECTED_ZIP_SHA256", "LEDGER_SHA256"))
def test_changed_archive_pin_does_not_silently_regenerate_expectations(fixture, monkeypatch, tmp_path, name):
    monkeypatch.setitem(getattr(fixture, name), "mixed_open", "0" * 64)
    with pytest.raises(ValueError, match="reviewed .* ZIP|reviewed date ledger"):
        fixture.write_fixtures(tmp_path)
    assert not list(tmp_path.iterdir())


def test_changed_sidecar_pin_is_rejected_before_output_creation(fixture, monkeypatch, tmp_path):
    monkeypatch.setattr(fixture, "SIDECAR_SHA256", "0" * 64)
    with pytest.raises(ValueError, match="reviewed sidecar"):
        fixture.write_fixtures(tmp_path)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("attribute,value", (
    ("FAMILIES", ("mixed",)), ("VARIANTS", VARIANTS[:-1]), ("CASE_IDS", KEYS[:-1]),
    ("DESTINATION_LONGITUDE", .027266), ("ORIGIN", (.0062, .018)),
    ("QUERY_WINDOW_SECONDS", 359), ("MAX_TRIP_DURATION_MINUTES", 41), ("MAX_TRIP_DURATION_MINUTES", 40.0),
    ("MAX_WALKING_SECONDS", 1199), ("MAX_PUBLIC_TRANSPORT_RIDES", 3),
    ("ACCESS_SEARCH_SECONDS", 301), ("EGRESS_SEARCH_SECONDS", 419), ("MAX_SOURCE_SECONDS", 93059),
    ("CIVIL_DEPARTURE", "2026-10-14T01:01:00"), ("ANCHOR_DATE", "2026-10-14"),
    ("TIMEZONE", "UTC"), ("SOURCE_DATES", DATES[:-1]), ("FIXTURE_ID", "other"),
    ("PROJECTION_ID", "other"), ("FIXTURE_KIND", "other"), ("SIDECAR_NAME", "../other.json"),
    ("ONWARD_TRIP", TRIPS[0]), ("ONWARD_SHAPE", "other"), ("ONWARD_STOPS", STOPS[:-1]),
    ("ONWARD_SEQUENCES", (1, 2, 3, 4, 5, 6)), ("ONWARD_ARRIVALS", ARRIVALS[2][:-1]),
    ("ONWARD_DEPARTURES", DEPARTURES[2][:-1]), ("ONWARD_SHAPE_METRES", DISTANCES[:-1]),
))
def test_changed_fixture_scope_fails_before_writing(fixture, monkeypatch, tmp_path, attribute, value):
    monkeypatch.setattr(fixture, attribute, value)
    with pytest.raises(ValueError, match="input inventory"):
        fixture.write_fixtures(tmp_path)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("field,value", (("source_name", "../elsewhere.zip"), ("projected_name", "/elsewhere.zip"),
                                        ("fixture_kind", "other")))
def test_archive_inventory_cannot_redirect_or_relabel_outputs(fixture, monkeypatch, tmp_path, field, value):
    monkeypatch.setitem(fixture.SOURCE_FIXTURES[-1], field, value)
    with pytest.raises(ValueError, match="input inventory"):
        fixture.write_fixtures(tmp_path)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("field,value", (("id", "other"), ("projection_key", "mixed_open"),
                                        ("family", "mixed"), ("permission_variant", "open"), ("destination_lon", .027266)))
def test_query_metadata_cannot_change_a_case_identity_or_destination(fixture, monkeypatch, tmp_path, field, value):
    monkeypatch.setitem(fixture.QUERY_CASES[-1], field, value)
    with pytest.raises(ValueError, match="input inventory"):
        fixture.write_fixtures(tmp_path)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("attribute", ("SOURCE_ZIP_SHA256", "PROJECTED_ZIP_SHA256", "LEDGER_SHA256", "PERMISSIONS"))
def test_no_case_or_permission_variant_can_disappear(fixture, monkeypatch, tmp_path, attribute):
    mapping = getattr(fixture, attribute)
    monkeypatch.delitem(mapping, next(reversed(mapping)))
    with pytest.raises(ValueError, match="input inventory"):
        fixture.write_fixtures(tmp_path)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("attribute,value", (("ANCHOR_DATE", "2026-10-14"), ("TIMEZONE", "UTC"),
                                           ("SOURCE_DATES", DATES[:-1]), ("MAX_SOURCE_SECONDS", 118019)))
def test_the_frozen_projection_axis_must_remain_unchanged(fixture, monkeypatch, tmp_path, attribute, value):
    monkeypatch.setattr(fixture.projection, attribute, value)
    with pytest.raises(ValueError, match="frozen calendar projection axis"):
        fixture.write_fixtures(tmp_path)
    assert not list(tmp_path.iterdir())


def test_the_frozen_source_basis_must_be_unchanged(fixture, monkeypatch, tmp_path):
    source = fixture.prior._source
    def changed(family):
        tables = source(family)
        tables["shapes.txt"] = tables["shapes.txt"].replace(b",2000.397\n", b",2000.396\n")
        return tables
    monkeypatch.setattr(fixture.prior, "_source", changed)
    with pytest.raises(ValueError, match="frozen transfer-positions source basis"):
        fixture.write_fixtures(tmp_path)
    assert not list(tmp_path.iterdir())


def test_missing_or_symlinked_workspaces_are_refused(fixture, tmp_path):
    with pytest.raises(ValueError, match="regular loop-visits workspace"):
        fixture.write_fixtures(tmp_path / "missing")
    target, link = tmp_path / "target", tmp_path / "link"
    target.mkdir()
    try:
        link.symlink_to(target, target_is_directory=True)
    except OSError:
        pytest.skip("Filesystem does not permit this symlink test")
    with pytest.raises(ValueError, match="regular loop-visits workspace"):
        fixture.write_fixtures(link)
    assert not list(target.iterdir())
