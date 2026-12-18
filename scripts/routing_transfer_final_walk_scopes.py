"""Restrict unequal final walks to the declared five-stop synthetic street graph."""
from __future__ import annotations

from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timedelta
import hashlib
import json
from pathlib import Path

import routing_interstop_transfer_adapter as prior


STOPS = dict(prior.STOP_COORDINATES, INTERSTOP_D=(240_000, 180_000))
INDEX_NAME = "homereach_five_stop_final_walk_spatial_index"
_active = False


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _graph(network, reference, flags):
    layer = network.street_layer._street_layer
    transit = network.transit_layer
    _require((int(layer.vertexStore.getVertexCount()), int(layer.edgeStore.nEdges())) == (54, 178),
             "Expected the complete five-stop graph (54 vertices, 178 directed edges).")
    points = [prior.index_base._vertex(layer, index) for index in range(54)]
    links = {}
    for index, scoped in enumerate(transit._transit_layer.stopIdForIndex):
        name = str(scoped).rsplit(":", 1)[-1]
        _require(name in STOPS and name not in links, "Unexpected five-stop identity.")
        vertex = int(transit.get_street_vertex_for_stop(index))
        coordinate = transit._transit_layer.getCoordinateForStopFixed(index)
        _require(0 <= vertex < 54 and points[vertex] == STOPS[name]
                 and (int(coordinate.getX()), int(coordinate.getY())) == STOPS[name],
                 "A transit connector moved from its declared street coordinate.")
        links[name] = vertex
    _require(set(links) == set(STOPS) and len(set(links.values())) == 5
             and Counter(points) == Counter(reference["nodes"].values()) + Counter(STOPS.values()),
             "The five connectors and original grid must account for every vertex.")
    linked = set(links.values())
    streets, observed, connectors, inventory = [], Counter(), Counter(), []
    for identifier in range(0, 178, 2):
        edge = layer.edgeStore.getCursor(identifier)
        reverse = layer.edgeStore.getCursor(identifier + 1)
        ends = int(edge.getFromVertex()), int(edge.getToVertex())
        _require(all(0 <= v < 54 for v in ends)
                 and (int(reverse.getToVertex()), int(reverse.getFromVertex())) == ends,
                 "A directed edge has lost its reverse partner.")
        coordinates = [points[v] for v in ends]
        shape = [(prior.index_base._fixed(p.x), prior.index_base._fixed(p.y))
                 for p in edge.getGeometry().getCoordinates()]
        permissions = [[bool(item.getFlag(flag)) for item in (edge, reverse)]
                       for flag in (flags.ALLOWS_PEDESTRIAN, flags.LINK, flags.LINKABLE)]
        length = int(edge.getLengthMm())
        _require(shape == coordinates and int(reverse.getLengthMm()) == length,
                 "A street edge changed its geometry or reverse length.")
        if set(ends) & linked:
            _require(permissions == [[True, True], [True, True], [False, False]]
                     and length == 0 and coordinates[0] == coordinates[1]
                     and len(set(ends) & linked) == 1,
                     "Each stop requires its unchanged zero-length pedestrian connector.")
            connectors.update(set(ends) & linked)
        else:
            _require(permissions == [[True, True], [False, False], [True, True]] and length > 0,
                     "Unexpected permission or nonpositive street length.")
            observed[tuple(sorted(coordinates))] += 1
            streets.append((identifier, tuple(coordinates)))
        inventory.append([identifier, *ends, length, *permissions, shape])
    _require(observed == reference["edges"] and connectors == Counter(links.values()),
             "The complete street or connector inventory differs from the fixture.")
    raw = json.dumps(dict(vertices=points, edges=inventory, linked_stops=links), sort_keys=True).encode()
    return streets, links, hashlib.sha256(raw).hexdigest()


@contextmanager
def corrected_index(network):
    """Restore the derived index even if routing fails; never alter the graph."""
    global _active
    _require(not (_active or prior._active_index or prior.base._active_index or prior.index_base._active),
             "Synthetic spatial-index scopes cannot overlap.")
    reference = prior.index_base._fixture_reference(prior.street_fixture)
    index_type, flags, envelope = prior.index_base._runtime_types()
    streets, links, digest = _graph(network, reference, flags)
    layer = network.street_layer._street_layer
    original, replacement = layer.spatialIndex, index_type()
    for identifier, _ in streets:
        replacement.insert(layer.edgeStore.getCursor(identifier).getEnvelope(), identifier)
    coverage = prior.index_base._coverage(replacement, streets, envelope)
    _require(coverage == {"edge_points_checked": 420, "missing_edge_candidates": 0},
             "The replacement index does not cover every street edge.")
    audit = dict(name=INDEX_NAME, version=1, source_sha256=hashlib.sha256(
        Path(__file__).read_bytes().replace(b"\r\n", b"\n")).hexdigest(),
        engine_sha256=prior.index_base.ENGINE_SHA256,
        fixture_xml_sha256=prior.index_base.FIXTURE_XML_SHA256,
        vertex_count=54, directed_edge_count=178, street_pairs=84, connector_pairs=5,
        linked_stop_vertices=links, graph_sha256_before=digest, graph_sha256_after=None,
        coverage_before=prior.index_base._coverage(original, streets, envelope), coverage_after=coverage,
        applied=False, restored=False, network_unchanged=False)
    _active = True
    try:
        layer.spatialIndex = replacement
        audit["applied"] = True
        yield audit
    finally:
        layer.spatialIndex = original
        _active = False
        audit["restored"] = True
        audit["graph_sha256_after"] = _graph(network, reference, flags)[2]
        audit["network_unchanged"] = audit["graph_sha256_after"] == digest
        _require(audit["network_unchanged"], "Routing changed the five-stop street graph.")


def align_request(request, request_class, network, longitude):
    """Rebase this passenger's request without replacing any planner method."""
    civil = "2026-10-14T01:00:00"
    _require(type(request) is request_class and request.transport_network is network
             and request.departure == datetime.fromisoformat(civil)
             and str(network.timezone) == "Australia/Melbourne",
             "Unexpected passenger, network or civil date.")
    _require(request.departure_time_window == timedelta(seconds=360)
             and request.max_time == timedelta(seconds=2400)
             and request.max_time_walking == timedelta(seconds=1200)
             and longitude in (0.027266, 0.027270, 0.027275)
             and prior.base._native_walking(request) == {"max_walk_minutes": 20, "street_time_minutes": 40},
             "The new query requires its explicit forty-minute trip and twenty-minute walk limits.")
    before = prior.native_request_fields(request._regional_task)
    expected = dict(native_date="2026-10-14", from_time=3600, to_time=3960,
                    from_lon=0.0061, from_lat=0.018, to_lon=longitude, to_lat=0.018,
                    monte_carlo_draws=60, max_trip_duration_minutes=40, max_rides=2,
                    suboptimal_minutes=5, walk_speed_mps=1.0, reverse_search=False,
                    transit_modes=["BUS"], access_modes=["WALK"], egress_modes=["WALK"])
    _require(before == expected, "The native passenger request differs from the declared fixture.")
    return prior.clock_base._rebase(request, dict(native_date="2026-10-13", from_time=90000, to_time=90360),
                                    civil, before)
