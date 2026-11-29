"""Align one fictional projected request with the pinned Python serializer.

Only the cloned request handed to TripPlanner is changed. Its Python midnight
and native timetable clock share the fixed Tuesday anchor; the original civil
query is retained in the audit. The upstream itinerary and table serializers
run unchanged. This context is restricted to the reviewed twelve-case fixture,
one routing job and one planner construction in a disposable worker process.
It restores the constructor binding, not the disposable cloned request.
"""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timedelta
import hashlib
import importlib
import inspect
from pathlib import Path

from _routing_service_day_anchor_worker import native_request_fields
import routing_service_day_fixture as fixture
import routing_service_day_projection as projection


ADAPTER_NAME = "r5py-projected-itinerary-clock"
ADAPTER_VERSION = 1
SUPPORTED_R5PY = "1.1.7"
ANCHOR_DATETIME = "2026-10-13T00:00:00"
SOURCE_SHA256 = {
    "r5/regional_task.py": "2cb5729eb461fc66d7e482f833373121e87e8b21cc68f81f46cc4d5ea8be6876",
    "r5/trip_planner.py": "541bcf3ec644bb717195518699ad540d1c448330539e26b1f36cd850ff7674a7",
    "r5/detailed_itineraries.py": "a8f56be6c13c2493ef8d967dd4716d71ca2725c1cd9cc94b64b2b31e4d3c00f0",
    "r5/trip.py": "ae7b1123d35d780cc5c10a407bc61dfb6017f919586259139b68f637422e96a9",
    "r5/trip_leg.py": "1270678a17061467609296084bcf283bd472728729d13680614f839d6a9a31ea",
}
CLOCK_FIELDS = frozenset(("native_date", "from_time", "to_time"))


def _require(condition, message):
    if not condition:
        raise RuntimeError(message)


def _verified_method(module, package, relative, owner, name, accessor=None):
    method = getattr(getattr(module, owner), name)
    if accessor is not None:
        method = getattr(method, accessor, None)
    _require(
        inspect.isfunction(method) and method.__module__ == module.__name__
        and method.__qualname__ == f"{owner}.{name}"
        and not hasattr(method, "__wrapped__")
        and Path(method.__code__.co_filename).resolve() == package / relative
        and inspect.getmodule(method) is module,
        "Itinerary clock alignment found an already modified runtime.",
    )
    return method


def _verified_runtime(r5py):
    _require(getattr(r5py, "__version__", None) == SUPPORTED_R5PY,
             "Itinerary clock alignment requires r5py 1.1.7.")
    jobs = r5py.DetailedItineraries.NUM_THREADS
    _require(type(jobs) is int and jobs == 1,
             "Itinerary clock alignment requires one Python routing job.")
    package = Path(r5py.__file__).resolve().parent
    hashes, modules = {}, {}
    for relative, expected in SOURCE_SHA256.items():
        source = (package / relative).read_bytes().replace(b"\r\n", b"\n")
        actual = hashlib.sha256(source).hexdigest()
        _require(actual == expected, f"Itinerary clock alignment source mismatch: {relative}.")
        hashes[relative] = actual
        module = importlib.import_module("r5py." + relative[:-3].replace("/", "."))
        _require(Path(module.__file__).resolve() == package / relative,
                 "Itinerary clock alignment found an unexpected module.")
        modules[Path(relative).stem] = module
    checked = (
        ("regional_task", "RegionalTask", "__copy__", None),
        ("regional_task", "RegionalTask", "departure", "fget"),
        ("regional_task", "RegionalTask", "departure", "fset"),
        ("trip_planner", "TripPlanner", "__init__", None),
        ("trip_planner", "TripPlanner", "transit_paths", "func"),
        ("detailed_itineraries", "DetailedItineraries", "_travel_details_per_od_pair", None),
        ("trip", "Trip", "as_table", None),
        ("trip_leg", "TripLeg", "as_table_row", None),
    )
    for module_name, owner, name, accessor in checked:
        _verified_method(modules[module_name], package, f"r5/{module_name}.py",
                         owner, name, accessor)
    planner = modules["trip_planner"].TripPlanner
    _require(r5py.DetailedItineraries is modules["detailed_itineraries"].DetailedItineraries
             and modules["detailed_itineraries"].TripPlanner is planner
             and modules["trip_planner"].Trip is modules["trip"].Trip,
             "Itinerary clock alignment found unexpected serializer class bindings.")
    return planner, modules["regional_task"].RegionalTask, hashes


def _validate_request(request, request_class, network, civil_departure):
    _require(type(request) is request_class and request.transport_network is network,
             "Itinerary clock alignment received a different request or network.")
    civil = datetime.fromisoformat(civil_departure)
    _require(type(request.departure) is datetime and request.departure == civil,
             "The Python request does not retain the declared civil departure.")
    _require(request.departure_time_window == timedelta(seconds=360)
             and request.max_time == timedelta(minutes=20)
             and request.max_time_walking == timedelta(minutes=20),
             "Itinerary clock alignment requires the fixed query and walking bounds.")
    native = request._regional_task
    _require(int(native.maxWalkTime) == 20 and int(native.streetTime) == 20,
             "Itinerary clock alignment requires the fixed native walking bounds.")
    before = native_request_fields(native)
    seconds = civil.hour * 3600 + civil.minute * 60
    expected = {
        "native_date": civil.date().isoformat(), "from_time": seconds,
        "to_time": seconds + 360,
        "from_lon": fixture.ORIGIN[0], "from_lat": fixture.ORIGIN[1],
        "to_lon": fixture.DESTINATION[0], "to_lat": fixture.DESTINATION[1],
        "monte_carlo_draws": 60, "max_trip_duration_minutes": 20,
        "max_rides": 1, "suboptimal_minutes": 5, "walk_speed_mps": 1.0,
        "reverse_search": False, "transit_modes": ["BUS"],
        "access_modes": ["WALK"], "egress_modes": ["WALK"],
    }
    _require(before == expected,
             "Native request differs from the reviewed two-stop civil query.")
    return before


def _rebase(request, specification, civil_departure, before):
    anchor = datetime.fromisoformat(ANCHOR_DATETIME)
    native = request._regional_task
    days = (datetime.fromisoformat(civil_departure).date() - anchor.date()).days
    native.date = native.date.minusDays(days)
    native.fromTime = specification["from_time"]
    native.toTime = specification["to_time"]
    # Calling the public setter would wrap extended hours to a civil-day clock.
    # Its pinned getter and __copy__ retain this private Python timestamp base.
    request._departure = anchor
    after = native_request_fields(native)
    nonclock = all(after[key] == value for key, value in before.items() if key not in CLOCK_FIELDS)
    _require(nonclock and all(after[key] == value for key, value in specification.items()),
             "The request clocks or nonclock settings changed unexpectedly during alignment.")
    return {
        "civil_departure": civil_departure,
        "python_departure_before": civil_departure,
        "python_departure_after": request.departure.isoformat(),
        "request_before": before, "request_after": after,
        "nonclock_settings_unchanged": nonclock,
    }


def _capture_exit(request, entry):
    entry["request_after_routing"] = native_request_fields(request._regional_task)
    entry["python_departure_after_routing"] = request.departure.isoformat()
    entry["request_unchanged_after_routing"] = (
        entry["request_after_routing"] == entry["request_after"]
        and entry["python_departure_after_routing"] == entry["python_departure_after"]
    )


@contextmanager
def align_projected_requests(r5py, network, civil_departure: str):
    """Rebase exactly one cloned planner request, retaining raw serializer output.

The constructor and every serializer remain untouched outside this context.
Request snapshots at entry and exit verify the shared anchor during the scoped
query. When routing raises, restoration occurs without hiding its exception.
"""
    specification = projection.request_spec(civil_departure)
    _require(civil_departure in {case["departure"] for case in fixture.CASES},
             "Only the twelve reviewed service-day departures are supported.")
    _require(str(network.timezone) == fixture.TIMEZONE,
             "Itinerary clock alignment requires the fixed Melbourne-timezone network.")
    planner_class, request_class, hashes = _verified_runtime(r5py)
    original = planner_class.__init__
    audit = {
        "name": ADAPTER_NAME, "version": ADAPTER_VERSION, "r5py": SUPPORTED_R5PY,
        "source_sha256": hashes, "civil_departure": civil_departure,
        "anchor_datetime": ANCHOR_DATETIME, "applied": False, "restored": False,
        "requests_attempted": 0, "requests": [],
    }
    captured = []
    initialized = False

    def aligned_init(self, transport_network, request):
        nonlocal initialized
        audit["requests_attempted"] += 1
        _require(audit["requests_attempted"] == 1 and transport_network is network,
                 "Itinerary clock alignment supports exactly one planner on the reviewed network.")
        before = _validate_request(request, request_class, network, civil_departure)
        entry = _rebase(request, specification, civil_departure, before)
        captured.append((request, entry))
        audit["requests"].append(entry)
        original(self, transport_network, request)
        initialized = True

    planner_class.__init__ = aligned_init
    audit["applied"] = True
    completed = False
    try:
        yield audit
        completed = True
    finally:
        current = planner_class.__init__
        planner_class.__init__ = original
        audit["restored"] = planner_class.__init__ is original
        exit_error = None
        for request, entry in captured:
            try:
                _capture_exit(request, entry)
            except Exception as error:
                entry["request_unchanged_after_routing"] = False
                exit_error = error
        if completed:
            _require(current is aligned_init,
                     "Itinerary clock alignment was modified during its scope.")
            _require(audit["requests_attempted"] == 1 and initialized,
                     "Itinerary clock alignment requires exactly one completed planner construction.")
            _require(exit_error is None and all(entry["request_unchanged_after_routing"]
                                               for _, entry in captured),
                     "The aligned request changed during itinerary serialization.")
