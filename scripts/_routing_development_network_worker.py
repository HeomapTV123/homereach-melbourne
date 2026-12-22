"""Internal isolated native loader; invoke the development-network parent CLI."""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import traceback
import warnings

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import routing_development_network_runtime as support


def _verify_inputs(work: Path, report: dict) -> dict:
    manifest = support.read_json_object(work / support.MANIFEST_NAME)
    if (type(manifest.get("schema_version")) is not int or manifest["schema_version"] != 1
            or manifest.get("stage") != "development_network_inspection"):
        raise ValueError("Unexpected development worker manifest.")
    if "station_walks" in manifest:
        if manifest["station_walks"] is not True:
            raise ValueError("Invalid station walking request.")
        report["station_walks_requested"] = True
    if "station_directions" in manifest:
        if manifest["station_directions"] is not True or not report.get("station_walks_requested"):
            raise ValueError("Direction checks require an explicit station walk request.")
        report["station_directions_requested"] = True
        _, sources = support.capture_sources(directions=True)
    else:
        _, sources = support.capture_sources()
    report["execution_source_sha256"] = sources
    if sources != manifest.get("execution_source_sha256"):
        raise ValueError("Execution sources changed before native loading.")
    prepared = manifest["input_preparation"]
    if prepared.get("preparation_complete") is not True:
        raise ValueError("Parent did not complete input preparation.")
    files = {"victoria-261001.osm.pbf": prepared["staged_inputs"]["osm"]["sha256"],
             "train.gtfs.zip": prepared["staged_inputs"]["gtfs"]["sha256"],
             support.ENGINE_NAME: support.ENGINE_SHA256}
    observed = {name: support.sha256(work / name) for name in files}
    if observed != files:
        raise ValueError("Staged input bytes differ before native loading.")
    support.check_engine(work / support.ENGINE_NAME)
    observed[support.MANIFEST_NAME] = support.sha256(work / support.MANIFEST_NAME)
    report["input_sha256"] = observed
    return prepared


def _start_runtime(work: Path, report: dict):
    package, hashes = support.verify_r5py_sources()
    report["r5py_source_sha256"] = hashes
    sys.addaudithook(support.python_write_guard(work))
    import configargparse
    configargparse.get_argument_parser(prog="r5py", default_config_files=[])
    jar = work / support.ENGINE_NAME
    sys.argv = [sys.argv[0], "--r5-classpath", str(jar), "--max-memory", support.MAX_MEMORY,
                "--temporary-directory", str(work / "tmp")]
    import r5py
    import jpype
    report["native_engine_started"] = jpype.isJVMStarted()
    from r5py.util.config import Config
    if Path(r5py.__file__).resolve().parent != package or r5py.__version__ != "1.1.7":
        raise ValueError("Imported r5py differs from the verified package.")
    system = jpype.JClass("java.lang.System")
    jar_source = jpype.JClass("java.io.File")(
        jpype.JClass("com.conveyal.r5.transit.TransportNetwork").class_.getProtectionDomain()
        .getCodeSource().getLocation().toURI())
    selected_source = Path(str(jar_source.getPath())).resolve()
    classpath = [Path(item).resolve() for item in str(system.getProperty("java.class.path")).split(os.pathsep)]
    temp = Path(str(system.getProperty("java.io.tmpdir"))).resolve()
    cache = Path(Config().CACHE_DIR).resolve()
    report["engine"] = dict(
        r5py=r5py.__version__, jar_sha256=support.sha256(jar), jvm_started=jpype.isJVMStarted(),
        java_version=str(system.getProperty("java.version")),
        max_heap_bytes=int(jpype.JClass("java.lang.Runtime").getRuntime().maxMemory()),
        classpath_verified=jar.resolve() in classpath and Path(Config().arguments.r5_classpath).resolve() == jar.resolve(),
        r5_class_source_verified=selected_source == jar.resolve() and support.sha256(selected_source) == support.ENGINE_SHA256,
        temporary_directory_verified=temp.is_relative_to(work / "tmp"),
        cache_directory_verified=cache.is_relative_to(work),
        default_configuration_files=[], allow_errors=False, transfer_configuration="OSM_ONLY",
        python_guard_scope="Python writes and socket calls; Java/native IO is not sandboxed",
    )
    flags = ("classpath_verified", "r5_class_source_verified", "temporary_directory_verified", "cache_directory_verified")
    if not all(report["engine"][name] for name in flags) or report["engine"]["max_heap_bytes"] != support.HEAP_BYTES:
        raise ValueError("Native JVM/cache configuration differs from the bounded contract.")
    import check_routing_runtime as runtime
    if runtime.java_major_version("java " + report["engine"]["java_version"]) != 21:
        raise ValueError("The embedded JVM must be Java 21 before native network construction.")
    return r5py


def execute(work: Path, report: dict) -> None:
    prepared = _verify_inputs(work, report)
    engine = _start_runtime(work, report)
    # The fresh workspace has no reusable network cache. No fixture-only
    # correction, timetable projection or permissive retry is installed.
    report["network_load_started"] = True
    network = engine.TransportNetwork(work / "victoria-261001.osm.pbf", [work / "train.gtfs.zip"], allow_errors=False)
    report["network_loaded"] = True
    report["loader_behavior"] = dict(support.LOADER_BEHAVIOR)
    from routing_development_network_native import observe_network
    report["observation"] = observe_network(network, prepared, gtfs_path=work / "train.gtfs.zip")
    if report.get("station_walks_requested"):
        from routing_station_walks_native import observe_walks
        report["station_walks"] = observe_walks(network, report["observation"], prepared)
    if report.get("station_directions_requested"):
        from routing_station_directions_native import observe_directions
        report["station_directions"] = observe_directions(
            network, report["observation"], prepared, report["station_walks"], work)
    report["status"] = "completed"


def main() -> int:
    work = Path.cwd().resolve()
    if not work.name.startswith(support.WORKSPACE_PREFIX) or work.is_relative_to(support.ROOT):
        raise ValueError("Run the development-network worker through its parent command.")
    report = dict(schema_version=1, stage="development_network_inspection", status="failed",
                  native_engine_started=False,
                  network_load_started=False, network_loaded=False, journeys_computed=0,
                  routing_ready=False, corrections_applied=[])
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        try:
            execute(work, report)
        except Exception as error:
            report["error"] = f"{type(error).__name__}: {error}"
            traceback.print_exc()
        finally:
            # An import can fail after starting Java. Preserve that state even
            # when no complete engine metadata was produced.
            if "jpype" in sys.modules:
                report["native_engine_started"] = sys.modules["jpype"].isJVMStarted()
        report["warnings"] = sorted({str(item.message) for item in caught})
    with (work / support.RESULT_NAME).open("w", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2, ensure_ascii=False, allow_nan=False)
        stream.write("\n")
    return 0 if report["status"] == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
