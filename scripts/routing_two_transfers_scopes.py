"""Confine the three-ride experiment to six connectors on the original grid."""
from __future__ import annotations

from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timedelta
import hashlib
import json
from pathlib import Path

import routing_transfer_final_walk_scopes as previous
from routing_service_day_transfer import _require, _strict_equal


STOPS = dict(previous.STOPS, INTERSTOP_E=(360_000, 180_000))
INDEX_NAME = "homereach_six_stop_two_transfers_spatial_index"
_active = False
base = previous.prior


def _graph(network, reference, flags):
    layer, transit = network.street_layer._street_layer, network.transit_layer
    _require((int(layer.vertexStore.getVertexCount()), int(layer.edgeStore.nEdges())) == (55, 180),
             "The two-transfer graph requires 55 vertices and 180 directed edges.")
    points = [base.index_base._vertex(layer, index) for index in range(55)]
    links = {}
    for index, scoped in enumerate(transit._transit_layer.stopIdForIndex):
        name = str(scoped).rsplit(":", 1)[-1]
        vertex = int(transit.get_street_vertex_for_stop(index))
        coordinate = transit._transit_layer.getCoordinateForStopFixed(index)
        _require(name in STOPS and name not in links and 0 <= vertex < len(points),
                 "Unexpected or duplicate six-stop connector.")
        _require(points[vertex] == STOPS[name]
                 and (int(coordinate.getX()), int(coordinate.getY())) == STOPS[name],
                 "A six-stop connector moved from its declared grid location.")
        links[name] = vertex
    _require(set(links) == set(STOPS) and len(set(links.values())) == 6
             and Counter(points) == Counter(reference["nodes"].values()) + Counter(STOPS.values()),
             "Every original grid vertex and all six distinct connectors must be retained.")
    streets, observed, connectors, inventory = [], Counter(), Counter(), []
    linked = set(links.values())
    for identifier in range(0, 180, 2):
        edge, reverse = (layer.edgeStore.getCursor(identifier + offset) for offset in (0, 1))
        ends = int(edge.getFromVertex()), int(edge.getToVertex())
        _require(all(0 <= value < len(points) for value in ends)
                 and (int(reverse.getToVertex()), int(reverse.getFromVertex())) == ends,
                 "The street graph lost a directed reverse edge.")
        coordinates = [points[value] for value in ends]
        shape = [(base.index_base._fixed(point.x), base.index_base._fixed(point.y))
                 for point in edge.getGeometry().getCoordinates()]
        permissions = [[bool(item.getFlag(flag)) for item in (edge, reverse)]
                       for flag in (flags.ALLOWS_PEDESTRIAN, flags.LINK, flags.LINKABLE)]
        length = int(edge.getLengthMm())
        _require(shape == coordinates and int(reverse.getLengthMm()) == length,
                 "A directed street edge changed its geometry or length.")
        connector = set(ends) & linked
        if connector:
            _require(len(connector) == 1 and length == 0 and coordinates[0] == coordinates[1]
                     and permissions == [[True, True], [True, True], [False, False]],
                     "Stop links must remain zero-length pedestrian connectors.")
            connectors.update(connector)
        else:
            _require(length > 0 and permissions == [[True, True], [False, False], [True, True]],
                     "Original streets must remain positive-length pedestrian edges.")
            observed[tuple(sorted(coordinates))] += 1
            streets.append((identifier, tuple(coordinates)))
        inventory.append([identifier, *ends, length, *permissions, shape])
    _require(observed == reference["edges"] and connectors == Counter(links.values()),
             "The complete original grid and six connector inventories do not balance.")
    raw = json.dumps(dict(vertices=points, edges=inventory, linked_stops=links), sort_keys=True).encode()
    return streets, links, hashlib.sha256(raw).hexdigest()


@contextmanager
def corrected_index(network):
    """Rebuild only the derived spatial index; verify restoration of its graph."""
    global _active
    _require(not any((_active, previous._active, base._active_index,
                      base.base._active_index, base.index_base._active)),
             "Synthetic spatial-index scopes cannot overlap.")
    reference = base.index_base._fixture_reference(base.street_fixture)
    index_type, flags, envelope = base.index_base._runtime_types()
    streets, links, digest = _graph(network, reference, flags)
    layer = network.street_layer._street_layer
    original, replacement = layer.spatialIndex, index_type()
    for identifier, _ in streets:
        replacement.insert(layer.edgeStore.getCursor(identifier).getEnvelope(), identifier)
    coverage = base.index_base._coverage(replacement, streets, envelope)
    _require(coverage == {"edge_points_checked": 420, "missing_edge_candidates": 0},
             "The derived index must cover all original street segments.")
    audit = dict(name=INDEX_NAME, version=1,
        source_sha256=hashlib.sha256(Path(__file__).read_bytes().replace(b"\r\n", b"\n")).hexdigest(),
        engine_sha256=base.index_base.ENGINE_SHA256,
        fixture_xml_sha256=base.index_base.FIXTURE_XML_SHA256,
        vertex_count=55, directed_edge_count=180, street_pairs=84, connector_pairs=6,
        linked_stop_vertices=links, graph_sha256_before=digest, graph_sha256_after=None,
        coverage_before=base.index_base._coverage(original, streets, envelope), coverage_after=coverage,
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
        _require(audit["network_unchanged"], "Three-ride routing changed the six-stop graph.")


def align_request(request, request_class, network, max_rides):
    """Validate the complete bounded request before rebasing its fixed date axis."""
    civil = "2026-10-14T01:00:00"
    _require(type(max_rides) is int and max_rides in (2, 3), "Expected an explicit two- or three-ride limit.")
    _require(type(request) is request_class and request.transport_network is network
             and request.departure == datetime.fromisoformat(civil)
             and str(network.timezone) == "Australia/Melbourne",
             "Unexpected passenger, network or civil date for the three-ride fixture.")
    _require(request.departure_time_window == timedelta(seconds=360)
             and request.max_time == timedelta(seconds=3600)
             and request.max_time_walking == timedelta(seconds=1800)
             and base.base._native_walking(request) == {"max_walk_minutes": 30, "street_time_minutes": 60},
             "Three rides require the declared 60-minute journey and 30-minute walking limits.")
    before = base.native_request_fields(request._regional_task)
    expected = dict(native_date="2026-10-14", from_time=3600, to_time=3960,
        from_lon=.0061, from_lat=.018, to_lon=.0359, to_lat=.018,
        monte_carlo_draws=60, max_trip_duration_minutes=60, max_rides=max_rides,
        suboptimal_minutes=5, walk_speed_mps=1.0, reverse_search=False,
        transit_modes=["BUS"], access_modes=["WALK"], egress_modes=["WALK"])
    _require(_strict_equal(before, expected), "The native three-ride request differs from the fixed contract.")
    return base.clock_base._rebase(request,
        dict(native_date="2026-10-13", from_time=90000, to_time=90360), civil, before)
