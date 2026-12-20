"""Apply scheduled pickup/drop-off rules before materializing transfer choices.

The native paths remain unchanged. Their clocks and positions are validated by
the accepted two-ride adapter; a separate inventory retains every prohibited
native path and every prohibited timetable alternative.
"""
from __future__ import annotations

from copy import deepcopy
import json

import routing_transfer_positions_adapter as accepted


SELECTION_POLICY = accepted.SELECTION_POLICY
PATTERN_FIELDS = {"pattern_index", "route_id", "stop_indices", "stop_ids", "pickups", "dropoffs"}
SUPPORTED_PERMISSIONS = {"SCHEDULED", "NONE"}


def _permissions(query, schedules):
    expected = {}
    for ride in schedules.values():
        identity = {key: ride[key] for key in ("pattern_index", "route_id", "stop_indices", "stop_ids")}
        previous = expected.setdefault(ride["pattern_index"], identity)
        if previous != identity:
            raise ValueError("Schedules disagree about their complete native pattern.")
    observed = query.get("stop_permissions_before")
    if type(observed) is not list or len(observed) != len(expected):
        raise ValueError("Every native pattern requires one complete permission inventory.")
    result = {}
    for item in observed:
        if type(item) is not dict or set(item) != PATTERN_FIELDS:
            raise ValueError("Malformed native pattern permission fields.")
        pattern = item["pattern_index"]
        if type(pattern) is not int or pattern not in expected or pattern in result:
            raise ValueError("Unexpected or repeated permission pattern index.")
        if (type(item["stop_indices"]) is not list
                or any(type(index) is not int for index in item["stop_indices"])):
            raise ValueError("Permission stop indices must be complete integer positions.")
        if any(item[key] != value for key, value in expected[pattern].items()):
            raise ValueError("Permission positions do not bind to the complete native schedule.")
        for action in ("pickups", "dropoffs"):
            values = item[action]
            if (type(values) is not list or len(values) != len(item["stop_ids"])
                    or any(type(value) is not str or value not in SUPPORTED_PERMISSIONS for value in values)):
                raise ValueError("Only complete SCHEDULED/NONE permission vectors are supported; conditional rules are unsupported.")
        result[pattern] = item
    return result


def _violations(first, onward, alight, permissions):
    findings = []
    for number, ride, end in ((0, first, 2), (1, onward, alight)):
        pattern = permissions[ride["pattern_index"]]
        for action, field, position in (("pickup", "pickups", 1), ("dropoff", "dropoffs", end)):
            if pattern[field][position] == "NONE":
                findings.append(dict(ride_index=number, action=action,
                    pattern_index=ride["pattern_index"], trip_index=ride["trip_index"],
                    scoped_trip_id=ride["scoped_trip_id"], stop_position=position,
                    stop_index=ride["stop_indices"][position], stop_id=ride["stop_ids"][position],
                    permission="NONE"))
    return findings


def _description(start, first, onward, alight, native_index, violations):
    identities, boards, alights = accepted._identity(first, onward, alight)
    return dict(departure_seconds=start, scoped_trip_ids=list(identities),
        boarding_seconds=[first["departures"][1], onward["departures"][1]],
        alighting_seconds=[first["arrivals"][2], onward["arrivals"][alight]],
        board_stop_positions=list(boards), alight_stop_positions=list(alights),
        origin="native" if native_index is not None else "timetable",
        native_path_index=native_index, violations=violations)


def plan(query):
    """Retain prohibited observations while emitting only legal passenger choices."""
    _, schedules, _ = accepted._schedules(query)
    permissions = _permissions(query, schedules)
    unrestricted = accepted.plan(query)
    native_findings = []
    for sample in query["native_control"]["samples"]:
        for index, chain in enumerate(sample["chains"]):
            first = schedules[chain[1]["pattern"], chain[1]["trip"]]
            onward = schedules[chain[3]["pattern"], chain[3]["trip"]]
            alight = chain[3]["alight_stop_position"]
            violations = _violations(first, onward, alight, permissions)
            if violations:
                native_findings.append(_description(sample["departure_seconds"], first, onward,
                    alight, index, violations))
    allowed, excluded = [], []
    for sample in unrestricted:
        choices = []
        for choice in sample["choices"]:
            first, onward, alight = choice["first"], choice["second"], choice["alight"]
            violations = _violations(first, onward, alight, permissions)
            if violations:
                record = _description(sample["departure_seconds"], first, onward, alight,
                    choice["native_path_index"], violations)
                excluded.append(dict(record, arrival_with_pad=choice["arrival_with_pad"]))
            else:
                choices.append(choice)
        allowed.append(dict(departure_seconds=sample["departure_seconds"], choices=choices))
    return dict(plans=allowed, excluded_candidates=excluded, native_permission_findings=native_findings)


def _semantic(result):
    comparable = deepcopy(result)
    for sample in comparable["plans"]:
        for choice in sample["choices"]:
            choice.pop("native_path_index")
    for field in ("excluded_candidates", "native_permission_findings"):
        for record in comparable[field]:
            record.pop("native_path_index")
    comparable["native_permission_findings"].sort(key=lambda item: json.dumps(item, sort_keys=True))
    return comparable


def materialize(planner, classes, modes, query):
    result = plan(query)
    reordered = deepcopy(query)
    reordered["native_catalog_before"]["schedules"].reverse()
    reordered["stop_permissions_before"].reverse()
    for sample in reordered["native_control"]["samples"]:
        sample["chains"].reverse()
    if _semantic(result) != _semantic(plan(reordered)):
        raise ValueError("Permission eligibility depends on catalog, permission or native path ordering.")
    trips, midnight = accepted._trips(planner, classes, modes, query, result["plans"])
    rows, _ = accepted._snapshot(trips)
    candidates, decisions = accepted._rank(result["plans"], rows, midnight)
    return dict(rows=rows, candidates=candidates, decisions=decisions, order_invariant=True,
        excluded_candidates=result["excluded_candidates"],
        native_permission_findings=result["native_permission_findings"])
