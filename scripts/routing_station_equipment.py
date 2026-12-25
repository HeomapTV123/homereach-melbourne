"""Directed equipment choices for one research corridor, with a fixed finish under the clocks."""
from __future__ import annotations

from dataclasses import replace
from itertools import product

from homereach.transport.gtfs import require
from routing_equipment_map import HYDE, IRVING, MODES
from routing_footscray_walks import mm
from routing_station_pathways import shortest, station_graph

FSY = "vic:rail:FSY_"
FSS = "vic:rail:FSS_"
MODE = dict(stairs="2", escalator="4", lift="5")
ENTRY = {HYDE: ("EN11", "LI4"), IRVING: ("EN4", "LI1")}
GATE = FSY + "EN9"
CLOCKS = FSS + "sEN1"
PLATFORM = "26508"
ARRIVALS = {"8": "12205", "9": "12204", "10": "12203"}


def graph_for(stops, source, prefix):
    selected = {k: s for k, s in stops.items() if s["parent_station"] == prefix.rstrip("_")}
    levels = {row["level_id"]: float(row["level_index"]) for row in source["levels"]}
    rows = [p for p in source["pathways"] if p["from_stop_id"] in selected]
    return station_graph(selected, levels, rows)


def search(graph, start, end, up, down, *, allow_level_walk=False):
    """Walk on one level at a time and constrain both vertical directions independently."""
    def keep(origin, arc):
        a, b = graph.levels[origin], graph.levels[arc.target]
        if arc.mode == "1":
            return a == b or allow_level_walk
        if arc.mode == "6":
            return (origin, arc.target, end) == (GATE, PLATFORM, PLATFORM) and a == b and not arc.reverse
        if (a, b) == (0, 1):
            return arc.mode == MODE[up] and origin == start
        if (a, b) == (1, 0) and down:
            return arc.mode == MODE[down] and (end == PLATFORM or arc.target == end)
        return False

    links = {origin: [arc for arc in arcs if keep(origin, arc)] for origin, arcs in graph.outgoing.items()}
    path = shortest(replace(graph, outgoing=links), start, end, allow_other_platforms=False)
    if path is None:
        return None
    ids = path["stop_ids"]
    arcs = []
    for a, b, key in zip(ids[:-1], ids[1:], path["pathway_ids"], strict=True):
        arc, = [v for v in links[a] if v.identifier == key and v.target == b]
        arcs.append(dict(id=key, mode=arc.mode, seconds=arc.seconds, reverse=arc.reverse))
    return dict(stops=ids, levels=path["level_indices"], arcs=arcs, seconds=path["pathway_seconds"],
                unresolved_level_walks=path["level_changes_without_vertical_mode"])


def access(graph, street, up, down, gate_id):
    start = FSY + ENTRY[street][int(up == "lift")]
    path = search(graph, start, PLATFORM, up, down)
    require(path and not path["unresolved_level_walks"], "Missing directed Footscray equipment route.")
    arcs = path["arcs"]
    require([a["mode"] for a in arcs if a["mode"] != "1"] == [MODE[up], MODE[down], "6"]
            and arcs[0]["mode"] == MODE[up] and arcs[-1]["id"] == gate_id
            and path["stops"][-2] == GATE and not arcs[-1]["reverse"],
            "Route must ascend, descend and enter the platform once.")
    return path


def egress(graph, stop, up):
    path = search(graph, stop, CLOCKS, up, "stairs")
    require(path and path["levels"] == [0, 1, 1, 0]
            and [a["mode"] for a in path["arcs"]] == [MODE[up], "1", "2"]
            and path["stops"][-2] == FSS + "CN1" and path["arcs"][-1]["reverse"],
            "Missing ascent, concourse or final exit stairs.")
    return path


def screen_exits(graph, stop):
    """Do not silently move the finish or assume an unexplained level change is flat."""
    result = {}
    for label in ("sEN1", "sEN2", "sEN3"):
        end = FSS + label
        strict = search(graph, stop, end, "lift", None)
        candidate = search(graph, stop, end, "lift", None, allow_level_walk=True)
        require(strict is None and (candidate is None if label == "sEN1" else
                candidate and candidate["arcs"][0]["mode"] == "5" and candidate["unresolved_level_walks"]),
                "Reassess changed lift-only exit evidence.")
        result[label] = dict(name=graph.stops[end]["stop_name"], strict_path=strict,
                             diagnostic_only=candidate, used_for_commute=False)
    return result


def paths(stops, source, gate_id):
    origin = graph_for(stops, source, FSY)
    destination = graph_for(stops, source, FSS)
    approaches = {street: {up + "_" + down: access(origin, street, up, down, gate_id)
                           for up, down in product(MODES, repeat=2)} for street in ENTRY}
    exits = {p: {up: egress(destination, stop, up) for up in MODES} for p, stop in ARRIVALS.items()}
    return dict(approaches=approaches, exits=exits,
                lift_exit_screen={p: screen_exits(destination, stop) for p, stop in ARRIVALS.items()})

def offsets(stops, nodes, mapped, routes):
    """Measure reference gaps. A decision point need not be at the machinery itself."""
    def gap(stop, node):
        location = stops[stop]
        return mm(nodes[node]["point"], (float(location["stop_lon"]), float(location["stop_lat"])))

    groups = {}
    for street, approaches in mapped["approaches"].items():
        groups[street] = {}
        for mode, item in approaches.items():
            route = routes["approaches"][street][mode + "_stairs"]
            equipment = item["equipment"]
            groups[street][mode] = dict(bottom_mm=gap(route["stops"][0], equipment["start"]),
                                        top_mm=gap(route["stops"][1], equipment["end"]))
    groups["McNab descent"] = {}
    for mode, item in mapped["descents"].items():
        route = routes["approaches"][HYDE]["stairs_" + mode]
        index, = [i for i, arc in enumerate(route["arcs"]) if i and arc["mode"] == MODE[mode]]
        equipment = item["equipment"]
        groups["McNab descent"][mode] = dict(top_mm=gap(route["stops"][index], equipment["start"]),
                                             bottom_mm=gap(route["stops"][index + 1], equipment["end"]))
    for p, options in mapped["exits"].items():
        groups["Platform " + p] = {
            mode: dict(top_mm=gap(routes["exits"][p][mode]["stops"][1], info["equipment"]["end"]))
            for mode, info in options.items()}
    return groups
