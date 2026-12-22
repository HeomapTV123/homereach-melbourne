# Where the Footscray and Flinders Street walks meet the station pathways

**Keep EN9 and sEN1 as candidates.** The [replay](evidence/routing_station_entrances_2026-12-22.json)
tests how to count each part of a walk once if those entrances are confirmed.
The Flinders exit still crosses a mapped turnstile that the train feed
does not describe. Passenger estimates remain disabled.

| Location | Street distance kept under this hypothesis | What the GTFS path would cover | Unresolved separation |
| --- | ---: | --- | ---: |
| McNab Avenue to Footscray platform 5 | 35.575 m | EN9 through the fare gate to the platform | 0.493 m from the last retained vertex to EN9 |
| Flinders Street platforms 8, 9 and 10 to the stair reference | No street edges | Ascent from the platform, concourse and exit stairs to sEN1 | 1.350 m from sEN1 to the lower stair reference |

Each separation measures the difference between two mapped locations.
Neither separation represents a known connector. The check leaves both
unresolved. It makes no travel time calculation and claims no distance
saving. The scheduled trips only determine which platforms to inspect.

## Footscray

The [pathway review](commute_station_pathways.md#footscray-platform-5)
found EN6 closest to the start of the walk. The more useful question is
where the walker reaches a gate. Starting at OSM node `2311217158`, edges
`3593936` and `3593938` lead to vertex `722309`. The next point along
edge `1502690` is turnstile `6208159034`. It lies inside that edge,
4.664 m from EN9. The check stops the street portion at the preceding
vertex and keeps the entire gate edge on the station side of the split.

[Metro's Footscray guide, page 5](https://ds12k1658w1f2.cloudfront.net/wp-content/uploads/2021/06/Footscray-Station-virtual-tour-DAT-TOC-update-January-21.docx.pdf)
describes a common level approach from McNab Avenue with platform 4 to
the left after the barriers and platform 5 to the right. The original walks
share the gate edge and diverge at vertex `722310`. The first outgoing
edge turns left for platform 4 (`1502701`) and right for platform 5
(`1502702`). The sign of the turn uses the last incoming and first
outgoing geometry segments in travel order. EN9 has a direct, same-level
fare gate towards each boarding record. The check excludes the reverse
exit gates. Platform 4 provides a layout comparison only.

For platform 5 the full native walk measures 66.589 m. Keeping its first
35.575 m excludes 31.014 m, including the 4.943 m link to the stop.
The separate GTFS fare gate record from `vic:rail:FSY_EN9` to `26508`
carries 30 seconds. Adding that record to the full walk would represent
the entrance twice. The maps cannot establish exactly how much of the
excluded distance corresponds to that record.

## Flinders Street

[Metro's Flinders Street guide, pages 3–5](https://ds12k1658w1f2.cloudfront.net/wp-content/uploads/2021/06/Flinders-St.-Station-DAT-TOC-version-update-Jan-21.docx.pdf)
describes the stairs beneath the clocks and places the unpaid concourse
between the barriers and the street. Both station guides predate this
snapshot. They support comparisons of layout only.

Each of the six [direction-screened walks](commute_station_directions.md#platform-9)
has the same ordering.

1. Ascend from the platform. Decision point DP5 for platforms 8 and 9
   projects 0.632 m from the walk. DP6 for platform 10 projects 0.177 m
   from the walk.
2. Cross turnstile `6738750072`. The end of edge `1263526` and the
   start of edge `1263528` describe a single visit.
3. Pass the projected Outer Concourse node `vic:rail:FSS_CN1` on
   `1263528`. It is 0.322 m off the mapped corridor. Its closest point
   lies 5.111 m along the geometry after the gate, before the stair landing.
4. Descend edge `531247` from node `13293687371` to `591431019`.
   The GTFS path also ends by descending stairs from CN1 to
   `vic:rail:FSS_sEN1`. The native corridor and stairs measure 22.810 m
   together. Counting that section again would duplicate the approach to
   the exit.

The mapped gate falls between the projections of the two endpoints of
the GTFS walkway leading to CN1. None of the 157 Flinders pathway records
uses a fare or exit gate mode. The projection helps locate the discrepancy.
It cannot supply a gate record, a crossing time or permission to pass.

| Arrival platform | Scheduled trips on 13 October 2026 | Departures from 07:00 to before 09:00 | Native walk with escalator ascent | Native walk with stair ascent |
| --- | ---: | ---: | ---: | ---: |
| 8 | 93 | 14 | 142.094 m | 142.311 m |
| 9 | 75 | 12 | 145.123 m | 142.470 m |
| 10 | 2 | 0 | 167.733 m | 167.899 m |

Both alternatives finish on fixed stairs. Platform 9 excludes the original
142.448 m walk because edge `4406981` runs against the mapped movement.
The escalator alternative uses `4406974`. Two policies produced the same
stair route and it appears once. Matching the type of ascent cannot identify
an individual machine in GTFS.

## How the comparison works

The [offline check](../scripts/check_routing_station_entrances.py)
pins the accepted Windows direction report, the archived pathway subset
and the timetable review by SHA-256. It replays the street, direction and
station checks and uses all three scheduled platform pairs. No network,
JAR, full GTFS archive or new Windows report is needed for this replay.

The [matching code](../scripts/routing_station_entrances.py) checks all
declared entrances at each proposed boundary. Counts use unrounded
spherical distances with radius 6,371,008.8 m. The 2 m limit is an
exploratory choice for these two locations. It requires exactly one
entrance inside the radius. These counts show how the choice matters.

| Comparison point | Entrances checked | Within 0.5 m | Within 1 m | Within 2 m | Within 5 m | Second closest |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| Footscray vertex before the gate | 15 | 1 | 1 | 1 | 1 | EN7 at 8.193 m |
| Flinders lower stair endpoint | 11 | 0 | 0 | 1 | 1 | sEN2 at 34.960 m |

The same 2 m screen applies to intermediate projections. Each GTFS point
is projected onto every non-link segment in a local plane centred on that
point. The nearest segment must be unambiguous and in the expected order.
Geometry offsets use the spherical radius and local longitude scale.
All street accounting instead uses the original integer millimetres from
R5. Each street edge belongs to exactly one of the retained and excluded
lists. The stop link always belongs to the excluded list. GTFS traces
preserve the direction and supplied seconds of each pathway, with other
boarding records excluded.

On 22 December 2026 an independent read of all 688,380 stop-time rows in
the original train archive reproduced the 170 scheduled trips and 26 in
the morning window. All 26 entrance separations and 19 directed pathway
traversals across the seven walks agreed. A separate geometry check used
the Linux direction observations, spherical bearings and Shapely to
verify both platform turns and all 12 intermediate projections.

From the repository root, run the following in the project Python environment.

```bat
python -B scripts\check_routing_station_entrances.py --json
python -B -m pytest tests\test_routing_station_entrances.py
```

Exit 0 means the comparison passed. Exit 2 indicates missing evidence and
exit 1 signals failed validation. The next step is to verify the entrance
locations and the paid boundary with dated station evidence, especially
the exit from the paid concourse towards the clocks. Keep the gate
unresolved until its location and direction of passage are supported.

Street data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright)
under [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/), from
Geofabrik's 1 October 2026 Victoria extract. Timetable and pathways derived
from the State of Victoria, Department of Transport and Planning, Transport
Victoria [GTFS Schedule](https://opendata.transport.vic.gov.au/dataset/gtfs-schedule)
under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
