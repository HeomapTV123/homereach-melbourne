"""Independent timetable, calendar, projection and staging requirements."""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta
import hashlib
import importlib
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile

import pytest

pytest.register_assert_rewrite("routing_projection_fixture_helpers")
from routing_projection_fixture_helpers import read_fixture_tables, service_seconds


FAMILIES = ("mixed", "same_day")
VARIANTS = ("valid", "first_boundary", "second_boundary", "remove_middle", "remove_last")
KEYS = tuple(f"{family}_{variant}" for family in FAMILIES for variant in VARIANTS)
ROLES = ("FIRST", "MIDDLE", "LAST")
DATES = ("2026-10-12", "2026-10-13", "2026-10-14", "2026-10-15")
MEMBERS = ("agency.txt", "stops.txt", "routes.txt", "trips.txt", "stop_times.txt", "calendar.txt", "shapes.txt", "feed_info.txt")
SIDECAR = "two-transfers-projections.json"
FILENAMES = tuple(f"two-transfers-{role}-{key}.gtfs.zip" for key in KEYS for role in ("source", "projected")) + (SIDECAR,)
STOP_ROWS = (
    ("A", "0.0060000"), ("B_IN", "0.0120000"), ("B_OUT", "0.0180000"),
    ("D", "0.0240000"), ("C", "0.0300000"), ("E", "0.0360000"),
)
PATTERNS = (("A", "B_IN"), ("B_OUT", "D"), ("C", "E"))
# Literal pins adopted from the separate complete archive/ledger audit.
REVIEWED_ARCHIVES = {'mixed_valid': ('0eac8aa5051875cbca7988986a7ee0c9683a3fb6ed65b5aaa46beef13b4dfacc',
                 '598d730bb7c50916640f3f827400a7582fb246cd86a01bf355b63307cee8861d'),
 'mixed_first_boundary': ('28422165f724c9187a8327421089cdba5a2e1c65626d9233e8d3f40d041ccc84',
                          '2f3eba1c25504d44e4d744bb674bbfcd4a5b3ff04e9045ec0b04935bd8469a7e'),
 'mixed_second_boundary': ('73c6b9fd348c9f922d132c02475eb34d5da3c0778481e555437dff1984c1d0c4',
                           '75fdfec68b74df9264d67c08f3f37307cd1f6a1c25fc7e8d9a3dc702a34a7fb2'),
 'mixed_remove_middle': ('700fd4a82ade457cc304735e68713d5d97d5b74faa9b68caedf0c574790f3d77',
                         '72278676fc618b628d90e0f7b5a3ac6c22fbfac106ad55e4660a8846b9d72026'),
 'mixed_remove_last': ('0c1b49fec310b8ccf0599d96ee382f31690a3e54f0de1f4abd2b52818b0f7694',
                       '952c70974d79c3c18e652dca510cc4e80e64859be729ebaef2381bc89ef7f485'),
 'same_day_valid': ('998f586c8641a6dbd2dd3271cb4bbc0837aa1f6834203742a3a4e549ef3e7b39',
                    '83aa760ddac2c873a23718c60e76a95b84adc5c693006a6122e6e3b33ab8ed77'),
 'same_day_first_boundary': ('cde8ec12fac0beec7c1f436db2429f2091aab3971a5234e50156d4f094400e94',
                             '9051903fe2d19b06629061cb6ff85e43e4eb52925c82d2f4f0654b4ef8744682'),
 'same_day_second_boundary': ('a871000945034041c196919989c0433cad4ecad5bcf107da486da64394a33cc5',
                              'ff883a6fc1222ebe14ea1496bc79439741dcd930c4f80d0832b1bbffe4e176b4'),
 'same_day_remove_middle': ('975640d9fbf7c6465a250886e323d9ed4118b454537239d6160da2772cac5daa',
                            'f8a4587c936824292f233816dc49ab0cf7b2145a8fd866b4e678400caccc0c18'),
 'same_day_remove_last': ('5a4713f6e70f167f81de0361fb8d590aadaa52877ce8ff64f09cbc3d7c6825a5',
                          'b5044eea2efd85438ba1ae7eed0ae977e222ced204fceef13696a3bfdee69bfd')}
REVIEWED_LEDGERS = {'mixed_valid': '801d2e5ffbf55235d71d147d76af07a2f4d4dd7dfac63c3af00ebb6329e6c808',
 'mixed_first_boundary': 'a4d54afa14cdc96daf0829c45d4f2116fbc448d1489d2709730fb6e3b7c978a1',
 'mixed_second_boundary': '65f8079c532342a95b79027d7b843dd7f65589c87671bd49273b1c632fcb2aaa',
 'mixed_remove_middle': 'dcf895d684c0c6e633cfb24482559ddba3e3db446d95ff728ef47d9b2917c5cf',
 'mixed_remove_last': 'd5d3caa6f8fe7fc133196033a5f67786378dc0d3f1b170f0229617c3cc0fafde',
 'same_day_valid': '1e17fd621a101a45c7312fc1325b9160024570ce90d4255a33c920911c16887b',
 'same_day_first_boundary': 'e21b6e83b588d74398b17de3ac22c683ca81076b2f34f52fe3de0730847b0fd6',
 'same_day_second_boundary': 'd144689bad78a1e4954440ef8b01f2c0932e8efd470c0f68b47d582a0c5b1749',
 'same_day_remove_middle': 'f0558d7b301e96271a905757a717ed8c6b4f0dcd7123b6b3a4e38633d231d534',
 'same_day_remove_last': '58a8737eece6f5e0f717e49e0e41d0b9c216eac0211bcdd7feb983320e8aa927'}
REVIEWED_SIDECAR = '3e03d23a0441473bcca56d6572bdb4ebade079ecc32beecc03deb0cd1ebff013'


@pytest.fixture
def fixture(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    return importlib.import_module("routing_two_transfers_fixture")


@pytest.fixture(scope="module")
def raw_cases():
    with pytest.MonkeyPatch.context() as patch:
        patch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
        module = importlib.import_module("routing_two_transfers_fixture")
        return {key: module._build_archives(key) for key in KEYS}


@pytest.fixture
def staged(fixture, tmp_path):
    fixture.write_fixtures(tmp_path)
    return tmp_path


def _clocks(family, variant, projected):
    first = ("25:05:00", "25:10:00") if family == "mixed" else ("01:05:00", "01:10:00")
    middle = ("01:22:07", "01:27:07") if variant == "first_boundary" else ("01:22:08", "01:27:08")
    last = ("01:39:15", "01:44:15") if variant == "second_boundary" else ("01:39:16", "01:44:16")
    values = (first, middle, last)
    return tuple(tuple("25" + value[2:] for value in pair) for pair in values) if projected else values


def _id(role, family, projected, service=False):
    original = "TWOTRANSFER_" + role + ("_SERVICE" if service else "")
    day = "20261013" if role == "FIRST" and family == "mixed" else "20261014"
    return "HRP_" + day + "_" + original if projected else original


def _expected_tables(family, variant, projected):
    roles = [role for role in ROLES if not projected or variant != "remove_" + role.lower()]
    clocks = dict(zip(ROLES, _clocks(family, variant, projected), strict=True))
    stops = dict(zip(ROLES, PATTERNS, strict=True))
    expected = {
        "agency.txt": [dict(agency_id="TWOTRANSFER", agency_name="HomeReach Fictional Two Transfers",
            agency_url="https://example.invalid/homereach-two-transfers", agency_timezone="Australia/Melbourne", agency_lang="en")],
        "stops.txt": [dict(stop_id="INTERSTOP_" + name, stop_name="Fictional " + name,
            stop_lat="0.0180000", stop_lon=longitude, location_type="0") for name, longitude in STOP_ROWS],
        "routes.txt": [dict(route_id="TWOTRANSFER_ROUTE_" + role, agency_id="TWOTRANSFER", route_short_name=role,
            route_long_name="Fictional two-transfer " + role.lower() + " bus", route_type="3") for role in ROLES],
        "trips.txt": [dict(route_id="TWOTRANSFER_ROUTE_" + role, service_id=_id(role, family, projected, True),
            trip_id=_id(role, family, projected), trip_headsign="Fictional East", direction_id="0",
            shape_id="TWOTRANSFER_SHAPE_" + role) for role in roles],
        "stop_times.txt": [dict(trip_id=_id(role, family, projected), arrival_time=clock, departure_time=clock,
            stop_id="INTERSTOP_" + stop, stop_sequence=sequence, pickup_type="0", drop_off_type="0", timepoint="1")
            for role in roles for sequence, stop, clock in zip(("10", "20"), stops[role], clocks[role], strict=True)],
        "calendar.txt": [dict(service_id=_id(role, family, projected, True), monday="0",
            tuesday="1" if projected or (role == "FIRST" and family == "mixed") else "0",
            wednesday="0" if projected or (role == "FIRST" and family == "mixed") else "1",
            thursday="0", friday="0", saturday="0", sunday="0",
            start_date="20261013" if projected else "20261012", end_date="20261013" if projected else "20261018") for role in roles],
        "shapes.txt": [dict(shape_id="TWOTRANSFER_SHAPE_" + role, shape_pt_lat="0.0180000",
            shape_pt_lon=dict(STOP_ROWS)[stop], shape_pt_sequence=sequence)
            for role in ROLES for sequence, stop in zip(("1", "2"), stops[role], strict=True)],
        "feed_info.txt": [dict(feed_publisher_name="HomeReach fictional two-transfer fixture",
            feed_publisher_url="https://example.invalid/homereach-two-transfers", feed_lang="en",
            feed_start_date="20261013" if projected else "20261012", feed_end_date="20261013" if projected else "20261018",
            feed_version=("homereach_two_transfers_projection_v1-" if projected else "homereach_two_transfers_v1-") + family + "_" + variant)],
    }
    if not projected and variant.startswith("remove_"):
        expected["calendar_dates.txt"] = [dict(service_id="TWOTRANSFER_" + variant[7:].upper() + "_SERVICE", date="20261014", exception_type="2")]
    return expected


def test_ten_inputs_and_twelve_queries_preserve_explicit_scope(fixture):
    assert fixture.CASE_IDS == KEYS
    assert (fixture.MAX_PUBLIC_TRANSPORT_RIDES, fixture.MAX_WALKING_SECONDS, fixture.MAX_TRIP_DURATION_MINUTES,
            fixture.ACCESS_SEARCH_SECONDS, fixture.EGRESS_SEARCH_SECONDS, fixture.MAX_SOURCE_SECONDS) == (3, 1800, 60, 300, 420, 90600)
    assert fixture.SOURCE_FIXTURES == tuple(dict(key=key, fixture_kind="two_transfers", case_id=key,
        source_name=f"two-transfers-source-{key}.gtfs.zip", projected_name=f"two-transfers-projected-{key}.gtfs.zip") for key in KEYS)
    expected = [dict(id=f"{family}_{variant}", projection_key=f"{family}_{variant}", family=family, variant=variant,
        civil_departure="2026-10-14T01:00:00", destination_lon=.0359, max_public_transport_rides=3)
        for family in FAMILIES for variant in VARIANTS]
    expected.extend(dict(id=family + "_two_rides", projection_key=family + "_valid", family=family, variant="two_rides",
        civil_departure="2026-10-14T01:00:00", destination_lon=.0359, max_public_transport_rides=2) for family in FAMILIES)
    assert list(fixture.QUERY_CASES) == expected
    assert fixture.request_spec("2026-10-14T01:00:00") == dict(native_date="2026-10-13", from_time=90000, to_time=90360)


@pytest.mark.parametrize("family", FAMILIES)
@pytest.mark.parametrize("variant", VARIANTS)
@pytest.mark.parametrize("projected", (False, True))
def test_every_csv_row_follows_the_independent_six_stop_contract(raw_cases, family, variant, projected):
    raw = raw_cases[family + "_" + variant][int(projected)]
    expected = _expected_tables(family, variant, projected)
    members = MEMBERS + (("calendar_dates.txt",) if "calendar_dates.txt" in expected else ())
    _, observed = read_fixture_tables(BytesIO(raw), members=members)
    assert observed == expected
    with ZipFile(BytesIO(raw)) as archive:
        assert all(info.create_system == 3 and info.external_attr == 0o100644 << 16 for info in archive.infolist())


@pytest.mark.parametrize("family", FAMILIES)
@pytest.mark.parametrize("variant", VARIANTS)
def test_all_twelve_dated_instances_and_calendar_decisions_are_retained(raw_cases, family, variant):
    ledger = raw_cases[family + "_" + variant][2]
    expected_instances, expected_decisions = [], []
    for date in DATES:
        for role, stops, clocks in zip(ROLES, PATTERNS, _clocks(family, variant, False), strict=True):
            day = "2026-10-13" if role == "FIRST" and family == "mixed" else "2026-10-14"
            removed = variant == "remove_" + role.lower() and date == "2026-10-14"
            active = date == day and not removed
            original = list(map(service_seconds, clocks))
            shift = (datetime.fromisoformat(date) - datetime(2026, 10, 13)).days * 86400
            civil = [(datetime.fromisoformat(date) + timedelta(seconds=value)).isoformat() for value in original]
            service = "TWOTRANSFER_" + role + "_SERVICE"
            instance_service = "HRP_" + date.replace("-", "") + "_" + service if active else None
            expected_decisions.append(dict(original_service_id=service, original_service_date=date,
                calendar_in_range=True, calendar_weekday_active=date == day, calendar_exception_type=2 if removed else None,
                active=active, projected_service_id=instance_service))
            expected_instances.append(dict(original_trip_id="TWOTRANSFER_" + role, original_route_id="TWOTRANSFER_ROUTE_" + role,
                original_service_id=service, original_service_date=date, active=active,
                projected_trip_id="HRP_" + date.replace("-", "") + "_TWOTRANSFER_" + role if active else None,
                projected_service_id=instance_service, original_stop_ids=["INTERSTOP_" + stop for stop in stops],
                original_arrivals=original, original_departures=original,
                projected_arrivals=[value + shift for value in original] if active else None,
                projected_departures=[value + shift for value in original] if active else None,
                civil_arrivals=civil, civil_departures=civil))
    assert json.dumps(ledger["instances"], sort_keys=True) == json.dumps(expected_instances, sort_keys=True)
    assert json.dumps(ledger["calendar_decisions"], sort_keys=True) == json.dumps(expected_decisions, sort_keys=True)
    assert ledger["max_source_seconds"] == (90600 if family == "mixed" else 6255 if variant == "second_boundary" else 6256)
    queries = [family + "_" + variant] + ([family + "_two_rides"] if variant == "valid" else [])
    assert ledger["coverage"] == dict(max_source_seconds_cap=90600, lookback_days=1, query_window_seconds=360,
        max_trip_duration_minutes=60, scope="fixed_dates_without_dst_transition", all_required_dates_covered=True,
        queries=[dict(id=key, civil_departure="2026-10-14T01:00:00", latest_arrival="2026-10-14T02:06:00",
            earliest_service_date="2026-10-13", latest_service_date="2026-10-14",
            required_service_dates=["2026-10-13", "2026-10-14"], covered=True) for key in queries])
    assert ledger["original_source_unchanged"] is True and ledger["production_ready"] is False


def test_all_outputs_match_the_separately_reviewed_pins(fixture, tmp_path):
    assert fixture.SOURCE_ZIP_SHA256 == {key: value[0] for key, value in REVIEWED_ARCHIVES.items()}
    assert fixture.PROJECTED_ZIP_SHA256 == {key: value[1] for key, value in REVIEWED_ARCHIVES.items()}
    assert fixture.LEDGER_SHA256 == REVIEWED_LEDGERS and fixture.SIDECAR_SHA256 == REVIEWED_SIDECAR
    assert tuple(REVIEWED_ARCHIVES) == KEYS
    first, second = tmp_path / "first", tmp_path / "second"
    first.mkdir()
    second.mkdir()
    assert fixture.write_fixtures(first) == fixture.write_fixtures(second) == FILENAMES
    assert {path.name for path in first.iterdir()} == set(FILENAMES)
    assert all((first / name).read_bytes() == (second / name).read_bytes() for name in FILENAMES)
    ledgers = fixture.verify_inputs(first)
    assert tuple(ledgers) == KEYS
    assert (first / SIDECAR).read_bytes() == fixture.sidecar_bytes(ledgers)
    assert hashlib.sha256((first / SIDECAR).read_bytes()).hexdigest() == REVIEWED_SIDECAR
    for key, ledger in ledgers.items():
        assert ledger == fixture.expected_ledger(key)
        assert hashlib.sha256(fixture.sidecar_bytes(ledger)).hexdigest() == REVIEWED_LEDGERS[key]


@pytest.mark.parametrize("name", FILENAMES)
@pytest.mark.parametrize("damage", ("missing", "changed", "extra", "symlink"))
def test_every_staged_input_requires_exact_regular_bytes(fixture, staged, name, damage):
    path = staged / name
    content = path.read_bytes()
    path.unlink()
    if damage == "changed":
        path.write_bytes(b"!" + content[1:])
    elif damage == "extra":
        path.write_bytes(content + b" ")
    elif damage == "symlink":
        target = staged / "target"
        target.write_bytes(content)
        path.symlink_to(target)
    with pytest.raises(ValueError, match="Missing|irregular|Changed"):
        fixture.verify_inputs(staged)


@pytest.mark.parametrize("name", FILENAMES)
def test_an_existing_output_prevents_any_writes(fixture, tmp_path, name):
    (tmp_path / name).write_bytes(b"user data")
    with pytest.raises(ValueError, match="already exists"):
        fixture.write_fixtures(tmp_path)
    assert {p.name: p.read_bytes() for p in tmp_path.iterdir()} == {name: b"user data"}


@pytest.mark.parametrize("key", (None, True, 0, [], {}, "mixed", "mixed_two_rides", "same_day_two_rides", "../mixed_valid"))
def test_only_source_case_keys_have_archives(fixture, key):
    with pytest.raises(ValueError, match="Unknown"):
        fixture._build_archives(key)


@pytest.mark.parametrize("field", ("pickup_type", "drop_off_type"))
@pytest.mark.parametrize("position", range(6))
@pytest.mark.parametrize("value", ("2", "3", ""))
def test_unsupported_passenger_actions_fail_before_staging(fixture, monkeypatch, tmp_path, field, position, value):
    source = fixture._source
    def changed(key):
        tables = source(key)
        rows = fixture.projection._rows(tables["stop_times.txt"])
        rows[position][field] = value
        tables["stop_times.txt"] = fixture.projection._csv_like(tables["stop_times.txt"], rows)
        return tables
    monkeypatch.setattr(fixture, "_source", changed)
    with pytest.raises(ValueError, match="permission|canonical"):
        fixture.write_fixtures(tmp_path)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("name", ("SOURCE_ZIP_SHA256", "PROJECTED_ZIP_SHA256", "LEDGER_SHA256"))
def test_changed_or_pending_pins_are_not_approved_by_regeneration(fixture, monkeypatch, tmp_path, name):
    monkeypatch.setattr(fixture, name, dict.fromkeys(KEYS, "0" * 64))
    with pytest.raises(ValueError, match="independently reviewed"):
        fixture.write_fixtures(tmp_path)
    assert not list(tmp_path.iterdir())


def test_changed_sidecar_pin_prevents_all_writes(fixture, monkeypatch, tmp_path):
    monkeypatch.setattr(fixture, "SIDECAR_SHA256", "0" * 64)
    with pytest.raises(ValueError, match="sidecar"):
        fixture.write_fixtures(tmp_path)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("attribute,value", (
    ("MAX_PUBLIC_TRANSPORT_RIDES", 4), ("MAX_WALKING_SECONDS", 1200), ("MAX_TRIP_DURATION_MINUTES", 40),
    ("QUERY_WINDOW_SECONDS", 360.0), ("MAX_SOURCE_SECONDS", 118020), ("ACCESS_SEARCH_SECONDS", 420),
    ("EGRESS_SEARCH_SECONDS", 300), ("DESTINATION_LONGITUDE", .0358), ("ORIGIN", (.006, .018)),
    ("TIMEZONE", "UTC"), ("SOURCE_DATES", DATES[:-1]), ("FIXTURE_ID", "altered"),
    ("VARIANTS", VARIANTS[:-1]), ("ROLES", ROLES[::-1]), ("CASE_IDS", KEYS[::-1]),
))
def test_changed_fixture_scope_is_refused_before_creation(fixture, monkeypatch, tmp_path, attribute, value):
    monkeypatch.setattr(fixture, attribute, value)
    with pytest.raises(ValueError, match="scope|inventory"):
        fixture.write_fixtures(tmp_path)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("attribute,field,value", (
    ("SOURCE_FIXTURES", "source_name", "../escape.zip"), ("SOURCE_FIXTURES", "key", "mixed_two_rides"),
    ("QUERY_CASES", "max_public_transport_rides", 4), ("QUERY_CASES", "projection_key", "same_day_valid"),
    ("QUERY_CASES", "variant", "two_rides"), ("QUERY_CASES", "destination_lon", .030),
))
def test_inventory_records_cannot_redirect_or_relabel_queries(fixture, monkeypatch, tmp_path, attribute, field, value):
    records = deepcopy(getattr(fixture, attribute))
    records[0][field] = value
    monkeypatch.setattr(fixture, attribute, records)
    with pytest.raises(ValueError, match="inventory"):
        fixture.write_fixtures(tmp_path)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("attribute,value", (("ANCHOR_DATE", "2026-10-14"), ("TIMEZONE", "UTC"),
    ("SOURCE_DATES", DATES[:-1]), ("MAX_SOURCE_SECONDS", 90600)))
def test_shared_projection_axis_remains_frozen(fixture, monkeypatch, tmp_path, attribute, value):
    monkeypatch.setattr(fixture.projection, attribute, value)
    with pytest.raises(ValueError, match="frozen projection"):
        fixture.write_fixtures(tmp_path)
    assert not list(tmp_path.iterdir())


def test_source_and_inactive_ledger_changes_need_independent_review(fixture, monkeypatch, tmp_path):
    original = fixture.projection._trip_projection
    def changed(*args):
        instances, trips, times = original(*args)
        instances[0]["original_arrivals"][0] += 1
        return instances, trips, times
    monkeypatch.setattr(fixture.projection, "_trip_projection", changed)
    with pytest.raises(ValueError, match="independently reviewed"):
        fixture.write_fixtures(tmp_path)
    assert not list(tmp_path.iterdir())


def test_missing_and_symlinked_workspaces_are_refused(fixture, tmp_path):
    missing, target, linked = tmp_path / "missing", tmp_path / "target", tmp_path / "linked"
    target.mkdir()
    linked.symlink_to(target, target_is_directory=True)
    for path in (missing, linked):
        with pytest.raises(ValueError, match="regular"):
            fixture.write_fixtures(path)
    assert not list(target.iterdir())
