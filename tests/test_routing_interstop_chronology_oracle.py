"""Declared before/after observations, not corrected native execution evidence.

The frozen baseline test declarations supply independent schedules and paths.
No candidate adapter, native routing package or network connection is used.
"""
from __future__ import annotations

import ast
import builtins
from copy import deepcopy
from datetime import datetime, timedelta
import hashlib
from pathlib import Path
import socket
import sys

import pytest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import routing_interstop_chronology_oracle as m
import test_routing_interstop_transfer_oracle as declared


ADAPTER_PATH = "scripts/routing_interstop_chronology_adapter.py"
SOURCE_HASHES = {**declared.SOURCE_HASHES,
    "r5/transfer_leg.py": "36516659d0defcce9f4e59716efa2214e770d75438a020dfc751113432d16ee1",
    "r5/direct_leg.py": "8b25383a67eec7434d37931a2ef5055a03cc21aa6b9d191ffdadaeb6950bad1e",
    "r5/transport_network.py": "bf830fcbec6325e61421449337d2a7d581bb13641bfbf92e841b4f481b2069a1",
    "r5/access_leg.py": "c65e2516e5be1a2f2be9001bb3fe11ec629fe59b44710b5827683289bbbb1877",
    "r5/egress_leg.py": "3577bef0191a6dac06bd28593b988c1549d0f737cdcd63325fb1ee2cf6fcfe58",
    "r5/transit_leg.py": "f0cae994accc9b9937962ec6439c842f838065e98d196b65f8d3df885768360f"}
ATTRIBUTES = ["transport_mode", "departure_time", "distance", "travel_time", "wait_time",
              "feed", "agency_id", "route_id", "start_stop_id", "end_stop_id", "geometry"]
CLASSES = ["AccessLeg", "TransitLeg", "TransferLeg", "TransitLeg", "EgressLeg"]


@pytest.fixture(autouse=True)
def prohibit_native_and_network(monkeypatch):
    original_import = builtins.__import__

    def guarded_import(name, *args, **kwargs):
        if name.split(".")[0] in {"r5py", "jpype", "java", "geopandas", "rasterio"}:
            raise AssertionError("Chronology oracle tests must not import a native runtime")
        return original_import(name, *args, **kwargs)

    def guarded_network(*args, **kwargs):
        raise AssertionError("Chronology oracle tests must not use network connections")

    monkeypatch.setattr(builtins, "__import__", guarded_import)
    monkeypatch.setattr(socket, "create_connection", guarded_network)
    monkeypatch.setattr(socket.socket, "connect", guarded_network)


def _extras(rows):
    entries = []
    for row in rows:
        segment = row["segment"]
        walking = segment % 2 == 0
        arrival = datetime.fromisoformat(row["departure_time"]) + timedelta(seconds=row["travel_time_seconds"])
        entries.append({"option": row["option"], "segment": segment, "class_name": CLASSES[segment],
            "attribute_names": sorted(ATTRIBUTES + (["arrival_time"] if walking else [])),
            "feed": None if walking else "declared", "arrival_time_present": walking,
            "arrival_time": arrival.isoformat() if walking else None})
    return entries


def _audit(query):
    corrected = deepcopy(query["rows"])
    raw = deepcopy(corrected)
    modifications = []
    for start in range(0, len(raw), 5):
        rows = raw[start:start + 5]
        rows[2]["departure_time"], rows[2]["wait_time_seconds"] = "2026-10-14T01:11:00", 59.0
        rows[3]["wait_time_seconds"] = 114.0
        modifications.append({"option": rows[0]["option"],
            "raw_transfer_departure": "2026-10-14T01:11:00", "corrected_transfer_departure": "2026-10-14T01:10:00",
            "raw_transfer_wait_seconds": 59.0, "corrected_transfer_wait_seconds": 0.0,
            "raw_bus_wait_seconds": 114.0, "corrected_bus_wait_seconds": 113.0,
            "raw_transfer_arrival": "2026-10-14T01:22:07", "corrected_transfer_arrival": "2026-10-14T01:21:07",
            "physical_transfer_seconds": 667.0, "native_transfer_seconds": 666})
    adapter_hash = hashlib.sha256((ROOT / ADAPTER_PATH).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    return {"name": "r5py-four-stop-interstop-transfer-chronology", "version": 1, "r5py": "1.1.7",
        "case_id": query["id"], "adapter_source_sha256": adapter_hash, "upstream_source_sha256": deepcopy(SOURCE_HASHES),
        "applied": True, "restored": True, "requests_attempted": 1, "requests_completed": 1,
        "raw_options": len(raw) // 5, "corrected_options": len(corrected) // 5,
        "raw_rows": raw, "corrected_rows": corrected, "raw_leg_extras": _extras(raw),
        "corrected_leg_extras": _extras(corrected), "modifications": modifications,
        "explicit_egress_pad_seconds": 60, "egress_padding_policy": "preserved_explicit_60_seconds",
        "rejected_options_count": 0, "original_trips_unchanged": True, "request_unchanged": True,
        "physical_attributes_unchanged": True, "option_order_count_unchanged": True,
        "scoped_binding_unchanged": True, "native_transfers_unchanged": True,
        "request_before": {"python_departure": "2026-10-13T00:00:00", "native": declared._request()},
        "request_after": {"python_departure": "2026-10-13T00:00:00", "native": declared._request()}}


def make_report(tmp_path):
    report = declared.make_report(tmp_path)
    adapter_hash = hashlib.sha256((ROOT / ADAPTER_PATH).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    report.update(chronology_correction_used=True, original_serialization_retained=True,
        egress_padding_policy="preserved_explicit_60_seconds", production_correction=False, routing_ready=False,
        execution_source_sha256={ADAPTER_PATH: adapter_hash})
    for query in report["queries"]:
        query["chronology_correction"] = _audit(query)
    return report


@pytest.fixture(scope="module")
def original_report(tmp_path_factory):
    return make_report(tmp_path_factory.mktemp("chronology-oracle"))


@pytest.fixture
def report(original_report):
    return deepcopy(original_report)


def _query(report, index=0):
    return report["queries"][index]


def _fail(report, fragment=None):
    problems = m.validate_interstop_chronology(report)
    assert problems and report["cases_passed"] < 8
    assert report["chronology_correction_verified"] is False
    if fragment:
        assert any(fragment.casefold() in problem.casefold() for problem in problems), problems
    return problems


def test_declared_correction_passes_unchanged_core_and_reproduces_original_failure(report):
    raw = deepcopy(report)
    assert m.validate_interstop_chronology(report) == []
    assert (report["cases_passed"], report["positive_cases_passed"], report["negative_cases_passed"]) == (8, 2, 6)
    assert report["native_cases_passed"] == report["python_cases_passed"] == report["chronology_cases_passed"] == 8
    assert report["chronology_correction_verified"] is report["original_baseline_reproduced"] is True
    assert report["chronology_options_checked"] == 2 and report["chronology_fields_changed"] == 6
    assert (report["original_cases_passed"], report["original_positive_cases_passed"],
            report["original_negative_cases_passed"]) == (6, 0, 6)
    assert report["original_native_cases_passed"] == 8 and report["original_python_cases_passed"] == 6
    assert len(report["original_problems"]) == 8
    assert report["queries"] == raw["queries"] and report["projections"] == raw["projections"]
    corrected = report["case_diagnostics"][0]["duration_accounting"][0]
    original = report["original_case_diagnostics"][0]["duration_accounting"][0]
    assert corrected["native_transfer_seconds"] == original["native_transfer_seconds"] == 666
    assert corrected["physical_transfer_walk_seconds"] == original["physical_transfer_walk_seconds"] == 667.0
    assert corrected["second_bus_chronological_wait_seconds"] == 113.0
    assert corrected["egress_pad_seconds"] == 60.0
    assert corrected["accounted_seconds"] == corrected["elapsed_seconds"] == 1725.0
    assert corrected["raw_sum_matches_elapsed"] is False
    assert original["raw_sum_matches_elapsed"] is True and original["accounted_minus_elapsed_seconds"] == 60.0
    assert len(original["problems"]) == 4 and corrected["problems"] == []


@pytest.mark.parametrize("key,value", [
    ("chronology_correction_used", False), ("original_serialization_retained", False),
    ("egress_padding_policy", "hidden_in_wait"), ("production_correction", True), ("routing_ready", True),
    ("chronology_correction_used", 1), ("original_serialization_retained", None),
])
def test_complete_experiment_scope_is_required(report, key, value):
    report[key] = value
    _fail(report, "Chronology experiment scope")
    assert report["chronology_cases_passed"] == 0


@pytest.mark.parametrize("field,value", [
    ("name", "other"), ("version", 2), ("version", True), ("r5py", "1.1.8"),
    ("case_id", "same_day_transfer"), ("adapter_source_sha256", "b" * 64),
    ("applied", False), ("restored", False), ("requests_attempted", 0), ("requests_attempted", 2),
    ("requests_completed", 0), ("requests_completed", True), ("explicit_egress_pad_seconds", 0),
    ("egress_padding_policy", "removed"), ("rejected_options_count", 1),
    ("original_trips_unchanged", False), ("request_unchanged", False), ("physical_attributes_unchanged", False),
    ("option_order_count_unchanged", False), ("scoped_binding_unchanged", False), ("native_transfers_unchanged", False),
    ("raw_options", 0), ("corrected_options", 2), ("raw_options", True),
])
def test_scope_binding_lifecycle_and_counts_are_checked(report, field, value):
    _query(report)["chronology_correction"][field] = value
    _fail(report, "Chronology correction")


@pytest.mark.parametrize("relative", sorted(SOURCE_HASHES))
def test_each_upstream_source_is_pinned_independently(report, relative):
    _query(report)["chronology_correction"]["upstream_source_sha256"][relative] = "f" * 64
    _fail(report, "upstream_source_sha256")


@pytest.mark.parametrize("change", ["invalid_map", "missing_adapter", "bad_digest", "different_digest", "missing_pin", "extra_pin"])
def test_source_inventories_are_complete_and_bound_to_parent(report, change):
    if change == "invalid_map": report["execution_source_sha256"] = None
    elif change == "missing_adapter": report["execution_source_sha256"].pop(ADAPTER_PATH)
    elif change == "bad_digest": report["execution_source_sha256"][ADAPTER_PATH] = "not-a-digest"
    elif change == "different_digest": report["execution_source_sha256"][ADAPTER_PATH] = "b" * 64
    elif change == "missing_pin": _query(report)["chronology_correction"]["upstream_source_sha256"].pop("r5/trip.py")
    else: _query(report)["chronology_correction"]["upstream_source_sha256"]["r5/other.py"] = "f" * 64
    _fail(report, "source")


@pytest.mark.parametrize("index", range(2, 8))
@pytest.mark.parametrize("change", ["missing", "no_restore", "filtered", "fake_original"])
def test_every_negative_has_complete_zero_change_audit(report, index, change):
    query = _query(report, index)
    if change == "missing": query.pop("chronology_correction")
    elif change == "no_restore": query["chronology_correction"]["restored"] = False
    elif change == "filtered": query["chronology_correction"]["rejected_options_count"] = 1
    else: query["chronology_correction"]["raw_rows"] = deepcopy(_query(report)["chronology_correction"]["raw_rows"])
    _fail(report)
    assert report["case_diagnostics"][index]["status"] == "failed"


@pytest.mark.parametrize("snapshot", ["request_before", "request_after"])
@pytest.mark.parametrize("change", ["missing", "python_date", "native_date", "from_time", "walking_speed", "coordinates", "extra_key"])
def test_complete_request_snapshots_are_independent(report, snapshot, change):
    audit = _query(report)["chronology_correction"]
    if change == "missing": audit.pop(snapshot)
    elif change == "python_date": audit[snapshot]["python_departure"] = "2026-10-14T00:00:00"
    elif change == "native_date": audit[snapshot]["native"]["native_date"] = "2026-10-14"
    elif change == "from_time": audit[snapshot]["native"]["from_time"] += 1
    elif change == "walking_speed": audit[snapshot]["native"]["walk_speed_mps"] = 2.0
    elif change == "coordinates": audit[snapshot]["native"]["from_lon"] = 0.006
    else: audit[snapshot]["unchecked"] = True
    _fail(report, snapshot)


@pytest.mark.parametrize("which", ["raw_rows", "corrected_rows"])
@pytest.mark.parametrize("change", ["missing", "not_list", "missing_leg", "reordered", "duplicate", "option", "bool_option", "bool_segment", "added_field", "removed_field"])
def test_complete_row_structure_order_and_identity_are_preserved(report, which, change):
    audit = _query(report)["chronology_correction"]
    rows = audit[which]
    if change == "missing": audit.pop(which)
    elif change == "not_list": audit[which] = {}
    elif change == "missing_leg": rows.pop()
    elif change == "reordered": rows[1], rows[2] = rows[2], rows[1]
    elif change == "duplicate": rows.extend(deepcopy(rows))
    elif change == "option": rows[2]["option"] = 1
    elif change == "bool_option": rows[2]["option"] = False
    elif change == "bool_segment": rows[1]["segment"] = True
    elif change == "added_field": rows[2]["hidden_mutation"] = 7
    else: rows[2].pop("route_id")
    _fail(report)


@pytest.mark.parametrize("segment,field,value", [
    (0, "departure_time", "2026-10-14T01:00:28"), (0, "travel_time_seconds", 13.0),
    (1, "departure_time", "2026-10-14T01:05:01"), (1, "agency_id", "OTHER"),
    (1, "route_id", "INTERSTOP_ROUTE_BC"), (1, "start_stop_id", "INTERSTOP_B_IN"),
    (2, "distance_m", 668.0), (2, "travel_time_seconds", 666.0), (2, "end_stop_id", "INTERSTOP_B_OUT"),
    (3, "travel_time_seconds", 301.0), (4, "departure_time", "2026-10-14T01:28:00"),
    (4, "wait_time_seconds", 60.0), (4, "distance_m", 12.0),
])
def test_undeclared_changes_fail_even_if_audit_rows_match_actual_output(report, segment, field, value):
    query = _query(report)
    query["rows"][segment][field] = value
    query["chronology_correction"]["corrected_rows"][segment][field] = value
    _fail(report)


def test_each_geometry_coordinate_is_preserved_exactly_beyond_broad_geometry_tolerance(report):
    query = _query(report)
    query["rows"][2]["geometry"]["coordinates"][0][0] += 0.000000001
    query["chronology_correction"]["corrected_rows"] = deepcopy(query["rows"])
    _fail(report, "three declared")


@pytest.mark.parametrize("field", ["departure_time", "wait_time_seconds"])
def test_omitted_transfer_correction_is_not_accepted(report, field):
    query = _query(report)
    audit = query["chronology_correction"]
    query["rows"][2][field] = audit["raw_rows"][2][field]
    audit["corrected_rows"] = deepcopy(query["rows"])
    _fail(report)


def test_audit_cannot_replace_actual_table_serialization(report):
    _query(report)["rows"][3]["wait_time_seconds"] = 114.0
    _fail(report, "actual table serializer output")


@pytest.mark.parametrize("change", ["missing", "empty", "duplicate", "option", "raw_wait", "new_wait", "arrival", "physical", "native", "extra_key"])
def test_modification_ledger_is_recomputed_from_rows_and_native_distance(report, change):
    audit = _query(report)["chronology_correction"]
    if change == "missing": audit.pop("modifications")
    elif change == "empty": audit["modifications"] = []
    elif change == "duplicate": audit["modifications"].append(deepcopy(audit["modifications"][0]))
    else:
        fields = {"option": ("option", 9), "raw_wait": ("raw_bus_wait_seconds", 113.0),
            "new_wait": ("corrected_bus_wait_seconds", 114.0), "arrival": ("corrected_transfer_arrival", "2026-10-14T01:21:06"),
            "physical": ("physical_transfer_seconds", 666.0), "native": ("native_transfer_seconds", 667),
            "extra_key": ("hidden_change", True)}
        field, value = fields[change]
        audit["modifications"][0][field] = value
    _fail(report, "modification ledger")


@pytest.mark.parametrize("which", ["raw_leg_extras", "corrected_leg_extras"])
@pytest.mark.parametrize("change", ["missing", "short", "order", "class", "attribute_missing", "attribute_added", "feed", "walk_feed", "arrival_presence", "arrival", "extra_field"])
def test_complete_object_attributes_and_class_ownership_are_bound(report, which, change):
    audit = _query(report)["chronology_correction"]
    entries = audit[which]
    if change == "missing": audit.pop(which)
    elif change == "short": entries.pop()
    elif change == "order": entries[0], entries[1] = entries[1], entries[0]
    elif change == "class": entries[2]["class_name"] = "DirectLeg"
    elif change == "attribute_missing": entries[2]["attribute_names"].remove("geometry")
    elif change == "attribute_added": entries[2]["attribute_names"].append("unchecked")
    elif change == "feed": entries[1]["feed"] = "another-feed"
    elif change == "walk_feed": entries[2]["feed"] = "declared"
    elif change == "arrival_presence": entries[1]["arrival_time_present"] = True
    elif change == "arrival": entries[2]["arrival_time"] = "2026-10-14T01:21:06"
    else: entries[2]["hidden"] = "mutation"
    _fail(report)


def test_preserving_same_wrong_feed_in_both_snapshots_still_fails_native_binding(report):
    audit = _query(report)["chronology_correction"]
    for which in ("raw_leg_extras", "corrected_leg_extras"):
        audit[which][1]["feed"] = "forged-feed"
    _fail(report, "native catalog")


@pytest.mark.parametrize("value", [float("nan"), float("inf"), -1.0, True])
@pytest.mark.parametrize("field", ["travel_time_seconds", "distance_m", "wait_time_seconds"])
def test_nonfinite_negative_and_boolean_values_fail(report, field, value):
    _query(report)["chronology_correction"]["raw_rows"][2][field] = value
    _fail(report)


@pytest.mark.parametrize("value", ["", " 2026-10-14T01:11:00", "2026-10-14T01:11:00+11:00", None])
def test_original_timestamp_format_is_checked(report, value):
    _query(report)["chronology_correction"]["raw_rows"][2]["departure_time"] = value
    _fail(report)


def _timing_pair(native_seconds=666, physical=667.0, gap=61):
    corrected = declared._rows()
    first_arrival = datetime(2026, 10, 14, 1, 10)
    bus_departure = first_arrival + timedelta(seconds=physical + gap)
    corrected[2]["travel_time_seconds"] = physical
    corrected[3]["departure_time"] = bus_departure.isoformat()
    corrected[3]["wait_time_seconds"] = float(gap)
    raw = deepcopy(corrected)
    raw[2]["departure_time"] = (first_arrival + timedelta(seconds=60)).isoformat()
    raw[2]["wait_time_seconds"] = float(native_seconds + 60 - physical)
    raw[3]["wait_time_seconds"] = float(physical + gap - native_seconds)
    return raw, corrected


@pytest.mark.parametrize("gap", [59, 60, 61])
def test_declared_physical_boarding_boundary_is_strict(gap):
    raw, corrected = _timing_pair(gap=gap)
    if gap <= 60:
        with pytest.raises(ValueError, match="strict 60-second"):
            m._modification(raw, corrected, 666)
    else:
        change = m._modification(raw, corrected, 666)
        assert change["corrected_bus_wait_seconds"] == 61.0


@pytest.mark.parametrize("millimetres,expected", [(666999, 666), (667000, 667), (667001, 667)])
def test_declared_native_floor_does_not_replace_physical_duration(millimetres, expected):
    observed = {"street_transfers_before": [{"stop_id": "INTERSTOP_B_IN", "transfers": [
        {"to_stop_id": "INTERSTOP_B_OUT", "distance_mm": millimetres}]}]}
    native_seconds = m._native_duration(observed)
    assert native_seconds == expected
    raw, corrected = _timing_pair(native_seconds, float(native_seconds + 1), gap=60)
    assert raw[3]["wait_time_seconds"] == 61.0  # Native feasibility would clear its strict slack.
    with pytest.raises(ValueError, match="strict 60-second"):
        m._modification(raw, corrected, native_seconds)
    raw, corrected = _timing_pair(native_seconds, float(native_seconds + 1), gap=61)
    change = m._modification(raw, corrected, native_seconds)
    assert change["physical_transfer_seconds"] == native_seconds + 1
    assert change["corrected_bus_wait_seconds"] == 61.0


@pytest.mark.parametrize("gap", [-1, 0])
def test_negative_wait_is_never_clipped_or_hidden(gap):
    raw, corrected = _timing_pair(gap=gap)
    corrected[3]["wait_time_seconds"] = 0.0
    with pytest.raises(ValueError, match="strict 60-second"):
        m._modification(raw, corrected, 666)


def test_fractional_physical_duration_is_refused_by_declared_integer_contract():
    raw, corrected = _timing_pair(physical=667.5)
    with pytest.raises(ValueError, match="integer seconds"):
        m._modification(raw, corrected, 666)


@pytest.mark.parametrize("pad", [0, 59, 61, 120])
def test_final_padding_cannot_be_removed_changed_or_double_counted(report, pad):
    query = _query(report)
    departure = (datetime(2026, 10, 14, 1, 28) + timedelta(seconds=pad)).isoformat()
    for rows in (query["rows"], query["chronology_correction"]["raw_rows"], query["chronology_correction"]["corrected_rows"]):
        rows[4]["departure_time"] = departure
    query["chronology_correction"]["raw_leg_extras"] = _extras(query["chronology_correction"]["raw_rows"])
    query["chronology_correction"]["corrected_leg_extras"] = _extras(query["chronology_correction"]["corrected_rows"])
    _fail(report, "egress")


def test_original_snapshot_cannot_be_replaced_with_an_already_corrected_example(report):
    query = _query(report)
    query["chronology_correction"]["raw_rows"] = deepcopy(query["rows"])
    _fail(report, "Uncorrected")
    assert report["original_baseline_reproduced"] is False


def test_arbitrary_original_failure_is_not_the_known_baseline(report):
    _query(report)["chronology_correction"]["raw_rows"][1]["route_id"] = "WRONG"
    _fail(report)
    assert report["original_baseline_reproduced"] is False


def _add_second_option(query):
    sample = query["native_control"]["samples"][1]
    sample.update(departure_seconds=90028, derived_civil_departure="2026-10-14T01:00:28", chains=[declared._chain(90028)])
    extra = deepcopy(query["rows"])
    for row in extra:
        row["option"] = 1
    extra[0]["departure_time"], extra[1]["wait_time_seconds"] = "2026-10-14T01:00:28", 260.0
    query["rows"].extend(extra)
    query["chronology_correction"] = _audit(query)


def test_valid_alternative_native_sample_inventory_is_not_hardcoded_to_38(report):
    _add_second_option(_query(report))
    assert m.validate_interstop_chronology(report) == []
    assert report["chronology_options_checked"] == 3 and report["chronology_fields_changed"] == 9
    assert len(report["original_problems"]) == 12
    first = report["case_diagnostics"][0]
    assert first["native_path_count"] == first["options_checked"] == first["chronology_options_checked"] == 2


def test_coherent_relabeling_of_every_snapshot_and_ledger_cannot_hide_serializer_order(report):
    query = _query(report)
    audit = query["chronology_correction"]
    for rows in (query["rows"], audit["raw_rows"], audit["corrected_rows"],
                 audit["raw_leg_extras"], audit["corrected_leg_extras"]):
        for row in rows:
            row["option"] = 7
    audit["modifications"][0]["option"] = 7
    _fail(report, "option/segment identity")


@pytest.mark.parametrize("change", ["drop_corrected", "drop_both", "reorder", "later_mutation", "duplicate_modification"])
def test_no_later_option_can_be_dropped_reordered_or_escape_validation(report, change):
    query = _query(report)
    _add_second_option(query)
    audit = query["chronology_correction"]
    if change == "drop_corrected":
        query["rows"] = query["rows"][:5]
        audit["corrected_rows"] = deepcopy(query["rows"])
        audit["corrected_options"] = 1
    elif change == "drop_both":
        query["rows"] = query["rows"][:5]
        query["chronology_correction"] = _audit(query)
    elif change == "reorder":
        query["rows"] = query["rows"][5:] + query["rows"][:5]
        audit["corrected_rows"] = deepcopy(query["rows"])
    elif change == "later_mutation":
        query["rows"][7]["wait_time_seconds"] = 1.0
        audit["corrected_rows"] = deepcopy(query["rows"])
    else:
        audit["modifications"][1] = deepcopy(audit["modifications"][0])
    _fail(report)


def test_all_stored_derived_diagnostics_are_recomputed(report):
    assert m.validate_interstop_chronology(report) == []
    report["original_problems"] = []
    report["original_case_diagnostics"][0]["native_status"] = "forged"
    report["original_cases_passed"] = 999
    report["chronology_fields_changed"] = 999
    report["chronology_correction_verified"] = False
    report["case_diagnostics"][0]["chronology_status"] = "forged"
    assert m.validate_interstop_chronology(report) == []
    assert report["original_cases_passed"] == 6 and len(report["original_problems"]) == 8
    assert report["chronology_fields_changed"] == 6 and report["chronology_correction_verified"] is True
    assert report["original_case_diagnostics"][0]["native_status"] == "passed"
    assert report["case_diagnostics"][0]["chronology_status"] == "passed"


@pytest.mark.parametrize("change", ["missing_query", "reordered_query", "duplicate_query", "not_list", "missing_projection"])
def test_case_and_projection_inventory_cannot_bypass_new_audits(report, change):
    if change == "missing_query": report["queries"].pop()
    elif change == "reordered_query": report["queries"].reverse()
    elif change == "duplicate_query": report["queries"][-1] = deepcopy(report["queries"][0])
    elif change == "not_list": report["queries"] = {}
    else: report["projections"].pop("same_day_transfer")
    _fail(report)


def test_oracle_does_not_import_candidate_fixture_adapter_or_native_packages():
    tree = ast.parse(Path(m.__file__).read_text())
    names = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            names.append(node.module)
    assert set(names) == {"__future__", "copy", "datetime", "hashlib", "pathlib", "routing_interstop_transfer_oracle"}


def test_child_report_without_reserved_parent_metadata_is_validated_locally(report):
    for field in ("execution_source_sha256", "production_correction", "routing_ready"):
        report.pop(field)
    assert m.validate_interstop_chronology(report) == []
    assert report["cases_passed"] == 8 and report["chronology_correction_verified"] is True
    assert all(field not in report for field in ("execution_source_sha256", "production_correction", "routing_ready"))


def test_candidate_source_bytes_are_checked_even_when_parent_inventory_is_absent(report, monkeypatch, tmp_path):
    report.pop("execution_source_sha256")
    adapter = tmp_path / ADAPTER_PATH
    adapter.parent.mkdir(parents=True)
    original = (ROOT / ADAPTER_PATH).read_bytes().replace(b"\r\n", b"\n")
    adapter.write_bytes(original.replace(b"\n", b"\r\n"))
    monkeypatch.setattr(m, "ROOT", tmp_path)
    assert m.validate_interstop_chronology(report) == []
    adapter.write_bytes(original + b"\n# altered execution source\n")
    _fail(report, "adapter_source_sha256")


def test_missing_candidate_source_is_a_diagnostic_failure(report, monkeypatch, tmp_path):
    monkeypatch.setattr(m, "ROOT", tmp_path)
    _fail(report)


def test_invalid_top_level_is_a_failure():
    assert m.validate_interstop_chronology([]) == ["The interstop chronology report must be a dictionary."]
