"""Measure one-retry choices and expose a faster later bus on private R5 networks."""
from __future__ import annotations

from contextlib import ExitStack
from datetime import datetime, timedelta
import json
from pathlib import Path
import sys
import traceback
import warnings

if __name__ == "__main__":
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import _routing_mixed_feasibility_worker as mixed
import routing_competing_arrivals_fixture as fixture
import routing_mixed_feasibility_selection as selection
import run_routing_competing_arrivals_test as runner

base, native, isolation = mixed.base, mixed.native, mixed.isolation


def _overtaken(retry, baseline):
    """A later departure from the same stop is reachable by every earlier boarder.

    In this fixture both remaining trips end at C with identical egress.
    Extra work is justified only for a strictly earlier arrival there.
    """
    onward = [s for s in retry["native_catalog_before"]["schedules"] if s["pattern_index"] == 1]
    if len(onward) != 2 or any(s["stop_ids"] != ["INTERSTOP_B_OUT", "INTERSTOP_C"]
                               or s["frequency_based"] is not False for s in onward):
        raise ValueError("Expected two scheduled fallback services on one corridor.")
    first, last = sorted(onward, key=lambda s: s["departures"][0])
    used = {row["scoped_trip_ids"][1] for row in baseline["samples"] if row["outcome"] == "recovered"}
    if (used != {first["scoped_trip_id"]} or first["scoped_trip_id"] == last["scoped_trip_id"]
            or first["departures"][0] >= last["departures"][0]):
        raise ValueError("Expected a unique earlier fallback in the single-retry result.")
    if last["arrivals"][1] < first["arrivals"][1]:
        return first["scoped_trip_id"]
    return None


def _arrival(rows):
    end = rows[-1]
    return datetime.fromisoformat(end["departure_time"]) + timedelta(seconds=end["travel_time_seconds"])


def _select(original, baseline, challenger):
    """Substitute complete observed five-leg options only where they finish sooner."""
    if challenger is None:
        return baseline
    other = selection.merge(original, challenger)
    final = {"id": baseline["id"], "samples": [], "rows": []}
    for current, later in zip(baseline["samples"], other["samples"], strict=True):
        if (current["departure_seconds"], current["outcome"], current["final_option"]) != (
                later["departure_seconds"], later["outcome"], later["final_option"]):
            raise ValueError("Different departure coverage in competing searches.")
        chosen = current
        group = []
        if current["final_option"] is not None:
            i = current["final_option"] * 5
            group = baseline["rows"][i:i+5]
            candidate = other["rows"][i:i+5]
            if current["outcome"] == "recovered" and _arrival(candidate) < _arrival(group):
                chosen = dict(later, source="second_retry")
                group = candidate
        final["samples"].append(chosen)
        final["rows"].extend(group)
    return final


def _case(engine, network, report, case):
    original = network._transport_network
    first = mixed._observe(engine, network, report, case)
    report["queries"].append(first)
    excluded = selection.exclusion(first)
    if excluded is None:
        raise ValueError("Expected both feasible and refused transfers on the first bus.")
    report["scenario_copies_attempted"] += 1
    view = isolation._scenario(engine, network, excluded)
    checks = isolation._sharing(engine, network, view, excluded)
    if not all(checks.values()):
        raise ValueError("Unexpected sharing in the first private network.")
    retry = mixed._observe(engine, view, report, case)
    report["retries"].append({"id": case["id"], "excluded_scoped_trip_id": excluded,
                              "query": retry, "isolation": checks})
    baseline = selection.merge(first, retry)
    report["single_retry_samples"].append({"id": case["id"], "samples": baseline["samples"]})
    overtaken = _overtaken(retry, baseline)
    challenger = None
    if overtaken is not None:
        # Chain the scenarios. The first excluded trip must stay excluded.
        item = mixed._retry(engine, view, report, case, retry, overtaken)
        report["retries"].append(item)
        challenger = item["query"]
    report["merged"].append(_select(first, baseline, challenger))

    # Recheck both ancestors after any second copy and its routing work.
    if checks != isolation._sharing(engine, network, view, excluded):
        raise ValueError("Scenario sharing changed during the competing searches.")
    checks["base_network_retained"] = isolation._same(engine, original, network._transport_network)
    for role, wrapper, observation in (("base", network, first), ("private", view, retry)):
        layer = wrapper._transport_network.transitLayer
        checks[role + "_catalog_unchanged"] = (
            base.native_catalog(layer) == observation["native_catalog_before"] == observation["native_catalog_after"])
        checks[role + "_transfers_unchanged"] = (
            native.transfer_inventory(layer) == observation["street_transfers_before"]
            == observation["street_transfers_after"])
    if not all(checks.values()):
        raise ValueError("A parent network or timetable changed.")


def execute(work, report):
    native.verify_engine_inputs(work)
    report["projections"] = fixture.verify_inputs(work)
    engine = native.initialize_engine(work, report)
    report["transfer_source_sha256"] = base.verify_transfer_serializer(engine.r5py)
    with ExitStack() as scopes:
        report["itinerary_adapter"] = scopes.enter_context(base.isolate_cached_legs(engine.r5py))
        correction = report["walking_correction"] = {}
        correction["origin"] = scopes.enter_context(base.correct_street_origins(
            engine.r5py, work, work / native.smoke.ENGINE_NAME))
        correction["geometry"] = scopes.enter_context(base.correct_street_geometries(engine.r5py))
        for case, item in zip(fixture.CASES, fixture.SOURCE_FIXTURES, strict=True):
            report["networks_attempted"] += 1
            network = engine.r5py.TransportNetwork(
                work / "streets.osm.pbf", [work / item["projected_name"]], allow_errors=False)
            _case(engine, network, report, case)
    report["status"] = "completed"


def main():
    work = Path.cwd().resolve()
    if not work.name.startswith(runner.WORKSPACE_PREFIX) or work.is_relative_to(native.smoke.ROOT):
        raise ValueError("Launch through run_routing_competing_arrivals_test.py.")
    report = {
        "status": "failed", "networks_attempted": 0, "queries_attempted": 0,
        "native_queries_attempted": 0, "walking_queries_attempted": 0, "queries": [], "retries": [],
        "merged": [], "single_retry_samples": [], "control_queries_attempted": 0, "scenario_copies_attempted": 0,
        "itinerary_mode": "isolated_legs", "transit_itinerary_serialization_used": True,
        "native_transit_router_modified": False, "fixed_artificial_access_egress_costs": False,
        "interstop_transfer_model": "unchanged_native_street_transfers",
        "physical_transfer_model": "interstop_B_IN_to_B_OUT_native_street_walk",
        "boarding_model": "post_serialization_per_option", "explicit_egress_pad_seconds": 60,
        "retry_model": "private_r5_remove_trips_scenario_copy",
    }
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        try:
            execute(work, report)
        except Exception as error:
            report["error"] = f"{type(error).__name__}: {error}"
            traceback.print_exc()
        report["warnings"] = sorted({str(w.message) for w in caught})
    with (work / "worker-result.json").open("x", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2, ensure_ascii=False, allow_nan=False)
    return 0 if report["status"] == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
