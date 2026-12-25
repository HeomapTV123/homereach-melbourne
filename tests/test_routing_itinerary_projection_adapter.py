"""The bounded request adapter preserves one serializer time axis without a JVM.

Source-backed stand-ins model request cloning and the pinned midnight-plus-offset
serializer contract. They are not native routing evidence.
"""
from __future__ import annotations

import copy
from datetime import datetime, timedelta
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace

import pytest


ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "routing_itinerary_projection_adapter_under_test",
    ROOT / "scripts/routing_itinerary_projection_adapter.py")
m = importlib.util.module_from_spec(spec)
previous_path, previous_bytecode = sys.path.copy(), sys.dont_write_bytecode
try:
    sys.path.insert(0, str(ROOT / "scripts"))
    spec.loader.exec_module(m)
finally:
    sys.path[:] = previous_path
    sys.dont_write_bytecode = previous_bytecode


SOURCES = {
    "trip": """class Trip:
    def as_table(self):
        return []
""",
    "trip_leg": """class TripLeg:
    def as_table_row(self):
        return []
""",
    "regional_task": """import copy
from datetime import datetime, timedelta
from types import SimpleNamespace

class LocalDate:
    def __init__(self, value):
        self.value = value

    def __str__(self):
        return self.value.isoformat()

    def minusDays(self, days):
        return type(self)(self.value - timedelta(days=days))

class RegionalTask:
    def __init__(self, network, civil):
        self.transport_network = network
        self.departure_time_window = timedelta(seconds=360)
        self.max_time = self.max_time_walking = timedelta(minutes=20)
        self._regional_task = SimpleNamespace(
            fromLon=0.0061, fromLat=0.018, toLon=0.0299, toLat=0.018,
            monteCarloDraws=60, maxTripDurationMinutes=20, maxRides=1,
            suboptimalMinutes=5, walkSpeed=1.0, reverseSearch=False,
            transitModes=['BUS'], accessModes=['WALK'], egressModes=['WALK'],
            maxWalkTime=20, streetTime=20)
        self.departure = datetime.fromisoformat(civil)

    def __copy__(self):
        result = super().__new__(type(self))
        result.__dict__ = dict(self.__dict__)
        result._regional_task = copy.copy(self._regional_task)
        return result

    @property
    def departure(self):
        return self._departure

    @departure.setter
    def departure(self, value):
        self._departure = value
        self._regional_task.date = LocalDate(value.date())
        self._regional_task.fromTime = value.hour * 3600 + value.minute * 60
        self._regional_task.toTime = self._regional_task.fromTime + 360
""",
    "trip_planner": """from datetime import timedelta
from functools import cached_property
from .trip import Trip

class TripPlanner:
    def __init__(self, transport_network, request):
        self.transport_network = transport_network
        self.request = request
        if getattr(transport_network, 'constructor_error', False):
            raise ValueError('original constructor failed')

    @cached_property
    def transit_paths(self):
        midnight = self.request.departure.replace(hour=0, minute=0, second=0, microsecond=0)
        seconds = self.request._regional_task.fromTime
        return [midnight + timedelta(seconds=seconds),
                midnight + timedelta(seconds=seconds + 300)]
""",
    "detailed_itineraries": """import copy
from .trip_planner import TripPlanner

class DetailedItineraries:
    NUM_THREADS = 1

    def _travel_details_per_od_pair(self, request, network):
        return TripPlanner(network, copy.copy(request))
""",
}


@pytest.fixture
def reviewed_runtime(tmp_path, monkeypatch):
    package = tmp_path / "r5py"
    (package / "r5").mkdir(parents=True)
    root = ModuleType("r5py")
    root.__file__ = str(package / "__init__.py")
    root.__path__ = [str(package)]
    root.__version__ = "1.1.7"
    nested = ModuleType("r5py.r5")
    nested.__path__ = [str(package / "r5")]
    monkeypatch.setitem(sys.modules, root.__name__, root)
    monkeypatch.setitem(sys.modules, nested.__name__, nested)
    modules, hashes = {}, {}
    for name, source in SOURCES.items():
        relative = f"r5/{name}.py"
        path = package / relative
        path.write_text(source, encoding="utf-8", newline="\n")
        module_spec = importlib.util.spec_from_file_location(f"r5py.r5.{name}", path)
        module = importlib.util.module_from_spec(module_spec)
        monkeypatch.setitem(sys.modules, module.__name__, module)
        module_spec.loader.exec_module(module)
        modules[name] = module
        hashes[relative] = hashlib.sha256(source.encode()).hexdigest()
    monkeypatch.setattr(m, "SOURCE_SHA256", hashes)
    root.DetailedItineraries = modules["detailed_itineraries"].DetailedItineraries
    network = SimpleNamespace(timezone="Australia/Melbourne")
    return SimpleNamespace(
        r5py=root, package=package, modules=modules, hashes=hashes, network=network,
        RegionalTask=modules["regional_task"].RegionalTask,
        TripPlanner=modules["trip_planner"].TripPlanner,
    )


def run_query(runtime, civil):
    request = runtime.RegionalTask(runtime.network, civil)
    planner = runtime.r5py.DetailedItineraries()._travel_details_per_od_pair(request, runtime.network)
    return request, planner


@pytest.mark.parametrize("civil,seconds", [
    ("2026-10-13T08:00:00", 28800),
    ("2026-10-13T23:50:00", 85800),
    ("2026-10-14T00:10:00", 87000),
    ("2026-10-14T01:00:00", 90000),
    ("2026-10-14T08:37:00", 117420),
    ("2026-10-14T09:00:00", 118800),
    ("2026-10-15T01:00:00", 176400),
])
def test_cloned_request_shares_native_and_python_axis(reviewed_runtime, civil, seconds):
    runtime = reviewed_runtime
    original = runtime.TripPlanner.__init__
    serializer = runtime.TripPlanner.transit_paths
    with m.align_projected_requests(runtime.r5py, runtime.network, civil) as audit:
        request, planner = run_query(runtime, civil)
        assert planner.request is not request
        assert planner.request._regional_task is not request._regional_task
        assert request.departure == datetime.fromisoformat(civil)
        assert str(request._regional_task.date) == civil[:10]
        assert planner.request.departure == datetime(2026, 10, 13)
        assert str(planner.request._regional_task.date) == "2026-10-13"
        assert planner.request._regional_task.fromTime == seconds
        assert planner.request._regional_task.toTime == seconds + 360
        assert runtime.TripPlanner.transit_paths is serializer
        assert planner.transit_paths == [datetime.fromisoformat(civil),
                                         datetime.fromisoformat(civil) + timedelta(seconds=300)]
        second_copy = copy.copy(planner.request)
        assert second_copy.departure == planner.request.departure
        assert second_copy._regional_task.fromTime == seconds
        assert audit["restored"] is False
    assert runtime.TripPlanner.__init__ is original
    assert audit["applied"] is True and audit["restored"] is True
    assert audit["requests_attempted"] == 1 and len(audit["requests"]) == 1
    assert audit["source_sha256"] == runtime.hashes
    entry = audit["requests"][0]
    assert entry["request_after"]["from_time"] == seconds
    assert entry["request_before"]["from_time"] == seconds % 86400
    assert entry["request_after_routing"] == entry["request_after"]
    assert entry["python_departure_after_routing"] == m.ANCHOR_DATETIME
    assert entry["request_unchanged_after_routing"] is True
    assert entry["nonclock_settings_unchanged"] is True
    assert json.loads(json.dumps(audit)) == audit


def test_native_only_rebase_reproduces_one_day_serializer_error(reviewed_runtime):
    runtime = reviewed_runtime
    civil = "2026-10-14T01:00:00"
    request, planner = run_query(runtime, civil)
    planner.request._regional_task.fromTime = 90000
    assert request.departure == datetime(2026, 10, 14, 1)
    assert planner.transit_paths[0] == datetime(2026, 10, 15, 1)


def test_constructor_exception_is_preserved_and_binding_restored(reviewed_runtime):
    runtime = reviewed_runtime
    original = runtime.TripPlanner.__init__
    runtime.network.constructor_error = True
    with pytest.raises(ValueError, match="original constructor failed"):
        with m.align_projected_requests(runtime.r5py, runtime.network, "2026-10-14T01:00:00") as audit:
            run_query(runtime, "2026-10-14T01:00:00")
    assert runtime.TripPlanner.__init__ is original
    assert audit["restored"] is True


def test_routing_exception_is_preserved_and_binding_restored(reviewed_runtime):
    runtime = reviewed_runtime
    original = runtime.TripPlanner.__init__
    with pytest.raises(ValueError, match="routing failed"):
        with m.align_projected_requests(runtime.r5py, runtime.network, "2026-10-14T01:00:00") as audit:
            run_query(runtime, "2026-10-14T01:00:00")
            raise ValueError("routing failed")
    assert runtime.TripPlanner.__init__ is original
    assert audit["restored"] is True
    assert audit["requests"][0]["request_unchanged_after_routing"] is True


def test_exit_snapshot_error_does_not_mask_original_routing_exception(reviewed_runtime, monkeypatch):
    runtime = reviewed_runtime
    original = runtime.TripPlanner.__init__

    def unavailable_snapshot(request, entry):
        raise RuntimeError("native snapshot unavailable")

    monkeypatch.setattr(m, "_capture_exit", unavailable_snapshot)
    with pytest.raises(ValueError, match="original routing error"):
        with m.align_projected_requests(runtime.r5py, runtime.network, "2026-10-14T01:00:00") as audit:
            run_query(runtime, "2026-10-14T01:00:00")
            raise ValueError("original routing error")
    assert runtime.TripPlanner.__init__ is original
    assert audit["restored"] is True
    assert audit["requests"][0]["request_unchanged_after_routing"] is False


@pytest.mark.parametrize("mutation", ["python", "native_date", "native_offset", "walk_speed"])
def test_request_change_during_serialization_fails_after_restoration(reviewed_runtime, mutation):
    runtime = reviewed_runtime
    original = runtime.TripPlanner.__init__
    with pytest.raises(RuntimeError, match="changed during itinerary serialization"):
        with m.align_projected_requests(runtime.r5py, runtime.network, "2026-10-14T01:00:00") as audit:
            _, planner = run_query(runtime, "2026-10-14T01:00:00")
            if mutation == "python":
                planner.request._departure += timedelta(days=1)
            elif mutation == "native_date":
                planner.request._regional_task.date = planner.request._regional_task.date.minusDays(-1)
            elif mutation == "native_offset":
                planner.request._regional_task.fromTime %= 86400
            else:
                planner.request._regional_task.walkSpeed = 2.0
    assert runtime.TripPlanner.__init__ is original
    assert audit["restored"] is True
    assert audit["requests"][0]["request_unchanged_after_routing"] is False


@pytest.mark.parametrize("name,value", [
    ("fromLon", 0.001), ("toLat", 0.02), ("monteCarloDraws", 59),
    ("maxTripDurationMinutes", 30), ("maxRides", 2), ("suboptimalMinutes", 6),
    ("walkSpeed", 2.0), ("reverseSearch", True), ("transitModes", ["RAIL"]),
    ("accessModes", ["BICYCLE"]), ("egressModes", []), ("fromTime", 90000),
    ("toTime", 9999), ("maxWalkTime", 30), ("streetTime", 30),
])
def test_unreviewed_native_request_fails_before_original_constructor(reviewed_runtime, name, value):
    runtime = reviewed_runtime
    original = runtime.TripPlanner.__init__
    request = runtime.RegionalTask(runtime.network, "2026-10-14T01:00:00")
    setattr(request._regional_task, name, value)
    with pytest.raises(RuntimeError, match="reviewed|fixed"):
        with m.align_projected_requests(runtime.r5py, runtime.network, "2026-10-14T01:00:00") as audit:
            runtime.TripPlanner(runtime.network, request)
    assert runtime.TripPlanner.__init__ is original
    assert audit["requests"] == []
    assert audit["restored"] is True


@pytest.mark.parametrize("name,value", [
    ("_departure", datetime(2026, 10, 13, 1)),
    ("departure_time_window", timedelta(seconds=60)),
    ("max_time", timedelta(minutes=30)),
    ("max_time_walking", timedelta(minutes=30)),
    ("transport_network", object()),
])
def test_wrong_python_request_is_rejected(reviewed_runtime, name, value):
    runtime = reviewed_runtime
    request = runtime.RegionalTask(runtime.network, "2026-10-14T01:00:00")
    setattr(request, name, value)
    with pytest.raises(RuntimeError):
        with m.align_projected_requests(runtime.r5py, runtime.network, "2026-10-14T01:00:00"):
            runtime.TripPlanner(runtime.network, request)


@pytest.mark.parametrize("civil", [None, "2026-10-14T01:00:01", "2026-10-14T01:00:00+11:00",
                                   "2026-10-14T01:00:00 ", "2026-10-16T01:00:00"])
def test_unsupported_query_never_installs_wrapper(reviewed_runtime, civil):
    runtime = reviewed_runtime
    original = runtime.TripPlanner.__init__
    with pytest.raises(ValueError, match="fixed reviewed"):
        with m.align_projected_requests(runtime.r5py, runtime.network, civil):
            pytest.fail("Unsupported query entered alignment scope.")
    assert runtime.TripPlanner.__init__ is original


def test_other_network_does_not_enter_scope(reviewed_runtime):
    runtime = reviewed_runtime
    original = runtime.TripPlanner.__init__
    runtime.network.timezone = "UTC"
    with pytest.raises(RuntimeError, match="Melbourne-timezone"):
        with m.align_projected_requests(runtime.r5py, runtime.network, "2026-10-14T01:00:00"):
            pytest.fail("Other timezone entered alignment scope.")
    assert runtime.TripPlanner.__init__ is original


@pytest.mark.parametrize("count", [0, 2])
def test_exactly_one_planner_is_required_even_when_inner_error_is_caught(reviewed_runtime, count):
    runtime = reviewed_runtime
    original = runtime.TripPlanner.__init__
    with pytest.raises(RuntimeError, match="exactly one"):
        with m.align_projected_requests(runtime.r5py, runtime.network, "2026-10-14T01:00:00") as audit:
            for _ in range(count):
                try:
                    run_query(runtime, "2026-10-14T01:00:00")
                except RuntimeError:
                    pass
    assert runtime.TripPlanner.__init__ is original
    assert audit["restored"] is True and audit["requests_attempted"] == count


def test_nested_scope_does_not_disturb_outer_wrapper(reviewed_runtime):
    runtime = reviewed_runtime
    original = runtime.TripPlanner.__init__
    with m.align_projected_requests(runtime.r5py, runtime.network, "2026-10-14T01:00:00") as audit:
        installed = runtime.TripPlanner.__init__
        with pytest.raises(RuntimeError, match="already modified"):
            with m.align_projected_requests(runtime.r5py, runtime.network, "2026-10-14T01:00:00"):
                pytest.fail("Nested alignment entered.")
        assert runtime.TripPlanner.__init__ is installed
        run_query(runtime, "2026-10-14T01:00:00")
    assert runtime.TripPlanner.__init__ is original and audit["restored"] is True


def test_interfering_constructor_is_restored_and_rejected(reviewed_runtime):
    runtime = reviewed_runtime
    original = runtime.TripPlanner.__init__
    with pytest.raises(RuntimeError, match="modified during its scope"):
        with m.align_projected_requests(runtime.r5py, runtime.network, "2026-10-14T01:00:00") as audit:
            run_query(runtime, "2026-10-14T01:00:00")
            runtime.TripPlanner.__init__ = lambda *args: None
    assert runtime.TripPlanner.__init__ is original and audit["restored"] is True


@pytest.mark.parametrize("version", [None, "1.1.6", "1.1.8", "1.1.7+local"])
def test_pinned_version_required(reviewed_runtime, version):
    runtime = reviewed_runtime
    runtime.r5py.__version__ = version
    with pytest.raises(RuntimeError, match="requires r5py 1.1.7"):
        with m.align_projected_requests(runtime.r5py, runtime.network, "2026-10-14T01:00:00"):
            pytest.fail("Unreviewed version entered.")


@pytest.mark.parametrize("jobs", [0, 2, True, 1.0, "1"])
def test_single_integer_routing_job_required(reviewed_runtime, jobs):
    runtime = reviewed_runtime
    runtime.r5py.DetailedItineraries.NUM_THREADS = jobs
    with pytest.raises(RuntimeError, match="one Python routing job"):
        with m.align_projected_requests(runtime.r5py, runtime.network, "2026-10-14T01:00:00"):
            pytest.fail("Unsupported routing-job count entered.")


@pytest.mark.parametrize("name", list(SOURCES))
def test_source_mutation_rejected_before_constructor_binding_changes(reviewed_runtime, name):
    runtime = reviewed_runtime
    original = runtime.TripPlanner.__init__
    path = runtime.package / f"r5/{name}.py"
    path.write_bytes(path.read_bytes() + b"\n# changed\n")
    with pytest.raises(RuntimeError, match="source mismatch"):
        with m.align_projected_requests(runtime.r5py, runtime.network, "2026-10-14T01:00:00"):
            pytest.fail("Changed source entered.")
    assert runtime.TripPlanner.__init__ is original


def test_crlf_equivalent_source_is_accepted(reviewed_runtime):
    runtime = reviewed_runtime
    for relative in runtime.hashes:
        path = runtime.package / relative
        path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
    with m.align_projected_requests(runtime.r5py, runtime.network, "2026-10-14T01:00:00") as audit:
        run_query(runtime, "2026-10-14T01:00:00")
    assert audit["source_sha256"] == runtime.hashes


def test_other_installation_module_is_rejected(reviewed_runtime):
    runtime = reviewed_runtime
    runtime.modules["trip"].__file__ = str(runtime.package / "other_trip.py")
    with pytest.raises(RuntimeError, match="unexpected module"):
        with m.align_projected_requests(runtime.r5py, runtime.network, "2026-10-14T01:00:00"):
            pytest.fail("Other installation entered.")


def test_modified_serializer_method_is_rejected(reviewed_runtime):
    runtime = reviewed_runtime
    original = runtime.TripPlanner.__init__
    runtime.modules["trip"].Trip.as_table = lambda self: []
    with pytest.raises(RuntimeError, match="already modified runtime"):
        with m.align_projected_requests(runtime.r5py, runtime.network, "2026-10-14T01:00:00"):
            pytest.fail("Changed serializer entered.")
    assert runtime.TripPlanner.__init__ is original
