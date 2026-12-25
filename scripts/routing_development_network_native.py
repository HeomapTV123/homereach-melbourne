"""Observe a freshly loaded native network without changing links or routing.

The observer compares the complete staged stops table with the native catalog.
Coordinate lookups use the existing spatial index as-is; their results are not
proof of the nearest usable street, station access or an end-to-end journey.
"""
from __future__ import annotations

from collections import Counter, defaultdict
import csv
import hashlib
import io
import json
import math
from pathlib import Path
from zipfile import ZipFile


LINK_RADIUS_METERS = 1600.0
FIXED_FACTOR = 10_000_000


def _runtime_types():
    # The explicit worker has already started and verified the pinned JVM.
    from com.conveyal.r5.profile import StreetMode
    from com.conveyal.r5.streets import EdgeStore
    return StreetMode.WALK, EdgeStore.EdgeFlag


def _id_digest(values):
    data = json.dumps(sorted(values), ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def _number(value):
    if value is None or value == "":
        return None
    result = float(value)
    return result if math.isfinite(result) else None


def _text(value):
    return None if value is None else str(value)


def _source(path):
    with ZipFile(path) as archive:
        if archive.namelist().count("stops.txt") != 1:
            raise ValueError("Native inspection requires a unique complete stops.txt member.")
        data = archive.read("stops.txt")
        rows = list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True))
        stops = {}
        for row in rows:
            identifier = row.get("stop_id")
            if not identifier or identifier in stops:
                raise ValueError("Native inspection requires unique nonempty source stop IDs.")
            stops[identifier] = row
        feed_id = path.name[:-4] if path.name.endswith(".zip") else path.name
        if "feed_info.txt" in archive.namelist():
            info = list(csv.DictReader(io.StringIO(archive.read("feed_info.txt").decode("utf-8-sig"))))
            declared = [row["feed_id"] for row in info if row.get("feed_id")]
            if len(set(declared)) > 1:
                raise ValueError("Source feed_info declares ambiguous feed IDs.")
            if declared:
                feed_id = declared[0]
    return stops, feed_id, hashlib.sha256(data).hexdigest()


def _expected_record(row, feed_id):
    return dict(feed_id=feed_id, stop_id=row["stop_id"], stop_name=row.get("stop_name"),
                location_type=int(row.get("location_type") or 0),
                parent_station=row.get("parent_station") or None,
                latitude=_number(row.get("stop_lat")), longitude=_number(row.get("stop_lon")))


def _native_record(stop):
    return dict(feed_id=_text(stop.feed_id), stop_id=_text(stop.stop_id), stop_name=_text(stop.stop_name),
                location_type=int(stop.location_type), parent_station=_text(stop.parent_station) or None,
                latitude=_number(stop.stop_lat), longitude=_number(stop.stop_lon))


def _graph_counts(layer):
    return dict(vertices=int(layer.vertexStore.getVertexCount()), directed_edges=int(layer.edgeStore.nEdges()))


def _vertex(layer, index):
    cursor = layer.vertexStore.getCursor(index)
    latitude, longitude = int(cursor.getFixedLat()), int(cursor.getFixedLon())
    return dict(vertex_index=index, fixed_latitude=latitude, fixed_longitude=longitude,
                latitude=latitude / FIXED_FACTOR, longitude=longitude / FIXED_FACTOR)


def _edge(layer, index, flags):
    edge = layer.edgeStore.getCursor(index)
    first, last = int(edge.getFromVertex()), int(edge.getToVertex())
    return dict(edge_index=index, from_vertex_index=first, to_vertex_index=last,
                from_vertex=_vertex(layer, first), to_vertex=_vertex(layer, last),
                length_mm=int(edge.getLengthMm()), osm_way_id=int(edge.getOSMID()),
                is_link=bool(edge.getFlag(flags.LINK)),
                allows_pedestrian=bool(edge.getFlag(flags.ALLOWS_PEDESTRIAN)),
                linkable=bool(edge.getFlag(flags.LINKABLE)),
                geometry=[[_number(point.x), _number(point.y)] for point in edge.getGeometry().getCoordinates()])


def _linked_location(layer, transit, index, scoped, source, native_record, flags, vertex_count):
    vertex = int(transit.streetVertexForStop.get(index)) if index < transit.streetVertexForStop.size() else None
    status = "unlinked" if vertex == -1 else "invalid_index"
    result = dict(stop_index=index, scoped_stop_id=scoped, native_source_record=native_record,
                  street_vertex_index=vertex, link_status=status, linked_vertex=None,
                  linked_vertex_matches_source_coordinates=None, incident_edge_count=0, link_edges=[])
    if vertex is None or not 0 <= vertex < vertex_count:
        return result
    result["link_status"] = "linked"
    result["linked_vertex"] = position = _vertex(layer, vertex)
    if source is not None:
        lat, lon = _number(source.get("stop_lat")), _number(source.get("stop_lon"))
        if lat is not None and lon is not None:
            # Java VertexStore multiplies a double then truncates toward zero.
            result["linked_vertex_matches_source_coordinates"] = (
                position["fixed_latitude"] == int(lat * FIXED_FACTOR)
                and position["fixed_longitude"] == int(lon * FIXED_FACTOR))
    incident = sorted({int(edge) for edges in (layer.incomingEdges.get(vertex), layer.outgoingEdges.get(vertex))
                       for edge in edges.toArray()})
    result["incident_edge_count"] = len(incident)
    for edge_index in incident:
        if layer.edgeStore.getCursor(edge_index).getFlag(flags.LINK):
            result["link_edges"].append(_edge(layer, edge_index, flags))
    return result


def _split(layer, split, flags):
    if split is None:
        return None
    return dict(edge_index=int(split.edge), segment_index=int(split.seg), fraction=_number(split.frac),
                fixed_longitude=int(split.fixedLon), fixed_latitude=int(split.fixedLat),
                distance_to_edge_squared_fixed_degrees=int(split.distanceToEdge_squaredFixedDegrees),
                distance_to_edge_mm=int(split.distanceToEdge_mm), distance0_mm=int(split.distance0_mm),
                distance1_mm=int(split.distance1_mm), vertex0=int(split.vertex0), vertex1=int(split.vertex1),
                edge=_edge(layer, int(split.edge), flags))


def _catalog(transit, sources, feed_id, source_hash, native_ids, native_records):
    expected = {feed_id + ":" + identifier: identifier for identifier in sources}
    mismatches = []
    for index, scoped in enumerate(native_ids):
        source_id = expected.get(scoped)
        if source_id is None:
            continue  # Already retained in extra_native_stop_ids.
        wanted = _expected_record(sources[source_id], feed_id)
        actual = native_records[index] if index < len(native_records) else None
        fields = ({key: {"source": value, "native": actual[key]} for key, value in wanted.items()
                   if actual[key] != value} if actual is not None else
                  {"record": {"source": "available", "native": None}})
        if fields:
            mismatches.append(dict(stop_index=index, scoped_stop_id=scoped, source_stop_id=source_id, fields=fields))
    frequencies = Counter(native_ids)
    # RouteInfo retains unscoped GTFS IDs. Keep list order and duplicates so
    # the parent can reject collisions, including IDs with embedded colons.
    routes = [dict(route_id=_text(route.route_id), route_type=str(int(route.route_type)))
              for route in transit.routes]
    return dict(source_feed_id=feed_id, native_feed_ids=sorted(str(key) for key in transit.feedChecksums.keySet()),
                source_stop_count=len(sources), native_stop_count=len(native_ids),
                native_stop_record_count=len(native_records), native_street_link_count=int(transit.streetVertexForStop.size()),
                source_stops_sha256=source_hash, source_stop_ids_sha256=_id_digest(sources),
                expected_native_stop_ids_sha256=_id_digest(expected), native_stop_ids_sha256=_id_digest(native_ids),
                native_duplicate_stop_ids=sorted(key for key, count in frequencies.items() if count > 1),
                missing_native_stop_ids=sorted(set(expected) - set(native_ids)),
                extra_native_stop_ids=sorted(set(native_ids) - set(expected)), native_stop_field_mismatches=mismatches,
                route_count=len(routes), route_inventory=routes, trip_pattern_count=len(transit.tripPatterns),
                trip_schedule_count=sum(len(pattern.tripSchedules) for pattern in transit.tripPatterns),
                service_count=len(transit.services),
                route_type_counts=dict(sorted(Counter(route["route_type"] for route in routes).items())),
                gtfs_transfer_source_count=int(transit.gtfsTransfers.size()))


def observe_network(network, input_report: dict, *, gtfs_path: Path) -> dict:
    """Return raw native observations; missing/duplicate/unlinked results survive.

    ``network`` must be freshly built from the complete staged inputs using the
    pinned unmodified constructor. In particular, stopForIndex is transient and
    a deserialized cache cannot supply the original native Stop records.
    The parent validates this JSON structure and preserves all unsuccessful
    observations. This function does not certify physical or routing access.
    """
    sources, feed_id, source_hash = _source(Path(gtfs_path))
    layer, transit = network.street_layer._street_layer, network.transit_layer._transit_layer
    mode, flags = _runtime_types()
    before = _graph_counts(layer)
    native_ids = [str(value) for value in transit.stopIdForIndex]
    native_records = [] if transit.stopForIndex is None else [_native_record(stop) for stop in transit.stopForIndex]
    index_for_id = defaultdict(list)
    for index, scoped in enumerate(native_ids):
        index_for_id[scoped].append(index)
    result = dict(schema_version=1, network_timezone=str(network.timezone),
                  catalog=_catalog(transit, sources, feed_id, source_hash, native_ids, native_records),
                  selected_locations=[], approach_points=[], graph_counts_before=before,
                  spatial_index_correction_applied=False, journeys_computed=0, routing_ready=False,
                  identity_hash_encoding="SHA256 of compact UTF-8 JSON sorted ID array; ensure_ascii=false; duplicates retained",
                  observation_limits=[
                      "Existing native spatial index is observed without repair; nearest or complete candidate coverage is unverified.",
                      "Native LINK edges are geometric engine connectors, not validated station access paths.",
                      "Before/after graph counts do not prove that every stored graph value is unchanged.",
                      "This observation pass performs no street routing, transit search, journey, public-access or accessibility verification.",
                      "Full source/native location identity accounting does not revalidate full native timetable semantics.",
                  ])
    for station in input_report["train_feed"]["stations"]:
        groups = [("station", [station["station"]]), ("boarding_platforms", station["boarding_platforms"]),
                  ("other_descendants", station["other_descendants"])]
        for group, records in groups:
            for record in records:
                identifier = record["fields"]["stop_id"]
                source = sources.get(identifier)
                scoped = feed_id + ":" + identifier
                matches = [_linked_location(layer, transit, index, scoped, source,
                                            native_records[index] if index < len(native_records) else None,
                                            flags, before["vertices"]) for index in index_for_id.get(scoped, [])]
                result["selected_locations"].append(dict(
                    reference_id=station["reference_id"], role=station["role"], inventory_group=group,
                    source_stop_id=identifier, source_stop_key=record["stop_key"], source_fields=source,
                    input_report_fields_match=source == record["fields"], native_matches=matches))
    for point in input_report["reference_points"]:
        split = layer.findSplit(float(point["latitude"]), float(point["longitude"]), LINK_RADIUS_METERS, mode)
        result["approach_points"].append(dict(
            reference_id=point["id"], role=point["role"], latitude=point["latitude"], longitude=point["longitude"],
            radius_meters=LINK_RADIUS_METERS, street_mode="WALK", split=_split(layer, split, flags)))
    result["graph_counts_after"] = _graph_counts(layer)
    result["graph_counts_unchanged"] = result["graph_counts_after"] == before
    return result
