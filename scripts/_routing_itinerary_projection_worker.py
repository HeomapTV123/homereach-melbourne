"""Run the unchanged pinned serializer with an explicitly aligned request axis."""
from __future__ import annotations

from contextlib import ExitStack
import datetime
import json
from pathlib import Path
import sys
import traceback
import warnings

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from _routing_smoke_worker import records
from _routing_service_day_anchor_worker import native_catalog
from routing_itinerary_projection_adapter import align_projected_requests
from routing_leg_isolation import isolate_cached_legs
import routing_native_transit_worker as native
import routing_service_day_fixture as fixture
import routing_service_day_projection as projection
import routing_smoke_fixture as street_fixture
from routing_street_geometry_correction import correct_street_geometries
from routing_street_index_correction import correct_fixture_index
from routing_street_origin_correction import correct_street_origins


SOURCE_NAME = "source-service_day.gtfs.zip"
PROJECTED_NAME = "projected-service_day.gtfs.zip"
SIDECAR_NAME = "itinerary-projection.json"


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate itinerary-projection sidecar key.")
        result[key] = value
    return result


def verify_inputs(work: Path) -> dict:
    """Verify the original, derived timetable and complete ledger before imports."""
    native.verify_engine_inputs(work)
    tables, audit = projection.prepare_projection(work / SOURCE_NAME, fixture_kind="service_day")
    projected = work / PROJECTED_NAME
    if native.smoke.sha256(projected) != audit["projected_sha256"]:
        raise ValueError("Projected itinerary timetable differs from the reviewed source projection.")
    native.verify_timetable(projected, tables, "Itinerary projection")
    with (work / SIDECAR_NAME).open("rb") as handle:
        raw = handle.read(1_000_001)
    if len(raw) > 1_000_000:
        raise ValueError("Itinerary projection sidecar exceeds its fixed size bound.")
    retained = json.loads(raw, object_pairs_hook=_unique_object,
                          parse_constant=native.smoke.finite_json_number)
    canonical = {"sort_keys": True, "separators": (",", ":"), "allow_nan": False}
    if json.dumps(retained, **canonical) != json.dumps(audit, **canonical):
        raise ValueError("Itinerary projection sidecar differs from the verified ledger.")
    return audit


def _query(engine, network, origins, destinations, departure, *, walking=False):
    minutes = 90 if walking else 20
    return engine.r5py.DetailedItineraries(
        network, origins=origins, destinations=destinations, departure=departure,
        departure_time_window=datetime.timedelta(seconds=fixture.QUERY_WINDOW_SECONDS),
        transport_modes=[engine.r5py.TransportMode.WALK if walking else engine.r5py.TransportMode.BUS],
        access_modes=[engine.r5py.TransportMode.WALK], egress_modes=[engine.r5py.TransportMode.WALK],
        snap_to_network=False, max_time=datetime.timedelta(minutes=minutes),
        max_time_walking=datetime.timedelta(minutes=minutes), max_public_transport_rides=1,
        speed_walking=native.smoke.WALK_SPEED_KMH,
    )


def _observe_case(engine, network, origins, destinations, case):
    observation = {
        "id": case["id"], "departure": case["departure"],
        "departure_time_window_seconds": fixture.QUERY_WINDOW_SECONDS,
        "max_time_seconds": 1200, "transport_modes": ["BUS"],
    }
    try:
        with align_projected_requests(engine.r5py, network, case["departure"]) as audit:
            observation["clock_alignment"] = audit
            frame = _query(engine, network, origins, destinations,
                           datetime.datetime.fromisoformat(case["departure"]))
            observation.update(rows=records(frame, include_geometry=True), geometry_crs=str(frame.crs))
    except Exception as error:
        observation["error"] = f"{type(error).__name__}: {error}"
        traceback.print_exc()
    return observation


def execute(work: Path, report: dict) -> None:
    report["projection"] = verify_inputs(work)
    engine = native.initialize_engine(work, report)
    network = engine.r5py.TransportNetwork(
        work / "streets.osm.pbf", [work / PROJECTED_NAME], allow_errors=False)
    report["engine"]["network_timezone"] = str(network.timezone)
    if str(network.timezone) != fixture.TIMEZONE:
        raise ValueError("Projected network timezone differs from the original fixture.")
    transit = network.transit_layer._transit_layer
    report["native_catalog_before"] = native_catalog(transit)
    active = transit.getActiveServicesForDate(engine.LocalDate.parse(projection.ANCHOR_DATE))
    report["active_service_bits"] = [i for i in range(len(transit.services)) if active.get(i)]
    if active.nextSetBit(len(transit.services)) != -1:
        raise ValueError("Active service bitset exceeds the native service inventory.")
    origins = engine.gpd.GeoDataFrame({"id": [native.smoke.ORIGIN_ID]},
        geometry=[engine.Point(*fixture.ORIGIN)], crs="EPSG:4326")
    destinations = engine.gpd.GeoDataFrame({"id": [native.smoke.DESTINATION_ID]},
        geometry=[engine.Point(*fixture.DESTINATION)], crs="EPSG:4326")
    with ExitStack() as contexts:
        report["itinerary_adapter"] = contexts.enter_context(isolate_cached_legs(engine.r5py))
        correction = report["walking_correction"] = {}
        correction["index"] = contexts.enter_context(correct_fixture_index(network, street_fixture))
        correction["origin"] = contexts.enter_context(correct_street_origins(
            engine.r5py, work, work / native.smoke.ENGINE_NAME))
        correction["geometry"] = contexts.enter_context(correct_street_geometries(engine.r5py))
        report["walking_queries_attempted"] += 1
        walking = _query(engine, network, origins, destinations,
                         datetime.datetime(2026, 10, 13, 8, 0), walking=True)
        report.update(walking=records(walking, include_geometry=True), walking_crs=str(walking.crs))
        for case in fixture.CASES:
            report["queries_attempted"] += 1
            report["queries"].append(_observe_case(engine, network, origins, destinations, case))
    report["native_catalog_after"] = native_catalog(transit)
    report["status"] = "completed"


def main() -> int:
    work = Path.cwd().resolve()
    if not work.name.startswith("homereach-itinerary-projection-") or work.is_relative_to(native.smoke.ROOT):
        raise ValueError("Use run_routing_itinerary_projection_test.py to launch this worker.")
    report = {
        "status": "failed", "queries_attempted": 0, "walking_queries_attempted": 0,
        "queries": [], "itinerary_mode": "isolated_legs",
        "transit_itinerary_serialization_used": True, "native_transit_router_modified": False,
        "fixed_artificial_access_egress_costs": False,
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
