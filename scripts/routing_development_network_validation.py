"""Independently bind bounded native observations to prepared source evidence.

Only selected source rows are present in the preparation report. Whole-feed
identity checks therefore bind the source member digest, counts and the
observer's complete native/source comparison; the parent does not pretend to
reconstruct every source ID from an ID-set digest. Unlinked stops and absent
coordinate candidates are valid observations, not verified journey access.
"""
from __future__ import annotations

from collections import Counter
import math
import re


FIXED_FACTOR = 10_000_000
_DIGEST = re.compile(r"[0-9a-f]{64}\Z")
_GROUPS = ("station", "boarding_platforms", "other_descendants")


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _object(value, label):
    _require(type(value) is dict, label + " must be an object.")
    return value


def _array(value, label):
    _require(type(value) is list, label + " must be an array.")
    return value


def _integer(value, label, minimum=0, maximum=2_147_483_647):
    _require(type(value) is int and minimum <= value <= maximum, label + " is outside its integer domain.")
    return value


def _number(value, label, minimum, maximum):
    _require(type(value) in (int, float) and math.isfinite(value)
             and minimum <= value <= maximum, label + " is outside its finite numeric domain.")
    return value


def _json_values(value):
    """Reject non-JSON/nonfinite values even when they are in advisory fields."""
    pending = [value]
    while pending:
        item = pending.pop()
        if type(item) is dict:
            _require(all(type(key) is str for key in item), "Object keys must be strings.")
            pending.extend(item.values())
        elif type(item) is list:
            pending.extend(item)
        elif type(item) is float:
            _require(math.isfinite(item), "Observation contains a nonfinite number.")
        else:
            _require(item is None or type(item) in (str, bool, int), "Observation contains a non-JSON value.")


def _counts(value):
    value = _object(value, "Graph counts")
    _integer(value["vertices"], "Graph vertex count", 1)
    edges = _integer(value["directed_edges"], "Graph directed-edge count", 2)
    _require(edges % 2 == 0, "Native directed edges must be stored in pairs.")
    return value


def _vertex(value, counts):
    value = _object(value, "Linked vertex")
    _integer(value["vertex_index"], "Vertex index", 0, counts["vertices"] - 1)
    for axis, bound in (("latitude", 90), ("longitude", 180)):
        fixed = _integer(value["fixed_" + axis], "Fixed " + axis, -bound * FIXED_FACTOR, bound * FIXED_FACTOR)
        coordinate = _number(value[axis], axis, -bound, bound)
        _require(coordinate == fixed / FIXED_FACTOR, "Vertex fixed and floating coordinates disagree.")
    facts = value["fixed_latitude"], value["fixed_longitude"]
    known = counts["observed_vertices"].setdefault(value["vertex_index"], facts)
    _require(known == facts, "Repeated native vertex observations have contradictory coordinates.")
    return value


def _edge(value, counts):
    value = _object(value, "Native edge")
    _integer(value["edge_index"], "Edge index", 0, counts["directed_edges"] - 1)
    for side in ("from", "to"):
        index = _integer(value[side + "_vertex_index"], "Edge endpoint", 0, counts["vertices"] - 1)
        _require(_vertex(value[side + "_vertex"], counts)["vertex_index"] == index,
                 "Edge endpoint record has the wrong vertex identity.")
    _integer(value["length_mm"], "Edge length")
    _integer(value["osm_way_id"], "OSM way ID", -(2**63), 2**63 - 1)
    for field in ("is_link", "allows_pedestrian", "linkable"):
        _require(type(value[field]) is bool, "Edge flag must be boolean: " + field)
    geometry = _array(value["geometry"], "Edge geometry")
    _require(len(geometry) >= 2, "Edge geometry must retain at least two coordinates.")
    for point in geometry:
        _require(type(point) is list and len(point) == 2, "Edge coordinate must be longitude/latitude.")
        _number(point[0], "Edge longitude", -180, 180)
        _number(point[1], "Edge latitude", -90, 90)
    facts = tuple(value[key] for key in ("from_vertex_index", "to_vertex_index", "length_mm", "osm_way_id",
                                         "is_link", "allows_pedestrian", "linkable")), tuple(map(tuple, geometry))
    known = counts["observed_edges"].setdefault(value["edge_index"], facts)
    _require(known == facts, "Repeated native edge observations have contradictory fields.")
    # Raw reverse-edge orientation is retained; this is not a geometry repair.
    return value


def _route_types(rows, label):
    types = {}
    for row in _array(rows, label + " route inventory"):
        _object(row, label + " route")
        key, code = row["route_id"], row["route_type"]
        _require(type(key) is str and bool(key.strip()) and key not in types,
                 label + " route ID is blank or duplicated.")
        _require(type(code) is str and re.fullmatch(r"[0-9]+", code),
                 label + " route type must be a source code.")
        types[key] = code
    return types


def _route_summary(types, count, histogram, label):
    _require(len(types) == _integer(count, label + " route count"),
             label + " route count disagrees with its inventory.")
    histogram = _object(histogram, label + " route types")
    for amount in histogram.values():
        _integer(amount, label + " route-type count", 1)
    _require(histogram == dict(Counter(types.values())),
             label + " route-type counts disagree with the individual routes.")


def _referenced_routes(train):
    service = train["service"]
    rows = service["route_inventory"]
    declared = _route_types(rows, "Source")
    _route_summary(declared, service["source_route_records"], service["source_route_types"], "Source")
    _require(len(declared) == _integer(train["tables"]["routes.txt"]["rows"], "Source routes.txt rows", 1),
             "Declared routes differ from routes.txt.")
    referenced, active = {}, {}
    total = on_date = 0
    for row in rows:
        key = row["route_id"]
        trips = _integer(row["source_trip_records"], "All-date trips on route")
        chosen = _integer(row["active_trip_records"], "Active trips on route", 0, trips)
        total += trips
        on_date += chosen
        if trips:
            referenced[key] = declared[key]
        if chosen:
            active[key] = declared[key]
    _require(total == _integer(service["source_trip_records"], "Source trips", 1)
             == _integer(train["tables"]["trips.txt"]["rows"], "Source trips.txt rows", 1),
             "Route trip counts disagree with trips.txt.")
    _require(on_date == _integer(service["active_trip_records"], "Active trips", 0, total),
             "Route trip counts disagree with active service.")
    _route_summary(active, service["active_route_records"], service["active_route_types"], "Active")
    return referenced


def _routes(value, train):
    # TransitLayer adds RouteInfo while constructing patterns from the full
    # trip table. A declared route without trips never reaches this step.
    expected = _referenced_routes(train)
    actual = _route_types(value["route_inventory"], "Native")
    _route_summary(actual, value["route_count"], value["route_type_counts"], "Native")
    if expected != actual:
        missing = sorted(expected.keys() - actual.keys())
        extra = sorted(actual.keys() - expected.keys())
        changed = sorted(key for key in expected.keys() & actual.keys() if expected[key] != actual[key])
        raise ValueError(f"Native routes differ from routes referenced by trips across all dates. "
                         f"Missing IDs {missing!r}, extra IDs {extra!r}, type changes {changed!r}.")


def _catalog(value, inputs):
    value = _object(value, "Native catalog")
    train = inputs["train_feed"]
    _require(train["feed_id"] == "2", "The development source must remain feed 2.")
    filename = inputs["staged_inputs"]["gtfs"]["filename"]
    _require(type(filename) is str and filename.endswith(".zip")
             and "/" not in filename and "\\" not in filename, "Invalid staged feed filename.")
    # The currently pinned train input has no feed_info override. A future
    # override needs its source value in the parent contract, not an assumption.
    _require("feed_info.txt" not in train["tables"], "Source feed_info identity requires a separate parent binding.")
    feed_id = filename[:-4]
    _require(bool(feed_id) and value["source_feed_id"] == feed_id
             and value["native_feed_ids"] == [feed_id], "Native feed namespace differs from the staged source.")
    expected_count = _integer(train["stops"]["location_records"], "Source location count", 1)
    _require(train["tables"]["stops.txt"]["rows"] == expected_count, "Source location counts disagree.")
    for field in ("source_stop_count", "native_stop_count", "native_stop_record_count", "native_street_link_count"):
        _require(_integer(value[field], field, 1) == expected_count, "Native/source catalog length differs: " + field)
    members = [member for member in train["members"] if member["name"] == "stops.txt"]
    _require(len(members) == 1, "Prepared stops member is missing or ambiguous.")
    for field in ("source_stops_sha256", "source_stop_ids_sha256", "expected_native_stop_ids_sha256", "native_stop_ids_sha256"):
        _require(type(value[field]) is str and _DIGEST.fullmatch(value[field]) is not None, "Malformed identity digest: " + field)
    _require(value["source_stops_sha256"] == members[0]["sha256"], "Source stops member fingerprint differs.")
    _require(value["expected_native_stop_ids_sha256"] == value["native_stop_ids_sha256"],
             "Native and source-derived scoped-ID inventories disagree.")
    for field in ("native_duplicate_stop_ids", "missing_native_stop_ids", "extra_native_stop_ids", "native_stop_field_mismatches"):
        _require(type(value[field]) is list and value[field] == [], "Native catalog discrepancy: " + field)
    service = train["service"]
    _routes(value, train)
    patterns = _integer(value["trip_pattern_count"], "Native trip-pattern count", 1)
    schedules = _integer(value["trip_schedule_count"], "Native trip-schedule count", 1)
    _require(patterns <= schedules <= service["source_trip_records"], "Native pattern/schedule counts are inconsistent.")
    services = _integer(value["service_count"], "Native service count", 1)
    source_service_bound = sum(train["tables"].get(name, {}).get("rows", 0)
                               for name in ("calendar.txt", "calendar_dates.txt"))
    _require(len(service["active_service_ids"]) <= services <= source_service_bound,
             "Native service count is inconsistent with the source calendars.")
    # The pinned constructor requests OSM_ONLY; GtfsTransferLoader returns
    # before populating TransitLayer's initially empty GTFS transfer map.
    _integer(value["gtfs_transfer_source_count"], "Native GTFS transfer source count", 0, 0)
    return feed_id, expected_count


def _native_record(value, fields, feed_id):
    value = _object(value, "Native source stop record")
    expected = dict(feed_id=feed_id, stop_id=fields["stop_id"], stop_name=fields["stop_name"],
                    parent_station=fields.get("parent_station") or None)
    _require(all(value[key] == wanted for key, wanted in expected.items()), "Native source stop identity fields differ.")
    _require(_integer(value["location_type"], "Native location type", 0, 4)
             == int(fields.get("location_type") or "0"), "Native location type differs from source.")
    for field, axis, bound in (("stop_lat", "latitude", 90), ("stop_lon", "longitude", 180)):
        if value[axis] is not None:
            _number(value[axis], "Native source " + axis, -bound, bound)
        if fields.get(field):
            _require(value[axis] == float(fields[field]), "Native source coordinates differ.")


def _link(value, fields, feed_id, stop_count, counts):
    value = _object(value, "Native stop match")
    stop_index = _integer(value["stop_index"], "Native stop index", 0, stop_count - 1)
    _require(value["scoped_stop_id"] == feed_id + ":" + fields["stop_id"],
             "Native scoped stop identity differs from the complete source ID.")
    _native_record(value["native_source_record"], fields, feed_id)
    index = _integer(value["street_vertex_index"], "Native street vertex index", -1, counts["vertices"] - 1)
    incident_count = _integer(value["incident_edge_count"], "Incident-edge count", 0, counts["directed_edges"])
    edges = _array(value["link_edges"], "Native LINK edges")
    if index == -1:
        _require(value["link_status"] == "unlinked" and value["linked_vertex"] is None
                 and value["linked_vertex_matches_source_coordinates"] is None
                 and incident_count == 0 and edges == [], "Unlinked stop has contradictory link evidence.")
        return stop_index
    _require(value["link_status"] == "linked", "Linked vertex has the wrong link status.")
    position = _vertex(value["linked_vertex"], counts)
    _require(position["vertex_index"] == index, "Linked vertex identity differs from the native stop link.")
    expected_match = None
    if fields.get("stop_lat") and fields.get("stop_lon"):
        expected_match = all(position["fixed_" + axis] == int(float(fields[source]) * FIXED_FACTOR)
                             for source, axis in (("stop_lat", "latitude"), ("stop_lon", "longitude")))
    _require(value["linked_vertex_matches_source_coordinates"] is expected_match,
             "Linked-vertex/source-coordinate comparison is inconsistent.")
    _require(len(edges) <= incident_count, "LINK-edge inventory exceeds all incident edges.")
    seen = set()
    for entry in edges:
        checked = _edge(entry, counts)
        _require(checked["edge_index"] not in seen and checked["is_link"] is True
                 and index in (checked["from_vertex_index"], checked["to_vertex_index"]),
                 "LINK-edge inventory contains a duplicate, non-LINK or nonincident edge.")
        seen.add(checked["edge_index"])
    return stop_index


def _selected(rows, inputs, feed_id, stop_count, counts):
    expected = {}
    for station in inputs["train_feed"]["stations"]:
        for group in _GROUPS:
            for point in [station[group]] if group == "station" else station[group]:
                key = (station["reference_id"], group, point["fields"]["stop_id"])
                _require(key not in expected, "Prepared selected-location inventory has duplicate entries.")
                expected[key] = station, point
    _require(bool(expected), "Prepared selected-location inventory is empty.")
    observed, stop_indices = set(), set()
    for row in _array(rows, "Selected locations"):
        _object(row, "Selected location")
        key = (row["reference_id"], row["inventory_group"], row["source_stop_id"])
        _require(key in expected and key not in observed, "Selected location is extra or duplicated.")
        observed.add(key)
        station, point = expected[key]
        _require(row["role"] == station["role"] and row["source_stop_key"] == point["stop_key"]
                 and row["source_stop_key"] == "2:" + point["fields"]["stop_id"]
                 and row["source_fields"] == point["fields"] and row["input_report_fields_match"] is True,
                 "Selected location differs from the prepared source row or role.")
        matches = _array(row["native_matches"], "Native matches")
        _require(len(matches) == 1, "Selected source location must have exactly one native identity match.")
        index = _link(matches[0], point["fields"], feed_id, stop_count, counts)
        _require(index not in stop_indices, "Different selected locations reuse one native stop index.")
        stop_indices.add(index)
    _require(observed == expected.keys(), "Selected source locations are missing from the observation.")


def _approaches(rows, inputs, counts):
    expected = {point["id"]: point for point in inputs["reference_points"]}
    _require(len(expected) == len(inputs["reference_points"]) == 2, "Expected two distinct provisional approach points.")
    seen = set()
    for row in _array(rows, "Approach observations"):
        _object(row, "Approach observation")
        identifier = row["reference_id"]
        _require(identifier in expected and identifier not in seen, "Approach point is extra or duplicated.")
        seen.add(identifier)
        source = expected[identifier]
        _require(row["role"] == source["role"] and row["street_mode"] == "WALK"
                 and _number(row["radius_meters"], "Lookup radius", 1600, 1600) == 1600,
                 "Approach role or lookup policy differs.")
        for axis, bound in (("latitude", 90), ("longitude", 180)):
            _require(_number(row[axis], "Approach " + axis, -bound, bound) == source[axis],
                     "Approach coordinates differ from the provisional reference.")
        split = row["split"]
        if split is None:
            continue
        _object(split, "Native split")
        edge = _edge(split["edge"], counts)
        index = _integer(split["edge_index"], "Split edge index", 0, counts["directed_edges"] - 1)
        _require(index == edge["edge_index"] and index % 2 == 0, "Split must bind its native forward edge.")
        _integer(split["segment_index"], "Split segment index", 0, len(edge["geometry"]) - 2)
        _number(split["fraction"], "Split fraction", 0, 1)
        for axis, bound in (("latitude", 90), ("longitude", 180)):
            _integer(split["fixed_" + axis], "Split fixed " + axis, -bound * FIXED_FACTOR, bound * FIXED_FACTOR)
        for field in ("distance_to_edge_squared_fixed_degrees", "distance_to_edge_mm", "distance0_mm", "distance1_mm"):
            _integer(split[field], "Split " + field, 0, 2**63 - 1)
        for field, endpoint in (("vertex0", "from_vertex_index"), ("vertex1", "to_vertex_index")):
            _require(_integer(split[field], "Split endpoint", 0, counts["vertices"] - 1) == edge[endpoint],
                     "Split endpoint differs from its native edge.")
    _require(seen == expected.keys(), "An approach observation is missing.")


def validate_observations(observation: dict | None, input_report: dict | None) -> list[str]:
    """Return problems without changing inputs or requiring every stop to link."""
    try:
        observation = _object(observation, "Native observations")
        inputs = _object(input_report, "Prepared input report")
        _json_values(observation)
        _json_values(inputs)
        _require(_integer(observation["schema_version"], "Observation schema", 1, 1) == 1,
                 "Unsupported native observation schema.")
        _require(observation["network_timezone"] == inputs["timezone"] == "Australia/Melbourne"
                 and inputs["train_feed"]["timezone"] == inputs["timezone"], "Native network timezone differs.")
        _require(observation["routing_ready"] is False and observation["spatial_index_correction_applied"] is False
                 and _integer(observation["journeys_computed"], "Journey count", 0, 0) == 0,
                 "Native inspection crossed its no-routing/no-correction boundary.")
        limits = _array(observation["observation_limits"], "Observation limitations")
        _require(bool(limits) and all(type(item) is str and bool(item.strip()) for item in limits),
                 "Observation limitations are missing.")
        before, after = _counts(observation["graph_counts_before"]), _counts(observation["graph_counts_after"])
        _require(before == after and observation["graph_counts_unchanged"] is True,
                 "Native graph counts changed during inspection.")
        counts = dict(vertices=before["vertices"], directed_edges=before["directed_edges"],
                      observed_vertices={}, observed_edges={})
        feed_id, stop_count = _catalog(observation["catalog"], inputs)
        _selected(observation["selected_locations"], inputs, feed_id, stop_count, counts)
        _approaches(observation["approach_points"], inputs, counts)
    except (KeyError, TypeError, ValueError, IndexError, OverflowError, AttributeError) as error:
        return ["Native development observation validation: " + str(error)]
    return []
