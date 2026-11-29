"""Shared native execution for bounded fictional transit diagnostics.

This module captures unmodified native R5 states. Its endpoint costs and empty
street-transfer scope are explicit artificial inputs, not walking validation.
"""
from __future__ import annotations

from contextlib import contextmanager
import datetime
import hashlib
import json
import os
from pathlib import Path
import sys
import traceback
from types import SimpleNamespace
import warnings
from zipfile import ZipFile

from _routing_service_day_anchor_worker import (
    REQUEST_SOURCE_SHA256, active_service_bits, native_catalog, native_costs,
    native_request_fields, native_state_chain,
)
import run_routing_smoke_test as smoke


def verify_engine_inputs(work: Path) -> None:
    smoke.check_engine(work / smoke.ENGINE_NAME)
    if smoke.sha256(work / "streets.osm.pbf") != smoke.STREET_SHA256:
        raise ValueError("The reviewed street fixture fingerprint changed.")


def verify_timetable(path: Path, expected: dict[str, bytes], label: str) -> None:
    with ZipFile(path) as archive:
        names = archive.namelist()
        if len(names) != len(expected) or set(names) != set(expected):
            raise ValueError(f"Unexpected {label} timetable members.")
        if any(archive.read(name) != value for name, value in expected.items()):
            raise ValueError(f"{label} timetable differs from its fixed case.")


def transfer_inventory(transit) -> list[dict]:
    """Snapshot actual native interstop distances, not inferred walking times."""
    if len(transit.streetTransfers) != len(transit.stopIdForIndex):
        raise ValueError("Native transfer list does not match the stop catalog.")
    rows = []
    for index, entries in enumerate(transit.streetTransfers):
        if entries is None or entries.size() % 2:
            raise ValueError("Malformed native interstop transfer list.")
        transfers = []
        for offset in range(0, entries.size(), 2):
            target, distance = int(entries.get(offset)), int(entries.get(offset + 1))
            if not 0 <= target < len(transit.stopIdForIndex) or distance < 0:
                raise ValueError("Invalid native interstop transfer identity or distance.")
            transfers.append({"to_stop_index": target,
                              "to_stop_id": str(transit.stopIdForIndex.get(target)).split(":")[-1],
                              "distance_mm": distance})
        rows.append({"stop_index": index,
                     "stop_id": str(transit.stopIdForIndex.get(index)).split(":")[-1],
                     "transfers": transfers})
    return rows


@contextmanager
def same_stop_transfer_model(transit, empty_list_factory, empty_int_list_factory):
    """Restore the original transfer object even if native routing fails."""
    original = transit.streetTransfers
    audit = {"name": "fictional_same_stop_transfers_only", "applied": False,
             "restored": False, "original": transfer_inventory(transit)}
    replacement = empty_list_factory()
    for _ in transit.stopIdForIndex:
        replacement.add(empty_int_list_factory())
    try:
        transit.streetTransfers = replacement
        audit["applied"] = True
        audit["scoped"] = transfer_inventory(transit)
        yield audit
    finally:
        try:
            audit["scoped_after"] = transfer_inventory(transit)
        finally:
            transit.streetTransfers = original
            audit["after"] = transfer_inventory(transit)
            audit["restored"] = audit["after"] == audit["original"]


def initialize_engine(work: Path, report: dict):
    """Load the pinned engine only after the caller has verified every input."""
    jar = work / smoke.ENGINE_NAME
    sys.addaudithook(smoke.python_write_guard(work))
    import configargparse

    configargparse.get_argument_parser(prog="r5py", default_config_files=[])
    sys.argv = [sys.argv[0], "--r5-classpath", str(jar), "--max-memory", "1G",
                "--temporary-directory", str(work / "tmp")]
    import r5py
    import geopandas as gpd
    import jpype
    import rasterio
    from shapely.geometry import Point
    from r5py.r5.regional_task import RegionalTask
    from r5py.util.config import Config

    package = Path(r5py.__file__).resolve().parent
    hashes = {name: hashlib.sha256((package / name).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
              for name in REQUEST_SOURCE_SHA256}
    if r5py.__version__ != "1.1.7" or hashes != REQUEST_SOURCE_SHA256:
        raise ValueError("Native diagnostic requires the reviewed r5py request/planner sources.")
    report["request_source_sha256"] = hashes
    r5py.DetailedItineraries.NUM_THREADS = 1
    if Path(Config().arguments.r5_classpath).resolve() != jar.resolve():
        raise ValueError("r5py selected a different classpath.")
    system = jpype.JClass("java.lang.System")
    report["engine"] = {
        "r5py": r5py.__version__, "sha256": smoke.sha256(jar),
        "jvm_started": jpype.isJVMStarted(), "java_version": str(system.getProperty("java.version")),
        "max_heap_bytes": int(jpype.JClass("java.lang.Runtime").getRuntime().maxMemory()),
        "classpath_verified": jar.resolve() in [Path(p).resolve() for p in
            str(system.getProperty("java.class.path")).split(os.pathsep)],
        "temporary_directory_verified": Path(str(system.getProperty("java.io.tmpdir"))).resolve().is_relative_to(work / "tmp"),
        "python_routing_jobs": 1, "rasterio_imported": rasterio.__version__,
        "default_configuration_files": [],
        "python_guard_scope": "Python file mutations and socket operations; not a Java/native sandbox",
    }
    return SimpleNamespace(
        r5py=r5py, gpd=gpd, jpype=jpype, Point=Point, RegionalTask=RegionalTask,
        NativeRouter=jpype.JClass("com.conveyal.r5.profile.McRaptorSuboptimalPathProfileRouter"),
        DominatingList=jpype.JClass("com.conveyal.r5.profile.SuboptimalDominatingList"),
        HashMap=jpype.JClass("java.util.HashMap"),
        ArrayList=jpype.JClass("java.util.ArrayList"),
        IntMap=jpype.JClass("gnu.trove.map.hash.TIntIntHashMap"),
        IntList=jpype.JClass("gnu.trove.list.array.TIntArrayList"),
        LegMode=jpype.JClass("com.conveyal.r5.api.util.LegMode"),
        LocalDate=jpype.JClass("java.time.LocalDate"),
    )


def _endpoint_costs(engine, indices, stop_ids):
    result = []
    for stop in (stop_ids[0], stop_ids[-1]):
        mapping, costs = engine.HashMap(), engine.IntMap()
        costs.put(engine.jpype.JInt(indices[stop]), engine.jpype.JInt(12))
        mapping.put(engine.LegMode.WALK, costs)
        result.append(mapping)
    return result


def _request(engine, network, case, origin, destination, max_minutes, max_rides, destination_id):
    destinations = engine.gpd.GeoDataFrame({"id": [destination_id]},
        geometry=[engine.Point(*destination)], crs="EPSG:4326")
    request = engine.RegionalTask(
        network, origin=engine.Point(*origin), destinations=destinations,
        departure=datetime.datetime.fromisoformat(case["civil_departure"]),
        departure_time_window=datetime.timedelta(seconds=360),
        transport_modes=[engine.r5py.TransportMode.BUS], access_modes=[engine.r5py.TransportMode.WALK],
        egress_modes=[engine.r5py.TransportMode.WALK], max_time=datetime.timedelta(minutes=max_minutes),
        max_time_walking=datetime.timedelta(minutes=max_minutes), max_public_transport_rides=max_rides,
        speed_walking=smoke.WALK_SPEED_KMH,
    )
    native = request._regional_task
    native.toLon, native.toLat = destination
    return native


def _native_samples(router, native):
    samples = router.finalStatesByDepartureTime
    keys = sorted(int(key) for key in samples.keys())
    if len(keys) > 60:
        raise ValueError("Native sample count exceeds the fixed diagnostic limit.")
    result = []
    for key in keys:
        paths = list(samples.get(key))
        if len(paths) > 10:
            raise ValueError("Native sample exceeds the fixed path limit.")
        result.append({
            "departure_seconds": key,
            "derived_civil_departure": (datetime.datetime.combine(
                datetime.date.fromisoformat(str(native.date)), datetime.time())
                + datetime.timedelta(seconds=key)).isoformat(),
            "chains": [native_state_chain(state) for state in paths],
        })
    return result


def run_native_case(engine, work: Path, report: dict, *, case: dict,
                    timetable_name: str, timezone: str, origin: tuple, destination: tuple,
                    stop_ids: tuple, max_minutes: int, max_rides: int,
                    clock_spec: dict | None = None,
                    destination_id: str = "synthetic_transfer_destination") -> None:
    """Build a fresh network, query it once, and retain before/after observations."""
    observed = {key: case[key] for key in ("id", "civil_departure", "family", "projection_key") if key in case}
    report["cases"].append(observed)
    report["networks_attempted"] += 1
    try:
        network = engine.r5py.TransportNetwork(work / "streets.osm.pbf",
            [work / timetable_name], allow_errors=False)
        observed["network_timezone"] = str(network.timezone)
        if observed["network_timezone"] != timezone:
            raise ValueError("Native network timezone differs from the fixed fixture.")
        transit = network.transit_layer._transit_layer
        observed.update(native_catalog(transit))
        indices = {row["stop_id"]: row["stop_index"] for row in observed["stops"]}
        if len(observed["stops"]) != len(stop_ids) or set(indices) != set(stop_ids):
            raise ValueError("The isolated network must contain exactly the fixed fixture stops.")
        access, egress = _endpoint_costs(engine, indices, stop_ids)
        native = _request(engine, network, case, origin, destination,
                          max_minutes, max_rides, destination_id)
        if clock_spec is not None:
            native.date = engine.LocalDate.parse(clock_spec["native_date"])
            native.fromTime, native.toTime = clock_spec["from_time"], clock_spec["to_time"]
        observed["request"] = native_request_fields(native)
        observed["costs_before"] = native_costs(access, egress, transit)

        def list_supplier(_departure):
            return engine.DominatingList(max(int(native.suboptimalMinutes), 0))

        try:
            with same_stop_transfer_model(transit, engine.ArrayList, engine.IntList) as model:
                observed["transfer_model"] = model
                report["queries_attempted"] += 1
                router = engine.NativeRouter(network._transport_network, native, access, egress,
                    list_supplier, None, True)
                observed["active_services"] = active_service_bits(router, len(observed["services"]))
                router.route()
                observed["samples"] = _native_samples(router, native)
        finally:
            observed["request_after"] = native_request_fields(native)
            observed["costs_after"] = native_costs(access, egress, transit)
            observed.update({key + "_after": value for key, value in native_catalog(transit).items()})
    except Exception as error:
        observed["error"] = f"{type(error).__name__}: {error}"
        traceback.print_exc()


def worker_main(execute, *, workspace_prefix: str, launcher: str) -> int:
    work = Path.cwd().resolve()
    if not work.name.startswith(workspace_prefix) or work.is_relative_to(smoke.ROOT):
        raise ValueError(f"Run this worker through {launcher}.")
    report = {"status": "failed", "networks_attempted": 0, "queries_attempted": 0,
              "walking_queries_attempted": 0, "cases": [],
              "transit_itinerary_serialization_used": False,
              "native_transit_router_modified": False,
              "fixed_artificial_access_egress_costs": True,
              "interstop_transfer_model": "scoped_empty_street_transfers",
              "physical_walking_validated": False}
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
