"""Execution inputs for the separate three-stop Python itinerary experiment.

The original transfer fixture and projection are frozen. This module selects
their eight cases and stages exclusive copies; acceptance expectations live in
the independent transfer-itinerary oracle, not in these execution settings.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import routing_service_day_projection as projection
import routing_service_day_transfer as transfer


SIDECAR_NAME = "transfer-itinerary-projections.json"
SIDECAR_LIMIT_BYTES = 1_000_000
SOURCE_FIXTURES = tuple(item for item in projection.SOURCE_FIXTURES
                        if item["fixture_kind"] == "transfer")
CASES = tuple(case for case in projection.case_definitions() if case["family"] == "transfer")
WALKING_CONTROLS = (
    {"id": "direct", "origin": (0.0061, 0.018), "destination": (0.0299, 0.018)},
    {"id": "access", "origin": (0.0061, 0.018), "destination": (0.006, 0.018)},
    {"id": "transfer_stop", "origin": (0.0179, 0.018), "destination": (0.0181, 0.018)},
    {"id": "egress", "origin": (0.03, 0.018), "destination": (0.0299, 0.018)},
)


def sidecar_bytes(audits: dict) -> bytes:
    return (json.dumps(audits, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False)
            + "\n").encode("utf-8")


def write_fixtures(work: Path) -> tuple[str, ...]:
    """Create eight original/projected pairs and the complete immutable ledger."""
    audits, names = {}, []
    cases = {case["id"]: case for case in transfer.CASES}
    for item in SOURCE_FIXTURES:
        source, projected = work / item["source_name"], work / item["projected_name"]
        transfer.write_gtfs(source, cases[item["case_id"]])
        audits[item["key"]] = projection.project_fixture(
            source, projected, fixture_kind="transfer", case_id=item["case_id"])
        names.extend((source.name, projected.name))
    with (work / SIDECAR_NAME).open("xb") as handle:
        handle.write(sidecar_bytes(audits))
    return (*names, SIDECAR_NAME)


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate transfer-itinerary sidecar key.")
        result[key] = value
    return result


def read_sidecar(work: Path) -> dict:
    """Read finite, duplicate-free JSON within the fixed evidence bound."""
    def reject_nonfinite(value):
        raise ValueError("Nonfinite transfer-itinerary sidecar number: " + value)

    def finite_float(value):
        parsed = float(value)
        if not math.isfinite(parsed):
            reject_nonfinite(value)
        return parsed

    with (work / SIDECAR_NAME).open("rb") as handle:
        raw = handle.read(SIDECAR_LIMIT_BYTES + 1)
    if len(raw) > SIDECAR_LIMIT_BYTES:
        raise ValueError("Transfer-itinerary sidecar exceeds its fixed size bound.")
    value = json.loads(raw, object_pairs_hook=_unique_object,
                       parse_constant=reject_nonfinite, parse_float=finite_float)
    if not isinstance(value, dict):
        raise ValueError("Transfer-itinerary sidecar must be an object.")
    return value
