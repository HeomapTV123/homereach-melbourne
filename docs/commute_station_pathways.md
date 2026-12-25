# Gates and level changes at Footscray and Flinders Street

**The closest entrance is a poor starting assumption at Footscray.**
The GTFS entrance nearest the McNab Avenue reference leads to a level
change in the feed. Another entrance has a direct fare gate to platform 5.
At Flinders Street the train feed lists no gate pathways, even though the
[street walks](commute_station_directions.md#platform-9) pass a mapped
Myki turnstile. Keep passenger estimates disabled.

This is an independent inspection of the metropolitan train feed for
13 October 2026. The [report](evidence/routing_station_pathways_2026-12-22.json)
uses the earlier Windows walk observations and Linux direction evidence.
The [Windows direction comparison](commute_station_directions.md#windows-verification)
then reproduced all 1,096 entrance and platform results from the new
Windows observations. Replaying the archived pathways requires no native run.

## Footscray platform 5

All [170 scheduled trips in the pilot pair](commute_station_walks.md#which-paths-matter-for-this-commute)
use stop `26508`. The table includes every declared entrance called McNab
Ave. Distances are straight-line separations from the provisional street
reference. The seconds sum only the supplied GTFS pathways starting at each
entrance. They exclude the approach from the street reference.

| GTFS entrance | Separation | Minimum sum of pathway seconds | Same-level path to platform 5 |
| --- | ---: | ---: | --- |
| `FSY_EN6` | 8.023 m | 252 | None |
| `FSY_LI3` | 10.309 m | 66 | Walkway to EN9 and fare gate |
| `FSY_EN8` | 22.392 m | 48 | Walkway to EN9 and fare gate |
| `FSY_EN7` | 34.541 m | 42 | Walkway to EN9 and fare gate |
| `FSY_EN9` | 35.220 m | 30 | Direct fare gate |

Station node IDs in the text omit the `vic:rail:` prefix. EN6 has only
one incident pathway. It is a walkway to DP5 from Level 0 to Level 1.
The minimum path returns by stairs to EN7 on Level 0, follows the walkway
to EN9 and crosses a fare gate to `26508`. A level change on a walkway
alone cannot establish the slope or equipment available there.

The nearest declared entrance to mapped turnstile `6208159034` is EN9,
4.664 m away. The feed gives EN9 a one-way fare gate towards platform 5
and a separate exit gate back.

**EN9 is the strongest candidate for this particular walk.** In the
[original platform 5 path](evidence/routing_station_walks_windows_2026-12-22.json),
edges `3593936` and `3593938` cover 35.575 m to street vertex `722309`.
EN9 is 0.493 m from that vertex. The next edge, `1502690`, starts there
and its next geometry point is the turnstile. This ordering supports a
possible handoff from the street to the station. Keep the IDs separate
until the entrance and paid boundary are confirmed. Adding the full
street walk and the gate pathway could count the same movement twice.

Removing all gate pathways still leaves an EN6 to platform 5 path with
a sum of 1,302 seconds. It passes through boarding records `15519` and
`22240` and changes levels on walkways. Excluding intermediate boarding
records disconnects that pair in this test. A path found after deleting
gate records cannot establish permission to enter a paid area.

## Flinders Street exits

`FSS_sEN1`, labelled Flinders St, lies 1.350 m from the lower stair
reference. Each of the three scheduled arrival platforms has a path up
to Level 1, across the concourse and down stairs to this exit on Level 0.

| Platform | Stop | First decision point | Escalator, walkway, stairs | Stairs, walkway, stairs |
| --- | --- | --- | ---: | ---: |
| 8 | `12205` | DP5 | 66 + 84 + 12 = 162 s | 90 + 84 + 12 = 186 s |
| 9 | `12204` | DP5 | 66 + 84 + 12 = 162 s | 90 + 84 + 12 = 186 s |
| 10 | `12203` | DP6 | 66 + 102 + 12 = 180 s | 90 + 102 + 12 = 204 s |

These are sums of feed fields. Parallel stairs and escalators have
distinct pathway IDs. The bidirectional escalator record for platform 9
does not identify the individual escalator in the street graph or resolve
the [wrong-way movement](commute_station_walks.md#platform-9-direction-conflict).
The check keeps both source descriptions.

Twelve of the 14 original Flinders street walks touch turnstile node
`6738750072`, including all three exits above. None of the 157 Flinders
pathway rows uses fare or exit gate mode. The nearest entrance to the
mapped gate is 24.101 m away. The Outer Concourse node `FSS_CN1` is
5.121 m from the turnstile, at the start of directed edge `1263528`.
The feed classifies CN1 as a generic node. Its proximity cannot supply
the missing gate record. Do not infer a gate-free exit.

Two other checks expose limits on interpreting the graph.

- The apparent same-level path from platform 1 to sEN1 passes through
  Degraves St entrance dEN1 and replacement-bus stop `26170`. When other
  boarding records are excluded, that same-level path disappears.
- Between dDP4 and LI7, the feed records a direct 120-second bidirectional
  lift. In both directions, the minimum sum is 96 seconds via platform 1
  with a 90-second stair pathway and a six-second walkway. This explains
  why a minimum alone cannot identify a lift journey. The earlier
  [street probe](commute_station_walks.md#shared-level-probe) returned to
  the same vertex and established no vertical movement.

## Scope and checks

The [reader](../scripts/check_routing_station_pathways.py) verifies the
outer ZIP against the project snapshot and reads only the reviewed train
member. It verifies the three source table fingerprints and inventories
and checks all 98 selected stop records against the accepted inspection.
The [station graph](../scripts/routing_station_pathways.py) follows
[GTFS pathways](https://gtfs.org/documentation/schedule/reference/#pathwaystxt)
and [relative GTFS level indices](https://gtfs.org/documentation/schedule/reference/#levelstxt).
No numerical relationship to an OSM level is assumed.

| Station | Entrances | Boarding records | Pathway rows | Directed arcs | Fare / exit gate rows | Walkways between levels |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Footscray | 15 | 8 | 63 | 113 | 7 / 6 | 7 |
| Flinders Street | 11 | 14 | 157 | 314 | 0 / 0 | 37 |

The audit keeps all direct boarding records, including replacement stops
and rows without an active trip. Footscray searches go from entrance to
platform. Flinders Street searches go from platform to exit. Entrances
include every child with `location_type=2`, regardless of its ID prefix.
The closest by spherical distance (radius 6,371,008.8 m) is a comparison
point only. All 274 pairs are checked under four conditions.

| Report field | Allowed pathways | Footscray pairs reached | Flinders pairs reached |
| --- | --- | ---: | ---: |
| `recorded` | As supplied | 120 | 154 |
| `unpowered` | Exclude moving walkways, escalators and lifts | 120 | 154 |
| `same_level` | Also exclude stairs and all changes of level index | 60 | 8 |
| `without_gates` | Exclude only fare and exit gates | 120 | 154 |

Each arc retains the original pathway ID and direction. Mode 7 exit gates
are one-way. Every selected record supplies a positive traversal time.
The audit rejects invalid or absent times instead of assigning a zero cost.
Equal sums are resolved by fewer arcs and then the ordered source IDs and
directions. A null result means no path under that condition. Each nearest
entrance comparison also excludes all other boarding records in a separate
calculation. The gate comparison uses the original OSM walk and the recorded
GTFS path. A gate on both is evidence of two observations, with identity
still unresolved.

On 22 December 2026 two reads produced byte-identical JSON. A separate
Floyd–Warshall calculation from the original archive matched all 1,096
pair results, 88 nearest-entrance results excluding other boarding
records and eight results for the two level probes. All 74 returned
nearest-entrance and level-probe traces replayed in source direction
with their recorded costs.

## Reproduce

From the repository root in the project Python environment, with the
original `data\raw\transport\gtfs.zip` in place, run the following.
The check needs no JAR, new street build or network connection.

```bat
python -B scripts\check_routing_station_pathways.py --json
python -B -m pytest tests\test_routing_station_pathways.py
```

Use `--gtfs` for a different location of the same original ZIP. Exit 0
means the diagnostic completed, 2 indicates a missing prerequisite and
1 signals failed validation. The offline tests replay the archived source
rows without the full ZIP. The [entrance and overlap check](commute_station_entrances.md)
now compares the McNab platform fork and the Flinders gate with these
pathways. It keeps the two entrance matches provisional.

Street evidence © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright),
[ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/), from Geofabrik's
1 October 2026 Victoria extract. Timetable and pathways derived from the
State of Victoria, Department of Transport and Planning, Transport Victoria
[GTFS Schedule](https://opendata.transport.vic.gov.au/dataset/gtfs-schedule),
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
