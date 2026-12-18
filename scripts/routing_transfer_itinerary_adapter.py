"""Separate bounded adapters for the fictional three-stop itinerary experiment.

The frozen two-stop guards remain unchanged. This module accepts the same exact
street grid with three declared transit connectors, bounds actual upstream
endpoint searches to five minutes, and aligns one two-ride planner request.
It neither substitutes access costs nor edits transit routing or returned rows.
"""
from __future__ import annotations

from collections import Counter
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime, timedelta
import hashlib
import importlib
import json
import math
from pathlib import Path

from _routing_service_day_anchor_worker import native_costs, native_request_fields
import routing_itinerary_projection_adapter as clock_base
import routing_service_day_projection as projection
import routing_smoke_fixture as street_fixture
import routing_street_index_correction as index_base


INDEX_ADAPTER_NAME = "homereach_three_stop_transfer_spatial_index"
WALK_ADAPTER_NAME = "r5py-three-stop-endpoint-walk-bounds"
CLOCK_ADAPTER_NAME = "r5py-three-stop-projected-itinerary-clock"
ADAPTER_VERSION = 1
CIVIL_DEPARTURE = "2026-10-14T01:00:00"
WALK_SECONDS = 300
STOP_COORDINATES = {"TRANSFER_A": (60_000, 180_000),
                    "TRANSFER_B": (180_000, 180_000),
                    "TRANSFER_C": (300_000, 180_000)}
_active_index = False
_active_walk_limits = None


def _require(condition, message):
    if not condition:
        raise RuntimeError(message)


def _reference():
    reference = index_base._fixture_reference(street_fixture)
    return dict(reference, stops=dict(STOP_COORDINATES))


def _inspect_graph(network, reference, flags):
    """Require exactly the declared grid plus three unchanged stop connectors."""
    layer, transit = network.street_layer._street_layer, network.transit_layer
    _require(int(layer.vertexStore.getVertexCount()) == 52 and int(layer.edgeStore.nEdges()) == 174,
             "Three-stop index correction requires 52 vertices and 174 directed edges.")
    stops = list(transit._transit_layer.stopIdForIndex)
    _require(len(stops) == 3, "Three-stop index correction requires exactly three transit stops.")
    linked = {}
    for index, scoped in enumerate(stops):
        identifier = str(scoped).rsplit(":", 1)[-1]
        _require(identifier in reference["stops"] and identifier not in linked,
                 "Unexpected or duplicate three-stop fixture identity.")
        vertex = int(transit.get_street_vertex_for_stop(index))
        expected = reference["stops"][identifier]
        coordinate = transit._transit_layer.getCoordinateForStopFixed(index)
        _require(index_base._vertex(layer, vertex) == expected
                 and (int(coordinate.getX()), int(coordinate.getY())) == expected,
                 "A three-stop fixture link is at the wrong coordinate.")
        linked[identifier] = vertex
    _require(len(set(linked.values())) == 3, "Three transit stops require distinct connector vertices.")
    vertices = [index_base._vertex(layer, i) for i in range(52)]
    _require(Counter(vertices) == Counter(reference["nodes"].values()) + Counter(reference["stops"].values()),
             "Loaded vertices differ from the declared three-stop fixture.")
    street_edges, connectors, inventory, actual_edges = [], [], [], Counter()
    for index in range(0, 174, 2):
        edge, reverse = layer.edgeStore.getCursor(index), layer.edgeStore.getCursor(index + 1)
        first, last = int(edge.getFromVertex()), int(edge.getToVertex())
        _require(0 <= first < 52 and 0 <= last < 52
                 and int(reverse.getFromVertex()) == last and int(reverse.getToVertex()) == first,
                 "Three-stop directed-edge endpoints are inconsistent.")
        ends = (vertices[first], vertices[last])
        geometry = [(index_base._fixed(p.x), index_base._fixed(p.y))
                    for p in edge.getGeometry().getCoordinates()]
        _require(geometry == list(ends), "Three-stop edge geometry differs from its reviewed endpoints.")
        walk = [bool(e.getFlag(flags.ALLOWS_PEDESTRIAN)) for e in (edge, reverse)]
        link = [bool(e.getFlag(flags.LINK)) for e in (edge, reverse)]
        linkable = [bool(e.getFlag(flags.LINKABLE)) for e in (edge, reverse)]
        length = int(edge.getLengthMm())
        _require(all(walk) and int(reverse.getLengthMm()) == length,
                 "Three-stop permissions or paired lengths differ from the reviewed graph.")
        stop_ends = {first, last}.intersection(linked.values())
        if all(link):
            _require(length == 0 and ends[0] == ends[1] and not any(linkable) and len(stop_ends) == 1,
                     "Expected a zero-length nonlinkable connector at each transit stop.")
            connectors.append(next(iter(stop_ends)))
        elif not any(link) and all(linkable) and length > 0:
            _require(not stop_ends, "A transit connector vertex replaced a grid endpoint.")
            actual_edges[tuple(sorted(ends))] += 1
            street_edges.append((index, ends))
        else:
            raise RuntimeError("Unexpected three-stop link or permission flag combination.")
        inventory.append([index, first, last, length, walk, link, linkable, geometry])
    _require(actual_edges == reference["edges"] and sorted(connectors) == sorted(linked.values()),
             "Loaded streets or connectors differ from the complete three-stop fixture.")
    digest = hashlib.sha256(json.dumps({"vertices": vertices, "edges": inventory,
                                       "linked_stops": linked}, sort_keys=True).encode()).hexdigest()
    return {"street_edges": street_edges, "fingerprint": digest, "linked_stop_vertices": linked,
            "street_pairs": len(street_edges), "connector_pairs": len(connectors)}


@contextmanager
def correct_transfer_fixture_index(network):
    """Replace only the derived index for this separately guarded three-stop graph."""
    global _active_index
    _require(not _active_index and not index_base._active,
             "Three-stop spatial-index correction cannot be nested.")
    reference = _reference()
    index_type, flags, envelope_type = index_base._runtime_types()
    graph = _inspect_graph(network, reference, flags)
    layer = network.street_layer._street_layer
    original, rebuilt = layer.spatialIndex, index_type()
    for identifier, _ in graph["street_edges"]:
        rebuilt.insert(layer.edgeStore.getCursor(identifier).getEnvelope(), identifier)
    before = index_base._coverage(original, graph["street_edges"], envelope_type)
    after = index_base._coverage(rebuilt, graph["street_edges"], envelope_type)
    _require(after["missing_edge_candidates"] == 0, "Three-stop replacement index omits a reviewed grid edge.")
    audit = {"name": INDEX_ADAPTER_NAME, "version": ADAPTER_VERSION,
             "source_sha256": hashlib.sha256(Path(__file__).read_bytes().replace(b"\r\n", b"\n")).hexdigest(),
             "engine_sha256": index_base.ENGINE_SHA256, "fixture_xml_sha256": index_base.FIXTURE_XML_SHA256,
             "vertex_count": 52, "directed_edge_count": 174,
             "graph_sha256_before": graph["fingerprint"], "graph_sha256_after": None,
             "street_pairs": 84, "connector_pairs": 3, "linked_stop_vertices": graph["linked_stop_vertices"],
             "coverage_before": before, "coverage_after": after,
             "applied": False, "restored": False, "network_unchanged": False}
    _active_index = True
    try:
        layer.spatialIndex = rebuilt
        audit["applied"] = True
        yield audit
    finally:
        layer.spatialIndex = original
        audit["restored"] = True
        _active_index = False
        checked = _inspect_graph(network, reference, flags)
        audit["graph_sha256_after"] = checked["fingerprint"]
        audit["network_unchanged"] = checked["fingerprint"] == graph["fingerprint"]
        _require(audit["network_unchanged"], "Three-stop graph changed during spatial-index correction.")


def _verified_walk_runtime(r5py):
    planner, request_class, hashes = clock_base._verified_runtime(r5py)
    module = importlib.import_module("r5py.r5.trip_planner")
    package = Path(r5py.__file__).resolve().parent
    for name in ("_transit_access_paths", "_transit_egress_paths", "_transit_access_times", "_transit_egress_times"):
        clock_base._verified_method(module, package, "r5/trip_planner.py", "TripPlanner", name, "func")
    return planner, request_class, hashes


@contextmanager
def bounded_transfer_walk_searches(r5py):
    """Set real upstream search inputs; never replace returned paths or costs."""
    global _active_walk_limits
    _require(_active_walk_limits is None, "Three-stop endpoint walking bounds cannot be nested.")
    planner, _, hashes = _verified_walk_runtime(r5py)
    access, egress = planner.MAX_ACCESS_TIME, planner.MAX_EGRESS_TIME
    _require(type(access) is timedelta and type(egress) is timedelta
             and access == egress == timedelta(hours=1),
             "Three-stop endpoint walking bounds require the pinned original one-hour limits.")
    audit = {"name": WALK_ADAPTER_NAME, "version": ADAPTER_VERSION, "r5py": "1.1.7",
             "source_sha256": hashes, "original_access_seconds": 3600, "original_egress_seconds": 3600,
             "scoped_access_seconds": WALK_SECONDS, "scoped_egress_seconds": WALK_SECONDS,
             "after_access_seconds": None, "after_egress_seconds": None,
             "applied": False, "restored": False, "scoped_settings_unchanged": False}
    bound = timedelta(seconds=WALK_SECONDS)
    _active_walk_limits = planner
    try:
        planner.MAX_ACCESS_TIME = planner.MAX_EGRESS_TIME = bound
        audit["applied"] = True
        yield audit
    finally:
        audit["scoped_settings_unchanged"] = planner.MAX_ACCESS_TIME == planner.MAX_EGRESS_TIME == bound
        planner.MAX_ACCESS_TIME, planner.MAX_EGRESS_TIME = access, egress
        _active_walk_limits = None
        audit["after_access_seconds"] = int(planner.MAX_ACCESS_TIME.total_seconds())
        audit["after_egress_seconds"] = int(planner.MAX_EGRESS_TIME.total_seconds())
        audit["restored"] = planner.MAX_ACCESS_TIME is access and planner.MAX_EGRESS_TIME is egress
        _require(audit["scoped_settings_unchanged"], "Endpoint walking limits changed during their bounded scope.")


def _native_walking(request):
    return {"max_walk_minutes": int(request._regional_task.maxWalkTime),
            "street_time_minutes": int(request._regional_task.streetTime)}


def _validate_request(request, request_class, network, civil):
    _require(type(request) is request_class and request.transport_network is network
             and type(request.departure) is datetime and request.departure == datetime.fromisoformat(civil),
             "Three-stop alignment received a different request, network or civil departure.")
    _require(request.departure_time_window == timedelta(seconds=360)
             and request.max_time == timedelta(minutes=30)
             and request.max_time_walking == timedelta(minutes=5)
             and _native_walking(request) == {"max_walk_minutes": 5, "street_time_minutes": 30},
             "Three-stop alignment requires a six-minute window, thirty-minute trip and five-minute walking bound.")
    before = native_request_fields(request._regional_task)
    expected = {"native_date": "2026-10-14", "from_time": 3600, "to_time": 3960,
                "from_lon": 0.0061, "from_lat": 0.018, "to_lon": 0.0299, "to_lat": 0.018,
                "monte_carlo_draws": 60, "max_trip_duration_minutes": 30, "max_rides": 2,
                "suboptimal_minutes": 5, "walk_speed_mps": 1.0, "reverse_search": False,
                "transit_modes": ["BUS"], "access_modes": ["WALK"], "egress_modes": ["WALK"]}
    _require(before == expected, "Native request differs from the bounded three-stop civil query.")
    return before


def _endpoint_walks(planner):
    """Snapshot the real cached searches consumed by the unchanged serializer."""
    from shapely.geometry import mapping

    transit = planner.transport_network.transit_layer._transit_layer
    costs = native_costs(planner._transit_access_times, planner._transit_egress_times, transit)
    paths = {}
    for role, by_mode in (("access", planner._transit_access_paths), ("egress", planner._transit_egress_paths)):
        rows = []
        for mode, stops in by_mode.items():
            for stop, leg in stops.items():
                duration, distance = float(leg.travel_time.total_seconds()), float(leg.distance)
                _require(math.isfinite(duration) and duration > 0 and math.isfinite(distance) and distance > 0,
                         "A native endpoint walking path has invalid distance or duration.")
                rows.append({"mode": mode.name, "stop_index": int(stop),
                             "stop_id": str(transit.stopIdForIndex.get(int(stop))).split(":")[-1],
                             "travel_time_seconds": duration, "distance_m": distance,
                             "geometry": deepcopy(mapping(leg.geometry))})
        paths[role] = sorted(rows, key=lambda row: (row["mode"], row["stop_index"]))
    return {"costs": costs, "paths": paths}


def _capture_exit(request, planner, entry):
    clock_base._capture_exit(request, entry)
    entry["native_walking_after_routing"] = _native_walking(request)
    if planner is not None:
        entry["endpoint_walks_after_routing"] = _endpoint_walks(planner)
        entry["endpoint_walks_unchanged_after_routing"] = (
            entry["endpoint_walks_after_routing"] == entry.get("endpoint_walks_before"))


@contextmanager
def align_transfer_projected_requests(r5py, network, civil_departure=CIVIL_DEPARTURE):
    """Align exactly one cloned two-ride request and observe its actual walk searches."""
    _require(civil_departure == CIVIL_DEPARTURE and str(network.timezone) == "Australia/Melbourne",
             "Only the fixed three-stop civil query and Melbourne timezone are supported.")
    planner_class, request_class, hashes = _verified_walk_runtime(r5py)
    _require(_active_walk_limits is planner_class
             and planner_class.MAX_ACCESS_TIME == planner_class.MAX_EGRESS_TIME == timedelta(seconds=300),
             "Three-stop clock alignment requires the active five-minute endpoint-search scope.")
    original = planner_class.__init__
    audit = {"name": CLOCK_ADAPTER_NAME, "version": ADAPTER_VERSION, "r5py": "1.1.7",
             "source_sha256": hashes, "civil_departure": civil_departure,
             "anchor_datetime": clock_base.ANCHOR_DATETIME,
             "applied": False, "restored": False, "requests_attempted": 0, "requests": []}
    captured = []
    specification = projection.request_spec(civil_departure)

    def aligned_init(self, transport_network, request):
        audit["requests_attempted"] += 1
        _require(audit["requests_attempted"] == 1 and transport_network is network,
                 "Three-stop alignment supports exactly one planner on the reviewed network.")
        before = _validate_request(request, request_class, network, civil_departure)
        walking = _native_walking(request)
        entry = clock_base._rebase(request, specification, civil_departure, before)
        entry.update(native_walking_before=walking, native_walking_after=_native_walking(request))
        capture = [request, None, entry]
        captured.append(capture)
        audit["requests"].append(entry)
        original(self, transport_network, request)
        capture[1] = self
        entry["endpoint_walks_before"] = _endpoint_walks(self)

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
        for request, planner, entry in captured:
            try:
                _capture_exit(request, planner, entry)
            except Exception as error:
                entry["request_unchanged_after_routing"] = False
                entry["endpoint_walks_unchanged_after_routing"] = False
                exit_error = error
        if completed:
            _require(current is aligned_init and audit["requests_attempted"] == 1
                     and len(captured) == 1 and captured[0][1] is not None,
                     "Three-stop alignment requires exactly one completed and unchanged planner binding.")
            _require(exit_error is None and all(
                entry.get("request_unchanged_after_routing") is True
                and entry.get("endpoint_walks_unchanged_after_routing") is True
                and entry.get("native_walking_after_routing") == entry.get("native_walking_before")
                for _, _, entry in captured),
                "The bounded three-stop request or physical walking evidence changed during serialization.")
