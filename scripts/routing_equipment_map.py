"""Check mapped equipment and its connecting paths separately on each physical level."""
from __future__ import annotations

from collections import defaultdict

from homereach.transport.gtfs import require
from routing_cooper_bridge import extract_ways
from routing_footscray_walks import BEFORE_GATE, OSM_HASH, mm, shortest

# Only the extra features needed alongside the two archived bridge walks.
SUPPLEMENT = {
    # Hyde / Irving street connections, escalators and lifts
    51335779, 1392282723, 1392282724, 1424726649,
    1392028869, 1412090320, 1424726648, 1392028870, 1529942855, 1424726647,
    # McNab descent and forecourt
    51335811, 1392282720, 241661385, 1412090321, 1392282717, 1392282715, 1161956935,
    # Flinders platform outlines and links to the lifts
    113689449, 1476663841, 46330984, 1166108780, 1166108781, 1420649139, 1388936534,
    # Flinders stairs, forward escalators and corridors
    1159871374, 1159871375, 185737817, 185737822, 1420649122, 1420636906,
    1420649123, 1420649125, 185737823, 1420649147, 1388145058, 1420649120, 1420649118, 1420649119,
    # Two service roads intersect an excluded shortcut to the Hyde lift.
    485980988, 485980991, 1116205392,
    # Diagnostic links from the platforms 8/9 lift to the same finish via Swanston Street.
    1420649145, 1420649157, 1420649158, 717565131, 46330919, 1163237368, 46324976,
}
HYDE, IRVING = "Hyde Street", "Railway Place"
# Shared approach to the GTFS entrance, branch to lift, stairs way, escalator way, lift node.
APPROACH = {
    HYDE: (12888161651, 12888161651, 1032787630, 51335779, 12888161643),
    IRVING: (13003647730, 12885987592, 1392028868, 1392028869, 12885987585),
}
DESCENT = (51335781, 1392282720, 12888161638)
# Platform outline, stair and escalator ways, lift node at Flinders Street.
PLATFORMS = {
    "8": (113689449, 185737817, 1420649122, 5856680745),
    "9": (1476663841, 185737817, 1420649122, 5856680745),
    "10": (46330984, 185737822, 1420636906, 12856944708),
}
MODES = ("stairs", "escalator", "lift")


def extract(path):
    return extract_ways(path, SUPPLEMENT)


def combine(original, extra):
    require(original["sha256"] == extra["sha256"] == OSM_HASH
            and set(map(int, extra["ways"])) == SUPPLEMENT, "Unexpected map supplement.")
    layers = []
    for field in ("ways", "nodes"):
        a, b = original[field], extra[field]
        require(all(a[k] == b[k] for k in a.keys() & b.keys()), "Conflicting street map records.")
        layers.append({int(k): v for k, v in (a | b).items()})
    return tuple(layers)

# Never join levels just because their coordinates or lift nodes coincide.
GROUND = {263351078, 1032787629, 1392282723, 1392282724, 1415089840, 1412090320, 1392028870,
          1529942855, 241661384, 241661385, 1392282717, 1392282715, 1161956935}
DECK = {1032787628, 1424726649, 1415089841, 1424726648, 1424726647, 1392028876,
        229676858, 51335811, 1412090321}
PLATFORM = {1159871374, 1159871375, 1166108780, 1166108781, 1388936534}
CONCOURSE = {1420649123, 1420649125, 185737823, 1420649147, 1388145058,
             1420649120, 1420649118, 1420649119, 1420649139}


def permitted(tags):
    return (tags.get("access", "yes") in {"yes", "designated"}
            and tags.get("foot", "yes") in {"yes", "designated"}
            and not tags.keys() & {"access:conditional", "foot:conditional", "oneway:foot",
                                   "foot:forward", "foot:backward", "opening_hours", "construction"}
            and tags.get("oneway", "no") == "no" and tags.get("barrier") in (None, "kerb"))


def flat_graph(ways, nodes, keys, level, *, diagnostic_gate=None):
    def admitted(node):
        attrs = nodes[node]["tags"]
        if node == diagnostic_gate:
            require(attrs.get("barrier") == "turnstile", "Missing Swanston gate.")
            return permitted({k: v for k, v in attrs.items() if k != "barrier"})
        return permitted(attrs)

    graph = defaultdict(list)
    for key in sorted(keys):
        way = ways[key]
        attrs, ids = way["tags"], way["refs"]
        kind = attrs.get("highway")
        require(permitted(attrs) and "conveying" not in attrs and attrs.get("level", "0") == level
                and kind in {"footway", "pedestrian", "cycleway", "corridor"}
                and (kind != "cycleway" or attrs.get("foot") in ("yes", "designated"))
                and (level != "1" or attrs.get("bridge") == "yes"), "Unreviewed connecting way.")
        for a, b in zip(ids, ids[1:]):
            if not all(admitted(n) for n in (a, b)):
                continue
            length = mm(nodes[a]["point"], nodes[b]["point"])
            require(length > 0, "Invalid walking segment.")
            graph[a].append((b, key, length))
            graph[b].append((a, key, length))
    return graph


def trace(graph, first, last):
    distance, next_step = shortest(graph, last, 200_000)
    require(first in distance, "Disconnected equipment or landing.")
    vertices, links = [first], []
    while vertices[-1] != last:
        n, k = next_step[vertices[-1]]
        vertices.append(n)
        links.append(k)
    return dict(nodes=vertices, ways=links, mm=distance[first])


def vertical(ways, nodes, assets, mode, *, descending=False, flinders=False):
    """Use the declared physical link, with separate evidence for operating direction."""
    key = assets[MODES.index(mode)]
    if mode == "lift":
        attrs = nodes[key]["tags"]
        levels = {"-1;0", "0;-1"} if flinders else {"0;1"}
        if key == APPROACH[IRVING][-1]:
            levels = {None}  # Only the incident street and deck links give the levels here.
        require(permitted(attrs) and attrs.get("highway") == "elevator"
                and attrs.get("level") in levels, "Unverified lift or levels.")
        return dict(node=key, start=key, end=key, levels=attrs.get("level"))

    attrs, refs = ways[key]["tags"], ways[key]["refs"]
    escalator = mode == "escalator"
    direction = ("forward" if flinders else "yes") if escalator else None
    levels = "-1;0" if flinders else ("1;0" if descending else "0;1")
    require(len(refs) == 2 and all(permitted(nodes[n]["tags"]) for n in refs)
            and permitted(attrs) and attrs.get("highway") == "steps"
            and attrs.get("conveying") == direction and attrs.get("level") == (None if key == 1420649122 else levels)
            and (flinders and escalator or attrs.get("incline") == ("down" if descending else "up")),
            "Incorrect equipment, level or escalator direction.")
    return dict(way=key, start=refs[0], end=refs[1], conveying=direction)


def approach(feature, mode, ground, ways, nodes):
    props = feature["properties"]
    street = props["street"]
    entrance, junction, *assets = APPROACH[street]
    branch = junction if mode == "lift" else entrance
    cut = props["nodes"].index(branch)
    prefix = props["nodes"][:cut + 1]
    equipment = vertical(ways, nodes, assets, mode)
    link = trace(ground, branch, equipment["start"])
    street_mm = sum(mm(nodes[a]["point"], nodes[b]["point"]) for a, b in zip(prefix, prefix[1:]))
    # EN4 and EN11 each supply both the stair and escalator pathway from that entrance.
    # A lift has a separate entrance. Only in that case is the spur added to the walk.
    return dict(branch=branch, start=prefix[0], street_mm=street_mm + (link["mm"] if mode == "lift" else 0),
                connection=link, equipment=equipment)


def inspect(ways, nodes, features):
    ground = flat_graph(ways, nodes, GROUND, "0")
    deck = flat_graph(ways, nodes, DECK, "1")
    platform = flat_graph(ways, nodes, PLATFORM, "-1")
    concourse = flat_graph(ways, nodes, CONCOURSE, "0")

    intersections = sorted(set(ways[1116205392]["refs"]) &
                           (set(ways[485980988]["refs"]) | set(ways[485980991]["refs"])))
    require(intersections == [10209020947, 12908836153] and ways[485980988]["tags"]["access"] == "private"
            and all(nodes[n]["tags"].get("highway") != "crossing" for n in intersections),
            "Reassess the excluded service-road crossing.")

    descents, walks = {}, {}
    for down in MODES:
        asset = vertical(ways, nodes, DESCENT, down, descending=True)
        descents[down] = dict(equipment=asset, forecourt=trace(ground, asset["end"], BEFORE_GATE))
    for feature in features:
        street = feature["properties"]["street"]
        walks[street] = {}
        for up in MODES:
            record = approach(feature, up, ground, ways, nodes)
            start = record["equipment"]["end"]
            record["deck"] = {down: trace(deck, start, d["equipment"]["start"]) for down, d in descents.items()}
            walks[street][up] = record

    exits = {}
    for number, (outline, *assets) in PLATFORMS.items():
        edge = ways[outline]
        require(edge["tags"].get("name") == "Platform " + number and edge["tags"].get("railway") == "platform"
                and edge["tags"].get("level") == "-1", "Unexpected platform boundary.")
        exits[number] = {}
        for mode in MODES:
            asset = vertical(ways, nodes, assets, mode, flinders=True)
            candidates = set(edge["refs"]) & platform.keys()
            distance, _ = shortest(platform, asset["start"], 200_000)
            reachable = sorted((distance[n], n) for n in candidates if n in distance)
            require(reachable, "Equipment does not connect to the arrival platform.")
            exits[number][mode] = dict(equipment=asset, platform=trace(platform, reachable[0][1], asset["start"]),
                                       concourse=trace(concourse, asset["end"], ways[185737824]["refs"][0]))
    return dict(approaches=walks, descents=descents, exits=exits, excluded_intersections=intersections)

def swanston_links(ways, nodes, stops):
    """Trace only mapped links. Missing level tags and payment evidence remain unresolved."""
    lift = PLATFORMS["8"][-1]
    fence = ways[717565131]
    require(fence["tags"].get("barrier") == "fence" and 6738695240 in fence["refs"],
            "Recheck the Swanston barrier line.")
    alternatives = []
    for label, corridor, candidate, gate in (
        ("sEN2", 1420649145, 13316343402, 6738695240),
        ("sEN3", 1420649158, 13306187130, None),
        ("sEN3", 1420649157, 13306187131, None),
    ):
        require(nodes[candidate]["tags"].get("railway") == "subway_entrance"
                and candidate in ways[corridor]["refs"], "Unmatched exit marker.")
        inside = flat_graph(ways, nodes, CONCOURSE | {corridor}, "0", diagnostic_gate=gate)
        outside = flat_graph(ways, nodes, {corridor, 46330919, 1163237368, 46324976}, "0")
        approach = trace(inside, lift, candidate)
        onward = trace(outside, candidate, 591431019)
        boundary = [n for n in approach["nodes"] if n in fence["refs"]]
        require(boundary == ([gate] if gate else []) and corridor in approach["ways"]
                and onward["ways"][0] == corridor, "Recheck the candidate boundary.")
        location = stops["vic:rail:FSS_" + label]
        gap = mm(nodes[candidate]["point"], (float(location["stop_lon"]), float(location["stop_lat"])))
        alternatives.append(dict(exit=label, marker=candidate, gap_mm=gap, turnstile_on_trace=gate,
                                 from_lift=approach, to_original_finish=onward, used_for_commute=False,
                                 level_continuity_verified=False, gate_operation_verified=False))
    return alternatives
