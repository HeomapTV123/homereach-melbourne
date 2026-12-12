"""Compare valid first choices with later buses on one fixed two-ride corridor."""
from __future__ import annotations

from contextlib import ExitStack
import json
from pathlib import Path
import sys
import traceback
import warnings

if __name__ == "__main__":
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from _routing_competing_arrivals_worker import _arrival
import _routing_mixed_feasibility_worker as mixed
import routing_mixed_feasibility_selection as selection
import routing_valid_alternatives_fixture as fixture
import run_routing_valid_alternatives_test as runner

base, native = mixed.base, mixed.native


def _screen(first, baseline):
    """Decide once per query from two active schedules with identical egress."""
    catalog = first["native_catalog_before"]["schedules"]
    onward = [s for s in catalog if s["pattern_index"] == 1]
    if (len(onward) != 2 or first["active_service_bits"] != [0, 1]
            or len({s["scoped_trip_id"] for s in catalog}) != len(catalog)):
        raise ValueError("Expected two unique active onward schedules.")
    for ride in onward:
        if (ride["frequency_based"] is not False or ride["service_code"] != 1
                or ride["stop_ids"] != ["INTERSTOP_B_OUT", "INTERSTOP_C"]
                or ride["route_id"] != "INTERSTOP_ROUTE_BC"
                or ride["scoped_trip_id"] != "projected-" + first["id"] + ".gtfs:" + ride["trip_id"]
                or len(ride["departures"]) != 2 or len(ride["arrivals"]) != 2
                or any(type(t) is not int for t in ride["departures"] + ride["arrivals"])
                or ride["arrivals"][1] <= ride["departures"][0]):
            raise ValueError("Expected two scheduled trips on the reviewed corridor.")
    early, late = sorted(onward, key=lambda s: s["departures"][0])
    used = {s["scoped_trip_ids"][1] for s in baseline["samples"] if s["outcome"] == "retained"}
    if (first["boarding_assessment"]["outcome"] != "accepted"
            or first["boarding_assessment"]["rejections"] or first["id"] != baseline["id"]
            or early["departures"][0] >= late["departures"][0] or used != {early["scoped_trip_id"]}):
        raise ValueError("Expected physically valid originals on the earlier departure.")
    # Both buses board at the same stop. A passenger who can catch the
    # first one can also catch the later one. On a tie keep the first bus.
    saving = early["arrivals"][1] - late["arrivals"][1]
    return {"id": first["id"], "original_trip": early["scoped_trip_id"],
            "alternative_trip": late["scoped_trip_id"], "scheduled_gain_seconds": saving,
            "search_required": saving > 0}


def _select(baseline, screen, retry):
    """Use only a complete observed itinerary that reaches the destination sooner."""
    if baseline["id"] != screen["id"] or screen["search_required"] is not (retry is not None):
        raise ValueError("Missing or unnecessary private search.")
    if retry is None:
        return baseline
    if retry["id"] != baseline["id"] or retry["boarding_assessment"]["outcome"] != "accepted":
        raise ValueError("Wrong private query or infeasible challenger.")
    # The frozen merger aligns accepted copies with the native departure
    # grid and renumbers the five-leg options. The two serializations may
    # have different raw option indices.
    later = selection.merge(retry)
    result = {"id": baseline["id"], "rows": [], "samples": []}
    for old, new in zip(baseline["samples"], later["samples"], strict=True):
        if any(old[k] != new[k] for k in ("departure_seconds", "outcome", "final_option")):
            raise ValueError("The alternative changed the original departure coverage.")
        chosen = old
        if old["final_option"] is not None:
            if (old["scoped_trip_ids"][0] != new["scoped_trip_ids"][0]
                    or old["scoped_trip_ids"][1] != screen["original_trip"]
                    or new["scoped_trip_ids"][1] != screen["alternative_trip"]):
                raise ValueError("Alternative changed feeder or used the wrong service.")
            i = 5 * old["final_option"]
            group, candidate = baseline["rows"][i:i+5], later["rows"][i:i+5]
            if _arrival(candidate) < _arrival(group):
                chosen = dict(new, source="retry", outcome="improved")
                group = candidate
            result["rows"].extend(group)
        result["samples"].append(chosen)
    return result


def _case(engine, network, report, case):
    first = mixed._observe(engine, network, report, case)
    report["queries"].append(first)
    baseline = selection.merge(first)
    report["baseline_samples"].append({"id": case["id"], "samples": baseline["samples"]})
    screen = _screen(first, baseline)
    report["screening"].append(screen)
    retry = None
    if screen["search_required"]:
        item = mixed._retry(engine, network, report, case, first, screen["original_trip"])
        report["retries"].append(item)
        retry = item["query"]
    report["merged"].append(_select(baseline, screen, retry))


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
        raise ValueError("Launch through run_routing_valid_alternatives_test.py.")
    report = {
        "status": "failed", "networks_attempted": 0, "queries_attempted": 0,
        "native_queries_attempted": 0, "walking_queries_attempted": 0, "queries": [], "retries": [],
        "merged": [], "baseline_samples": [], "screening": [],
        "control_queries_attempted": 0, "scenario_copies_attempted": 0,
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
