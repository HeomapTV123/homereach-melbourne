"""Measure the original search and bounded exclusion retry on fresh synthetic networks."""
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

import _routing_boarding_boundary_worker as boundary
import routing_alternatives_fixture as fixture

base, native = boundary.base, boundary.native


def verify_inputs(work):
    native.verify_engine_inputs(work)
    ledgers = {}
    for item in fixture.SOURCE_FIXTURES:
        name = item["case_id"]
        tables, ledger = fixture.prepare_projection(work / item["source_name"], case_id=name)
        archive = work / item["projected_name"]
        if native.smoke.sha256(archive) != ledger["projected_sha256"]:
            raise ValueError("Wrong projected archive for " + name)
        native.verify_timetable(archive, tables, name)
        ledgers[name] = ledger
    if fixture.sidecar_bytes(ledgers) != fixture.sidecar_bytes(fixture.read_sidecar(work)):
        raise ValueError("Alternative schedules disagree with their projection ledger.")
    return ledgers


def _retry_trigger(first, retry_id):
    """Only a whole-query refusal by the existing physical guard can trigger a retry."""
    assessment = first["boarding_assessment"]
    count = assessment["raw_options"]
    if (first["id"] + "_retry" != retry_id or "error" in first
            or assessment["outcome"] != "rejected" or type(count) is not int or not 0 < count <= 60
            or assessment["rejections"] != [{"option": i, "reason": boundary.SLACK_ERROR}
                                            for i in range(count)]
            or any(type(item["option"]) is not int for item in assessment["rejections"])
            or any(assessment[key] != [] for key in ("corrected_rows", "corrected_leg_extras", "modifications"))):
        raise ValueError("Missing a complete boarding refusal before " + retry_id)
    # Identify the selected service instance from the real native chains.
    schedules = {(s["pattern_index"], s["trip_index"]): s["trip_id"]
                 for s in first["native_catalog_before"]["schedules"]}
    if len(schedules) != len(first["native_catalog_before"]["schedules"]):
        raise ValueError("Duplicate native schedule index.")
    selected = [schedules[chain[3]["pattern"], chain[3]["trip"]]
                for sample in first["native_control"]["samples"] for chain in sample["chains"]]
    if len(selected) != count or len(set(selected)) != 1:
        raise ValueError("Refusals do not identify one scheduled connection.")
    return {"first_id": first["id"], "retry_id": retry_id, "excluded_projected_trip_id": selected[0]}


def observe_networks(engine, work, report):
    for case, item in zip(fixture.CASES, fixture.SOURCE_FIXTURES, strict=True):
        name = case["id"]
        if name.endswith("_retry"):
            trigger = _retry_trigger(report["queries"][-1], name)
            original = report["projections"][trigger["first_id"]]["instances"]
            remaining = [r for r in original if r["active"]
                         and r["projected_trip_id"] != trigger["excluded_projected_trip_id"]]
            if (len(remaining) + 1 != sum(r["active"] for r in original)
                    or remaining != [r for r in report["projections"][name]["instances"] if r["active"]]):
                raise ValueError("Retry changed a surviving service instance.")
            report["retry_triggers"].append(trigger)
        # Use the identical fixed street graph, endpoints, limits, native control,
        # actual planner cache and physical assessment on each new network.
        result = boundary._observe_case(engine, work, report, case, item["projected_name"])
        report["queries"].append(result)
        if "error" in result:
            raise ValueError(f"{name}: {result['error']}")


def execute(work, report):
    report["projections"] = verify_inputs(work)
    engine = native.initialize_engine(work, report)
    report["transfer_source_sha256"] = base.verify_transfer_serializer(engine.r5py)
    with ExitStack() as scopes:
        report["itinerary_adapter"] = scopes.enter_context(base.isolate_cached_legs(engine.r5py))
        correction = report["walking_correction"] = {}
        correction["origin"] = scopes.enter_context(base.correct_street_origins(
            engine.r5py, work, work / native.smoke.ENGINE_NAME))
        correction["geometry"] = scopes.enter_context(base.correct_street_geometries(engine.r5py))
        observe_networks(engine, work, report)
    report["status"] = "completed"


def main():
    work = Path.cwd().resolve()
    if not work.name.startswith("homereach-alternatives-") or work.is_relative_to(native.smoke.ROOT):
        raise ValueError("Launch this worker through run_routing_alternatives_test.py.")
    report = {
        "status": "failed", "networks_attempted": 0, "queries_attempted": 0,
        "native_queries_attempted": 0, "walking_queries_attempted": 0, "queries": [], "retry_triggers": [],
        "itinerary_mode": "isolated_legs", "transit_itinerary_serialization_used": True,
        "native_transit_router_modified": False, "fixed_artificial_access_egress_costs": False,
        "interstop_transfer_model": "unchanged_native_street_transfers",
        "physical_transfer_model": "interstop_B_IN_to_B_OUT_native_street_walk",
        "boarding_model": "post_serialization_whole_query", "explicit_egress_pad_seconds": 60,
        "retry_model": "one_fresh_synthetic_network_excluding_refused_trip",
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
