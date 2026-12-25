"""Independently audit stop permissions without discarding raw native paths.

The permission vectors, input pins and action rules are declarations here.
Only frozen calendar, timing, geometry and lifecycle oracles are reused; no
new fixture, adapter, worker or runner supplies an expected result. A valid
Python eligibility result does not imply that the native router obeyed GTFS
pickup/drop-off rules.
"""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json

import routing_transfer_positions_oracle as frozen


previous, baseline, chronology = frozen.previous, frozen.baseline, frozen.chronology
_equal, _require, _expect, _fields = frozen._equal, frozen._require, frozen._expect, frozen._fields
FAMILIES, CIVIL, ROOT = frozen.FAMILIES, frozen.CIVIL, previous.ROOT
SELECTION_POLICY = list(frozen.SELECTION_POLICY)
ZERO = (0, 0, 0, 0)
# Feeder pickup, feeder drop-off, onward pickup, onward drop-off at positions 0..3.
PERMISSIONS = {
    "open": (ZERO, ZERO, ZERO, ZERO),
    "no_first_pickup": ((0, 1, 0, 0), ZERO, ZERO, ZERO),
    "no_first_dropoff": (ZERO, (0, 0, 1, 0), ZERO, ZERO),
    "no_onward_pickup": (ZERO, ZERO, (0, 1, 0, 0), ZERO),
    "no_D_alight": (ZERO, ZERO, (0, 0, 1, 0), (0, 0, 1, 0)),
    "no_C_alight": (ZERO, ZERO, ZERO, (0, 0, 0, 1)),
    "no_final_alight": (ZERO, ZERO, ZERO, (0, 0, 1, 1)),
    "unrelated_rules": ((1, 0, 1, 1), (1, 1, 0, 1), (1, 0, 1, 1), (1, 1, 0, 0)),
}
VARIANTS = tuple(PERMISSIONS)
CASE_IDS = tuple(f"{family}_{variant}" for family in FAMILIES for variant in VARIANTS)
DESTINATIONS = {variant: .027266 if variant == "no_D_alight" else .027275 if variant == "no_C_alight"
                else .027270 for variant in VARIANTS}
LABELS = {variant: "slower" if variant == "no_D_alight" else "faster" if variant == "no_C_alight"
          else "tied" for variant in VARIANTS}
TOTALS = ("native_samples", "native_options", "native_permitted_options", "native_forbidden_options",
    "unfiltered_candidate_options", "excluded_options", "candidate_options", "candidate_legs", "added_options",
    "final_options", "no_path_samples", "restriction_changes_winner_samples",
    "restriction_removes_all_options_samples", "restricted_through_stop_journeys")
QUERY_FIELDS = (*frozen.QUERY_FIELDS, "family", "permission_variant", "stop_permissions_before",
                "stop_permissions_after", "excluded_candidates", "native_permission_findings")
PERMISSION_FIELDS = ("pattern_index", "route_id", "stop_indices", "stop_ids", "pickups", "dropoffs")
SIDECAR_NAME = "stop-permissions-projections.json"
SIDECAR_SHA256 = "963b08a69688952b599cb7af4d4a72ab8e8a7f09719eb4a2322529e6e357587c"
STREET_SHA256 = "5d8eee5ad473e362142887d9ea41f135d804b6d1fba42576e9a66fc56cf12879"
FROZEN_INVENTORY = "9a4f24f45e80f6de1f35c393ac4f4d6c0f7e08a8e27b111f795a213e9bad23a7"
NEW_SOURCES = tuple("scripts/" + name for name in (
    "routing_stop_permissions_fixture.py", "routing_stop_permissions_adapter.py", "routing_stop_permissions_oracle.py",
    "_routing_stop_permissions_worker.py", "run_routing_stop_permissions_test.py"))
# Independently reviewed all 256 CSV members / 1,088 rows against the accepted
# archives plus the declarations above. Values are source ZIP, projected ZIP,
# canonical source-table inventory and canonical projected-table inventory.
_PIN_FIELDS = ("source_sha256", "projected_sha256", "source_table_sha256", "projected_table_sha256")
_PIN_VALUES = {
    "mixed_open": (
        "fc5156e15fecf76d1a5173faea658aac03db9883683639e1d30da9eb098b92af",
        "2fd0d803a0503fbb2521a1187f125a906b1c72bc114ec270638954ab21098257",
        "3c3cab74763c11d8051f615534a60e5d74cca8ba7a4a421b21736ed834487600",
        "782b3074b6e449225f3892529d9d496e4451eaaa091ba0cee37d5f2904f6cebf"),
    "mixed_no_first_pickup": (
        "581bcb70495785db3fee744c7889598962ad28c5d63fe30fa06993f5c51f27a3",
        "4436a8a15891e71e13cfacd2034e674f7cc285f9d42b34bd7ce39bc6565d2cc0",
        "cac0c8bf14eae8184830c74b2f52f085d97f370d6dd995a5ffbc81c6fc4f10d0",
        "6825eb3c141bc384fac072f8a2ef2ae17f540a9392d2e57eb8c0e4ec12afa0b3"),
    "mixed_no_first_dropoff": (
        "aa73c7b45463986868e7c89b72de337d9d56381de9b6853c58dd2b810b29e51d",
        "1d27c8d279d3447fcdc9c5fe01c8295b835c87760c96bfba32aad92803dde8f7",
        "c014e705b219bc9315128459698708a486a016bc8ab85c12519cd28629dee5c0",
        "24d412e92525b7572dbdaf279cb78024acc5dd6e114985c39c3e5c3d0b6090b2"),
    "mixed_no_onward_pickup": (
        "9a015f6e8fa6d2c16ee27f3fc39a04f4469d7223378774d5a9607cf836a25e4a",
        "c5ec0132259d41643b8a5d019253ec938de8681a4aef3b1f37df5a4e3ea5acc8",
        "6b8123b3f0f8c3a2e8718c22e551516933bc9b03954c5305884b0c6592c0f058",
        "b46d09247bcc6c17bd008e2377e3fe012776904ac458e5a37dc79e2184601e32"),
    "mixed_no_D_alight": (
        "9de5fd91c68475682438028042fe7edc33b5f23f1b34ecd3a80150ecb24d0551",
        "55cce445338a2b097dadf244687350fa12fc8599382b7c7150e25df721677399",
        "d2c11ff671e8ee73dec02b18ad907473ceb68421ee065e7970d7b40a3115de45",
        "36ddc920feaabb290a6edb0ef3a58b49746693dcd7129c33720a979b4a28980b"),
    "mixed_no_C_alight": (
        "de59eb1ace42c38d83c12ab8de5ed287bcd539cca441373892baa9baa3940b1e",
        "2c964c514717540f9147f4b780efe07d2562505c49907fed3851e56a2304c156",
        "48aa3b9c17901a94241e57d1b26edd896adbce6d5f60bd37ca7cd556c093cbf1",
        "48bc75f6025399b172197701de379134e9660744fd08086961cc85e86270f2a8"),
    "mixed_no_final_alight": (
        "df7033e182e688b2a00382a1da4bd9a6f8f6edd72c6071ac02426dff5308e15e",
        "92fd77c330e2a221f8ca7ed45c08104a3e20a1180e8dce82a32612c7da967568",
        "626689e79866f06299a663cd0ab6bc5ef7897d4825d4f14729ec4b6959161138",
        "081d6b278fe1530f5d84456ea8aeb3f2ec7c88852fa4b788d055c46336fcf69d"),
    "mixed_unrelated_rules": (
        "cd2add7643336a66851dee49e888f6e71264786d60055291985d86a52f047166",
        "3bdf1036451544857d5daf9cb32f1b4bf15cf0dc97105a8681d8aaed3693735c",
        "2c9ad1f26334918ceb28cbea08299a9c67be50110bcbdee1143c9d3de96eebca",
        "18c8f54bb8896586a81ac2225d1931d082e63ebd73245c325d1974586abfc72b"),
    "same_day_open": (
        "0cdd2f64d133b218679477fd6531b65e6c07afd8486623197eeab61f058939c6",
        "31fd1c3c674fdb0c1fb344f7e228f4fd4f5c02cf8b6a0082beb7e75ba817a090",
        "04a82c88714998eb398a773120846a26f5db738f5c668eae82c798e5c3a30816",
        "70c5166bebaf3738ed18810a27fd9d73a87e949344d0ee041b304c5a30b32d2d"),
    "same_day_no_first_pickup": (
        "3dff43331cfa39b66a0f11c5caa9b5c2b04de3e12dbe78d954438007b159e832",
        "62ae5a7477312b58626e6f6da026d1eb3cb4120c0356d6b7d20fa5d75d7d5fcf",
        "263e54377697155ac9e437433255da71f803fb9ec207603074e3f2526a321e62",
        "1d403cdf90cec764b4ac4365db14d6cc23f4fb9f793859e0ebca2cf79e16e0c6"),
    "same_day_no_first_dropoff": (
        "a5403bc2d96eb9bcd6c92319bbdd0be19f5470cd12ae2f6192c6446c5d3b6821",
        "afcf01dbc4296c71d2bb3c1527268fd83e60b284432252290ae51f2b0f20b8ba",
        "2c2b84fa6a9ddcce9cfebfc763b5e68ba65a5f401fd07d8dafdf73c4ff89ed38",
        "084987e382630976b2db8f24db22dea309e5b43ec73f239db9ca640d05442e94"),
    "same_day_no_onward_pickup": (
        "e97cec577b04685f6090ba3b6fe174f79b4c6a033b40f5464cd700f6f67d0719",
        "a57541ab391d7baef2ef8fe38555025034fe4b4605391598ebc93d2dd56655e8",
        "61116507e3ed1c6ee0b40c0aa2f43f3e97475dc52465cfbe189ab6d00bd21eb7",
        "c5bb51f273fbda6b12a95a4ecf69ad31486c132d2d7a25fa71fbd9785e98deab"),
    "same_day_no_D_alight": (
        "c8bdc3a600fddf616e44a132f4a3d48ec7dd8355134016174ce0bbd762875692",
        "717654ad0de6297e148bd8c1c8942eb3a6c53e2ca829b7d9da7ee1634d6e5f70",
        "69e70089e0e3c1d35316e3c0767e695beb4da23cd79e342719ac303961cc2606",
        "28a4431d623deca239a2b60c9dc721879a5f8fa9932ccd3cf4b21d77ee0ffebb"),
    "same_day_no_C_alight": (
        "550d759bbdfede04fb31cc1da2f8ef3c3c1dfec028750b0912e3d16a2aff38ca",
        "b15e574f208e0b86036d33cd4a0cd483e23227ec186425e39defe78421e069ca",
        "5e56790faecf07815a93bceb3742c27832841b8c87451d5105f60d70cad5465d",
        "caa7b1c2851a92c225c0cd0dc24bad0077ec0b3130c2a8cc12b4505c3bca2431"),
    "same_day_no_final_alight": (
        "f8b5225da5c86732fc5265873cbc492f67bf0bcd83b061aa6c0b86498dd0db30",
        "759d1416a21c2f4213e280e08cc184872ebe52a89dc6322f1198d77ee435d03c",
        "2114d8dab076093a3d3d470d1a01d6b2593a114410f378a12f9cbe25152b2f9c",
        "7118bb46fc08a809beba6790cb2841ce97ab48fd4514a14884653555ba34ffc5"),
    "same_day_unrelated_rules": (
        "f1c933a151b4a53d964b0b7252e846855f17d853ed982177de2a07b4d7a449ec",
        "2e56f4cb6d0e73709984d789aa37306c6d59cb40b3809905d1a1b750c01f379e",
        "0003ff9b3f75e224958509592a504a479381aaf7c59391af574cc7e5ce2cc24b",
        "198864418dd9e0b0ef802fe2c4edeefea02946421e1b8bc033bf974f4730fdf1"),
}
FINGERPRINTS = {key: dict(zip(_PIN_FIELDS, pins, strict=True)) for key, pins in _PIN_VALUES.items()}


def _canonical_hash(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def _prefix(key):
    return "stop-permissions-projected-" + key + ".gtfs:"


def _projection(key, family, ledger):
    identity = dict(schema_version=1, projection_id="homereach_stop_permissions_projection_v1",
        fixture_kind="stop_permissions", case_id=key, anchor_date="2026-10-13", timezone="Australia/Melbourne",
        source_dates=list(previous.SOURCE_DATES), max_source_seconds=93060 if family == "mixed" else 6660,
        original_source_unchanged=True, production_ready=False, calendar_decisions=previous._calendar(family),
        instances=frozen.expected_instances(family))
    coverage = dict(max_source_seconds_cap=93060, lookback_days=1, query_window_seconds=360,
        max_trip_duration_minutes=40, scope="fixed_non_dst_fixture_dates", all_required_dates_covered=True,
        queries=[dict(id=key, civil_departure=CIVIL, latest_arrival="2026-10-14T01:46:00",
            earliest_service_date="2026-10-13", latest_service_date="2026-10-14",
            required_service_dates=["2026-10-13", "2026-10-14"], covered=True)])
    _fields(ledger, (*identity, "coverage", *_PIN_FIELDS), "Stop-permission projection ledger")
    _expect(ledger, **identity, coverage=coverage)
    for field, pin in FINGERPRINTS[key].items():
        observed = ledger[field]
        if field.endswith("table_sha256"):
            _require(baseline.strict._hashes(observed, baseline.strict.MEMBERS), "Incomplete projected table inventory.")
            observed = _canonical_hash(observed)
        _equal(observed, pin, key + " independently reviewed " + field)
    return [ride for ride in identity["instances"] if ride["active"]]


def _catalog(query, active):
    """Bind the new namespace before reusing the unchanged schedule audit."""
    before = query["native_catalog_before"]
    _equal(query["native_catalog_after"], before, "Unchanged complete permission-stage catalog")
    copied = deepcopy(before)
    key = query["projection_key"]
    for name, scoped, local in (("stops", "scoped_stop_id", "stop_id"), ("schedules", "scoped_trip_id", "trip_id")):
        for row in copied[name]:
            _equal(row[scoped], _prefix(key) + row[local], "Exact permission-feed scoped identity")
            row[scoped] = frozen._prefix(key) + row[local]
    frozen._catalog(dict(projection_key=key, native_catalog_before=copied, native_catalog_after=copied,
                         active_service_bits=query["active_service_bits"]), active)
    return {(ride["pattern_index"], ride["trip_index"]): ride for ride in before["schedules"]}


def _permissions(query, schedules):
    before = query["stop_permissions_before"]
    _equal(query["stop_permissions_after"], before, "Native permission vectors unchanged after routing")
    _require(type(before) is list and len(before) == 2, "Both complete native permission patterns are required.")
    for row in before:
        _fields(row, PERMISSION_FIELDS, "Native stop-permission pattern")
        _require(type(row["pattern_index"]) is int, "Permission pattern index must be an integer.")
        for action in ("pickups", "dropoffs"):
            values = row[action]
            _require(type(values) is list and len(values) == 4, "Every complete pattern position needs its permission.")
            _require(all(type(value) is str and value in ("SCHEDULED", "NONE") for value in values),
                     "Conditional or unknown pickup/drop-off permissions are unsupported, including unused positions.")
    patterns = {ride["pattern_index"]: ride for ride in schedules.values()}
    expected, vectors = [], PERMISSIONS[query["permission_variant"]]
    for index, ride in sorted(patterns.items()):
        role = 0 if ride["route_id"] == frozen.FEEDER_ROUTE else 2
        expected.append(dict(pattern_index=index, route_id=ride["route_id"], stop_indices=ride["stop_indices"],
            stop_ids=ride["stop_ids"], pickups=[("SCHEDULED", "NONE")[value] for value in vectors[role]],
            dropoffs=[("SCHEDULED", "NONE")[value] for value in vectors[role + 1]]))
    _equal(sorted(before, key=lambda row: row["pattern_index"]), expected, "All source-bound native permission vectors")
    return {row["pattern_index"]: row for row in expected}


def _violations(rides, boards, alights, permissions):
    result = []
    for number, (ride, board, alight) in enumerate(zip(rides, boards, alights, strict=True)):
        pattern = ride["pattern_index"]
        for action, field, position in (("pickup", "pickups", board), ("dropoff", "dropoffs", alight)):
            if permissions[pattern][field][position] == "NONE":
                result.append(dict(ride_index=number, action=action, pattern_index=pattern,
                    trip_index=ride["trip_index"], scoped_trip_id=ride["scoped_trip_id"], stop_position=position,
                    stop_index=ride["stop_indices"][position], stop_id=ride["stop_ids"][position], permission="NONE"))
    return result


def _action_record(start, rides, boards, alights, index, violations):
    return dict(departure_seconds=start, scoped_trip_ids=[ride["scoped_trip_id"] for ride in rides],
        boarding_seconds=[ride["departures"][position] for ride, position in zip(rides, boards, strict=True)],
        alighting_seconds=[ride["arrivals"][position] for ride, position in zip(rides, alights, strict=True)],
        board_stop_positions=list(boards), alight_stop_positions=list(alights),
        origin="native" if index is not None else "timetable", native_path_index=index, violations=violations)


def _native(sample, schedules, permissions, walks, unfiltered, prefix):
    start, chains = sample["departure_seconds"], sample["chains"]
    _require(type(chains) is list and len(chains) <= 2, "Raw native alternatives exceed the bounded inventory.")
    identities, findings = {}, []
    for index, chain in enumerate(chains):
        identity = frozen._native_chain(chain, start, schedules, walks)
        _require(identity not in identities, "Repeated raw native trip-and-position identity.")
        identities[identity] = index
        rides = [schedules[state["pattern"], state["trip"]] for state in (chain[1], chain[3])]
        violations = _violations(rides, identity[1], identity[2], permissions)
        if violations:
            findings.append(_action_record(start, rides, identity[1], identity[2], index, violations))
    first_by_alight = {}
    for choice in unfiltered:
        first_by_alight.setdefault(choice[2], choice)
    _equal(set(identities), {frozen._identity(choice, prefix) for choice in first_by_alight.values()},
           "Complete unmodified native paths, including permission-invalid boardings and alights")
    return identities, findings


def _admitted_rows(query, candidates, choices, start, walks, controls, references, egress, native, prefix):
    result = []
    for choice in choices:
        option = len(candidates)
        candidate = frozen._candidate(option, 5 * option, start, choice, egress, native, prefix)
        group = query["rows"][5 * option:5 * (option + 1)]
        _require(len(group) == 5, "A permitted candidate must own five complete rows.")
        for row in group:
            _fields(row, chronology.ROW_FIELDS, "Permitted serialized leg")
        frozen._legs(group, option, start, choice, walks, controls, references)
        candidates.append(candidate)
        result.append(candidate)
    return result


def _through_restriction(choice, by_id, permissions):
    for ride, board, alight in zip(choice[:2], (1, 1), (2, choice[2]), strict=True):
        observed = by_id[ride["projected_trip_id"]]
        rules = permissions[observed["pattern_index"]]
        if any(rules["pickups"][position] == rules["dropoffs"][position] == "NONE"
               for position in range(board + 1, alight)):
            return True
    return False


def _query(query, active):
    _fields(query, QUERY_FIELDS, "Stop-permission passenger query")
    family, variant = query["family"], query["permission_variant"]
    _require(family in FAMILIES and variant in VARIANTS, "Unknown stop-permission family or variant.")
    key = family + "_" + variant
    _expect(query, id=key, projection_key=key, departure=CIVIL, origin_lon=.0061,
        destination_lon=DESTINATIONS[variant], departure_time_window_seconds=360,
        max_time_seconds=2400, max_time_walking_seconds=1200, max_public_transport_rides=2,
        transport_modes=["BUS"], network_timezone="Australia/Melbourne", geometry_crs="EPSG:4326", order_invariant=True)
    schedules = _catalog(query, active)
    permissions = _permissions(query, schedules)
    by_id = {ride["trip_id"]: ride for ride in schedules.values()}
    frozen._hops(query, schedules)
    references = frozen._references(query["destination_lon"])
    walks = previous._walks(query, LABELS[variant], references)
    controls = previous._controls(query, references)
    previous._index(query)
    frozen._transfers(query)
    previous._clock(query, walks)
    for phase in ("before", "after"):
        _fields(query["native_control"]["costs_" + phase], ("access", "egress"), "Native walking map roles")
    samples = query["native_control"]["samples"]
    _require(type(samples) is list and type(query["rows"]) is list, "Ordered native samples and serialized rows required.")
    _equal([sample["departure_seconds"] for sample in samples], [90000 + value for value in previous.OFFSETS],
           "All sixty raw departure samples, including empty decisions")
    egress = {cost["stop_id"]: cost["seconds"] for cost in walks["costs"]["egress"]}
    totals = dict.fromkeys(TOTALS, 0)
    candidates, decisions, exclusions, findings = [], [], [], []
    prefix = _prefix(key)
    for sample in samples:
        _fields(sample, ("departure_seconds", "derived_civil_departure", "chains"), "Raw native sample")
        start = sample["departure_seconds"]
        _equal(sample["derived_civil_departure"], frozen._stamp(start), "Raw native civil departure")
        unfiltered = frozen.feasible_journeys(start, active, egress)
        native, forbidden = _native(sample, schedules, permissions, walks, unfiltered, prefix)
        findings.extend(forbidden)
        totals["native_options"] += len(native)
        totals["native_forbidden_options"] += len(forbidden)
        totals["unfiltered_candidate_options"] += len(unfiltered)
        permitted = []
        for choice in unfiltered:
            identity = frozen._identity(choice, prefix)
            rides = [by_id[ride["projected_trip_id"]] for ride in choice[:2]]
            violations = _violations(rides, identity[1], identity[2], permissions)
            if violations:
                exclusions.append(dict(_action_record(start, rides, identity[1], identity[2], native.get(identity), violations),
                                       arrival_with_pad=frozen._score(choice, egress)[0]))
            else:
                permitted.append(choice)
        current = _admitted_rows(query, candidates, permitted, start, walks, controls, references, egress, native, prefix)
        if not current:
            decisions.append(frozen._empty(start))
            totals["no_path_samples"] += 1
            totals["restriction_removes_all_options_samples"] += int(bool(unfiltered))
            continue
        best_index = min(range(len(permitted)), key=lambda i: frozen._score(permitted[i], egress))
        best = permitted[best_index]
        decisions.append(current[best_index])
        unrestricted_best = min(unfiltered, key=lambda choice: frozen._score(choice, egress))
        totals["restriction_changes_winner_samples"] += int(frozen._identity(best, prefix) != frozen._identity(unrestricted_best, prefix))
        totals["restricted_through_stop_journeys"] += int(_through_restriction(best, by_id, permissions))
    _equal(query["candidates"], candidates, "Every compact permitted candidate and its native provenance")
    _equal(query["decisions"], decisions, "Permission-aware six-key winners and all empty decisions")
    _equal(query["excluded_candidates"], exclusions, "Every excluded alternative, clock, position and forbidden action")
    _equal(query["native_permission_findings"], findings, "Every forbidden raw native path in its recorded order")
    _equal(len(query["rows"]), 5 * len(candidates), "No excluded, orphaned or trailing itinerary rows")
    totals.update(native_samples=len(samples), native_permitted_options=totals["native_options"] - len(findings),
        excluded_options=len(exclusions), candidate_options=len(candidates), candidate_legs=len(query["rows"]),
        added_options=sum(candidate["origin"] == "timetable" for candidate in candidates),
        final_options=len(samples) - totals["no_path_samples"])
    return dict(id=key, family=family, permission_variant=variant, **totals)


def _parent_bindings(report):
    expected_inputs = {"r5-v7.5.1-r5py-all.jar": baseline.ENGINE_SHA256,
                       "streets.osm.pbf": STREET_SHA256, SIDECAR_NAME: SIDECAR_SHA256}
    for key, pins in FINGERPRINTS.items():
        for kind in ("source", "projected"):
            expected_inputs[f"stop-permissions-{kind}-{key}.gtfs.zip"] = pins[kind + "_sha256"]
    _equal(report["fixture_sha256"], expected_inputs, "All thirty-five staged input pins")
    raw = (json.dumps(report["projections"], indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n").encode()
    _equal(hashlib.sha256(raw).hexdigest(), SIDECAR_SHA256, "The complete independent service-date sidecar")
    hashes = report["execution_source_sha256"]
    _require(type(hashes) is dict and len(hashes) == 103 and set(NEW_SOURCES).issubset(hashes),
             "Expected the frozen ninety-eight sources and exactly five new execution sources.")
    older = {name: digest for name, digest in hashes.items() if name not in NEW_SOURCES}
    _equal(_canonical_hash(older), FROZEN_INVENTORY, "Unchanged ninety-eight-source execution inventory")
    for name, digest in hashes.items():
        path = ROOT / name
        _require(path.is_file() and not path.is_symlink(), "Missing or irregular execution source: " + name)
        _equal(hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest(), digest,
               "Current execution-source binding " + name)


def _scope(report):
    _require(report["status"] in ("completed", "passed") and "error" not in report, "Incomplete permission experiment.")
    _equal(report.get("problems", []), [], "Permission experiment problems")
    _equal(set(report["projections"]), set(CASE_IDS), "All sixteen source permission ledgers")
    _equal([query["id"] for query in report["queries"]], list(CASE_IDS), "Sixteen permission queries in declared order")
    _expect(report, native_queries_attempted=16, networks_attempted=16, walking_queries_attempted=80,
        selection_policy=SELECTION_POLICY, scenario_copies_attempted=0, controls_read=0, fallback_queries_attempted=0,
        permission_policy="scheduled_pickup_and_dropoff_at_used_positions",
        native_transit_router_modified=False, fixed_artificial_access_egress_costs=False, explicit_egress_pad_seconds=60,
        interstop_transfer_model="unchanged_native_street_transfers",
        physical_transfer_model="interstop_B_IN_to_B_OUT_native_street_walk",
        request_source_sha256=baseline.reviewed.REQUEST_SOURCE_SHA256,
        transfer_source_sha256=baseline.TRANSFER_SOURCE_SHA256, serializer_source_sha256=chronology.UPSTREAM_SOURCE_SHA256)
    if report["status"] == "passed" or "stage" in report:
        _expect(report, stage="synthetic_stop_permissions", status="passed", schema_version=1,
            synthetic_fixture_only=True, real_project_datasets_read=0, melbourne_journeys_computed=0,
            routing_ready=False, production_correction=False, date_service_projection_used=True,
            fixed_fixture_walking_correction=True, protected_inputs_unchanged=True,
            temporary_workspace_created=True, temporary_workspace_removed=True,
            input_fingerprints_verified=True, source_fingerprints_verified=True)
        _parent_bindings(report)
    engine = report["engine"]
    _expect(engine, r5py="1.1.7", sha256=baseline.ENGINE_SHA256, jvm_started=True, classpath_verified=True,
        temporary_directory_verified=True, python_routing_jobs=1, default_configuration_files=[],
        python_guard_scope="Python file mutations and socket operations; not a Java/native sandbox")
    _require(type(engine["java_version"]) is str and engine["java_version"].startswith("21.")
        and type(engine["max_heap_bytes"]) is int and 0 < engine["max_heap_bytes"] <= 1024 ** 3
        and type(engine["rasterio_imported"]) is str and bool(engine["rasterio_imported"]), "Invalid pinned native runtime.")
    baseline.reviewed._global_corrections(report, engine)
    _expect(report["itinerary_adapter"], legs_snapshotted=3900)
    _expect(report["walking_correction"]["origin"], routers_created=128, origins_initialized=128,
            states_registered=144, reverse_states_rebuilt=32)
    _expect(report["walking_correction"]["geometry"], segments_constructed=144)
    _equal(report["warnings"], ["The currently loaded GTFS data sets do not define any services on 2026-10-14."],
           "The audited pre-rebase service-date warning")


def validate_stop_permissions(report):
    """Rebuild eighteen derived fields while preserving every raw observation."""
    if type(report) is not dict:
        return ["Expected a stop-permission report object."]
    problems, diagnostics = [], []
    try:
        _scope(report)
        for query in report["queries"]:
            active = _projection(query["projection_key"], query["family"], report["projections"][query["projection_key"]])
            diagnostics.append(_query(query, active))
    except previous.ERRORS as error:
        problems.append("Stop-permission validation failed. " + str(error))
    totals = {field: sum(case[field] for case in diagnostics) for field in TOTALS}
    report.update(totals, stop_permissions_verified=not problems, cases_passed=len(diagnostics), case_diagnostics=diagnostics,
                  native_stop_permissions_respected=not problems and totals["native_forbidden_options"] == 0)
    return problems
