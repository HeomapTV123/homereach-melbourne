"""Independently rebuild feasible two-bus pairs on eight reviewed timetables.

The native paths remain observations. Every candidate is proved against the
original service dates, physical walks and scheduled boardings before ranking.
"""
from __future__ import annotations

from datetime import datetime, timedelta

import routing_valid_alternatives_oracle as prior


mixed, four_stop = prior.prior, prior.prior.four_stop
chronology, boundary = mixed.chronology, mixed.boundary
_equal, _require = prior._equal, prior._require
CASE_IDS = prior.CASE_IDS
_ANCHOR = datetime(2026, 10, 13)
OFFSETS = (4, 11, 16, 20, 27, 31, 39, 43, 50, 55, 62, 69, 77, 81, 88, 96, 103, 111, 117, 121,
           127, 130, 136, 144, 151, 157, 162, 168, 171, 178, 184, 189, 192, 197, 201, 205, 213, 221,
           229, 233, 241, 247, 254, 257, 263, 267, 270, 276, 282, 288, 296, 301, 305, 312, 320, 327, 334, 342, 349, 357)
TOTALS = ("native_samples", "native_options", "candidate_options", "candidate_legs", "added_options",
          "final_options", "no_path_samples", "improved_options", "retained_options",
          "saved_60_seconds", "saved_1_second")


def _expect(record, **expected):
    for key, value in expected.items():
        _equal(record[key], value, key)


def _scope(report):
    _require(report["status"] in ("completed", "passed") and "error" not in report,
             "The candidate worker did not complete cleanly.")
    _equal(report.get("problems", []), [], "Worker problems")
    _expect(report, native_queries_attempted=8, networks_attempted=8, walking_queries_attempted=32,
            scenario_copies_attempted=0, controls_read=0, fallback_queries_attempted=0,
            native_transit_router_modified=False, fixed_artificial_access_egress_costs=False,
            explicit_egress_pad_seconds=60, interstop_transfer_model="unchanged_native_street_transfers",
            physical_transfer_model="interstop_B_IN_to_B_OUT_native_street_walk",
            request_source_sha256=four_stop.reviewed.REQUEST_SOURCE_SHA256,
            transfer_source_sha256=four_stop.TRANSFER_SOURCE_SHA256,
            serializer_source_sha256=chronology.UPSTREAM_SOURCE_SHA256,
            warnings=["The currently loaded GTFS data sets do not define any services on 2026-10-14."])
    if report["status"] == "passed" or "stage" in report:
        _expect(report, status="passed", stage="synthetic_transfer_candidates", schema_version=1,
                synthetic_fixture_only=True, real_project_datasets_read=0, melbourne_journeys_computed=0,
                routing_ready=False, production_correction=False, date_service_projection_used=True,
                fixed_fixture_walking_correction=True, protected_inputs_unchanged=True,
                temporary_workspace_created=True, temporary_workspace_removed=True,
                input_fingerprints_verified=True, source_fingerprints_verified=True)
    _require(type(report["projections"]) is dict and set(report["projections"]) == set(CASE_IDS),
             "Expected all eight original service-date ledgers.")
    queries = report["queries"]
    _require(type(queries) is list, "Missing destination queries.")
    _equal([query["id"] for query in queries], list(CASE_IDS), "Complete ordered timetable inventory")
    engine = report["engine"]
    _expect(engine, r5py="1.1.7", sha256=four_stop.ENGINE_SHA256, jvm_started=True,
            classpath_verified=True, temporary_directory_verified=True, python_routing_jobs=1,
            default_configuration_files=[],
            python_guard_scope="Python file mutations and socket operations; not a Java/native sandbox")
    _require(type(engine["java_version"]) is str and engine["java_version"].startswith("21.")
             and type(engine["max_heap_bytes"]) is int and 0 < engine["max_heap_bytes"] <= 1024 ** 3
             and type(engine["rasterio_imported"]) is str and engine["rasterio_imported"],
             "Invalid JVM, heap or rasterio evidence.")
    four_stop.reviewed._global_corrections(report, engine)
    _expect(report["itinerary_adapter"], legs_snapshotted=5200)
    # Four independent controls, two endpoint searches and one cached transfer per case.
    _expect(report["walking_correction"]["origin"], routers_created=56, origins_initialized=56,
            states_registered=56, reverse_states_rebuilt=16)
    _expect(report["walking_correction"]["geometry"], segments_constructed=56)


def _query_scope(query, name):
    expected = dict(id=name, departure=four_stop.CIVIL, departure_time_window_seconds=360,
                    max_time_seconds=1800, max_time_walking_seconds=900, max_public_transport_rides=2,
                    transport_modes=["BUS"], network_timezone="Australia/Melbourne", geometry_crs="EPSG:4326",
                    order_invariant=True)
    _expect(query, **expected)
    fields = set(expected) | {"walking_controls", "native_catalog_before", "native_catalog_after",
        "street_transfers_before", "street_transfers_after", "active_service_bits", "walking_index",
        "walking_limits", "clock_alignment", "native_control", "rows", "candidates", "decisions"}
    boundary._fields(query, fields, "transfer candidate query")


def _score(pair, egress):
    first, second = pair
    return (second["projected_arrivals"][1] + 60 + egress,
            first["projected_departures"][0], second["projected_departures"][0],
            first["projected_trip_id"], second["projected_trip_id"])


def _legs(query, group, option, start, pair, calendar, schedules, references, walks, transfers):
    selected = {key: value for key, value in schedules.items()
                if value["trip_id"] in [ride["projected_trip_id"] for ride in pair]}
    aliases = {ride["projected_trip_id"]: dict(ride, original_trip_id=label)
               for ride, label in zip(pair, calendar["expected_trip_ids"], strict=True)}
    _, account, _, problems = four_stop._option(calendar, option, group, aliases, selected,
                                               references, walks, transfers)
    _equal(problems, [], "Complete candidate itinerary chronology")
    _expect(account, physical_transfer_walk_seconds=667.0, native_transfer_seconds=666,
            total_walking_seconds=691.0, egress_pad_seconds=60.0,
            transfer_pre_walk_gap_seconds=0.0, transfer_reported_wait_seconds=0.0,
            accounted_minus_elapsed_seconds=0.0)
    first, second = pair
    access, egress = (walks["costs"][role][0]["seconds"] for role in ("access", "egress"))
    a, b = first["projected_departures"][0], first["projected_arrivals"][1]
    c, d = second["projected_departures"][0], second["projected_arrivals"][1]
    clocks = ((start, access, 0), (a, b - a, a - start - access), (b, 667, 0),
              (c, d - c, c - b - 667), (d + 60, egress, 0))
    for row, (clock, duration, wait) in zip(group, clocks, strict=True):
        _expect(row, departure_time=(_ANCHOR + timedelta(seconds=clock)).isoformat(),
                travel_time_seconds=float(duration), wait_time_seconds=float(wait))
    for key in ("geometry", "distance_m", "travel_time_seconds"):
        _equal(group[2][key], query["walking_controls"][2]["rows"][0][key], "Physical transfer " + key)
    # The broader frozen checker also derives these paths from the reviewed street XML.
    # Pin the full path and projected length for each of this fixture's two bus sections.
    for segment, role, distance in ((1, "bus_ab", 668.566647148), (3, "bus_bc", 1337.114928164)):
        _equal(group[segment]["geometry"], {"type": "LineString", "coordinates": references[role]["path"]},
               "Complete scheduled bus geometry")
        _require(abs(group[segment]["distance_m"] - distance) < 1e-6,
                 "Unexpected projected bus distance.")


def _query(query, ledger, references):
    name = query["id"]
    _query_scope(query, name)
    calendar = dict(id="mixed_day_transfer" if name.startswith("mixed_") else "same_day_transfer",
                    expected_trip_ids=["INTERSTOP_AB", "INTERSTOP_BC"])
    active = prior._projection(name, ledger, calendar)
    stops, schedules = mixed._catalog(query, active, None)
    transfers, walks, _, physical = boundary._walking(query, stops, calendar, references)
    for role, distance in (("access", 11.1), ("egress", 11.254)):
        _expect(walks["paths"][role][0], distance_m=distance, travel_time_seconds=12.0)
    native = mixed._sample_choices(query, calendar, stops, schedules, active, walks, transfers)
    _equal(list(native), [90000 + offset for offset in OFFSETS], "Complete native departure grid")
    groups = chronology._groups(query["rows"], "Candidate")
    _require(type(query["candidates"]) is list and type(query["decisions"]) is list,
             "Candidate identities and choices must be ordered lists.")
    prefix = "projected-" + name + ".gtfs:"
    candidates, decisions, savings = [], [], []
    native_count = 0
    for start, observed in native.items():
        feasible = [(a, b) for a in active[:2] for b in active[2:]
                    if a["projected_departures"][0] > start + 12 + 60
                    and b["projected_departures"][0] > a["projected_arrivals"][1] + physical + 60]
        feasible.sort(key=lambda pair: _score(pair, 12)[1:])
        by_pair = {}
        native_pair = ([prefix + ride["projected_trip_id"] for ride in observed[0]] if observed else None)
        for pair in feasible:
            option = len(candidates)
            _require(option < len(groups), "A feasible five-leg option is missing.")
            _legs(query, groups[option], option, start, pair, calendar, schedules, references, walks, transfers)
            ids = [prefix + ride["projected_trip_id"] for ride in pair]
            captured = ids == native_pair
            native_count += int(captured)
            candidate = dict(option=option, departure_seconds=start, scoped_trip_ids=ids,
                             arrival_with_pad=_score(pair, 12)[0], origin="native" if captured else "timetable",
                             native_path_index=0 if captured else None)
            candidates.append(candidate)
            by_pair[tuple(ids)] = candidate
        best = min(feasible, key=lambda pair: _score(pair, 12), default=None)
        if best is None:
            _require(observed is None, "The candidate grid lost a native route.")
            decisions.append(dict(option=None, departure_seconds=start, scoped_trip_ids=[],
                                  arrival_with_pad=None, origin=None, native_path_index=None))
        else:
            winner = by_pair[tuple(prefix + ride["projected_trip_id"] for ride in best)]
            decisions.append(winner)
            _require(native_pair is not None, "Unexpected recovered departure coverage.")
            old = by_pair[tuple(native_pair)]
            savings.append(old["arrival_with_pad"] - winner["arrival_with_pad"])
    _equal(query["candidates"], candidates, "Complete ordered candidate identities and provenance")
    _equal(query["decisions"], decisions, "Earliest finish and deterministic boarding tie breaks")
    _equal(len(groups), len(candidates), "Every candidate has exactly five legs")
    _equal(native_count, sum(value is not None for value in native.values()), "Unique native-to-candidate coverage")
    _equal(sorted(set(savings)), [max(0, 5228 - prior.ARRIVALS[name.rsplit("_", 1)[1]])],
           "Per-journey timetable saving")
    return dict(id=name, native_samples=len(native), native_options=native_count,
                candidate_options=len(candidates), candidate_legs=5 * len(candidates),
                added_options=len(candidates) - native_count, final_options=len(savings),
                no_path_samples=len(native) - len(savings), improved_options=sum(s > 0 for s in savings),
                retained_options=savings.count(0), saved_60_seconds=savings.count(60),
                saved_1_second=savings.count(1))


def validate_transfer_candidates(report):
    """Regenerate every diagnostic from the complete native and timetable evidence."""
    if type(report) is not dict:
        return ["Expected a transfer candidate report object."]
    diagnostics, problems = [], []
    try:
        _scope(report)
        references = four_stop.walking_references()
        for query in report["queries"]:
            diagnostics.append(_query(query, report["projections"][query["id"]], references))
    except (*prior.ERRORS, OSError) as error:
        problems.append("Transfer candidate validation failed. " + str(error))
    report.update(transfer_candidates_verified=not problems, cases_passed=len(diagnostics),
                  case_diagnostics=diagnostics)
    for field in TOTALS:
        report[field] = sum(case[field] for case in diagnostics)
    return problems
