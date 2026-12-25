"""Pinned runtime and IO boundaries for the development network diagnostic."""
from __future__ import annotations

import hashlib
from importlib.util import find_spec
import json
import math
import os
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
ENGINE_NAME = "r5-v7.5.1-r5py-all.jar"
ENGINE_SHA256 = "d50be106cadd7b636cfc0e209052767d7df570629f79fdf98ecd5cf5d2d89be7"
ENGINE_BYTES = 64_437_972
MAX_MEMORY = "4G"
HEAP_BYTES = 4 * 1024 ** 3
TIMEOUT_SECONDS = 900
REPORT_LIMIT_BYTES = 16 * 1024 ** 2
WORKSPACE_PREFIX = "homereach-development-inputs-"
MANIFEST_NAME = "worker-input.json"
RESULT_NAME = "worker-result.json"
LOADER_BEHAVIOR = {
    "allow_errors": False,
    "transfer_configuration": "OSM_ONLY",
    "source_transfer_rules_applied": False,
    "source_pathways_interpreted": False,
    "source_levels_interpreted": False,
    "source_platform_codes_interpreted": False,
    "shape_loading_requested": True,
    "shape_semantics_verified": False,
    "constructor_precomputes_street_transfers_and_distance_tables": True,
    "source_tables_removed_or_rewritten": False,
}
SOURCE_PATHS = (
    "scripts/check_routing_development_network.py",
    "scripts/_routing_development_network_worker.py",
    "scripts/routing_development_network_runtime.py",
    "scripts/routing_development_network_native.py",
    "scripts/routing_development_network_validation.py",
    "scripts/routing_station_walks.py",
    "scripts/routing_station_walks_native.py",
    "scripts/check_routing_runtime.py",
    "src/homereach/__init__.py", "src/homereach/routing/__init__.py",
    "src/homereach/routing/development_inputs.py",
    "src/homereach/routing/development_gtfs.py",
    "src/homereach/routing/preflight.py",
    "src/homereach/routing/timetable_audit.py",
    "src/homereach/routing/stop_times_audit.py",
    "src/homereach/transport/__init__.py", "src/homereach/transport/gtfs.py",
    "src/homereach/transport/snapshot.py", "src/homereach/transport/service.py",
    "scripts/check_routing_development_inputs.py",
)
DIRECTION_SOURCES = (
    "scripts/routing_station_directions.py",
    "scripts/routing_station_directions_native.py",
)
# Identical canonical source bytes in the official PyPI 1.1.7 wheel and
# conda-forge 1.1.7 pyhd8ed1ab_0 package; these govern loading/configuration.
R5PY_SOURCE_SHA256 = {
    "__init__.py": "8afa458092d39b736c3d382b56802a7030d5431feb2d4f0d5318ab111d7b267d",
    "r5/transport_network.py": "bf830fcbec6325e61421449337d2a7d581bb13641bfbf92e841b4f481b2069a1",
    "r5/transit_layer.py": "fb7be5b5600125a15044d4bcb537d107e8df6121697d2748ef27a0cb167b6b8f",
    "r5/street_layer.py": "73dcf29a4e42f191af3fcc2acb91457636d51de0e8f26903355f281e92e84b4a",
    "util/working_copy.py": "60a6c865965430c4e7e1d04a8aaff7365ee57c320bfc80c94f2f0493c50bd770",
    "util/config.py": "c8408e2e5f6a8125e0ca2b4f82424b55bc395dc822725acde72716159998f236",
    "util/jvm.py": "d9b99afb535bbc7d544ed00dac7cde9dec85eb8232e4220e8956ab97bcd5b022",
}


def sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def check_engine(path: Path) -> None:
    if not path.is_file():
        raise FileNotFoundError(f"Reviewed local R5 JAR is missing: {path}")
    if path.stat().st_size != ENGINE_BYTES or sha256(path) != ENGINE_SHA256:
        raise ValueError("R5 JAR bytes differ from the reviewed release.")


def capture_sources(*, directions=False) -> tuple[dict[Path, str], dict[str, str]]:
    raw, canonical = {}, {}
    for name in SOURCE_PATHS + (DIRECTION_SOURCES if directions else ()):
        path = ROOT / name
        data = path.read_bytes()
        raw[path] = hashlib.sha256(data).hexdigest()
        canonical[name] = hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()
    return raw, canonical


def check_preservation(originals: dict[Path, str]) -> tuple[bool | None, list[str]]:
    """Attempt every final read; distinguish a change from unreadable evidence."""
    changed, errors = [], []
    for path, expected in originals.items():
        try:
            if sha256(path) != expected:
                changed.append(path)
        except OSError as error:
            errors.append(f"Cannot recheck {path}: {error}")
    problems = [f"Changed protected file: {path}" for path in changed] + errors
    return (False if changed else None if errors else True), problems


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate JSON object key: {key}")
        result[key] = value
    return result


def _finite_number(value):
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("JSON numbers must be finite.")
    return number


def read_json_object(path: Path, *, limit_bytes: int = REPORT_LIMIT_BYTES) -> dict:
    if path.stat().st_size > limit_bytes:
        raise ValueError("JSON exceeds the fixed size limit.")
    # A bounded read also handles growth after stat().
    with path.open("rb") as stream:
        raw = stream.read(limit_bytes + 1)
    if len(raw) > limit_bytes:
        raise ValueError("JSON exceeds the fixed size limit.")
    try:
        result = json.loads(raw, object_pairs_hook=_unique_object,
                            parse_constant=_finite_number, parse_float=_finite_number)
    except RecursionError as error:
        raise ValueError("JSON nesting exceeds the parser limit.") from error
    if not isinstance(result, dict):
        raise ValueError("JSON result must be an object.")
    return result


def child_environment(work: Path) -> dict[str, str]:
    excluded = {"JAVA_TOOL_OPTIONS", "JDK_JAVA_OPTIONS", "_JAVA_OPTIONS", "CLASSPATH",
                "PYTHONPATH", "PYTHONSTARTUP"}
    result = {key: value for key, value in os.environ.items() if key.upper() not in excluded}
    for name, folder in (("APPDATA", "config"), ("LOCALAPPDATA", "cache"),
                         ("XDG_CONFIG_HOME", "config"), ("XDG_CACHE_HOME", "cache"),
                         ("TMPDIR", "tmp"), ("TEMP", "tmp"), ("TMP", "tmp")):
        result[name] = str(work / folder)
    result.update(PYTHONDONTWRITEBYTECODE="1", PROJ_NETWORK="OFF",
                  OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1", MKL_NUM_THREADS="1")
    return result


def python_write_guard(work: Path):
    """Constrain Python writes/sockets; this is not a Java/native IO sandbox."""
    work = work.resolve()
    flags = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND
    def check(path, dir_fd=None):
        if dir_fd not in (None, -1):
            raise PermissionError("Directory-relative writes are outside this diagnostic.")
        if isinstance(path, int):
            if path not in (1, 2):
                raise PermissionError("Unexpected writable descriptor.")
        elif not Path(os.fsdecode(path)).resolve().is_relative_to(work):
            raise PermissionError("Python writes must remain in the development workspace.")
    def audit(event, args):
        if event == "open":
            path, mode, open_flags = args
            if (mode and any(c in mode for c in "wax+")) or open_flags & flags:
                check(path)
        elif event in {"os.mkdir", "os.remove", "os.rmdir"}:
            check(args[0], args[-1])
        elif event == "os.truncate":
            check(args[0])
        elif event in {"os.rename", "os.link"}:
            check(args[0], args[2])
            check(args[1], args[3])
        elif event == "os.symlink":
            raise PermissionError("This diagnostic does not create symbolic links.")
        elif event in {"socket.connect", "socket.connect_ex", "socket.getaddrinfo"}:
            raise PermissionError("This diagnostic does not download inputs.")
    return audit


def verify_r5py_sources() -> tuple[Path, dict[str, str]]:
    """Check loader/config source bytes before importing and starting r5py."""
    spec = find_spec("r5py")
    if spec is None or not spec.origin:
        raise ModuleNotFoundError("r5py is absent", name="r5py")
    package = Path(spec.origin).resolve().parent
    observed = {name: hashlib.sha256((package / name).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
                for name in R5PY_SOURCE_SHA256}
    if observed != R5PY_SOURCE_SHA256:
        raise ValueError("Installed r5py loader/configuration source differs from the reviewed 1.1.7 bytes.")
    return package, observed


def log_tail(path: Path) -> str:
    try:
        with path.open("rb") as stream:
            stream.seek(max(0, path.stat().st_size - 16_384))
            return stream.read(16_384).decode("utf-8", errors="replace")
    except OSError as error:
        return f"Cannot read worker log: {error}"
