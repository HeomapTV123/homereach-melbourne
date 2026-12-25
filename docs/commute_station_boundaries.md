# Paid boundaries at Footscray and Flinders Street

**The station layouts support the proposed route. Operation of the individual
gates on 13 October 2026 remains unverified.** The 23 December review compares
Metro's descriptions, photographs, the [mapped objects](commute_station_access_review.md)
and the [seven walks](commute_station_entrances.md). The
[offline report](evidence/routing_station_boundaries_2026-12-23.json)
records the checks that can be reproduced from repository data. No
passenger time, fare decision or accessibility claim follows from them.

![Footscray approach and Flinders Street corridors, with the inferred paid boundaries and nearby GTFS locations](evidence/routing_station_boundaries_2026-12-23.svg)

The panels use equal scales and local east and north offsets from the
McNab approach and the Flinders corridor junction respectively. Only the
relevant portions of the walks are shown. Symbols have a fixed display
size. Distances below come from source coordinates.

## Footscray

**The public approach reaches a turnstile before either platform marker.**
[Metro's Footscray guide, pages 5–6 and 14](https://ds12k1658w1f2.cloudfront.net/wp-content/uploads/2021/06/Footscray-Station-virtual-tour-DAT-TOC-update-January-21.docx.pdf)
describes the forecourt, the separation of unpaid and paid space and the
split towards platforms 4 and 5. A [24 October 2019 photograph by Marcus Wong](https://railgallery.wongm.com/myki-vix/F137_2235.jpg.html)
shows gates at the combined platform entrance during reader work.

The archived street walk follows McNab node `2311217158`, then `12888161631`
and `2492542319`. The next node is turnstile `6208159034` on way
`241661382`. Beyond it the path forks at `2492542323`.

| Branch after the gate | OSM node tagged `entrance=main` | GTFS platform stop | Direct entry from EN9 | Separate exit back to EN9 |
| --- | --- | --- | --- | --- |
| Left to platform 4 | `3953464544` | `15521` | Mode 6 | Mode 7 |
| Right to platform 5 | `3953464542` | `26508` | Mode 6 | Mode 7 |

Of 15 declared entrances, only `vic:rail:FSY_EN9` has all four directed
records. This test uses the platform connections independently of the
distance ranking. [GTFS pathway modes and directions](https://gtfs.org/documentation/schedule/reference/#pathwaystxt)
distinguish crossing into a paid area from exiting it. Neither of the
two main tags is a suitable start for the street approach. Both are
already beyond the mapped barrier in this direction.

EN9 lies 0.493 m from the street vertex before the turnstile and 4.664 m
from the turnstile itself. Treat EN9 as a candidate for entering the
station graph. Keep the turnstile and both platform markers as separate
objects. Retain the [conditional 35.575 m street prefix](commute_station_entrances.md#footscray)
only for comparison.

## Flinders Street

**All six exit walks use the same gate and descend the same staircase.**
[Metro's Flinders Street guide, pages 3–6](https://ds12k1658w1f2.cloudfront.net/wp-content/uploads/2021/06/Flinders-St.-Station-DAT-TOC-version-update-Jan-21.docx.pdf)
distinguishes the corner stairs beneath the clocks from level access on
Swanston Street. It locates the unpaid concourse between the barriers and
the street. The [Transport Victoria precinct map](https://www.ptv.vic.gov.au/assets/DTP1124-FlindersStreetStation-Precinct-Map_Degraves-Subway_web_Stage-1_v3.pdf)
provides orientation and shows other exits. It is a schematic and gives
no individual gate coordinates.

From junction `1964021911`, both mapped corridors pass a Myki turnstile
and a node tagged `railway=subway_entrance` with **the same** `ref=1`.
The two street endpoints tell them apart. Each row was compared with all
11 declared entrances. The gaps here are spherical separations in metres.

| Corridor and gate | Tagged node | Street endpoint | To sEN1, Flinders St | To sEN2, Swanston St | Pilot walks |
| --- | --- | --- | ---: | ---: | ---: |
| `185737824` via `6738750072` | `13293687371` | `591431019` at foot of stairs | 1.350 | 34.960 | 6 |
| `1420649145` via `6738695240` | `13316343402` | `591431015` at corridor end | 37.112 | 1.318 | 0 |

The second corridor is a comparison only. Its endpoint matches the
Swanston Street candidate under the same exploratory 2 m screen. Neither
endpoint has an entrance within 1 m. The names `sEN1` and `sEN2` abbreviate
feed IDs. They cannot be equated with signed exit numbers.

Three dated observations help interpret the site.

- A [12 July 2024 photograph and caption](https://railgallery.wongm.com/flinders-street-station/H102_2151.jpg.html)
  document a sign at an earlier barrier position. Using the sign as the
  boundary could put the crossing in the wrong place.
- A [14 October 2025 photograph](https://railgallery.wongm.com/flinders-street-station/H110_7078.jpg.html)
  shows Flinders Street exit signage above a bank of gates.
- A [26 November 2025 photograph](https://railgallery.wongm.com/melbourne-station-signs/H111_8270.jpg.html)
  shows separate Swanston Street exit signage. These images by Marcus Wong
  do not assign an OSM node to any lane.

### Where the feed loses the crossing

The six walks cover stairs and escalator ascents from platforms 8, 9 and 10.
In each walk the projected decision point precedes the turnstile, then
the projected Outer Concourse point follows it. All six finish by descending
the nine steps of way `46325052`. The crossing therefore falls within the
part of the walk corresponding to one of two **walkway** records.

| Arrival platforms | Inferred paid to unpaid interval | GTFS pathway as stored | Traversal |
| --- | --- | --- | --- |
| 8 and 9 | DP5 to CN1 | `vic:rail:FSS_CN1_vic:rail:FSS_DP5_walkway_1` | Reverse |
| 10 | DP6 to CN1 | `vic:rail:FSS_CN1_vic:rail:FSS_DP6_walkway_1` | Reverse |

The records permit reverse travel along the walkway. That permission
cannot establish the operating direction of any barrier. All 157 station
pathways use modes 1, 2, 4 or 5. The feed contains no explicit gate
crossing here. Keep the missing crossing attached to the two intervals
for review. Do not insert a timed gate, count the stairs twice or use
another station's gate duration. The feed provides no breakdown showing
whether the walkway times already include a crossing.

## Decision and evidence still needed

The October street extract, schedule, operator descriptions and historic
photos support the layout. No source reviewed identifies an operating
gate lane at these coordinates during the pilot on 13 October 2026.
[Transport Victoria's realtime feeds](https://opendata.transport.vic.gov.au/dataset/gtfs-realtime)
describe service alerts. A missing alert cannot demonstrate an open gate.

For a date-specific decision, seek an operator plan or asset record
linking these entrances to their gate banks, plus access or works records
covering the scheduled crossings. Confirm entry towards Footscray platform
5 and exit towards the clocks separately. A present-day site observation
could refine the locations but cannot establish historic availability.
The 0.493 m and 1.350 m gaps remain mapping discrepancies with no assigned
walking cost. Keep passenger estimates disabled.

The [research calculation](commute_research_pilot.md) assumes the gates
operate and shows how a hypothetical extra minute at each station changes
the result. These scenarios leave the physical review open.

The [24 December access review](commute_cooper_bridge.md#physical-station-access)
checks both William Cooper Bridge approaches against these same barriers.
It records the remaining evidence needed from the operator for each site.

The [Swanston Street sEN2 review](commute_station_sen2.md) follows a
different outbound path from the platforms 8 and 9 lift. It crosses
the same fence at another turnstile before reaching the exit marker.
Wide lane identity and historical operation remain open.

## Reproduce the data checks

Run from the repository root with Python 3.12. The check reads archived
data only. It requires no JAR, live network or new Windows capture.

```bat
python -B scripts\check_routing_station_boundaries.py --json
python -B -m pytest tests\test_routing_station_boundaries.py
```

The [check](../scripts/check_routing_station_boundaries.py) verifies the
three input fingerprints, reproduces the previous entrance report and
compares the 16 nodes shared between the OSM extracts and the archived
native way records. It checks the source order of the two platform
branches and each exit walk. Only the November text extract normalises
CRLF to LF for its recorded hash. The operator documents and photographs
were reviewed separately.

A second check queried the original train ZIP with SQLite, confirming the
directed gate pairs and all Flinders mode counts. A spherical geodesic
calculation with radius 6,371,008.8 m reproduced all 22 endpoint gaps to
the displayed millimetre. The earlier Windows walks and the Linux
direction searches also reproduced both platform branches and all six
exit sequences.

Exit 0 means the data checks passed. Exit 2 indicates missing evidence
and exit 1 indicates failed validation. A passing report still records
`physical_review=partial`. The null fields for gate direction on the
service date and additional gate seconds mean unknown.

Street data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright)
under [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/), via
Geofabrik's Victoria extract of 1 October 2026. Train data derived from
the State of Victoria, Department of Transport and Planning, Transport
Victoria [GTFS Schedule](https://opendata.transport.vic.gov.au/dataset/gtfs-schedule)
under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
