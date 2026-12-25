"""Select one observed itinerary per departure in the four-stop mixed experiment.

The private scenario covers the full departure grid. Its options may only fill
specific physical refusals. Native trip indexes and serialized option indexes
are local to a search, so use departure seconds and stable service identities.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta

from _routing_boarding_boundary_worker import SLACK_ERROR


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _by_departure(query):
    audit = query["boarding_assessment"]
    count = audit["raw_options"]
    kept = audit["accepted_indices"]
    refused = audit["rejections"]
    _require(type(count) is int and 0 <= count <= 60 and len(query["rows"]) == count * 5,
             "Invalid original option inventory.")
    _require(type(kept) is list and all(type(i) is int for i in kept)
             and kept == sorted(set(kept)) and len(audit["corrected_rows"]) == len(kept) * 5,
             "Invalid accepted option mapping.")
    _require(refused == [{"option": i, "reason": SLACK_ERROR} for i in range(count) if i not in kept]
             and all(type(item["option"]) is int for item in refused) and len(kept) + len(refused) == count,
             "Only the exact boarding refusal can trigger a partial retry.")
    samples = query["native_control"]["samples"]
    indices = [s["departure_seconds"] for s in samples]
    _require(len(indices) == 60 and all(type(t) is int and 90000 <= t < 90360 for t in indices)
             and indices == sorted(set(indices)), "Invalid departure grid.")
    schedules = query["native_catalog_before"]["schedules"]
    catalog = {(s["pattern_index"], s["trip_index"]): s for s in schedules}
    _require(len(catalog) == len(schedules) and all(type(p) is type(t) is int for p, t in catalog),
             "Duplicate or invalid native schedule.")
    raw_by_time = {}
    for i in range(count):
        rows = query["rows"][i * 5:i * 5 + 5]
        stamp = rows[0]["departure_time"]
        _require(stamp not in raw_by_time and all(type(r["option"]) is int and r["option"] == i for r in rows),
                 "Duplicate departure or interleaved original options.")
        raw_by_time[stamp] = i
    accepted = {raw: compact for compact, raw in enumerate(kept)}
    result = {}
    for sample in samples:
        sec = sample["departure_seconds"]
        civil = (datetime(2026, 10, 13) + timedelta(seconds=sec)).isoformat()
        _require(civil == sample["derived_civil_departure"], "Native sample clock changed.")
        chains = sample["chains"]
        i = raw_by_time.pop(civil, None)
        _require(len(chains) == int(i is not None), "Expected one original option per native path.")
        if i is None:
            result[sec] = None
            continue
        chain, = chains
        _require(len(chain) == 5, "Missing transfer states.")
        rides = []
        for segment in (1, 3):
            state = chain[segment]
            _require(type(state["pattern"]) is type(state["trip"]) is int
                     and (state["pattern"], state["trip"]) in catalog, "Invalid native trip reference.")
            ride = catalog[state["pattern"], state["trip"]]
            leg = query["rows"][5 * i + segment]
            _require(ride["pattern_index"] == segment // 2 and ride["frequency_based"] is False
                     and ride["departures"][0] == state["board_time"]
                     and ride["arrivals"][1] == state["time"]
                     and ride["route_id"] == leg["route_id"]
                     and (datetime(2026, 10, 13) + timedelta(seconds=state["board_time"])).isoformat()
                     == leg["departure_time"], "Serialized and native BUS identities disagree.")
            rides.append(ride["scoped_trip_id"])
        compact = accepted.get(i)
        if compact is not None:
            group = audit["corrected_rows"][5 * compact:5 * compact + 5]
            _require(group[0]["departure_time"] == civil and
                     all(type(r["option"]) is int and r["option"] == compact for r in group),
                     "Compact accepted option changed departure.")
        result[sec] = (compact, *rides)
    _require(not raw_by_time, "Unmatched original option.")
    return result


def exclusion(query):
    """A single private exclusion is permitted only for a shared onward trip."""
    offered = [x for x in _by_departure(query).values() if x is not None]
    refused = {second for compact, _, second in offered if compact is None}
    if not refused:
        return None
    retained = {second for compact, _, second in offered if compact is not None}
    _require(len(refused) == 1 and refused <= retained,
             "Expected the same onward trip to be feasible and refused in this search.")
    trip, = refused
    _require(trip.startswith("projected-" + query["id"] + ".gtfs:") and
             sum(s["scoped_trip_id"] == trip for s in query["native_catalog_before"]["schedules"]) == 1,
             "Ambiguous exclusion or wrong feed.")
    return trip


def merge(original, retry=None):
    """Keep original successes, fill refusals once, and preserve empty samples."""
    excluded = exclusion(original)
    _require((retry is None) == (excluded is None), "Missing or unnecessary private retry.")
    first = _by_departure(original)
    later = {}
    if retry is not None:
        _require(original["id"] == retry["id"] and not retry["boarding_assessment"]["rejections"],
                 "Wrong retry or further refusal.")
        later = _by_departure(retry)
        _require(all(row["scoped_trip_id"] != excluded for row in retry["native_catalog_before"]["schedules"]),
                 "Retry still contains the excluded service.")
        _require(list(first) == list(later), "Retry shifted the departure grid.")
    choices, rows = [], []
    for sec, candidate in first.items():
        chosen, source, outcome = None, None, "no_native_path"
        if candidate is not None:
            if candidate[0] is not None:
                chosen, source, outcome = candidate, "original", "retained"
            elif later[sec] is None:
                outcome = "no_feasible_connection"
            else:
                chosen, source, outcome = later[sec], "retry", "recovered"
                _require(chosen[1] == candidate[1] and chosen[2] != excluded,
                         "Recovery changed feeder or repeated the excluded service.")
        index = None
        if chosen is not None:
            index = len(rows) // 5
            query = original if source == "original" else retry
            start = chosen[0] * 5
            group = deepcopy(query["boarding_assessment"]["corrected_rows"][start:start + 5])
            for row in group:
                row["option"] = index
            rows.extend(group)
        choices.append({"departure_seconds": sec, "outcome": outcome, "source": source,
                        "source_option": chosen[0] if chosen else None, "final_option": index,
                        "scoped_trip_ids": list(chosen[1:]) if chosen else []})
    return {"id": original["id"], "samples": choices, "rows": rows}
