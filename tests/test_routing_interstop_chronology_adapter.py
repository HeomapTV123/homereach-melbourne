"""Copied-itinerary correction guards and failures without starting a JVM.

Source-backed stand-ins expose upstream trip ownership and complete raw fields.
Declared unit inputs test rounding/slack boundaries; actual engine behavior is
established separately by the retained native experiment.
"""
from __future__ import annotations

import copy
from datetime import datetime, timedelta
from enum import Enum
import hashlib
import importlib.util
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace

import pytest
from shapely.geometry import LineString


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import routing_interstop_chronology_adapter as m


class Mode(Enum):
    WALK = "WALK"
    BUS = "BUS"


SOURCES = {
    "trip_leg": """class TripLeg:
    COLUMNS = ['transport_mode','departure_time','distance','travel_time','wait_time',
               'feed','agency_id','route_id','start_stop_id','end_stop_id','geometry']
    def __init__(self, **values):
        self.__dict__.update({name: values.get(name) for name in self.COLUMNS})
    def as_table_row(self):
        return [getattr(self, name) for name in self.COLUMNS]
""",
    "direct_leg": """from .trip_leg import TripLeg
class DirectLeg(TripLeg):
    def __init__(self, **values):
        super().__init__(**values)
""",
    "transfer_leg": "from .direct_leg import DirectLeg\nclass TransferLeg(DirectLeg):\n    pass\n",
    "access_leg": "from .transfer_leg import TransferLeg\nclass AccessLeg(TransferLeg):\n    pass\n",
    "egress_leg": "from .transfer_leg import TransferLeg\nclass EgressLeg(TransferLeg):\n    pass\n",
    "transit_leg": "from .trip_leg import TripLeg\nclass TransitLeg(TripLeg):\n    pass\n",
    "trip": """from .trip_leg import TripLeg
class Trip:
    COLUMNS = ['segment'] + TripLeg.COLUMNS
    def __init__(self, legs=None):
        self.legs = [] if legs is None else legs
    def as_table(self):
        return [[i] + leg.as_table_row() for i, leg in enumerate(self.legs)]
""",
    "regional_task": """from datetime import datetime, timedelta
from types import SimpleNamespace
class RegionalTask:
    def __init__(self, network):
        self.transport_network = network
        self.departure = datetime(2026, 10, 13)
        self.departure_time_window = timedelta(seconds=360)
        self.max_time = timedelta(minutes=30)
        self.max_time_walking = timedelta(minutes=15)
        self._regional_task = SimpleNamespace(date='2026-10-13', fromTime=90000, toTime=90360,
            fromLon=.0061, fromLat=.018, toLon=.0299, toLat=.018,
            monteCarloDraws=60, maxTripDurationMinutes=30, maxRides=2,
            suboptimalMinutes=5, walkSpeed=1.0, reverseSearch=False,
            transitModes=['BUS'], accessModes=['WALK'], egressModes=['WALK'],
            maxWalkTime=15, streetTime=30)
""",
    "transport_network": """from types import SimpleNamespace
class NativeList(list):
    def get(self, index):
        return self[index]
    def size(self):
        return len(self)
class TransportNetwork:
    def __init__(self):
        self.timezone = 'Australia/Melbourne'
        self.raw_trips = []
        self.calls = 0
        self.on_route = lambda planner: None
        native = SimpleNamespace(stopIdForIndex=NativeList('projected-mixed_day_transfer.gtfs:'+s for s in
            ['INTERSTOP_A','INTERSTOP_B_IN','INTERSTOP_B_OUT','INTERSTOP_C']),
            streetTransfers=NativeList([NativeList(),NativeList([2,666799]),NativeList(),NativeList()]))
        self.transit_layer = SimpleNamespace(_transit_layer=native)
""",
    "trip_planner": """from datetime import timedelta
from functools import cached_property
from .trip import Trip
from .direct_leg import DirectLeg
from .transfer_leg import TransferLeg
from .access_leg import AccessLeg
from .egress_leg import EgressLeg
from .transit_leg import TransitLeg
class TripPlanner:
    MAX_ACCESS_TIME = timedelta(seconds=300)
    MAX_EGRESS_TIME = timedelta(seconds=300)
    def __init__(self, network, request):
        self.transport_network, self.request = network, request
    @cached_property
    def transit_paths(self):
        self.transport_network.calls += 1
        self.transport_network.on_route(self)
        return self.transport_network.raw_trips
    @property
    def direct_paths(self):
        return []
    @property
    def trips(self):
        return self.direct_paths + self.transit_paths
    def _transit_transfer_path(self, first, last):
        raise NotImplementedError
""",
    "detailed_itineraries": """from .trip import Trip
from .trip_planner import TripPlanner
class DetailedItineraries:
    NUM_THREADS = 1
    def _travel_details_per_od_pair(self, first, last):
        return []
""",
}


@pytest.fixture
def runtime(tmp_path, monkeypatch):
    package = tmp_path / "r5py"
    (package / "r5").mkdir(parents=True)
    root, nested = ModuleType("r5py"), ModuleType("r5py.r5")
    root.__file__, root.__path__, root.__version__ = str(package / "__init__.py"), [str(package)], "1.1.7"
    nested.__path__ = [str(package / "r5")]
    monkeypatch.setitem(sys.modules, "r5py", root)
    monkeypatch.setitem(sys.modules, "r5py.r5", nested)
    modules, hashes = {}, {}
    for name, source in SOURCES.items():
        path = package / "r5" / (name + ".py")
        path.write_text(source, encoding="utf-8", newline="\n")
        spec = importlib.util.spec_from_file_location("r5py.r5." + name, path)
        module = importlib.util.module_from_spec(spec)
        monkeypatch.setitem(sys.modules, module.__name__, module)
        spec.loader.exec_module(module)
        modules[name] = module
        hashes["r5/" + name + ".py"] = hashlib.sha256(source.encode()).hexdigest()
    monkeypatch.setattr(m, "SOURCE_SHA256", hashes)
    root.DetailedItineraries = modules["detailed_itineraries"].DetailedItineraries
    root.TransportNetwork = modules["transport_network"].TransportNetwork
    planner = modules["trip_planner"].TripPlanner
    monkeypatch.setattr(m.baseline, "_active_clock", True)
    monkeypatch.setattr(m.baseline, "_active_index", True)
    monkeypatch.setattr(m.baseline.base, "_active_walk_limits", planner)
    network = root.TransportNetwork()
    classes = {name: getattr(modules[module], name) for name, module in (
        ("Trip", "trip"), ("TripLeg", "trip_leg"), ("AccessLeg", "access_leg"),
        ("TransitLeg", "transit_leg"), ("TransferLeg", "transfer_leg"), ("EgressLeg", "egress_leg"))}
    r = SimpleNamespace(r5py=root, modules=modules, package=package, hashes=hashes,
                        network=network, TripPlanner=planner,
                        RegionalTask=modules["regional_task"].RegionalTask, **classes)
    network.raw_trips = [make_trip(r, offset=0), make_trip(r, offset=10)]
    return r


def make_trip(r, *, offset=0, physical=667, native=666):
    first = datetime(2026, 10, 14, 1, 10)
    access_start = datetime(2026, 10, 14, 1) + timedelta(seconds=offset)
    specs = [(r.AccessLeg, access_start, 12, 0, None),
             (r.TransitLeg, first-timedelta(seconds=300), 300, 288-offset, "AB"),
             (r.TransferLeg, first+timedelta(seconds=60), physical, native-physical+60, None),
             (r.TransitLeg, first+timedelta(seconds=780), 300, 780-native, "BC"),
             (r.EgressLeg, first+timedelta(seconds=1140), 12, 0, None)]
    lines = [((.0061,.018),(.006,.018)), ((.006,.018),(.012,.018)),
             ((.012,.018),(.018,.018)), ((.018,.018),(.030,.018)), ((.030,.018),(.0299,.018))]
    distances = [11.23, 668.5666, 667.059, 1337.1149, 11.384]
    legs = []
    for i, (kind, start, duration, wait, route) in enumerate(specs):
        ends = ("INTERSTOP_A", "INTERSTOP_B_IN") if route == "AB" else ("INTERSTOP_B_OUT", "INTERSTOP_C")
        leg = kind(transport_mode=Mode.BUS if route else Mode.WALK, departure_time=start,
                   distance=distances[i], travel_time=timedelta(seconds=duration), wait_time=timedelta(seconds=wait),
                   feed="projected-mixed_day_transfer.gtfs" if route else None,
                   agency_id="INTERSTOP" if route else None, route_id="INTERSTOP_ROUTE_"+route if route else None,
                   start_stop_id=ends[0] if route else None, end_stop_id=ends[1] if route else None,
                   geometry=LineString(lines[i]))
        if route is None:
            leg.arrival_time = start + leg.travel_time
        legs.append(leg)
    return r.Trip(legs)


def run_query(r, case="mixed_day_transfer"):
    with m.correct_interstop_chronology(r.r5py, r.network, case) as audit:
        planner = r.TripPlanner(r.network, r.RegionalTask(r.network))
        result = planner.transit_paths
    return result, audit


def test_actual_duration_corrects_only_owned_copies_and_keeps_order(runtime):
    r = runtime
    before = m._snapshot(r.network.raw_trips)
    original = r.TripPlanner.transit_paths
    with m.correct_interstop_chronology(r.r5py, r.network, "mixed_day_transfer") as audit:
        planner = r.TripPlanner(r.network, r.RegionalTask(r.network))
        corrected = planner.transit_paths
        assert planner.transit_paths is corrected
        assert r.network.calls == 1
        assert not audit["restored"]
        assert len(corrected) == 2
        for raw, fixed in zip(r.network.raw_trips, corrected):
            assert raw is not fixed and raw.legs is not fixed.legs
            assert all(a is not b and a.geometry is b.geometry for a, b in zip(raw.legs, fixed.legs))
            assert fixed.legs[2].departure_time == datetime(2026, 10, 14, 1, 10)
            assert fixed.legs[2].arrival_time == datetime(2026, 10, 14, 1, 21, 7)
            assert fixed.legs[2].travel_time == timedelta(seconds=667)
            assert fixed.legs[2].wait_time == timedelta(0)
            assert fixed.legs[3].wait_time == timedelta(seconds=113)
            assert fixed.legs[4].departure_time == datetime(2026, 10, 14, 1, 29)
        assert m._snapshot(r.network.raw_trips) == before
    assert r.TripPlanner.transit_paths is original and not m._active
    assert audit["restored"] and audit["requests_attempted"] == audit["requests_completed"] == 1
    assert audit["raw_options"] == audit["corrected_options"] == 2
    assert audit["rejected_options_count"] == 0
    assert all(audit[key] for key in ("original_trips_unchanged", "request_unchanged", "physical_attributes_unchanged",
                                     "option_order_count_unchanged", "native_transfers_unchanged", "scoped_binding_unchanged"))
    assert [audit["raw_rows"], audit["raw_leg_extras"]] == before
    assert [audit["corrected_rows"], audit["corrected_leg_extras"]] == m._snapshot(corrected)
    assert audit["modifications"][0] == {
        "option": 0, "raw_transfer_departure": "2026-10-14T01:11:00", "corrected_transfer_departure": "2026-10-14T01:10:00",
        "raw_transfer_wait_seconds": 59.0, "corrected_transfer_wait_seconds": 0.0,
        "raw_bus_wait_seconds": 114.0, "corrected_bus_wait_seconds": 113.0,
        "raw_transfer_arrival": "2026-10-14T01:22:07", "corrected_transfer_arrival": "2026-10-14T01:21:07",
        "physical_transfer_seconds": 667.0, "native_transfer_seconds": 666}
    assert audit["upstream_source_sha256"] == r.hashes
    assert audit["adapter_source_sha256"] == hashlib.sha256(Path(m.__file__).read_bytes()).hexdigest()


@pytest.mark.parametrize("case", ["mixed_remove_first", "mixed_remove_second", "mixed_too_short_walk",
                                  "same_day_remove_first", "same_day_remove_second", "same_day_too_short_walk"])
def test_negative_controls_keep_complete_empty_audit(runtime, case):
    runtime.network.raw_trips = []
    result, audit = run_query(runtime, case)
    assert result == []
    assert audit["raw_options"] == audit["corrected_options"] == 0
    assert all(audit[key] == [] for key in ("raw_rows", "corrected_rows", "raw_leg_extras", "corrected_leg_extras", "modifications"))
    assert audit["original_trips_unchanged"] and audit["restored"] and audit["requests_completed"] == 1


@pytest.mark.parametrize("mm,physical,wait", [(666000,666,114),(666999,667,113),(667000,667,113),(667999,668,112)])
def test_native_integer_boundaries_do_not_replace_physical_walk(runtime, mm, physical, wait):
    r = runtime
    r.network.transit_layer._transit_layer.streetTransfers[1][1] = mm
    r.network.raw_trips = [make_trip(r, physical=physical, native=mm//1000)]
    result, audit = run_query(r)
    assert result[0].legs[2].travel_time == timedelta(seconds=physical)
    assert result[0].legs[3].wait_time == timedelta(seconds=wait)
    assert audit["modifications"][0]["native_transfer_seconds"] == mm//1000
    assert r.network.transit_layer._transit_layer.streetTransfers[1][1] == mm


@pytest.mark.parametrize("physical", [720,721])
def test_exact_or_insufficient_physical_slack_rejects_whole_query_and_retains_raw(runtime, physical):
    r = runtime
    r.network.raw_trips.append(make_trip(r, offset=20, physical=physical))
    before, original = m._snapshot(r.network.raw_trips), r.TripPlanner.transit_paths
    with pytest.raises(RuntimeError, match="strict 60-second"):
        with m.correct_interstop_chronology(r.r5py, r.network, "mixed_day_transfer") as audit:
            r.TripPlanner(r.network, r.RegionalTask(r.network)).transit_paths
    assert audit["raw_options"] == 3 and audit["corrected_options"] == 0
    assert audit["corrected_rows"] == audit["modifications"] == []
    assert [audit["raw_rows"], audit["raw_leg_extras"]] == before
    assert m._snapshot(r.network.raw_trips) == before
    assert audit["rejected_options_count"] == 1 and audit["requests_completed"] == 0
    assert audit["restored"] and r.TripPlanner.transit_paths is original


def test_sixty_one_second_physical_slack_is_accepted(runtime):
    runtime.network.raw_trips = [make_trip(runtime, physical=719)]
    result, _ = run_query(runtime)
    assert result[0].legs[3].wait_time == timedelta(seconds=61)


@pytest.mark.parametrize("version", [None,"1.1.6","1.2.0"])
def test_other_versions_rejected_before_patch(runtime, version):
    runtime.r5py.__version__ = version
    original = runtime.TripPlanner.transit_paths
    with pytest.raises(RuntimeError, match="1.1.7"):
        with m.correct_interstop_chronology(runtime.r5py, runtime.network, "mixed_day_transfer"):
            pytest.fail("invalid version entered")
    assert runtime.TripPlanner.transit_paths is original


@pytest.mark.parametrize("jobs", [True,1.0,0,2,-1])
def test_only_one_integer_job_supported(runtime, jobs):
    runtime.r5py.DetailedItineraries.NUM_THREADS = jobs
    with pytest.raises(RuntimeError, match="one Python routing job"):
        with m.correct_interstop_chronology(runtime.r5py, runtime.network, "mixed_day_transfer"):
            pytest.fail("unreviewed concurrency entered")


@pytest.mark.parametrize("source", list(SOURCES))
def test_each_changed_runtime_source_is_rejected(runtime, source):
    path = runtime.package / "r5" / (source + ".py")
    path.write_bytes(path.read_bytes() + b"\n# changed\n")
    with pytest.raises(RuntimeError, match="source mismatch"):
        with m.correct_interstop_chronology(runtime.r5py, runtime.network, "mixed_day_transfer"):
            pytest.fail("changed source entered")


def test_windows_source_line_endings_normalize(runtime):
    for source in SOURCES:
        path = runtime.package / "r5" / (source + ".py")
        path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
    _, audit = run_query(runtime)
    assert audit["upstream_source_sha256"] == runtime.hashes


@pytest.mark.parametrize("change", ["property","table","class","inheritance","columns","module_path"])
def test_replaced_serializer_bindings_refused(runtime, change):
    r = runtime
    if change == "property":
        r.TripPlanner.transit_paths = property(lambda self: [])
    elif change == "table":
        r.Trip.as_table = lambda self: []
    elif change == "class":
        r.modules["trip_planner"].TransferLeg = r.EgressLeg
    elif change == "inheritance":
        r.modules["transfer_leg"].TransferLeg = type("TransferLeg", (r.TripLeg,), {})
    elif change == "columns":
        r.TripLeg.COLUMNS = [*r.TripLeg.COLUMNS, "unexpected"]
    else:
        r.modules["trip_planner"].__file__ = str(r.package / "elsewhere.py")
    with pytest.raises(RuntimeError):
        with m.correct_interstop_chronology(r.r5py, r.network, "mixed_day_transfer"):
            pytest.fail("replaced binding entered")
    assert not m._active


@pytest.mark.parametrize("scope", ["clock","index","walk","bounds"])
def test_required_existing_scopes_must_be_active(runtime, monkeypatch, scope):
    r = runtime
    if scope in ("clock","index"):
        monkeypatch.setattr(m.baseline, "_active_" + scope, False)
    elif scope == "walk":
        monkeypatch.setattr(m.baseline.base, "_active_walk_limits", None)
    else:
        r.TripPlanner.MAX_ACCESS_TIME = timedelta(hours=1)
    with pytest.raises(RuntimeError, match="active four-stop"):
        with m.correct_interstop_chronology(r.r5py, r.network, "mixed_day_transfer"):
            pytest.fail("missing guard entered")


@pytest.mark.parametrize("change", ["case","timezone"])
def test_fixed_case_and_timezone_required(runtime, change):
    if change == "timezone":
        runtime.network.timezone = "UTC"
    with pytest.raises(RuntimeError, match="declared fictional"):
        with m.correct_interstop_chronology(runtime.r5py, runtime.network,
                                            "unknown" if change == "case" else "mixed_day_transfer"):
            pytest.fail("unreviewed case entered")


@pytest.mark.parametrize("change", ["python_time","native_time","walk_limit","network","request_type","trip_limit"])
def test_unreviewed_request_rejected_before_original_routing(runtime, change):
    r = runtime
    request = r.RegionalTask(r.network)
    if change == "python_time": request.departure += timedelta(days=1)
    elif change == "native_time": request._regional_task.fromTime += 1
    elif change == "walk_limit": request._regional_task.maxWalkTime = 16
    elif change == "network": request.transport_network = object()
    elif change == "trip_limit": request.max_time = timedelta(minutes=31)
    else: request.__class__ = type("OtherRequest", (r.RegionalTask,), {})
    with pytest.raises(RuntimeError):
        with m.correct_interstop_chronology(r.r5py, r.network, "mixed_day_transfer") as audit:
            r.TripPlanner(r.network, request).transit_paths
    assert r.network.calls == 0 and audit["restored"]


@pytest.mark.parametrize("change", ["walk_type","extra_attribute","trip_attribute","leg_order","raw_wait", "raw_departure",
                                  "raw_arrival","feed","bus_id","egress_pad","endpoint_wait","duration_fraction","distance_nan"])
def test_malformed_or_unreviewed_raw_objects_rejected_without_repair(runtime, change):
    r = runtime
    trip = r.network.raw_trips[0]
    transfer = trip.legs[2]
    if change == "walk_type": transfer.__class__ = r.EgressLeg
    elif change == "extra_attribute": transfer.new_field = "unsupported"
    elif change == "trip_attribute": trip.new_field = "unsupported"
    elif change == "leg_order": trip.legs[1], trip.legs[3] = trip.legs[3], trip.legs[1]
    elif change == "raw_wait": transfer.wait_time += timedelta(seconds=1)
    elif change == "raw_departure": transfer.departure_time += timedelta(seconds=1)
    elif change == "raw_arrival": transfer.arrival_time += timedelta(seconds=1)
    elif change == "feed": transfer.feed = "unreviewed"
    elif change == "bus_id": trip.legs[3].route_id = "other"
    elif change == "egress_pad": trip.legs[4].departure_time -= timedelta(seconds=60); trip.legs[4].arrival_time -= timedelta(seconds=60)
    elif change == "endpoint_wait": trip.legs[4].wait_time = timedelta(seconds=60)
    elif change == "duration_fraction": transfer.travel_time += timedelta(microseconds=1); transfer.arrival_time += timedelta(microseconds=1)
    else: transfer.distance = float("nan")
    with pytest.raises((RuntimeError, ValueError)):
        with m.correct_interstop_chronology(r.r5py, r.network, "mixed_day_transfer") as audit:
            r.TripPlanner(r.network, r.RegionalTask(r.network)).transit_paths
    assert audit["restored"] and audit["corrected_rows"] == []


def test_nesting_does_not_disturb_outer_scope(runtime):
    r = runtime
    with m.correct_interstop_chronology(r.r5py, r.network, "mixed_day_transfer") as audit:
        outer = r.TripPlanner.transit_paths
        with pytest.raises(RuntimeError, match="cannot be nested"):
            with m.correct_interstop_chronology(r.r5py, r.network, "mixed_day_transfer"):
                pytest.fail("nested scope entered")
        assert r.TripPlanner.transit_paths is outer
        r.TripPlanner(r.network, r.RegionalTask(r.network)).transit_paths
    assert audit["restored"] and not m._active


def test_second_planner_is_refused_but_first_result_remains_cached(runtime):
    r = runtime
    with pytest.raises(RuntimeError, match="exactly one planner"):
        with m.correct_interstop_chronology(r.r5py, r.network, "mixed_day_transfer") as audit:
            first = r.TripPlanner(r.network, r.RegionalTask(r.network))
            result = first.transit_paths
            assert first.transit_paths is result
            r.TripPlanner(r.network, r.RegionalTask(r.network)).transit_paths
    assert r.network.calls == 1 and audit["restored"]


def test_scope_requires_query_and_original_exception_is_preserved(runtime):
    r = runtime
    original = r.TripPlanner.transit_paths
    with pytest.raises(RuntimeError, match="incomplete"):
        with m.correct_interstop_chronology(r.r5py, r.network, "mixed_day_transfer") as audit:
            pass
    assert audit["restored"] and r.TripPlanner.transit_paths is original
    def fail(_):
        raise ValueError("native routing failure")
    r.network.on_route = fail
    with pytest.raises(ValueError, match="native routing failure"):
        with m.correct_interstop_chronology(r.r5py, r.network, "mixed_day_transfer") as audit:
            r.TripPlanner(r.network, r.RegionalTask(r.network)).transit_paths
    assert audit["restored"] and r.TripPlanner.transit_paths is original


@pytest.mark.parametrize("change", ["property","table","request","native_transfer","raw_leg","raw_feed"])
def test_exit_detects_changed_bindings_or_original_observations_after_restoration(runtime, change):
    r = runtime
    original = r.TripPlanner.transit_paths
    with pytest.raises(RuntimeError, match="incomplete"):
        with m.correct_interstop_chronology(r.r5py, r.network, "mixed_day_transfer") as audit:
            planner = r.TripPlanner(r.network, r.RegionalTask(r.network))
            planner.transit_paths
            if change == "property": r.TripPlanner.transit_paths = property(lambda self: [])
            elif change == "table": r.Trip.as_table = lambda self: []
            elif change == "request": planner.request._regional_task.fromTime += 1
            elif change == "native_transfer": r.network.transit_layer._transit_layer.streetTransfers[1][1] += 1
            elif change == "raw_feed": r.network.raw_trips[0].legs[3].feed = "tampered"
            else: r.network.raw_trips[0].legs[2].wait_time += timedelta(seconds=1)
    assert audit["restored"] and r.TripPlanner.transit_paths is original


@pytest.mark.parametrize("kind", ["trip","leg"])
def test_copy_aliases_fail_without_modifying_original_objects(runtime, monkeypatch, kind):
    r = runtime
    before = m._snapshot(r.network.raw_trips)
    original_copy = copy.copy
    def unsafe(value):
        if (kind == "trip" and type(value) is r.Trip) or (kind == "leg" and type(value) is r.TransferLeg):
            return value
        return original_copy(value)
    monkeypatch.setattr(m.copy, "copy", unsafe)
    with pytest.raises(RuntimeError, match="independent"):
        with m.correct_interstop_chronology(r.r5py, r.network, "mixed_day_transfer") as audit:
            r.TripPlanner(r.network, r.RegionalTask(r.network)).transit_paths
    assert m._snapshot(r.network.raw_trips) == before
    assert audit["restored"] and audit["original_trips_unchanged"]


@pytest.mark.parametrize("case,empty", [("mixed_day_transfer",True),("mixed_remove_first",False)])
def test_missing_positive_or_unexpected_negative_options_are_not_hidden(runtime, case, empty):
    if empty: runtime.network.raw_trips = []
    with pytest.raises(RuntimeError, match="declared case"):
        with m.correct_interstop_chronology(runtime.r5py, runtime.network, case) as audit:
            runtime.TripPlanner(runtime.network, runtime.RegionalTask(runtime.network)).transit_paths
    assert audit["restored"] and audit["corrected_options"] == 0


def test_accounting_retains_explicit_egress_padding_once(runtime):
    result, audit = run_query(runtime)
    for trip in result:
        legs = trip.legs
        elapsed = (legs[-1].arrival_time - legs[0].departure_time).total_seconds()
        travel = sum(leg.travel_time.total_seconds() for leg in legs)
        waiting = sum(leg.wait_time.total_seconds() for leg in legs)
        assert travel + waiting + audit["explicit_egress_pad_seconds"] == elapsed
        assert travel + waiting == elapsed - 60
        assert legs[-1].wait_time == timedelta()
    assert audit["egress_padding_policy"] == "preserved_explicit_60_seconds"


@pytest.mark.parametrize("distance", [True, 666799.0, 666799.5, 0, -1, None])
def test_native_distance_requires_positive_exact_integer(runtime, monkeypatch, distance):
    r = runtime
    inventory = m.transfer_inventory(r.network.transit_layer._transit_layer)
    inventory[1]["transfers"][0]["distance_mm"] = distance
    monkeypatch.setattr(m, "transfer_inventory", lambda _: copy.deepcopy(inventory))
    with pytest.raises(RuntimeError, match="invalid native transfer distance"):
        with m.correct_interstop_chronology(r.r5py, r.network, "mixed_day_transfer") as audit:
            r.TripPlanner(r.network, r.RegionalTask(r.network)).transit_paths
    assert audit["restored"] and audit["raw_options"] == 2 and audit["corrected_options"] == 0


@pytest.mark.parametrize("module", ["direct_leg", "transfer_leg", "access_leg", "egress_leg", "transit_leg"])
@pytest.mark.parametrize("field", ["as_table_row", "COLUMNS"])
def test_live_inherited_serializer_or_column_override_rejected(runtime, module, field):
    r = runtime
    cls = getattr(r.modules[module], "".join(part.title() for part in module.split("_")))
    original = getattr(cls, field)
    setattr(cls, field, (lambda self: original(self)) if field == "as_table_row" else list(original))
    with pytest.raises(RuntimeError, match="inherited leg serializer or columns"):
        with m.correct_interstop_chronology(r.r5py, r.network, "mixed_day_transfer"):
            pytest.fail("live serializer override entered")
    assert not m._active


@pytest.mark.parametrize("owner", ["Trip", "TripLeg", "TransferLeg", "AccessLeg", "EgressLeg", "TransitLeg"])
@pytest.mark.parametrize("change", ["replace_columns", "mutate_columns", "serializer"])
def test_equivalent_live_serializer_and_column_changes_detected_on_exit(runtime, owner, change):
    r = runtime
    cls = getattr(r, owner)
    original = r.TripPlanner.transit_paths
    with pytest.raises(RuntimeError, match="incomplete"):
        with m.correct_interstop_chronology(r.r5py, r.network, "mixed_day_transfer") as audit:
            r.TripPlanner(r.network, r.RegionalTask(r.network)).transit_paths
            if change == "replace_columns":
                cls.COLUMNS = list(cls.COLUMNS)
            elif change == "mutate_columns":
                cls.COLUMNS.reverse()
            else:
                name = "as_table" if owner == "Trip" else "as_table_row"
                previous = getattr(cls, name)
                setattr(cls, name, lambda self: previous(self))
    assert audit["restored"] and r.TripPlanner.transit_paths is original
    assert not audit["scoped_binding_unchanged"]


def test_deleted_property_still_restores_original_binding(runtime):
    r = runtime
    original = r.TripPlanner.transit_paths
    with pytest.raises(RuntimeError, match="incomplete"):
        with m.correct_interstop_chronology(r.r5py, r.network, "mixed_day_transfer") as audit:
            r.TripPlanner(r.network, r.RegionalTask(r.network)).transit_paths
            del r.TripPlanner.transit_paths
    assert audit["restored"] and r.TripPlanner.transit_paths is original
