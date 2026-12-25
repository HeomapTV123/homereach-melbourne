"""Check the two pilot paid boundaries against archived paths and OSM object order."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "src")]

import check_routing_station_entrances as previous
from audit_routing_walk_topology import _validated_way, parse_tags
from routing_development_network_validation import _require
from routing_station_directions import _matches
from routing_station_entrances import entrances
from routing_station_pathways import GATES


EVIDENCE_DIR = ROOT / "docs/evidence"
ENTRANCES = "routing_station_entrances_2026-12-22.json"
BOTH = "footscray_flinders_access_2026-11-18.opl.txt"
FLINDERS = "flinders_access_2026-12-21.opl.txt"
DIGESTS = {
    ENTRANCES: "44031868b75bc87abb931a687c599a9015dd81847a5c1ab08feb8f9a81ec9d66",
    BOTH: "f12daf766bad7e9d7ced70f2eb02c65f9e7bcaa58f75c782441e428f2a933a87",
    FLINDERS: "9a5078408cd20a04081a10616b0d7d07c025a63d4a5f78181cdce8318119f82d",
}
# A mapped crossing supplies neither a lane assignment nor an incremental wait.
UNRESOLVED = dict(physical_gate_id_verified=False, operating_direction_on_service_date=None,
                  extra_gate_seconds=None)


def _read(name):
    data = (EVIDENCE_DIR / name).read_bytes()
    if name == BOTH:  # The November text receipt was fingerprinted with LF endings.
        data = data.replace(b"\r\n", b"\n")
    _require(hashlib.sha256(data).hexdigest() == DIGESTS[name], f"Reviewed evidence changed at {name}.")
    return data


def baseline():
    archived = json.loads(_read(ENTRANCES))
    nodes, ways, seen = {}, {}, {}
    for name in (BOTH, FLINDERS):
        for line in _read(name).decode("utf-8").splitlines():
            key, *fields = line.split()
            _require(seen.setdefault(key, line) == line, "Conflicting OSM records.")
            if key.startswith("w"):
                way, refs, tags = _validated_way(line)
                ways[way] = dict(refs=refs, tags=tags)
            else:
                _require(key.startswith("n"), "Expected a node or way.")
                tags = parse_tags(next(f for f in fields if f.startswith("T")))
                point = [float(next(f[1:] for f in fields if f.startswith(axis))) for axis in "xy"]
                nodes[int(key[1:])] = dict(tags=tags, point=point)
    native, stations, timetable = previous.baseline()
    _require(previous.analyse(native, stations, timetable) == archived, "Entrance replay changed.")
    return native, stations["source"]["pathways"], archived, nodes, ways


def _ordered_nodes(indices, edges, sources):
    """Bind directed edge geometry to contiguous source nodes, collapsing only shared ends."""
    trail = []
    for index in indices:
        edge = edges[index]
        records = sources[edge["osm_way_id"]]
        positions = []
        for point in edge["geometry"]:
            hits = [i for i, node in enumerate(records) if _matches(point, node)]
            _require(len(hits) == 1, "Missing or ambiguous source point.")
            positions.append(hits[0])
        step = positions[1] - positions[0]
        _require(abs(step) == 1 and all(b - a == step for a, b in zip(positions, positions[1:])),
                 "Non-contiguous source geometry.")
        ids = [records[i]["node_id"] for i in positions]
        _require(not trail or trail[-1] == ids[0], "Disconnected source nodes.")
        trail.extend(ids[1:] if trail else ids)
    return trail


def _gate_pairs(entries, paths, branches):
    """Look for a unique directed entry and a separate exit for each platform."""
    matches = {}
    for entry in entries:
        pairs = {}
        for branch in branches:
            key = branch["stop_id"]
            between = [p for p in paths if {p["from_stop_id"], p["to_stop_id"]} == {entry, key}
                       and p["pathway_mode"] in GATES]
            gate = {(p["from_stop_id"], p["pathway_mode"], p["is_bidirectional"]): p["pathway_id"]
                    for p in between}
            if len(between) == 2 and gate.keys() == {(entry, "6", "0"), (key, "7", "0")}:
                pairs[key] = dict(entry_id=gate[entry, "6", "0"], exit_id=gate[key, "7", "0"])
        if len(pairs) == len(branches):
            matches[entry] = pairs
    return matches


def _footscray(entries, paths, prior, nodes, ways, edges, sources):
    access = prior["access"]
    entry = access["entrances"]["stop_id"]
    matches = _gate_pairs(entries, paths, access["branches"])
    _require(list(matches) == [entry] and entries[entry]["stop_name"] == "McNab Ave",
             "Expected a unique directed gate match for the McNab approach.")
    prefix = access["street"]["kept_edges"] + [access["gate_edge"]]
    approach = _ordered_nodes(prefix, edges, sources)
    crossing = sources[edges[prefix[-1]]["osm_way_id"]]
    gates = [n["node_id"] for n in crossing if n["barrier"] == "turnstile"]
    _require(approach[0] == prior["reference_nodes"]["origin"] and approach[0] in ways[28615601]["refs"]
             and gates == [access["gate_node"]] == approach[-2:-1], "Wrong McNab gate or approach.")
    branch_way = ways[241661387]["refs"]
    fork = branch_way.index(approach[-1])
    platforms = []
    for branch in access["branches"]:
        key = branch["stop_id"]
        edge = branch["edge"]
        outgoing = _ordered_nodes([edge], edges, sources)
        marker = outgoing[-1]
        _require(edges[edge]["osm_way_id"] == 241661387 and outgoing[0] == approach[-1]
                 and abs(branch_way.index(marker) - fork) == 1
                 and nodes[marker]["tags"].get("entrance") == "main"
                 and matches[entry][key]["entry_id"] == branch["fare_gate"], "Invalid platform marker or gate.")
        platforms.append(dict(platform=branch["platform"], stop_id=key, main_tag_after_gate=marker,
                              **matches[entry][key]))
    _require(len({b["main_tag_after_gate"] for b in platforms}) == 2, "Expected two distinct platform markers.")
    return dict(entrances_checked=len(entries), matching_entrances=list(matches), approach_nodes=approach,
                gate_node=gates[0], crossing="unpaid_to_paid", platforms=platforms, **UNRESOLVED)


def _corridor(way_id, entries, nodes, ways):
    way = ways[way_id]
    refs = way["refs"]
    gates = [k for k in refs if nodes[k]["tags"].get("barrier") == "turnstile"]
    markers = [k for k in refs if nodes[k]["tags"].get("railway") == "subway_entrance"]
    _require(way["tags"]["highway"] == "corridor" and len(gates) == len(markers) == 1
             and refs.index(gates[0]) < refs.index(markers[0]), "Expected a gate before the entrance marker.")
    endpoint, stairs = refs[-1], None
    if way_id == 185737824:
        stair = ways[46325052]
        lower, upper = stair["refs"]
        _require(upper == endpoint == markers[0] and stair["tags"]["highway"] == "steps"
                 and stair["tags"]["incline"] == "up" and stair["tags"]["ramp"] == "no"
                 and lower in ways[46324976]["refs"], "Disconnected or reversed exit stairs.")
        endpoint, stairs = lower, int(stair["tags"]["step_count"])
    match = entrances(nodes[endpoint]["point"], entries)
    return dict(way=way_id, gate=gates[0], tagged_entrance=markers[0], ref=nodes[markers[0]]["tags"]["ref"],
                endpoint=endpoint, stairs=stairs, nearby_entrance=match["stop_id"], matched_walks=0,
                gap_m={e["stop_id"]: e["gap_m"] for e in match["ranked"]})


def _flinders(entries, paths, prior, nodes, ways, edges, sources):
    _require(not any(p["pathway_mode"] in GATES for p in paths), "Reassess Flinders gate coverage.")
    expected = {(p["to_stop"], mode) for p in prior["pairs"] for mode in ("escalator", "stairs")}
    walks = [(r["stop_id"], r["ascent"]) for r in prior["egress"]]
    _require(len(walks) == len(expected) == 6 and set(walks) == expected, "Incomplete exit walk coverage.")
    selected, other = [_corridor(k, entries, nodes, ways) for k in (185737824, 1420649145)]
    a, b = selected["nearby_entrance"], other["nearby_entrance"]
    corridor = ways[selected["way"]]["refs"]
    control = ways[other["way"]]["refs"]
    _require(corridor[0] == control[0] and set(corridor).intersection(control) == {corridor[0]}
             and selected["ref"] == other["ref"] == "1" and a != b and a == prior["exit"]["stop_id"]
             and selected["endpoint"] == prior["reference_nodes"]["destination"]
             and entries[a]["stop_name"] == "Flinders St" and entries[b]["stop_name"] == "Swanston St",
             "Ambiguous parallel corridors or mismatched endpoints.")
    by_id = {p["pathway_id"]: p for p in paths}
    intervals = set()
    for row in prior["egress"]:
        ids = row["street"]["excluded_edges"]
        start = next((i for i, k in enumerate(ids) if edges[k]["osm_way_id"] == selected["way"]), None)
        _require(start is not None, "Missing Flinders corridor.")
        suffix = _ordered_nodes(ids[start:], edges, sources)
        _require(suffix == corridor + [selected["endpoint"]] and row["gate_node"] == selected["gate"]
                 and not any(edges[k]["osm_way_id"] == other["way"] for k in ids), "Different Flinders gate.")
        trace = row["gtfs"]
        _, dp, cn, exit_id = trace["stop_ids"]
        walk, stairs = [by_id[k] for k in trace["pathway_ids"][-2:]]
        _require(exit_id == a and trace["reverse"][-2:] == [True, True]
                 and (walk["from_stop_id"], walk["to_stop_id"], walk["pathway_mode"]) == (cn, dp, "1")
                 and (stairs["from_stop_id"], stairs["to_stop_id"], stairs["pathway_mode"]) == (a, cn, "2")
                 and walk["is_bidirectional"] == stairs["is_bidirectional"] == "1",
                 "Changed exit direction or pathway type.")
        intervals.add((dp, cn))
        selected["matched_walks"] += 1
    return dict(entrances_checked=len(entries), pathway_rows=len(paths), gtfs_gate_rows=0,
                crossing="paid_to_unpaid", missing_gate_intervals=[list(x) for x in sorted(intervals)],
                corridors=[selected, other], **UNRESOLVED)


def analyse(native, paths, prior, nodes, ways):
    worker = native["worker"]
    edges = {e["edge_index"]: e for e in worker["station_walks"]["edges"] + worker["station_directions"]["extra_edges"]}
    sources = {w["way_id"]: w["nodes"] for w in worker["station_directions"]["ways"]}
    stops = {s["source_stop_id"]: s["source_fields"] for s in worker["observation"]["selected_locations"]}
    shared = set()
    for way, records in sources.items():
        if way in ways:
            _require(ways[way]["refs"] == [n["node_id"] for n in records], "Changed OSM way ordering.")
        for record in records:
            key = record["node_id"]
            if key in nodes:
                shared.add(key)
                fixed = [round(x * 10_000_000) for x in nodes[key]["point"]]
                _require(fixed == [record["lon_e7"], record["lat_e7"]], "Conflicting OSM node coordinate.")
                _require(nodes[key]["tags"].get("barrier") == record["barrier"], "Conflicting barrier tag.")

    def inspect(station, check):
        entries = {k: s for k, s in stops.items() if s["parent_station"] == station and s["location_type"] == "2"}
        rows = [p for p in paths if stops[p["from_stop_id"]]["parent_station"] == station]
        return check(entries, rows, prior, nodes, ways, edges, sources)

    return dict(schema_version=1, stage="station_boundaries", status="passed", physical_review="partial",
                service_date=prior["service_date"], timezone=prior["timezone"], evidence=DIGESTS,
                shared_osm_nodes_checked=len(shared), screening_radius_m=prior["screening_radius_m"],
                crossing_basis="layout_inference_only",
                footscray=inspect("vic:rail:FSY", _footscray), flinders_street=inspect("vic:rail:FSS", _flinders),
                gtfs_attribution=prior["gtfs_attribution"], street_attribution=prior["street_attribution"],
                **previous.LIMITS)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        report, code = analyse(*baseline()), 0
    except (OSError, ValueError, KeyError, IndexError, TypeError, StopIteration) as error:
        code = 2 if isinstance(error, FileNotFoundError) else 1
        report = dict(status="blocked" if code == 2 else "failed", errors=[str(error)], **previous.LIMITS)
    if args.json:
        print(json.dumps(report, indent=2, allow_nan=False))
    else:
        print("Boundary replay", report["status"])
        if not code:
            print("Footscray gate candidate", report["footscray"]["gate_node"])
            print("Flinders walks with an unrepresented gate",
                  report["flinders_street"]["corridors"][0]["matched_walks"])
            print("Physical review", report["physical_review"])
        print("Passenger estimates enabled", report["eligible_for_estimates"])
        for message in report.get("errors", []):
            print(message, file=sys.stderr)
    return code


if __name__ == "__main__":
    sys.exit(main())
