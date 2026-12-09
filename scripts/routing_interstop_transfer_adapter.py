"""Bounded four-stop graph and clock scopes for an unmodified transfer baseline.

The three-stop endpoint-search implementation is reusable without changing its
300-second limits. Its name and audit remain intact. The new graph guard and
900-second walking request are separate from every frozen fixture guard.
Native observations consume the planner's real cached maps before serialization.
"""
from __future__ import annotations

from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timedelta
import hashlib
import json
from pathlib import Path

from _routing_service_day_anchor_worker import native_request_fields
import routing_interstop_transfer_fixture as fixture
import routing_transfer_itinerary_adapter as base


index_base = base.index_base
street_fixture = base.street_fixture
clock_base = base.clock_base
bounded_interstop_walk_searches = base.bounded_transfer_walk_searches
INDEX_ADAPTER_NAME = "homereach_four_stop_interstop_spatial_index"
CLOCK_ADAPTER_NAME = "r5py-four-stop-interstop-projected-itinerary-clock"
STOP_COORDINATES = {"INTERSTOP_A": (60_000, 180_000),
                    "INTERSTOP_B_IN": (120_000, 180_000),
                    "INTERSTOP_B_OUT": (180_000, 180_000),
                    "INTERSTOP_C": (300_000, 180_000)}
_active_index = False
_active_clock = False


def _require(condition, message):
    if not condition:
        raise RuntimeError(message)


def _inspect_graph(network, reference, flags):
    """Check all vertices, paired edges, permissions, links and stop identities."""
    layer = network.street_layer._street_layer
    transit = network.transit_layer
    vertex_count, edge_count = int(layer.vertexStore.getVertexCount()), int(layer.edgeStore.nEdges())
    _require((vertex_count, edge_count) == (53, 176),
             "Four-stop index requires exactly 53 vertices and 176 directed edges.")
    vertices = [index_base._vertex(layer, i) for i in range(vertex_count)]
    linked = {}
    for i, scoped in enumerate(transit._transit_layer.stopIdForIndex):
        stop = str(scoped).rsplit(":", 1)[-1]
        _require(stop in STOP_COORDINATES and stop not in linked, "Unknown or duplicate four-stop identity.")
        vertex = int(transit.get_street_vertex_for_stop(i))
        coordinate = transit._transit_layer.getCoordinateForStopFixed(i)
        _require(0 <= vertex < vertex_count and vertices[vertex] == STOP_COORDINATES[stop]
                 and (int(coordinate.getX()), int(coordinate.getY())) == STOP_COORDINATES[stop],
                 "Four-stop connector or transit coordinate changed.")
        linked[stop] = vertex
    _require(set(linked) == set(STOP_COORDINATES) and len(set(linked.values())) == 4,
             "Four distinct transit connector vertices are required.")
    _require(Counter(vertices) == Counter(reference["nodes"].values()) + Counter(STOP_COORDINATES.values()),
             "Four-stop vertices differ from the frozen grid and declared connectors.")
    streets, actual, connectors, inventory = [], Counter(), Counter(), []
    for i in range(0, edge_count, 2):
        edge, reverse = layer.edgeStore.getCursor(i), layer.edgeStore.getCursor(i + 1)
        ends = (int(edge.getFromVertex()), int(edge.getToVertex()))
        _require(all(0 <= v < vertex_count for v in ends)
                 and (int(reverse.getFromVertex()), int(reverse.getToVertex())) == ends[::-1],
                 "Four-stop paired edge endpoints are inconsistent.")
        coordinates = [vertices[v] for v in ends]
        geometry = [(index_base._fixed(p.x), index_base._fixed(p.y)) for p in edge.getGeometry().getCoordinates()]
        length = int(edge.getLengthMm())
        permissions = [[bool(e.getFlag(flag)) for e in (edge, reverse)]
                       for flag in (flags.ALLOWS_PEDESTRIAN, flags.LINK, flags.LINKABLE)]
        walk, link, linkable = permissions
        _require(geometry == coordinates and walk == [True, True]
                 and int(reverse.getLengthMm()) == length,
                 "Four-stop geometry, walking permissions or paired lengths changed.")
        stop_ends = set(ends) & set(linked.values())
        if link == [True, True] and linkable == [False, False]:
            _require(length == 0 and coordinates[0] == coordinates[1] and len(stop_ends) == 1,
                     "Each four-stop connector must be an unchanged zero-length link.")
            connectors.update(stop_ends)
        else:
            _require(link == [False, False] and linkable == [True, True] and length > 0 and not stop_ends,
                     "Unexpected four-stop street edge or connector flags.")
            actual[tuple(sorted(coordinates))] += 1
            streets.append((i, tuple(coordinates)))
        inventory.append([i, *ends, length, *permissions, geometry])
    _require(actual == reference["edges"] and connectors == Counter(linked.values()),
             "Four-stop complete street or connector inventory changed.")
    fingerprint = hashlib.sha256(json.dumps(
        {"vertices": vertices, "edges": inventory, "linked_stops": linked}, sort_keys=True).encode()).hexdigest()
    return {"fingerprint": fingerprint, "street_edges": streets, "linked_stop_vertices": linked}


@contextmanager
def correct_interstop_fixture_index(network):
    """Replace a derived spatial index only after checking the complete new graph."""
    global _active_index
    _require(not _active_index and not base._active_index and not index_base._active,
             "Four-stop index scope cannot be nested with another fixture index.")
    reference = index_base._fixture_reference(street_fixture)
    index_type, flags, envelope = index_base._runtime_types()
    graph = _inspect_graph(network, reference, flags)
    layer = network.street_layer._street_layer
    original, rebuilt = layer.spatialIndex, index_type()
    for identifier, _ in graph["street_edges"]:
        rebuilt.insert(layer.edgeStore.getCursor(identifier).getEnvelope(), identifier)
    before = index_base._coverage(original, graph["street_edges"], envelope)
    after = index_base._coverage(rebuilt, graph["street_edges"], envelope)
    _require(after["missing_edge_candidates"] == 0, "Four-stop replacement index omits a reviewed edge.")
    audit = {"name": INDEX_ADAPTER_NAME, "version": 1,
             "source_sha256": hashlib.sha256(Path(__file__).read_bytes().replace(b"\r\n", b"\n")).hexdigest(),
             "engine_sha256": index_base.ENGINE_SHA256, "fixture_xml_sha256": index_base.FIXTURE_XML_SHA256,
             "vertex_count": 53, "directed_edge_count": 176, "street_pairs": 84, "connector_pairs": 4,
             "linked_stop_vertices": graph["linked_stop_vertices"],
             "graph_sha256_before": graph["fingerprint"], "graph_sha256_after": None,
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
        audit["network_unchanged"] = graph["fingerprint"] == checked["fingerprint"]
        _require(audit["network_unchanged"], "Four-stop graph changed during the index scope.")


def _validate_request(request, request_class, network, civil):
    _require(type(request) is request_class and request.transport_network is network
             and type(request.departure) is datetime and request.departure == datetime.fromisoformat(civil),
             "Four-stop alignment received an unsupported request, network or departure.")
    _require(request.departure_time_window == timedelta(seconds=360)
             and request.max_time == timedelta(minutes=30)
             and request.max_time_walking == timedelta(minutes=15)
             and base._native_walking(request) == {"max_walk_minutes": 15, "street_time_minutes": 30},
             "Four-stop request requires a six-minute window, thirty-minute trip and fifteen-minute walk allowance.")
    observed = native_request_fields(request._regional_task)
    expected = {"native_date": "2026-10-14", "from_time": 3600, "to_time": 3960,
                "from_lon": 0.0061, "from_lat": 0.018, "to_lon": 0.0299, "to_lat": 0.018,
                "monte_carlo_draws": 60, "max_trip_duration_minutes": 30, "max_rides": 2,
                "suboptimal_minutes": 5, "walk_speed_mps": 1.0, "reverse_search": False,
                "transit_modes": ["BUS"], "access_modes": ["WALK"], "egress_modes": ["WALK"]}
    _require(observed == expected, "Four-stop native request differs from its fixed civil query.")
    return observed


@contextmanager
def align_interstop_projected_requests(r5py, network, civil_departure, *, native_observer):
    """Observe native feasibility and unchanged Python serialization on one planner."""
    global _active_clock
    _require(not _active_clock and civil_departure == "2026-10-14T01:00:00"
             and str(network.timezone) == "Australia/Melbourne" and callable(native_observer),
             "Four-stop clock scope requires its fixed query and a native observer; nesting is unsupported.")
    planner_class, request_class, hashes = base._verified_walk_runtime(r5py)
    _require(base._active_walk_limits is planner_class
             and planner_class.MAX_ACCESS_TIME == planner_class.MAX_EGRESS_TIME == timedelta(seconds=300),
             "Four-stop alignment requires the active 300-second endpoint-search bounds.")
    original = planner_class.__init__
    audit = {"name": CLOCK_ADAPTER_NAME, "version": 1, "r5py": "1.1.7", "source_sha256": hashes,
             "civil_departure": civil_departure, "anchor_datetime": clock_base.ANCHOR_DATETIME,
             "applied": False, "restored": False, "requests_attempted": 0,
             "native_observations": 0, "requests": []}
    captures = []

    def observed_init(self, transport_network, request):
        audit["requests_attempted"] += 1
        _require(audit["requests_attempted"] == 1 and transport_network is network,
                 "Four-stop clock scope accepts exactly one planner on the reviewed network.")
        before = _validate_request(request, request_class, network, civil_departure)
        entry = clock_base._rebase(request, fixture.request_spec(civil_departure), civil_departure, before)
        walking = base._native_walking(request)
        entry.update(native_walking_before=walking, native_walking_after=walking.copy())
        captures.append([request, None, entry])
        audit["requests"].append(entry)
        original(self, transport_network, request)
        captures[-1][1] = self
        entry["endpoint_walks_before"] = base._endpoint_walks(self)
        native_observer(request, self)
        audit["native_observations"] += 1
        base._capture_exit(request, self, entry)
        _require(entry["request_unchanged_after_routing"]
                 and entry["endpoint_walks_unchanged_after_routing"]
                 and entry["native_walking_after_routing"] == walking,
                 "Native observation changed the planner request or cached endpoint paths.")

    _active_clock = True
    planner_class.__init__ = observed_init
    audit["applied"] = True
    completed = False
    try:
        yield audit
        completed = True
    finally:
        unchanged_binding = planner_class.__init__ is observed_init
        planner_class.__init__ = original
        audit["restored"] = planner_class.__init__ is original
        _active_clock = False
        errors = []
        for request, planner, entry in captures:
            try:
                base._capture_exit(request, planner, entry)
            except Exception as error:
                entry["request_unchanged_after_routing"] = False
                entry["endpoint_walks_unchanged_after_routing"] = False
                errors.append(str(error))
        if completed:
            _require(unchanged_binding and audit["requests_attempted"] == 1
                     and audit["native_observations"] == 1 and len(captures) == 1 and captures[0][1] is not None,
                     "Four-stop planner or native-observer binding was incomplete or changed.")
            _require(not errors and all(entry.get("request_unchanged_after_routing") is True
                     and entry.get("endpoint_walks_unchanged_after_routing") is True
                     and entry.get("native_walking_after_routing") == entry.get("native_walking_before")
                     for _, _, entry in captures),
                     "Four-stop request or cached endpoint evidence changed during serialization.")
