"""Fresh uncorrected native baseline for fictional service-day transfers."""
from __future__ import annotations

from pathlib import Path
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

import routing_native_transit_worker as native
from routing_native_transit_worker import same_stop_transfer_model, transfer_inventory
import routing_service_day_transfer as fixture


def verify_inputs(work: Path) -> None:
    """Require the reviewed engine/streets and every independently staged case."""
    native.verify_engine_inputs(work)
    for case in fixture.CASES:
        native.verify_timetable(work / (case["id"] + ".gtfs.zip"),
                                fixture.gtfs_tables(case), "Transfer")


def execute(work: Path, report: dict) -> None:
    verify_inputs(work)
    engine = native.initialize_engine(work, report)
    for case in fixture.CASES:
        native.run_native_case(engine, work, report, case=case,
            timetable_name=case["id"] + ".gtfs.zip", timezone=fixture.TIMEZONE,
            origin=fixture.ORIGIN, destination=fixture.DESTINATION,
            stop_ids=fixture.STOP_IDS, max_minutes=30, max_rides=2)
    report["status"] = "completed"


def main() -> int:
    return native.worker_main(execute, workspace_prefix="homereach-service-day-transfer-",
                              launcher="run_routing_service_day_transfer_test.py")


if __name__ == "__main__":
    raise SystemExit(main())
