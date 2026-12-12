"""Evaluate fixed projected service instances using unchanged native routing."""
from __future__ import annotations

import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

import routing_native_transit_worker as native
import routing_service_day_fixture as service_day
import routing_service_day_projection as projection
import routing_service_day_transfer as transfer


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate projection-sidecar key.")
        result[key] = value
    return result


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def verify_inputs(work: Path) -> dict:
    """Recompute every projection and ledger before importing native packages."""
    native.verify_engine_inputs(work)
    sidecar = work / projection.PROJECTIONS_FILENAME
    with sidecar.open("rb") as handle:
        raw = handle.read(1_000_001)
    if len(raw) > 1_000_000:
        raise ValueError("Projection sidecar exceeds the fixed diagnostic bound.")
    retained = json.loads(raw, object_pairs_hook=_unique_object,
                          parse_constant=native.smoke.finite_json_number)
    expected = {}
    for source in projection.SOURCE_FIXTURES:
        tables, audit = projection.prepare_projection(
            work / source["source_name"], fixture_kind=source["fixture_kind"],
            case_id=source["case_id"])
        projected = work / source["projected_name"]
        if native.smoke.sha256(projected) != audit["projected_sha256"]:
            raise ValueError("Projected timetable differs from its verified source projection.")
        native.verify_timetable(projected, tables, "Projected")
        expected[source["key"]] = audit
    if _canonical(retained) != _canonical(expected):
        raise ValueError("Projection sidecar differs from independently prepared fixed inputs.")
    return expected


def execute(work: Path, report: dict) -> None:
    report["projections"] = verify_inputs(work)
    engine = native.initialize_engine(work, report)
    archives = {source["key"]: source["projected_name"] for source in projection.SOURCE_FIXTURES}
    for case in projection.case_definitions():
        if case["family"] == "transfer":
            fixture, stops, minutes, rides = transfer, transfer.STOP_IDS, 30, 2
        else:
            fixture = service_day
            stops, minutes, rides = (service_day.START_STOP_ID, service_day.END_STOP_ID), 20, 1
        native.run_native_case(engine, work, report, case=case,
            timetable_name=archives[case["projection_key"]], timezone=fixture.TIMEZONE,
            origin=fixture.ORIGIN, destination=fixture.DESTINATION, stop_ids=stops,
            max_minutes=minutes, max_rides=rides,
            clock_spec=projection.request_spec(case["civil_departure"]))
    report["status"] = "completed"


def main() -> int:
    return native.worker_main(execute, workspace_prefix="homereach-service-day-projection-",
                              launcher="run_routing_service_day_projection_test.py")


if __name__ == "__main__":
    raise SystemExit(main())
