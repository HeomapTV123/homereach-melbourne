"""Independent acceptance for the bounded four-stop chronology correction.

The frozen interstop oracle still decides native feasibility, service identity,
geometry and complete corrected chronology. This module additionally verifies
the complete original/corrected serialization and replays the original failure.
It imports neither the candidate fixture nor the chronology adapter.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import timedelta
import hashlib
from pathlib import Path

import routing_interstop_transfer_oracle as baseline


ADAPTER_SOURCE_PATH = "scripts/routing_interstop_chronology_adapter.py"
ROOT = Path(__file__).resolve().parents[1]
ADAPTER_NAME = "r5py-four-stop-interstop-transfer-chronology"
EGRESS_POLICY = "preserved_explicit_60_seconds"
UPSTREAM_SOURCE_SHA256 = {
    "r5/regional_task.py": "2cb5729eb461fc66d7e482f833373121e87e8b21cc68f81f46cc4d5ea8be6876",
    "r5/trip_planner.py": "541bcf3ec644bb717195518699ad540d1c448330539e26b1f36cd850ff7674a7",
    "r5/detailed_itineraries.py": "a8f56be6c13c2493ef8d967dd4716d71ca2725c1cd9cc94b64b2b31e4d3c00f0",
    "r5/trip.py": "ae7b1123d35d780cc5c10a407bc61dfb6017f919586259139b68f637422e96a9",
    "r5/trip_leg.py": "1270678a17061467609296084bcf283bd472728729d13680614f839d6a9a31ea",
    "r5/transfer_leg.py": "36516659d0defcce9f4e59716efa2214e770d75438a020dfc751113432d16ee1",
    "r5/direct_leg.py": "8b25383a67eec7434d37931a2ef5055a03cc21aa6b9d191ffdadaeb6950bad1e",
    "r5/transport_network.py": "bf830fcbec6325e61421449337d2a7d581bb13641bfbf92e841b4f481b2069a1",
    "r5/access_leg.py": "c65e2516e5be1a2f2be9001bb3fe11ec629fe59b44710b5827683289bbbb1877",
    "r5/egress_leg.py": "3577bef0191a6dac06bd28593b988c1549d0f737cdcd63325fb1ee2cf6fcfe58",
    "r5/transit_leg.py": "f0cae994accc9b9937962ec6439c842f838065e98d196b65f8d3df885768360f",
}
ROW_FIELDS = frozenset(("from_id", "to_id", "option", "segment", "mode", "departure_time",
    "travel_time_seconds", "wait_time_seconds", "distance_m", "geometry_nonempty", "agency_id",
    "route_id", "start_stop_id", "end_stop_id", "geometry"))
LEG_ATTRIBUTES = ("transport_mode", "departure_time", "distance", "travel_time", "wait_time",
    "feed", "agency_id", "route_id", "start_stop_id", "end_stop_id", "geometry")
LEG_CLASSES = ("AccessLeg", "TransitLeg", "TransferLeg", "TransitLeg", "EgressLeg")
EXTRA_FIELDS = frozenset(("option", "segment", "class_name", "attribute_names", "feed",
    "arrival_time_present", "arrival_time"))
ORIGINAL_FAILURES = (
    "Segment 2 reported wait differs from its chronological gap by -1 seconds.",
    "Segment 3 BUS violates strict 60-second boarding slack after the serialized preceding leg.",
    "Segment 3 reported wait differs from its chronological gap by 61 seconds.",
    "Serialized duration accounting differs from travel, reported waits and the explicit egress pad.",
)
PASS_COUNTS = ("cases_passed", "positive_cases_passed", "negative_cases_passed",
    "native_cases_passed", "python_cases_passed")
ERRORS = (KeyError, TypeError, ValueError, OverflowError, IndexError)
_require, _equal, _datetime = baseline._require, baseline._equal, baseline._datetime


def _groups(rows, label):
    """Require complete serialized order; sorting must not conceal a mutation."""
    _require(isinstance(rows, list) and len(rows) % 5 == 0,
             label + " must contain complete five-leg options.")
    groups, seen = [], set()
    for start in range(0, len(rows), 5):
        group = rows[start:start + 5]
        for segment, row in enumerate(group):
            _require(isinstance(row, dict) and set(row) == ROW_FIELDS,
                     label + " row fields were added, removed or malformed.")
            _require(type(row["option"]) is int and row["option"] == start // 5
                     and type(row["segment"]) is int and row["segment"] == segment,
                     label + " option/segment identity or row order is malformed.")
            _equal(row["mode"], "WALK" if segment % 2 == 0 else "BUS", label + " leg mode")
            for field in ("travel_time_seconds", "distance_m"):
                _require(baseline._finite(row[field], positive=True), label + " has an invalid " + field + ".")
            _require(baseline._finite(row["wait_time_seconds"]), label + " has an invalid wait.")
            _datetime(row["departure_time"])
        option = group[0]["option"]
        _require(option not in seen and all(row["option"] == option for row in group),
                 label + " duplicates or interleaves option identities.")
        seen.add(option)
        groups.append(group)
    return groups


def _arrival(row):
    return _datetime(row["departure_time"]) + timedelta(seconds=row["travel_time_seconds"])


def _native_duration(observed):
    entries = [edge for row in observed["street_transfers_before"]
               if row["stop_id"] == "INTERSTOP_B_IN" for edge in row["transfers"]
               if edge["to_stop_id"] == "INTERSTOP_B_OUT"]
    _require(len(entries) == 1 and type(entries[0]["distance_mm"]) is int
             and entries[0]["distance_mm"] > 0, "Missing unique native transfer distance.")
    return entries[0]["distance_mm"] // 1000


def _modification(raw, corrected, native_seconds):
    """Derive the permitted change independently from both complete row sets."""
    first_arrival = _arrival(raw[1])
    physical = raw[2]["travel_time_seconds"]
    _require(type(physical) in (int, float) and float(physical).is_integer(),
             "Physical transfer duration must retain the observed integer seconds.")
    raw_departure = first_arrival + timedelta(seconds=60)
    raw_wait = float(native_seconds + 60 - physical)
    raw_bus_wait = (_datetime(raw[3]["departure_time"]) - first_arrival).total_seconds() - native_seconds
    _equal(raw[2]["departure_time"], raw_departure.isoformat(), "Uncorrected transfer departure")
    _equal(raw[2]["wait_time_seconds"], raw_wait, "Uncorrected transfer wait")
    _equal(raw[3]["wait_time_seconds"], raw_bus_wait, "Uncorrected second-BUS wait")
    physical_arrival = first_arrival + timedelta(seconds=physical)
    bus_wait = (_datetime(raw[3]["departure_time"]) - physical_arrival).total_seconds()
    _require(bus_wait > 60, "Corrected physical transfer violates strict 60-second boarding slack.")
    expected = deepcopy(raw)
    expected[2]["departure_time"] = first_arrival.isoformat()
    expected[2]["wait_time_seconds"] = 0.0
    expected[3]["wait_time_seconds"] = bus_wait
    _equal(corrected, expected, "Only the three declared transfer chronology fields may change")
    changed = [(i, key) for i, (old, new) in enumerate(zip(raw, corrected)) for key in ROW_FIELDS
               if not baseline.strict._equal(old[key], new[key])]
    _equal(sorted(changed), [(2, "departure_time"), (2, "wait_time_seconds"), (3, "wait_time_seconds")],
           "Complete three-field correction inventory")
    return {"option": raw[0]["option"], "raw_transfer_departure": raw[2]["departure_time"],
            "corrected_transfer_departure": corrected[2]["departure_time"],
            "raw_transfer_wait_seconds": raw[2]["wait_time_seconds"],
            "corrected_transfer_wait_seconds": corrected[2]["wait_time_seconds"],
            "raw_bus_wait_seconds": raw[3]["wait_time_seconds"],
            "corrected_bus_wait_seconds": corrected[3]["wait_time_seconds"],
            "raw_transfer_arrival": _arrival(raw[2]).isoformat(),
            "corrected_transfer_arrival": physical_arrival.isoformat(),
            "physical_transfer_seconds": physical, "native_transfer_seconds": native_seconds}


def _extras(entries, rows, label, catalog):
    _require(isinstance(entries, list) and len(entries) == len(rows), label + " leg-attribute inventory is incomplete.")
    for entry, row in zip(entries, rows):
        _require(isinstance(entry, dict) and set(entry) == EXTRA_FIELDS,
                 label + " leg-attribute fields were added or removed.")
        segment = row["segment"]
        for field in ("option", "segment"):
            _equal(entry[field], row[field], label + " attribute " + field)
        _equal(entry["class_name"], LEG_CLASSES[segment], label + " exact leg class")
        walking = segment % 2 == 0
        _equal(entry["attribute_names"], sorted((*LEG_ATTRIBUTES, *(("arrival_time",) if walking else ()))),
               label + " complete object attribute whitelist")
        _equal(entry["arrival_time_present"], walking, label + " object arrival presence")
        _equal(entry["arrival_time"], _arrival(row).isoformat() if walking else None, label + " object arrival")
        if walking:
            _equal(entry["feed"], None, label + " WALK feed")
        else:
            _require(isinstance(entry["feed"], str) and bool(entry["feed"].strip()), label + " BUS feed is missing.")
            stops = [stop for stop in catalog["stops"] if stop["stop_id"] == row["end_stop_id"]]
            trips = [trip for trip in catalog["schedules"] if trip["route_id"] == row["route_id"]]
            _require(len(stops) == len(trips) == 1, label + " BUS feed has no unique native catalog binding.")
            for item, key in ((stops[0], "scoped_stop_id"), (trips[0], "scoped_trip_id")):
                _equal(entry["feed"], item[key].rpartition(":")[0], label + " BUS feed and native catalog")


def _case_audit(observed, case, source_hash):
    audit = observed.get("chronology_correction")
    _require(isinstance(audit, dict), "Missing chronology correction audit, including for negative cases.")
    expected = {"name": ADAPTER_NAME, "version": 1, "r5py": "1.1.7", "case_id": case["id"],
        "adapter_source_sha256": source_hash, "upstream_source_sha256": UPSTREAM_SOURCE_SHA256,
        "applied": True, "restored": True, "requests_attempted": 1, "requests_completed": 1,
        "explicit_egress_pad_seconds": 60, "egress_padding_policy": EGRESS_POLICY, "rejected_options_count": 0,
        "original_trips_unchanged": True, "request_unchanged": True, "physical_attributes_unchanged": True,
        "option_order_count_unchanged": True, "scoped_binding_unchanged": True, "native_transfers_unchanged": True}
    for key, value in expected.items():
        _equal(audit.get(key), value, "Chronology correction " + key)
    request = {"python_departure": baseline.ANCHOR, "native": baseline.request_spec()}
    for key in ("request_before", "request_after"):
        _equal(audit.get(key), request, "Chronology correction " + key)
    raw, corrected = audit.get("raw_rows"), audit.get("corrected_rows")
    original_groups, corrected_groups = _groups(raw, "Original serialization"), _groups(corrected, "Corrected serialization")
    _equal(corrected, observed.get("rows"), "Corrected audit rows and actual table serializer output")
    _require(len(original_groups) == len(corrected_groups), "Correction filtered or added an option.")
    for field in ("raw_options", "corrected_options"):
        _equal(audit.get(field), len(original_groups), "Chronology correction " + field)
    _require(bool(original_groups) == bool(case["expected_trip_ids"]),
             "Chronology option inventory disagrees with the positive/negative case.")
    changes = []
    if original_groups:
        native_seconds = _native_duration(observed)
        changes = [_modification(old, new, native_seconds) for old, new in zip(original_groups, corrected_groups)]
    _equal(audit.get("modifications"), changes, "Independently derived correction modification ledger")
    old_extras, new_extras = audit.get("raw_leg_extras"), audit.get("corrected_leg_extras")
    _extras(old_extras, raw, "Original", observed["native_catalog_before"])
    _extras(new_extras, corrected, "Corrected", observed["native_catalog_before"])
    permitted_extras = deepcopy(old_extras)
    for entry, row in zip(permitted_extras, corrected):
        if row["segment"] == 2:
            entry["arrival_time"] = _arrival(row).isoformat()
    _equal(new_extras, permitted_extras, "Only the transfer object's arrival attribute may also change")
    return original_groups


def _original_replay(report):
    original = deepcopy(report)
    queries = original.get("queries")
    if isinstance(queries, list):
        for observed in queries:
            if isinstance(observed, dict):
                audit = observed.get("chronology_correction")
                observed["rows"] = deepcopy(audit.get("raw_rows")) if isinstance(audit, dict) else []
    problems = baseline.validate_interstop_transfer(original)
    report["original_case_diagnostics"] = original["case_diagnostics"]
    report["original_problems"] = problems
    for name in PASS_COUNTS:
        report["original_" + name] = original[name]
    return original, problems


def _original_case_errors(case, diagnostic, groups):
    """Require the original known failure, not an arbitrary failed baseline."""
    expected = "failed" if case["expected_trip_ids"] else "passed"
    _equal(diagnostic["native_status"], "passed", "Original replay native feasibility")
    _equal(diagnostic["python_status"], expected, "Original replay Python status")
    _equal(diagnostic["status"], expected, "Original replay overall status")
    _equal(diagnostic["native_python_departures_match"], True, "Original replay complete native departure inventory")
    _equal(diagnostic["options_checked"], len(groups), "Original replay option count")
    _equal(len(diagnostic["duration_accounting"]), len(groups), "Original replay complete duration accounting")
    expected_messages = []
    for group, account in zip(sorted(groups, key=lambda rows: rows[0]["option"]), diagnostic["duration_accounting"]):
        _equal(account["option"], group[0]["option"], "Original replay accounting option")
        _equal(account["problems"], list(ORIGINAL_FAILURES), "Original replay exact four chronology failures")
        expected_messages.extend(f"{case['id']}: Option {group[0]['option']}: {problem}" for problem in ORIGINAL_FAILURES)
    _equal(diagnostic["problem_count"], len(expected_messages), "Original replay complete failure count")
    return expected_messages


def validate_interstop_chronology(report: dict) -> list[str]:
    """Recompute candidate acceptance and retained baseline failure independently."""
    if not isinstance(report, dict):
        return ["The interstop chronology report must be a dictionary."]
    problems = baseline.validate_interstop_transfer(report)
    original, original_problems = _original_replay(report)
    global_errors, source_hash = [], None
    try:
        for key, value in (("chronology_correction_used", True), ("original_serialization_retained", True),
                           ("egress_padding_policy", EGRESS_POLICY)):
            _equal(report.get(key), value, "Chronology experiment scope " + key)
        for key in ("production_correction", "routing_ready"):
            _equal(report.get(key, False), False, "Chronology experiment scope " + key)
        source_hash = hashlib.sha256((ROOT / ADAPTER_SOURCE_PATH).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
        # The fresh child is validated before reserved parent metadata is merged.
        # Read pinned local bytes without importing the candidate; a later replay
        # additionally binds the parent-owned inventory when it is present.
        if "execution_source_sha256" in report:
            sources = report["execution_source_sha256"]
            _require(isinstance(sources, dict), "Malformed parent-owned chronology source inventory.")
            _equal(sources.get(ADAPTER_SOURCE_PATH), source_hash,
                   "Parent-owned chronology adapter source fingerprint")
    except (*ERRORS, OSError) as error:
        global_errors.append(str(error))
    queries = report.get("queries")
    queries = queries if isinstance(queries, list) else []
    expected_original, audited_options = [], 0
    replay_errors = []
    for index, case in enumerate(baseline.CASES):
        errors, groups = list(global_errors), []
        diagnostic = report["case_diagnostics"][index]
        try:
            observed = queries[index] if index < len(queries) else None
            _require(isinstance(observed, dict) and observed.get("id") == case["id"],
                     "Missing or reordered chronology query.")
            groups = _case_audit(observed, case, source_hash)
            expected_original.extend(_original_case_errors(case, original["case_diagnostics"][index], groups))
        except ERRORS as error:
            errors.append(str(error))
            replay_errors.append(case["id"] + ": " + str(error))
        audited_options += len(groups)
        diagnostic.update(chronology_status="failed" if errors else "passed",
            chronology_options_checked=len(groups), chronology_fields_changed=3 * len(groups),
            chronology_problems=errors[:baseline.MAX_PROBLEM_EXAMPLES],
            original_status=original["case_diagnostics"][index]["status"],
            original_problem_count=original["case_diagnostics"][index]["problem_count"])
        if errors:
            diagnostic["status"] = diagnostic["python_status"] = "failed"
            diagnostic["problem_count"] += len(errors)
            for key in ("problems", "python_problems"):
                diagnostic[key] = (diagnostic[key] + errors)[:baseline.MAX_PROBLEM_EXAMPLES]
            problems.extend(case["id"] + ": " + error for error in errors)
    if not replay_errors and original_problems != sorted(set(expected_original)):
        replay_errors.append("Original replay contains missing or additional failure categories.")
        problems.extend(replay_errors)
        for diagnostic in report["case_diagnostics"]:
            diagnostic["status"] = diagnostic["python_status"] = diagnostic["chronology_status"] = "failed"
            diagnostic["problem_count"] += len(replay_errors)
            for key in ("problems", "python_problems", "chronology_problems"):
                diagnostic[key] = (diagnostic[key] + replay_errors)[:baseline.MAX_PROBLEM_EXAMPLES]
    diagnostics = report["case_diagnostics"]
    report["cases_passed"] = sum(d["status"] == "passed" for d in diagnostics)
    report["positive_cases_passed"] = sum(d["status"] == "passed" and bool(c["expected_trip_ids"])
                                          for d, c in zip(diagnostics, baseline.CASES))
    report["negative_cases_passed"] = sum(d["status"] == "passed" and not c["expected_trip_ids"]
                                          for d, c in zip(diagnostics, baseline.CASES))
    report["python_cases_passed"] = sum(d["python_status"] == "passed" for d in diagnostics)
    report["chronology_cases_passed"] = sum(d["chronology_status"] == "passed" for d in diagnostics)
    report["chronology_options_checked"] = audited_options
    report["chronology_fields_changed"] = 3 * audited_options
    report["chronology_correction_verified"] = not problems
    report["original_baseline_reproduced"] = not global_errors and not replay_errors
    return sorted(set(problems))
