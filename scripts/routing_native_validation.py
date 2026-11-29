"""Common provenance checks for explicitly transit-only synthetic diagnostics.

Timetable, calendar and path acceptance remain in each experiment's independent
oracle. This module checks only the shared engine identity and execution scope.
"""
from __future__ import annotations

import check_routing_runtime as runtime
import run_routing_smoke_test as smoke


REQUEST_SOURCE_SHA256 = {
    "r5/regional_task.py": "2cb5729eb461fc66d7e482f833373121e87e8b21cc68f81f46cc4d5ea8be6876",
    "r5/trip_planner.py": "541bcf3ec644bb717195518699ad540d1c448330539e26b1f36cd850ff7674a7",
}
NATIVE_SCOPE = {
    "transit_itinerary_serialization_used": False,
    "native_transit_router_modified": False,
    "fixed_artificial_access_egress_costs": True,
    "interstop_transfer_model": "scoped_empty_street_transfers",
    "physical_walking_validated": False,
}


def _contains_strict_values(actual: dict, expected: dict) -> bool:
    return all(type(actual.get(key)) is type(value) and actual[key] == value
               for key, value in expected.items())


def validate_native_runtime(report: dict, *, case_count: int) -> list[str]:
    """Check native evidence without accepting any particular journey."""
    problems = []
    if report.get("status") != "completed":
        problems.append(str(report.get("error", "Worker did not complete the native diagnostic.")))
    if not _contains_strict_values(report, NATIVE_SCOPE):
        problems.append("Native-only algorithm and explicitly artificial transfer-model scope were not verified.")
    if report.get("request_source_sha256") != REQUEST_SOURCE_SHA256:
        problems.append("The pinned request and planner source fingerprints were not verified.")
    engine = report.get("engine")
    if not isinstance(engine, dict):
        problems.append("Missing engine identity.")
        engine = {}
    expected = {"r5py": runtime.BASELINE_R5PY, "sha256": smoke.ENGINE_SHA256,
                "jvm_started": True, "classpath_verified": True,
                "temporary_directory_verified": True, "python_routing_jobs": 1,
                "default_configuration_files": []}
    if not _contains_strict_values(engine, expected):
        problems.append("Engine identity, isolation or execution settings were not verified.")
    if not isinstance(engine.get("java_version"), str) or not engine["java_version"].startswith("21."):
        problems.append("Embedded JVM is not the reviewed Java 21 baseline.")
    heap = engine.get("max_heap_bytes")
    if type(heap) is not int or not 0 < heap <= smoke.HEAP_BYTES:
        problems.append("Embedded Java heap was not bounded to 1 GiB.")
    if not _contains_strict_values(report, {"networks_attempted": case_count,
                                          "queries_attempted": case_count}):
        problems.append("Not all separate networks and native queries were attempted.")
    if type(report.get("walking_queries_attempted")) is not int or report["walking_queries_attempted"] != 0:
        problems.append("The transit-only diagnostic unexpectedly attempted a walking query.")
    return problems
