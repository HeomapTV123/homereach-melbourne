"""Read-only native observations retain source identities and unresolved links."""
from __future__ import annotations

import csv
import hashlib
import importlib
import io
import json
from pathlib import Path
from types import SimpleNamespace as Box
from zipfile import ZipFile

import pytest


class NativeList(list):
    """java.util.List supports JPype's Python collection protocol."""

    def get(self, index):
        return self[index]

    def size(self):
        return len(self)


class TroveList:
    """TIntArrayList has explicit methods, not Python len/iteration/indexing."""

    def __init__(self, values):
        self._values = list(values)

    def get(self, index):
        return self._values[index]

    def set(self, index, value):
        previous = self._values[index]
        self._values[index] = value
        return previous

    def size(self):
        return len(self._values)

    def toArray(self):
        return tuple(self._values)


class NativeMap(dict):
    def keySet(self):
        return list(self)

    def size(self):
        return len(self)


class Vertex:
    def __init__(self, lon, lat):
        self.lon, self.lat = int(lon * 10_000_000), int(lat * 10_000_000)

    def getFixedLon(self):
        return self.lon

    def getFixedLat(self):
        return self.lat


class Edge:
    def __init__(self, first, last, *, link, length=1200):
        self.first, self.last, self.link, self.length = first, last, link, length

    def getFromVertex(self):
        return self.first

    def getToVertex(self):
        return self.last

    def getLengthMm(self):
        return self.length

    def getOSMID(self):
        return -1 if self.link else 123

    def getFlag(self, flag):
        return {"LINK": self.link, "LINKABLE": not self.link, "ALLOWS_PEDESTRIAN": True}[flag]

    def getGeometry(self):
        return Box(getCoordinates=lambda: [Box(x=144.9, y=-37.8), Box(x=144.9001, y=-37.8)])


@pytest.fixture
def observer(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    module = importlib.import_module("routing_development_network_native")
    flags = Box(LINK="LINK", LINKABLE="LINKABLE", ALLOWS_PEDESTRIAN="ALLOWS_PEDESTRIAN")
    monkeypatch.setattr(module, "_runtime_types", lambda: ("native-walk", flags))
    return module


def case(tmp_path, *, feed_id=None):
    rows = [
        dict(stop_id="vic:rail:FSY", stop_name="Station", stop_lat="-37.8", stop_lon="144.9", location_type="1", parent_station=""),
        dict(stop_id="P:1", stop_name="Platform", stop_lat="-37.8", stop_lon="144.9001", location_type="", parent_station="vic:rail:FSY"),
        dict(stop_id="NO:LINK", stop_name="Entrance", stop_lat="-37.81", stop_lon="144.91", location_type="2", parent_station="vic:rail:FSY"),
        dict(stop_id="OTHER:STOP", stop_name="Elsewhere", stop_lat="-37.82", stop_lon="144.92", location_type="0", parent_station=""),
    ]
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    source = stream.getvalue().encode()
    path = tmp_path / "train.gtfs.zip"
    with ZipFile(path, "w") as archive:
        archive.writestr("stops.txt", source)
        if feed_id:
            archive.writestr("feed_info.txt", "feed_id\n" + feed_id + "\n")
    namespace = feed_id or "train.gtfs"
    stops = NativeList(Box(feed_id=namespace, stop_id=row["stop_id"], stop_name=row["stop_name"],
                           location_type=int(row["location_type"] or 0), parent_station=row["parent_station"] or None,
                           stop_lat=float(row["stop_lat"]), stop_lon=float(row["stop_lon"])) for row in rows)
    vertices = [Vertex(144.9, -37.8), Vertex(144.9001, -37.8), Vertex(144.92, -37.82)]
    edges = [Edge(0, 1, link=True), Edge(1, 0, link=True), Edge(1, 2, link=False), Edge(2, 1, link=False)]
    split = Box(edge=2, seg=0, frac=0.25, fixedLon=1449001000, fixedLat=-378000000,
                distanceToEdge_squaredFixedDegrees=17, distanceToEdge_mm=12,
                distance0_mm=300, distance1_mm=900, vertex0=1, vertex1=2)
    calls = []
    def find_split(*args):
        calls.append(args)
        return split
    layer = Box(vertexStore=Box(getVertexCount=lambda: len(vertices), getCursor=lambda i: vertices[i]),
                edgeStore=Box(nEdges=lambda: len(edges), getCursor=lambda i: edges[i]),
                outgoingEdges=NativeList([TroveList([0]), TroveList([1, 2]), TroveList([3])]),
                incomingEdges=NativeList([TroveList([1]), TroveList([0, 3]), TroveList([2])]),
                findSplit=find_split)
    transit = Box(stopIdForIndex=NativeList(namespace + ":" + row["stop_id"] for row in rows),
                  stopForIndex=stops, streetVertexForStop=TroveList([0, 1, -1, 2]),
                  feedChecksums=NativeMap({namespace: 456}), routes=NativeList([Box(route_id="rail:01", route_type=400)]),
                  tripPatterns=NativeList([Box(tripSchedules=NativeList([Box()]))]), services=NativeList([Box()]),
                  gtfsTransfers=NativeMap())
    network = Box(street_layer=Box(_street_layer=layer), transit_layer=Box(_transit_layer=transit), timezone="Australia/Melbourne")
    def record(row):
        return {"stop_key": "2:" + row["stop_id"], "fields": row.copy(),
                "latitude": float(row["stop_lat"]), "longitude": float(row["stop_lon"])}
    report = {"train_feed": {"stations": [{"reference_id": "origin", "role": "origin", "station": record(rows[0]),
                                          "boarding_platforms": [record(rows[1])], "other_descendants": [record(rows[2])]}]},
              "reference_points": [{"id": "origin", "role": "origin", "latitude": -37.8, "longitude": 144.9}]}
    return Box(path=path, source=source, rows=rows, network=network, report=report,
               transit=transit, layer=layer, vertices=vertices, edges=edges, calls=calls)


def inspect(observer, fixture):
    original = fixture.path.read_bytes()
    result = observer.observe_network(fixture.network, fixture.report, gtfs_path=fixture.path)
    assert fixture.path.read_bytes() == original
    json.dumps(result, allow_nan=False)
    return result


def test_complete_catalog_and_embedded_colons_are_preserved(observer, tmp_path):
    f = case(tmp_path)
    result = inspect(observer, f)
    catalog = result["catalog"]
    assert catalog["source_stop_count"] == catalog["native_stop_count"] == 4
    assert catalog["source_feed_id"] == "train.gtfs"
    assert catalog["native_feed_ids"] == ["train.gtfs"]
    assert catalog["source_stops_sha256"] == hashlib.sha256(f.source).hexdigest()
    for key in ("native_duplicate_stop_ids", "missing_native_stop_ids", "extra_native_stop_ids", "native_stop_field_mismatches"):
        assert catalog[key] == []
    station = result["selected_locations"][0]
    assert station["source_stop_id"] == "vic:rail:FSY"
    assert station["native_matches"][0]["scoped_stop_id"] == "train.gtfs:vic:rail:FSY"
    assert all(row["input_report_fields_match"] for row in result["selected_locations"])
    assert f.calls == [(-37.8, 144.9, 1600.0, "native-walk")]
    assert result["graph_counts_before"] == result["graph_counts_after"] == {"vertices": 3, "directed_edges": 4}
    assert result["routing_ready"] is False and result["journeys_computed"] == 0


def test_native_route_inventory_retains_raw_ids_duplicates_and_types(observer, tmp_path):
    f = case(tmp_path)
    f.transit.routes.extend([Box(route_id="bus:01", route_type=3), Box(route_id="rail:01", route_type=400)])
    catalog = inspect(observer, f)["catalog"]
    assert catalog["route_inventory"] == [
        {"route_id": "rail:01", "route_type": "400"},
        {"route_id": "bus:01", "route_type": "3"},
        {"route_id": "rail:01", "route_type": "400"},
    ]
    assert catalog["route_type_counts"] == {"3": 1, "400": 2}


def test_unlinked_and_no_approach_candidate_remain_observations(observer, tmp_path):
    f = case(tmp_path)
    f.layer.findSplit = lambda *args: None
    result = inspect(observer, f)
    unlinked = result["selected_locations"][2]["native_matches"][0]
    assert unlinked["street_vertex_index"] == -1 and unlinked["link_status"] == "unlinked"
    assert unlinked["linked_vertex"] is None and unlinked["link_edges"] == []
    assert result["approach_points"][0]["split"] is None


def test_global_missing_extra_and_duplicate_ids_are_not_hidden(observer, tmp_path):
    f = case(tmp_path)
    f.transit.stopIdForIndex[:] = ["train.gtfs:vic:rail:FSY", "train.gtfs:P:1", "train.gtfs:P:1", "alien:OTHER:STOP"]
    result = inspect(observer, f)
    catalog = result["catalog"]
    assert catalog["native_duplicate_stop_ids"] == ["train.gtfs:P:1"]
    assert catalog["missing_native_stop_ids"] == ["train.gtfs:NO:LINK", "train.gtfs:OTHER:STOP"]
    assert catalog["extra_native_stop_ids"] == ["alien:OTHER:STOP"]
    assert len(result["selected_locations"][1]["native_matches"]) == 2
    assert result["selected_locations"][2]["native_matches"] == []


def test_declared_feed_namespace_is_independent_of_filename(observer, tmp_path):
    f = case(tmp_path, feed_id="operator:feed")
    result = inspect(observer, f)
    assert result["catalog"]["source_feed_id"] == "operator:feed"
    assert result["selected_locations"][0]["native_matches"][0]["scoped_stop_id"] == "operator:feed:vic:rail:FSY"
    assert result["catalog"]["missing_native_stop_ids"] == []


def test_fields_of_unselected_native_locations_are_checked(observer, tmp_path):
    f = case(tmp_path)
    f.transit.stopForIndex[3].stop_lat = -35.0
    result = inspect(observer, f)
    mismatch = result["catalog"]["native_stop_field_mismatches"]
    assert len(mismatch) == 1 and mismatch[0]["source_stop_id"] == "OTHER:STOP"
    assert mismatch[0]["fields"]["latitude"] == {"source": -37.82, "native": -35.0}


def test_input_report_fields_do_not_replace_staged_source(observer, tmp_path):
    f = case(tmp_path)
    f.report["train_feed"]["stations"][0]["station"]["fields"]["stop_name"] = "Different"
    result = inspect(observer, f)
    station = result["selected_locations"][0]
    assert station["input_report_fields_match"] is False
    assert station["source_fields"]["stop_name"] == "Station"


def test_link_edges_and_split_fields_are_recorded_without_repair(observer, tmp_path):
    f = case(tmp_path)
    result = inspect(observer, f)
    matched = result["selected_locations"][1]["native_matches"][0]
    assert matched["linked_vertex_matches_source_coordinates"] is True
    assert matched["incident_edge_count"] == 4
    assert [e["edge_index"] for e in matched["link_edges"]] == [0, 1]
    assert all(e["is_link"] and e["length_mm"] == 1200 and not e["linkable"] for e in matched["link_edges"])
    split = result["approach_points"][0]["split"]
    assert split["edge_index"] == 2 and split["distance_to_edge_mm"] == 12
    assert split["distance0_mm"] == 300 and split["distance1_mm"] == 900
    assert split["fraction"] == 0.25 and split["edge"]["osm_way_id"] == 123


def test_changed_graph_counts_are_reported(observer, tmp_path):
    f = case(tmp_path)
    def change(*args):
        f.vertices.append(Vertex(144.9, -37.9))
        return None
    f.layer.findSplit = change
    result = inspect(observer, f)
    assert result["graph_counts_before"]["vertices"] == 3
    assert result["graph_counts_after"]["vertices"] == 4
    assert result["graph_counts_unchanged"] is False


@pytest.mark.parametrize("vertex", [-2, 99])
def test_invalid_link_indices_are_preserved_without_cursor_reads(observer, tmp_path, vertex):
    f = case(tmp_path)
    f.transit.streetVertexForStop.set(1, vertex)
    result = inspect(observer, f)
    matched = result["selected_locations"][1]["native_matches"][0]
    assert matched["link_status"] == "invalid_index"
    assert matched["street_vertex_index"] == vertex and matched["linked_vertex"] is None


def test_missing_transient_records_are_exposed(observer, tmp_path):
    f = case(tmp_path)
    f.transit.stopForIndex = None
    result = inspect(observer, f)
    assert result["catalog"]["native_stop_record_count"] == 0
    assert len(result["catalog"]["native_stop_field_mismatches"]) == 4
    assert result["selected_locations"][0]["native_matches"][0]["native_source_record"] is None
