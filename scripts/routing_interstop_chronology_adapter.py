"""Correct copied four-stop itinerary clocks after untouched native routing.

The pinned planner first selects and deduplicates its complete upstream trips.
This separate experiment retains those observations, copies every trip and leg,
and changes only the transfer departure/arrival/wait and following BUS wait.
The table serializer, native states, physical paths and original objects are
not changed. Final egress retains its separately accounted sixty-second pad.
This process-wide scope is only for one fixed fictional query in a fresh worker.
"""
from __future__ import annotations

from contextlib import contextmanager
import copy
from datetime import datetime, timedelta
from functools import cached_property
import hashlib
import importlib
import json
import math
from pathlib import Path

from _routing_service_day_anchor_worker import native_request_fields
import routing_interstop_transfer_adapter as baseline
import routing_interstop_transfer_fixture as fixture
from routing_native_transit_worker import transfer_inventory


ADAPTER_NAME = "r5py-four-stop-interstop-transfer-chronology"
ADAPTER_VERSION = 1
EGRESS_POLICY = "preserved_explicit_60_seconds"
ANCHOR = "2026-10-13T00:00:00"
SOURCE_SHA256 = {
    "r5/regional_task.py": "2cb5729eb461fc66d7e482f833373121e87e8b21cc68f81f46cc4d5ea8be6876",
    "r5/trip_planner.py": "541bcf3ec644bb717195518699ad540d1c448330539e26b1f36cd850ff7674a7",
    "r5/detailed_itineraries.py": "a8f56be6c13c2493ef8d967dd4716d71ca2725c1cd9cc94b64b2b31e4d3c00f0",
    "r5/trip.py": "ae7b1123d35d780cc5c10a407bc61dfb6017f919586259139b68f637422e96a9",
    "r5/trip_leg.py": "1270678a17061467609296084bcf283bd472728729d13680614f839d6a9a31ea",
    "r5/transfer_leg.py": "36516659d0defcce9f4e59716efa2214e770d75438a020dfc751113432d16ee1",
    "r5/direct_leg.py": "8b25383a67eec7434d37931a2ef5055a03cc21aa6b9d191ffdadaeb6950bad1e",
    "r5/transport_network.py": "bf830fcbec6325e61421449337d2a7d581bb13641bfbf92e841b4f481b2069a1",
    "r5/access_leg.py": "c65e2516e5be1a2f2be9001bb3fe11ec629fe59b44710b5827683289bbbb1877",
    "r5/egress_leg.py": "3577bef0191a6dac06bd28593b988c1549d0f737cdcd63325fb1ee2cf6fcfe58",
    "r5/transit_leg.py": "f0cae994accc9b9937962ec6439c842f838065e98d196b65f8d3df885768360f",
}
LEG_COLUMNS = ["transport_mode", "departure_time", "distance", "travel_time", "wait_time",
               "feed", "agency_id", "route_id", "start_stop_id", "end_stop_id", "geometry"]
_active = False


def _require(condition, message):
    if not condition:
        raise RuntimeError(message)


def _verified_runtime(r5py):
    _require(getattr(r5py, "__version__", None) == "1.1.7",
             "Transfer chronology requires r5py 1.1.7.")
    jobs = r5py.DetailedItineraries.NUM_THREADS
    _require(type(jobs) is int and jobs == 1, "Transfer chronology requires one Python routing job.")
    package, modules, hashes = Path(r5py.__file__).resolve().parent, {}, {}
    for relative, expected in SOURCE_SHA256.items():
        actual = hashlib.sha256((package / relative).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
        _require(actual == expected, "Transfer chronology source mismatch: " + relative)
        module = importlib.import_module("r5py." + relative[:-3].replace("/", "."))
        _require(Path(module.__file__).resolve() == package / relative,
                 "Transfer chronology loaded an unexpected module path.")
        modules[Path(relative).stem], hashes[relative] = module, actual
    bindings = []
    for module, owner, name, accessor in (
            ("trip_planner", "TripPlanner", "transit_paths", "func"),
            ("trip_planner", "TripPlanner", "trips", "fget"),
            ("trip_planner", "TripPlanner", "direct_paths", "fget"),
            ("trip_planner", "TripPlanner", "_transit_transfer_path", None),
            ("trip", "Trip", "__init__", None), ("trip", "Trip", "as_table", None),
            ("trip_leg", "TripLeg", "__init__", None), ("trip_leg", "TripLeg", "as_table_row", None),
            ("direct_leg", "DirectLeg", "__init__", None),
            ("detailed_itineraries", "DetailedItineraries", "_travel_details_per_od_pair", None),
            ("transport_network", "TransportNetwork", "__init__", None)):
        baseline.clock_base._verified_method(modules[module], package, "r5/" + module + ".py",
                                              owner, name, accessor)
        cls = getattr(modules[module], owner)
        bindings.append((cls, name, getattr(cls, name)))
    planner = modules["trip_planner"].TripPlanner
    classes = {name: getattr(modules[module], name) for name, module in (
        ("Trip", "trip"), ("TripLeg", "trip_leg"), ("DirectLeg", "direct_leg"),
        ("TransferLeg", "transfer_leg"), ("AccessLeg", "access_leg"),
        ("EgressLeg", "egress_leg"), ("TransitLeg", "transit_leg"))}
    _require(type(planner.transit_paths) is cached_property,
             "Transfer chronology requires the original cached transit property.")
    _require(type(classes["TripLeg"].COLUMNS) is list and classes["TripLeg"].COLUMNS == LEG_COLUMNS
             and type(classes["Trip"].COLUMNS) is list and classes["Trip"].COLUMNS == ["segment", *LEG_COLUMNS],
             "Transfer chronology table columns differ from the pinned serializers.")
    for child, parent in (("DirectLeg", "TripLeg"), ("TransferLeg", "DirectLeg"),
                          ("AccessLeg", "TransferLeg"), ("EgressLeg", "TransferLeg"),
                          ("TransitLeg", "TripLeg")):
        _require(classes[child].__bases__ == (classes[parent],),
                 "Transfer chronology leg inheritance changed.")
    for name in ("TransferLeg", "AccessLeg", "EgressLeg"):
        _require(classes[name].__init__ is classes["DirectLeg"].__init__,
                 "Transfer chronology WALK constructor was replaced.")
    _require(classes["TransitLeg"].__init__ is classes["TripLeg"].__init__,
             "Transfer chronology BUS constructor was replaced.")
    for name, cls in classes.items():
        bindings.append((cls, "COLUMNS", cls.COLUMNS))
        if name != "Trip":
            _require(cls.as_table_row is classes["TripLeg"].as_table_row
                     and cls.COLUMNS is classes["TripLeg"].COLUMNS,
                     "Transfer chronology inherited leg serializer or columns were replaced.")
            bindings.append((cls, "as_table_row", cls.as_table_row))
    _require(all(getattr(modules["trip_planner"], name) is classes[name]
                 for name in ("Trip", "DirectLeg", "TransferLeg", "AccessLeg", "EgressLeg", "TransitLeg"))
             and modules["detailed_itineraries"].TripPlanner is planner
             and modules["detailed_itineraries"].Trip is classes["Trip"]
             and r5py.DetailedItineraries is modules["detailed_itineraries"].DetailedItineraries
             and r5py.TransportNetwork is modules["transport_network"].TransportNetwork,
             "Transfer chronology runtime class bindings changed.")
    return planner, modules["regional_task"].RegionalTask, classes, hashes, bindings


def _request_snapshot(planner, request_class, network):
    request = planner.request
    _require(type(request) is request_class and request.transport_network is network
             and planner.transport_network is network and type(request.departure) is datetime
             and request.departure.isoformat() == ANCHOR,
             "Transfer chronology received an unaligned request or different network.")
    _require(request.departure_time_window == timedelta(seconds=360)
             and request.max_time == timedelta(minutes=30)
             and request.max_time_walking == timedelta(minutes=15)
             and baseline.base._native_walking(request) == {"max_walk_minutes": 15, "street_time_minutes": 30},
             "Transfer chronology request limits differ from the fixed experiment.")
    native = native_request_fields(request._regional_task)
    expected = {"native_date": "2026-10-13", "from_time": 90000, "to_time": 90360,
                "from_lon": 0.0061, "from_lat": 0.018, "to_lon": 0.0299, "to_lat": 0.018,
                "monte_carlo_draws": 60, "max_trip_duration_minutes": 30, "max_rides": 2,
                "suboptimal_minutes": 5, "walk_speed_mps": 1.0, "reverse_search": False,
                "transit_modes": ["BUS"], "access_modes": ["WALK"], "egress_modes": ["WALK"]}
    _require(native == expected, "Transfer chronology native request changed.")
    return {"python_departure": request.departure.isoformat(), "native": native}


def _seconds(value, label, *, positive=False):
    _require(type(value) is timedelta, label + " must be a timedelta.")
    seconds = value.total_seconds()
    _require(math.isfinite(seconds) and seconds.is_integer() and (seconds > 0 if positive else seconds >= 0),
             label + " must contain finite whole seconds.")
    return seconds


def _snapshot(trips):
    """Use unchanged table serializers; retain their omitted object fields too."""
    from shapely.geometry import mapping
    rows, extras = [], []
    for option, trip in enumerate(trips):
        table = trip.as_table()
        _require(type(table) is list and len(table) == len(trip.legs), "Incomplete upstream trip table.")
        for segment, (values, leg) in enumerate(zip(table, trip.legs)):
            _require(type(values) is list and len(values) == len(trip.COLUMNS), "Malformed upstream trip table row.")
            row = dict(zip(trip.COLUMNS, values))
            _require(row["segment"] == segment, "Upstream trip table reordered its legs.")
            geometry = row["geometry"]
            rows.append({"from_id": "synthetic_origin", "to_id": "synthetic_destination",
                         "option": option, "segment": segment, "mode": row["transport_mode"].name,
                         "departure_time": row["departure_time"].isoformat(),
                         "travel_time_seconds": float(row["travel_time"].total_seconds()),
                         "wait_time_seconds": float(row["wait_time"].total_seconds()),
                         "distance_m": float(row["distance"]),
                         "geometry_nonempty": geometry is not None and not geometry.is_empty,
                         **{name: row[name] if isinstance(row[name], str) else None
                            for name in ("agency_id", "route_id", "start_stop_id", "end_stop_id")},
                         "geometry": None if geometry is None else mapping(geometry)})
            arrival = getattr(leg, "arrival_time", None)
            extras.append({"option": option, "segment": segment, "class_name": type(leg).__name__,
                           "attribute_names": sorted(vars(leg)), "feed": leg.feed,
                           "arrival_time_present": hasattr(leg, "arrival_time"),
                           "arrival_time": None if arrival is None else arrival.isoformat()})
    # Normalize geometry tuples exactly as the retained worker JSON does.
    return json.loads(json.dumps([rows, extras], allow_nan=False))


def _validate_trip(trip, classes):
    _require(type(trip) is classes["Trip"] and set(vars(trip)) == {"legs"}
             and type(trip.legs) is list and len(trip.legs) == 5,
             "Transfer chronology requires one complete five-leg upstream Trip.")
    shape = ("AccessLeg", "TransitLeg", "TransferLeg", "TransitLeg", "EgressLeg")
    for segment, (leg, name) in enumerate(zip(trip.legs, shape)):
        walking = segment in (0, 2, 4)
        _require(type(leg) is classes[name]
                 and set(vars(leg)) == set(LEG_COLUMNS) | ({"arrival_time"} if walking else set()),
                 "Transfer chronology rejects unknown leg types, subclasses or attributes.")
        _require(leg.transport_mode.name == ("WALK" if walking else "BUS")
                 and type(leg.departure_time) is datetime and leg.departure_time.tzinfo is None
                 and isinstance(leg.distance, (int, float)) and not isinstance(leg.distance, bool)
                 and math.isfinite(leg.distance) and leg.distance > 0
                 and leg.geometry is not None and not leg.geometry.is_empty
                 and leg.geometry.geom_type == "LineString",
                 "Transfer chronology received a malformed physical leg.")
        _seconds(leg.travel_time, "Physical leg duration", positive=True)
        _seconds(leg.wait_time, "Raw leg wait")
        if walking:
            _require(type(leg.arrival_time) is datetime
                     and leg.arrival_time == leg.departure_time + leg.travel_time
                     and all(getattr(leg, key) is None for key in
                             ("feed", "agency_id", "route_id", "start_stop_id", "end_stop_id")),
                     "Transfer chronology WALK fields changed.")
        else:
            expected = ("INTERSTOP_ROUTE_AB", "INTERSTOP_A", "INTERSTOP_B_IN") if segment == 1 else (
                "INTERSTOP_ROUTE_BC", "INTERSTOP_B_OUT", "INTERSTOP_C")
            _require((leg.route_id, leg.start_stop_id, leg.end_stop_id) == expected
                     and leg.agency_id == "INTERSTOP" and type(leg.feed) is str and bool(leg.feed),
                     "Transfer chronology BUS identity changed.")


def _correct_trip(trip, classes, native_seconds, option):
    _validate_trip(trip, classes)
    access, first, transfer, second, egress = trip.legs
    first_arrival, second_arrival = first.departure_time + first.travel_time, second.departure_time + second.travel_time
    physical = _seconds(transfer.travel_time, "Transfer physical duration", positive=True)
    _require(access.wait_time == egress.wait_time == timedelta(0)
             and first.wait_time == first.departure_time - access.arrival_time
             and first.wait_time > timedelta(seconds=60)
             and egress.departure_time == second_arrival + timedelta(seconds=60),
             "Transfer chronology endpoint waits, boarding slack or explicit egress pad changed.")
    _require(transfer.departure_time == first_arrival + timedelta(seconds=60)
             and transfer.wait_time == timedelta(seconds=native_seconds - physical + 60)
             and second.wait_time == second.departure_time - first_arrival - timedelta(seconds=native_seconds),
             "Transfer chronology raw fields differ from the pinned upstream formula.")
    physical_arrival = first_arrival + transfer.travel_time
    physical_wait = second.departure_time - physical_arrival
    _require(physical_wait > timedelta(seconds=60),
             "Physical transfer violates strict 60-second boarding slack; no itinerary is filtered or rescheduled.")
    _require(sum((trip.legs[i].travel_time for i in (0, 2, 4)), timedelta()) <= timedelta(seconds=900),
             "Physical walking exceeds the requested 900-second allowance.")
    _require(datetime(2026, 10, 14, 1) <= access.departure_time < datetime(2026, 10, 14, 1, 6)
             and timedelta() < egress.arrival_time - access.departure_time <= timedelta(minutes=30),
             "Transfer chronology falls outside the fixed query or journey bounds.")
    result = copy.copy(trip)
    _require(result is not trip and type(result) is type(trip) and vars(result) is not vars(trip),
             "Transfer chronology could not create an independent trip copy.")
    result.legs = [copy.copy(leg) for leg in trip.legs]
    _require(result is not trip and result.legs is not trip.legs
             and all(clone is not original and type(clone) is type(original)
                     for original, clone in zip(trip.legs, result.legs)),
             "Transfer chronology could not create independent trip and leg copies.")
    result.legs[2].departure_time = first_arrival
    result.legs[2].arrival_time = physical_arrival
    result.legs[2].wait_time = timedelta()
    result.legs[3].wait_time = physical_wait
    for segment, (original, clone) in enumerate(zip(trip.legs, result.legs)):
        changed = {"departure_time", "arrival_time", "wait_time"} if segment == 2 else (
            {"wait_time"} if segment == 3 else set())
        _require(set(vars(original)) == set(vars(clone)) and clone.geometry is original.geometry
                 and all(getattr(clone, key) == value for key, value in vars(original).items() if key not in changed),
                 "Transfer chronology changed a physical or unrelated object attribute.")
    change = {"option": option, "raw_transfer_departure": transfer.departure_time.isoformat(),
              "corrected_transfer_departure": first_arrival.isoformat(),
              "raw_transfer_wait_seconds": transfer.wait_time.total_seconds(), "corrected_transfer_wait_seconds": 0.0,
              "raw_bus_wait_seconds": second.wait_time.total_seconds(),
              "corrected_bus_wait_seconds": physical_wait.total_seconds(),
              "raw_transfer_arrival": transfer.arrival_time.isoformat(),
              "corrected_transfer_arrival": physical_arrival.isoformat(),
              "physical_transfer_seconds": physical, "native_transfer_seconds": native_seconds}
    return result, change


@contextmanager
def correct_interstop_chronology(r5py, network, case_id):
    """Retain upstream trips and return independently owned corrected copies."""
    global _active
    _require(not _active, "Transfer chronology scopes cannot be nested.")
    cases = {case["id"]: case for case in fixture.CASES}
    _require(case_id in cases and str(network.timezone) == "Australia/Melbourne",
             "Transfer chronology requires a declared fictional case and timezone.")
    planner_class, request_class, classes, hashes, bindings = _verified_runtime(r5py)
    _require(baseline._active_clock and baseline._active_index
             and baseline.base._active_walk_limits is planner_class
             and planner_class.MAX_ACCESS_TIME == planner_class.MAX_EGRESS_TIME == timedelta(seconds=300),
             "Transfer chronology requires the active four-stop index, clock and endpoint scopes.")
    original = planner_class.transit_paths
    columns = [(cls, tuple(cls.COLUMNS)) for cls in classes.values()]
    transfers = transfer_inventory(network.transit_layer._transit_layer)
    audit = {"name": ADAPTER_NAME, "version": ADAPTER_VERSION, "r5py": "1.1.7", "case_id": case_id,
             "adapter_source_sha256": hashlib.sha256(Path(__file__).read_bytes().replace(b"\r\n", b"\n")).hexdigest(),
             "upstream_source_sha256": hashes, "applied": False, "restored": False,
             "requests_attempted": 0, "requests_completed": 0, "raw_options": 0, "corrected_options": 0,
             "raw_rows": [], "corrected_rows": [], "raw_leg_extras": [], "corrected_leg_extras": [],
             "modifications": [], "explicit_egress_pad_seconds": 60, "egress_padding_policy": EGRESS_POLICY,
             "rejected_options_count": 0, "original_trips_unchanged": False, "request_unchanged": False,
             "physical_attributes_unchanged": False, "option_order_count_unchanged": False,
             "native_transfers_unchanged": False, "scoped_binding_unchanged": False,
             "request_before": None, "request_after": None}
    captures = []

    def corrected_paths(self):
        audit["requests_attempted"] += 1
        _require(audit["requests_attempted"] == 1 and type(self) is planner_class,
                 "Transfer chronology accepts exactly one planner invocation.")
        audit["request_before"] = _request_snapshot(self, request_class, network)
        raw = original.func(self)
        _require(type(raw) is list and len(raw) <= 60, "Transfer chronology requires a bounded complete upstream list.")
        audit["raw_options"] = len(raw)
        audit["raw_rows"], audit["raw_leg_extras"] = _snapshot(raw)
        captures.append((self, raw))
        expected_positive = case_id in ("mixed_day_transfer", "same_day_transfer")
        _require(bool(raw) == expected_positive, "Upstream options disagree with the declared case.")
        corrected, modifications = [], []
        distances = [entry["distance_mm"] for row in transfers if row["stop_id"] == "INTERSTOP_B_IN"
                     for entry in row["transfers"] if entry["to_stop_id"] == "INTERSTOP_B_OUT"]
        if raw:
            _require(len(distances) == 1 and type(distances[0]) is int and distances[0] > 0,
                     "Missing, ambiguous or invalid native transfer distance.")
        for option, trip in enumerate(raw):
            try:
                clone, change = _correct_trip(trip, classes, distances[0] // 1000, option)
            except Exception:
                audit["rejected_options_count"] += 1
                raise
            corrected.append(clone)
            modifications.append(change)
        _require(len({id(leg) for trip in corrected for leg in trip.legs}) == 5 * len(corrected),
                 "Corrected alternatives share mutable leg objects.")
        rows, extras = _snapshot(corrected)
        _require(_snapshot(raw) == [audit["raw_rows"], audit["raw_leg_extras"]],
                 "Copying or serialization changed the original upstream observations.")
        audit.update(corrected_options=len(corrected), corrected_rows=rows, corrected_leg_extras=extras,
                     modifications=modifications, physical_attributes_unchanged=True,
                     option_order_count_unchanged=len(corrected) == len(raw), requests_completed=1)
        return corrected

    replacement = cached_property(corrected_paths)
    replacement.__set_name__(planner_class, "transit_paths")
    _active = True
    planner_class.transit_paths = replacement
    audit["applied"] = True
    completed = False
    try:
        yield audit
        completed = True
    finally:
        audit["scoped_binding_unchanged"] = getattr(planner_class, "transit_paths", None) is replacement and all(
            getattr(owner, name, None) is (replacement if owner is planner_class and name == "transit_paths" else binding)
            for owner, name, binding in bindings) and all(
                type(getattr(cls, "COLUMNS", None)) is list and tuple(cls.COLUMNS) == expected
                for cls, expected in columns)
        planner_class.transit_paths = original
        audit["restored"] = planner_class.transit_paths is original
        _active = False
        errors = []
        try:
            audit["native_transfers_unchanged"] = transfer_inventory(network.transit_layer._transit_layer) == transfers
            if len(captures) == 1:
                planner, raw = captures[0]
                audit["request_after"] = _request_snapshot(planner, request_class, network)
                audit["request_unchanged"] = audit["request_after"] == audit["request_before"]
                audit["original_trips_unchanged"] = _snapshot(raw) == [audit["raw_rows"], audit["raw_leg_extras"]]
        except Exception as error:
            errors.append(str(error))
        if completed:
            _require(not errors and audit["requests_attempted"] == audit["requests_completed"] == 1
                     and all(audit[key] for key in ("scoped_binding_unchanged", "native_transfers_unchanged",
                                                    "request_unchanged", "original_trips_unchanged")),
                     "Transfer chronology scope was incomplete or its request, originals or bindings changed.")
