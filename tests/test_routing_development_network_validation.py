"""Independent source bindings and bounded native inspection observations."""
from copy import deepcopy
import hashlib
import importlib.util
import json
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def validate():
    path = ROOT / "scripts/routing_development_network_validation.py"
    spec = importlib.util.spec_from_file_location("development_network_validation_under_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.validate_observations


def test_missing_schema_is_rejected(validate):
    assert validate({}, {})
    assert validate(None, {})


def digest(values):
    return hashlib.sha256(json.dumps(sorted(values), ensure_ascii=False,
                                     separators=(",", ":")).encode()).hexdigest()


def vertex(index, latitude=-378016000, longitude=1449020000):
    return dict(vertex_index=index, fixed_latitude=latitude, fixed_longitude=longitude,
                latitude=latitude / 10_000_000, longitude=longitude / 10_000_000)


def edge(index=0, first=None, last=None, *, link=True):
    first, last = first or vertex(0), last or vertex(2, -378016100, 1449020100)
    return dict(edge_index=index, from_vertex_index=first["vertex_index"],
                to_vertex_index=last["vertex_index"], from_vertex=deepcopy(first),
                to_vertex=deepcopy(last), length_mm=1000, osm_way_id=-1 if link else 123,
                is_link=link, allows_pedestrian=True, linkable=not link,
                geometry=[[first["longitude"], first["latitude"]],
                          [last["longitude"], last["latitude"]]])


@pytest.fixture
def evidence():
    def source(identifier, name, kind, parent, destination=False):
        fields = dict(stop_id=identifier, stop_name=name, location_type=kind,
                      parent_station=parent, stop_lat="-37.81830004" if destination else "-37.80160004",
                      stop_lon="144.96700004" if destination else "144.90200004",
                      platform_code="", wheelchair_boarding="")
        return dict(stop_key="2:" + identifier, fields=fields,
                    latitude=float(fields["stop_lat"]), longitude=float(fields["stop_lon"]))

    first, last = "vic:rail:FSY", "vic:rail:FSS"
    stations = [
        dict(reference_id="origin", role="origin", station=source(first, "First", "1", ""),
             boarding_platforms=[source(first + ":1", "First platform", "", first),
                                 source(first + ":unserved", "Unused", "0", first)],
             other_descendants=[source(first + ":gate", "Gate", "2", first)]),
        dict(reference_id="destination", role="destination", station=source(last, "Last", "1", "", True),
             boarding_platforms=[source(last + ":1", "Last platform", "0", last, True)],
             other_descendants=[]),
    ]
    references = [dict(id="origin", role="origin", latitude=-37.8019695, longitude=144.9018732),
                  dict(id="destination", role="destination", latitude=-37.8177265, longitude=144.9671961)]
    rows = []
    for station in stations:
        for group in ("station", "boarding_platforms", "other_descendants"):
            for point in [station[group]] if group == "station" else station[group]:
                rows.append((station, group, point))
    ids = [row[2]["fields"]["stop_id"] for row in rows] + ["unselected:outside"]
    stops_digest = hashlib.sha256(b"independent complete source stop member").hexdigest()
    input_report = dict(service_date="2026-10-13", timezone="Australia/Melbourne", reference_points=references,
        staged_inputs=dict(gtfs=dict(filename="train.gtfs.zip")),
        train_feed=dict(feed_id="2", timezone="Australia/Melbourne", stations=stations,
            members=[dict(name="stops.txt", sha256=stops_digest)],
            stops=dict(location_records=len(ids)),
            tables={"stops.txt": dict(rows=len(ids)), "calendar.txt": dict(rows=2),
                    "calendar_dates.txt": dict(rows=1), "transfers.txt": dict(rows=3),
                    "routes.txt": dict(rows=1), "trips.txt": dict(rows=4)},
            service=dict(source_route_records=1, source_route_types={"400": 1},
                         active_route_records=1, active_route_types={"400": 1}, active_trip_records=2,
                         route_inventory=[dict(route_id="rail:01", route_type="400",
                                               source_trip_records=4, active_trip_records=2)],
                         source_trip_records=4, active_service_ids=["weekday"]),
            stop_times=dict(selected_platforms=[dict(stop_id=first + ":unserved", active_row_records=0)])))
    observation = dict(schema_version=1, network_timezone="Australia/Melbourne",
        catalog=dict(source_feed_id="train.gtfs", native_feed_ids=["train.gtfs"],
            source_stop_count=len(ids), native_stop_count=len(ids), native_stop_record_count=len(ids),
            native_street_link_count=len(ids),
            source_stops_sha256=stops_digest, source_stop_ids_sha256=digest(ids),
            expected_native_stop_ids_sha256=digest("train.gtfs:" + identifier for identifier in ids),
            native_stop_ids_sha256=digest("train.gtfs:" + identifier for identifier in ids),
            native_duplicate_stop_ids=[], missing_native_stop_ids=[], extra_native_stop_ids=[],
            native_stop_field_mismatches=[], route_count=1, trip_pattern_count=1,
            trip_schedule_count=3, service_count=2, route_type_counts={"400": 1},
            route_inventory=[dict(route_id="rail:01", route_type="400")], gtfs_transfer_source_count=0),
        selected_locations=[], approach_points=[], graph_counts_before=dict(vertices=6, directed_edges=8),
        graph_counts_after=dict(vertices=6, directed_edges=8), graph_counts_unchanged=True,
        spatial_index_correction_applied=False, journeys_computed=0, routing_ready=False,
        observation_limits=["Link presence does not establish public access or a usable journey."])
    for index, (station, group, point) in enumerate(rows):
        fields = point["fields"]
        linked = group != "other_descendants"
        destination = station["role"] == "destination"
        linked_vertex = vertex(1, -378183000, 1449670000) if destination else vertex(0)
        observation["selected_locations"].append(dict(reference_id=station["reference_id"],
            role=station["role"], inventory_group=group, source_stop_id=fields["stop_id"],
            source_stop_key=point["stop_key"], source_fields=deepcopy(fields), input_report_fields_match=True,
            native_matches=[dict(stop_index=index, scoped_stop_id="train.gtfs:" + fields["stop_id"],
                native_source_record=dict(feed_id="train.gtfs", stop_id=fields["stop_id"],
                    stop_name=fields["stop_name"], location_type=int(fields["location_type"] or "0"),
                    parent_station=fields["parent_station"] or None,
                    latitude=point["latitude"], longitude=point["longitude"]),
                street_vertex_index=linked_vertex["vertex_index"] if linked else -1,
                link_status="linked" if linked else "unlinked",
                linked_vertex=linked_vertex if linked else None,
                linked_vertex_matches_source_coordinates=True if linked else None,
                incident_edge_count=1 if linked else 0,
                link_edges=[edge(index=2 if destination else 0, first=linked_vertex)] if linked else [])]))
    for point in references:
        observation["approach_points"].append(dict(reference_id=point["id"], role=point["role"],
            latitude=point["latitude"], longitude=point["longitude"], radius_meters=1600,
            street_mode="WALK", split=None))
    return observation, input_report


def test_colon_ids_unserved_shared_vertices_unlinked_and_no_split_are_valid(validate, evidence):
    observation, inputs = evidence
    before = deepcopy(evidence)
    assert validate(observation, inputs) == []
    assert evidence == before


@pytest.fixture
def mixed_routes(evidence):
    observation, inputs = evidence
    train = inputs["train_feed"]
    service = train["service"]
    train["tables"]["routes.txt"]["rows"] = 3
    service.update(source_route_records=3, source_route_types={"400": 2, "3": 1})
    service["route_inventory"][0]["source_trip_records"] = 3
    service["route_inventory"].extend([
        dict(route_id="other:01", route_type="3", source_trip_records=1, active_trip_records=0),
        dict(route_id="unused:01", route_type="400", source_trip_records=0, active_trip_records=0),
    ])
    catalog = observation["catalog"]
    catalog.update(route_count=2, route_type_counts={"400": 1, "3": 1}, trip_pattern_count=2)
    catalog["route_inventory"].insert(0, dict(route_id="other:01", route_type="3"))
    return observation, inputs


def test_unreferenced_route_can_be_absent_but_other_dates_must_be_kept(validate, mixed_routes):
    observation, inputs = mixed_routes
    assert validate(observation, inputs) == []
    catalog = observation["catalog"]
    catalog["route_inventory"].pop(0)
    catalog.update(route_count=1, route_type_counts={"400": 1})
    assert validate(observation, inputs)


def test_equal_counts_and_histograms_cannot_hide_wrong_route_ids_or_types(validate, mixed_routes):
    observation, inputs = mixed_routes
    routes = observation["catalog"]["route_inventory"]
    routes[1]["route_id"] = "unused:01"
    assert validate(observation, inputs)
    routes[1]["route_id"] = "rail:01"
    routes[0]["route_type"], routes[1]["route_type"] = "400", "3"
    assert validate(observation, inputs)


@pytest.mark.parametrize("problem", [
    "duplicate_native", "duplicate_source", "missing_native_inventory", "missing_source_inventory",
    "extra_unused", "invalid_active", "bool_count", "wrong_total", "wrong_histogram", "wrong_table_count",
])
def test_route_evidence_fails_closed(validate, mixed_routes, problem):
    observation, inputs = mixed_routes
    train, native = inputs["train_feed"], observation["catalog"]
    service = train["service"]
    source = service["route_inventory"]
    if problem == "duplicate_native":
        native["route_inventory"][0]["route_id"] = "rail:01"
    elif problem == "duplicate_source":
        source[2]["route_id"] = "rail:01"
    elif problem == "missing_native_inventory":
        del native["route_inventory"]
    elif problem == "missing_source_inventory":
        del service["route_inventory"]
    elif problem == "extra_unused":
        native["route_inventory"].append(dict(route_id="unused:01", route_type="400"))
        native.update(route_count=3, route_type_counts={"400": 2, "3": 1})
    elif problem == "invalid_active":
        source[2]["active_trip_records"] = 1
    elif problem == "bool_count":
        source[1]["source_trip_records"] = True
    elif problem == "wrong_total":
        source[0]["source_trip_records"] = 4
    elif problem == "wrong_histogram":
        service["source_route_types"] = {"400": 3}
    elif problem == "wrong_table_count":
        train["tables"]["routes.txt"]["rows"] = 4
    assert validate(observation, inputs)


def test_missing_route_ids_do_not_pass_even_when_counts_match(validate, evidence):
    observation, inputs = evidence
    del observation["catalog"]["route_inventory"]
    assert validate(observation, inputs)


def test_native_schedule_retention_is_observed_not_forced_to_equal_source_trips(validate, evidence):
    observation, inputs = evidence
    assert observation["catalog"]["trip_schedule_count"] != inputs["train_feed"]["service"]["source_trip_records"]
    assert validate(observation, inputs) == []


@pytest.mark.parametrize("field,value", [
    ("network_timezone", "UTC"), ("schema_version", True), ("routing_ready", True),
    ("journeys_computed", 1), ("spatial_index_correction_applied", True),
    ("graph_counts_unchanged", False), ("observation_limits", []),
])
def test_scope_and_runtime_claims_are_checked(validate, evidence, field, value):
    observation, inputs = evidence
    observation[field] = value
    assert validate(observation, inputs)


@pytest.mark.parametrize("field,value", [
    ("source_feed_id", "2"), ("native_feed_ids", ["different"]),
    ("source_stop_count", 1), ("native_stop_count", 1), ("native_stop_record_count", 1), ("native_street_link_count", 1),
    ("source_stops_sha256", "0" * 64), ("source_stop_ids_sha256", "not a digest"),
    ("expected_native_stop_ids_sha256", "0" * 64), ("native_stop_ids_sha256", "0" * 64),
    ("native_duplicate_stop_ids", ["train.gtfs:vic:rail:FSY"]),
    ("missing_native_stop_ids", ["train.gtfs:vic:rail:FSY"]),
    ("extra_native_stop_ids", ["train.gtfs:unknown"]),
    ("native_stop_field_mismatches", [dict(stop_id="vic:rail:FSY")]),
    ("route_count", True), ("route_type_counts", {"3": 1}),
    ("trip_pattern_count", -1), ("trip_schedule_count", True),
    ("service_count", 0), ("gtfs_transfer_source_count", 4), ("gtfs_transfer_source_count", 1),
])
def test_catalog_source_bindings_and_consistency(validate, evidence, field, value):
    observation, inputs = evidence
    observation["catalog"][field] = value
    assert validate(observation, inputs)


@pytest.mark.parametrize("change", ["missing", "extra", "duplicate", "wrong_group", "wrong_role", "wrong_source", "false_match"])
def test_selected_source_inventory_is_exact(validate, evidence, change):
    observation, inputs = evidence
    rows = observation["selected_locations"]
    if change == "missing": rows.pop()
    elif change == "extra": rows.append(deepcopy(rows[0]) | {"source_stop_id": "another"})
    elif change == "duplicate": rows[-1] = deepcopy(rows[0])
    elif change == "wrong_group": rows[0]["inventory_group"] = "boarding_platforms"
    elif change == "wrong_role": rows[0]["role"] = "destination"
    elif change == "wrong_source": rows[0]["source_fields"]["stop_name"] = "Nearby station"
    else: rows[0]["input_report_fields_match"] = False
    assert validate(observation, inputs)


@pytest.mark.parametrize("change", ["missing", "duplicate", "suffix_only", "wrong_native_record", "wrong_native_type", "wrong_native_coordinates", "duplicate_index"])
def test_native_identity_is_not_replaced_or_collapsed(validate, evidence, change):
    observation, inputs = evidence
    row = observation["selected_locations"][0]
    native = row["native_matches"][0]
    if change == "missing": row["native_matches"] = []
    elif change == "duplicate": row["native_matches"].append(deepcopy(native))
    elif change == "suffix_only": native["scoped_stop_id"] = "train.gtfs:FSY"
    elif change == "wrong_native_record": native["native_source_record"]["stop_id"] = "FSY"
    elif change == "wrong_native_type": native["native_source_record"]["location_type"] = True
    elif change == "wrong_native_coordinates": native["native_source_record"]["latitude"] = 144.90200004
    else: native["stop_index"] = observation["selected_locations"][1]["native_matches"][0]["stop_index"]
    assert validate(observation, inputs)


def test_native_fixed_coordinates_accept_quantization_and_preserve_real_mismatch(validate, evidence):
    observation, inputs = evidence
    native = observation["selected_locations"][0]["native_matches"][0]
    assert native["native_source_record"]["latitude"] != native["linked_vertex"]["latitude"]
    assert validate(observation, inputs) == []
    for row in observation["selected_locations"]:
        shared = row["native_matches"][0]
        if shared["street_vertex_index"] == 0:
            shared["linked_vertex"] = vertex(0, -378016001)
            shared["link_edges"] = [edge(first=shared["linked_vertex"])]
            shared["linked_vertex_matches_source_coordinates"] = False
    assert validate(observation, inputs) == []
    native["linked_vertex_matches_source_coordinates"] = True
    assert validate(observation, inputs)


@pytest.mark.parametrize("change", ["vertex", "edge"])
def test_repeated_native_identity_cannot_carry_conflicting_graph_values(validate, evidence, change):
    observation, inputs = evidence
    native = observation["selected_locations"][1]["native_matches"][0]
    if change == "vertex":
        native["link_edges"][0]["from_vertex"] = vertex(0, -378016001)
    else:
        native["link_edges"][0]["length_mm"] += 1
    assert validate(observation, inputs)


@pytest.mark.parametrize("change", ["bool_index", "out_of_range", "bad_unlinked", "bad_fixed", "float_mismatch", "bad_link_edge", "not_incident", "edge_range", "nonfinite_geometry"])
def test_link_structure_and_numeric_domains(validate, evidence, change):
    observation, inputs = evidence
    native = observation["selected_locations"][0]["native_matches"][0]
    if change == "bool_index": native["street_vertex_index"] = True
    elif change == "out_of_range": native["street_vertex_index"] = 6
    elif change == "bad_unlinked": native["street_vertex_index"] = -2; native["link_status"] = "unlinked"
    elif change == "bad_fixed": native["linked_vertex"]["fixed_latitude"] = True
    elif change == "float_mismatch": native["linked_vertex"]["latitude"] = -37.9
    elif change == "bad_link_edge": native["link_edges"][0]["is_link"] = False
    elif change == "not_incident": native["link_edges"] = [edge(first=vertex(3), last=vertex(4))]
    elif change == "edge_range": native["link_edges"][0]["edge_index"] = 8
    else: native["link_edges"][0]["geometry"][0][0] = float("nan")
    assert validate(observation, inputs)


def split_evidence():
    return dict(edge_index=4, segment_index=0, fraction=0.5,
                fixed_longitude=1449020050, fixed_latitude=-378016050,
                distance_to_edge_squared_fixed_degrees=25, distance_to_edge_mm=5,
                distance0_mm=500, distance1_mm=500, vertex0=0, vertex1=2,
                edge=edge(index=4, link=False))


def test_split_records_raw_candidate_without_certifying_geometry_orientation(validate, evidence):
    observation, inputs = evidence
    split = split_evidence()
    split["edge"]["geometry"].reverse()
    observation["approach_points"][0]["split"] = split
    assert validate(observation, inputs) == []


@pytest.mark.parametrize("change", ["wrong_point", "wrong_mode", "wrong_radius", "extra_point", "fraction", "segment", "split_index", "endpoint", "negative_distance", "nonfinite"])
def test_approach_bindings_and_split_domains(validate, evidence, change):
    observation, inputs = evidence
    point = observation["approach_points"][0]
    split = split_evidence()
    point["split"] = split
    if change == "wrong_point": point["latitude"] += 0.01
    elif change == "wrong_mode": point["street_mode"] = "CAR"
    elif change == "wrong_radius": point["radius_meters"] = 1601
    elif change == "extra_point": observation["approach_points"].append(deepcopy(point))
    elif change == "fraction": split["fraction"] = 1.001
    elif change == "segment": split["segment_index"] = 1
    elif change == "split_index": split["edge_index"] = 5
    elif change == "endpoint": split["vertex0"] = 3
    elif change == "negative_distance": split["distance_to_edge_mm"] = -1
    else: split["fraction"] = float("inf")
    assert validate(observation, inputs)


@pytest.mark.parametrize("target", [None, [], "passed", 1, True])
def test_malformed_inputs_return_problems_without_raising(validate, evidence, target):
    observation, inputs = evidence
    assert validate(target, inputs)
    assert validate(observation, target)
