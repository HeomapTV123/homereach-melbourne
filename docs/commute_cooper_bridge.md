# William Cooper Bridge and physical station access

**The bridge gets the modelled walker to Footscray platform 5 sooner
from both sidewalks.** The change leads to an earlier finish at Flinders
Street for 5,100 of 7,200 starts from Hyde Street and all 7,200 starts
from Railway Place. This comparison assumes usable stairs and gates.
The [physical review](#physical-station-access) remains partial.

![Time to platform 5, median trip and share within 30 minutes for each route](evidence/routing_cooper_bridge_2026-12-24.svg)

[Full results](evidence/routing_cooper_bridge_2026-12-24.json) ·
[Paired minute starts](evidence/routing_cooper_bridge_2026-12-24.csv) ·
[Map evidence](evidence/routing_cooper_bridge_osm_2026-12-24.json) ·
[Sidewalks and route map](commute_footscray_residential.md)

The [lift and escalator study](commute_station_equipment.md) tests all
nine combinations of bridge ascent and descent while keeping the same
finish at Flinders Street. It also checks the two Swanston Street exits
separately for routes avoiding stairs.

## How the train choice changes

Each row covers one start per second from 07:00:00 through 08:59:59 on
Tuesday 13 October 2026, Melbourne time. Both alternatives start at the
same public point on each street and end beneath the clocks. Durations
use minutes and seconds. The 90th percentile uses nearest rank.

| Sidewalk | Route | To platform 5 | Median trip | 90th percentile | Within 30 minutes |
| --- | --- | ---: | ---: | ---: | ---: |
| Hyde Street | Footway | 13:42 | 33:06 | 36:54 | 72 (1.0%) |
| Hyde Street | Bridge | 10:12 | 29:36 | 33:24 | 4,152 (57.7%) |
| Railway Place | Footway | 20:35 | 39:59 | 43:40 | 0 (0.0%) |
| Railway Place | Bridge | 13:00 | 32:24 | 36:12 | 372 (5.2%) |

**At 08:00 both bridge walks catch the 08:15 train.** They arrive at
08:29 and finish at 08:31:42. The Hyde footway catches that train too.
The Railway Place footway needs the 08:22 train and finishes at 08:36:42.

All four half-hour examples from Hyde Street give the same finish on
both routes. Just one minute after the 07:00 example, the bridge still
catches the 07:15 train while the footway needs the 07:18. Across the
whole window the bridge ties on 2,100 Hyde starts and never finishes
later at either origin. Comparing each pair of identical start times
gives a median saving of **2:00 at Hyde and 8:00 at Railway Place**.
Subtracting the two route medians gives a different quantity, 3:30 and
7:35 respectively.

The [direct train calculation](commute_research_pilot.md) tests the 38
scheduled departures from 07:00 to before 10:00, requires more than 60 s
of waiting on platform 5 and selects the earliest finish within one hour.
The wait includes the boarding allowance. The exit from platforms 8 and
9 takes 162 s in this model, including an escalator ascent and 12 s down
the nine steps beneath the clocks. The study covers two selected walks
per point. It cannot establish the fastest route from a home, a step-free
trip, the chance of catching a train or the reliability of a service.

## How the stair times enter the calculation

The [street search](../scripts/routing_footscray_walks.py) found shorter
walks of 569.574 m and 735.472 m. Those map lengths include the horizontal
traces of two staircases. The archived train feed supplies **30 seconds
per staircase**. GTFS defines [traversal time](https://gtfs.org/documentation/schedule/reference/#pathwaystxt)
as the average time for a pathway. No measured walking speed on these
stairs, riser count or elevation gain was available.

Keep the street walk up to the matched entrance, round up once at 1 m/s
and replace the rest of the mapped walk with directed station paths.
Add the fare gate path once. The following table uses the short forms
of `vic:rail:FSY_` identifiers. Both paths finish at stop `26508`.

| Component | Hyde Street | Railway Place |
| --- | --- | --- |
| Start node | `13751814167` | `13816381486` |
| Last street node and feed entrance | `12888161651` to EN11, gap 1.592 m | `13003647730` to EN4, gap 0.219 m |
| Retained walk | 467.184 m → 468 s | 641.998 m → 642 s |
| Replaced map length, including stairs | 102.390 m | 93.474 m |
| Climb from level 0 to 1 | EN11 → DP9, 30 s | EN4 → CN1, 30 s |
| Cross the deck | DP9 → DP6 → DP5, 18 + 24 s | CN1 → DP4 → DP5, 18 + 18 s |
| Descend from level 1 to 0 | DP5 → EN7, 30 s | DP5 → EN7, 30 s |
| Reach the gate | EN7 → EN9, 12 s | EN7 → EN9, 12 s |
| Enter platform 5 | EN9 → 26508, 30 s | EN9 → 26508, 30 s |
| Total to platform | 468 + 144 = 612 s | 642 + 138 = 780 s |

The [path check](../scripts/routing_cooper_bridge.py) follows consecutive
OSM nodes and checks their access tags, levels and travel directions.
Stair ways `1032787630` and `1392028868` lead up from opposite sides.
On the Irving Street approach, the unnamed 3.297 m landing on
`1415089841` links the stair to the deck. Both routes follow part of
`229676858` and descend `51335781`. The feed permits reverse traversal
on the shared descent and both deck links from DP9. The selected
Footscray paths use fixed stairs and avoid intermediate platforms.

The match requires the same order and level, with entrance offsets of
at most 2 m and internal offsets of at most 6 m. These are screening
choices. The largest internal offset is 4.253 m at DP5. Offsets use
WGS84 geodesics and add no travel time. The EN9 offset of 0.495 m
differs slightly from the earlier spherical calculation of 0.493 m.

## Sensitivity to walking assumptions

Each row changes one assumption and selects the trains again. Values
are median trips via the bridge. The [results](evidence/routing_cooper_bridge_2026-12-24.json)
include both alternatives and the paired outcomes for every case.

| Change from the baseline | Hyde Street | Railway Place |
| --- | ---: | ---: |
| Street speed 0.8 m/s | 31:32 | 35:05 |
| Street speed 1.4 m/s | 27:22 | 29:21 |
| Add 20 s per mapped signal node | 30:16 | 33:04 |
| Allow 60 s for each bridge staircase | 30:36 | 33:24 |
| Time the mapped flat sections at 1 m/s | 29:40 | 32:31 |

Doubling stair times cuts the share within 30 minutes to **37.2%**
(2,676 starts) at Hyde and **0.5%** (36) at Railway Place. Both bridge
medians stay below the corresponding footway medians in every case.
The signal case adds 40 s to each bridge walk and 80 s to each footway.
The last case removes 43.575 m and 39.451 m of stair traces from the
respective full walks, times the remaining distance, then adds only
the two stair times and the entry path. This changes platform readiness
by 4 s and 7 s. These scenarios test assumptions about this timetable.
They do not measure delays on the day.

## Physical station access

**Decision on 24 December 2026.** The desk review supports the order of
the stairs, unpaid approaches and fare boundaries on these corridors.
Actual use on the service date remains unconfirmed. The checks retain
`physical_review = partial`, leave unobserved quantities unknown and
keep passenger estimates disabled.

| Place | Evidence supporting the layout | What would finish verification |
| --- | --- | --- |
| William Cooper Bridge | [Metro's Footscray guide, pp. 4–6 and 14](https://ds12k1658w1f2.cloudfront.net/wp-content/uploads/2021/06/Footscray-Station-virtual-tour-DAT-TOC-update-January-21.docx.pdf) describes the Hyde and Irving stairs and descent to the McNab forecourt. The mapped levels and feed paths agree. | Dated operator records of public access to the two ascents, deck and common descent, including works and diversions. |
| Footscray entry | Both approaches reach node `2492542319`, then turnstile `6208159034` and fork `2492542323`. The right branch reaches marker `3953464542`. EN9 has a directed mode 6 path to platform 5. | An operator plan tying this gate bank to the mapped entrance and confirmation of entry towards platform 5 that morning. |
| Flinders Street exit | [Metro's Flinders Street guide, pp. 3–6](https://ds12k1658w1f2.cloudfront.net/wp-content/uploads/2021/06/Flinders-St.-Station-DAT-TOC-version-update-Jan-21.docx.pdf) describes the barriers, unpaid space and clocks stairs. The six reviewed walks pass turnstile `6738750072` before descending way `46325052` to `591431019`. | Identify the exit bank and confirm outward passage towards the clocks. Establish whether the concourse time includes the gate crossing. |

The [paid boundary review](commute_station_boundaries.md) locates the
Flinders crossing for platforms 8 and 9 between FSS DP5 and CN1. None
of the 157 Flinders pathway rows specifies a gate. The model adds no
separate delay there and leaves the possible extra seconds unknown.
A dated access restriction or changed gate direction requires a fresh
review before reusing the comparison.

The [station entries data](https://opendata.transport.vic.gov.au/dataset/annual-metropolitan-train-station-patronage-station-entries)
aggregate patronage. They cannot identify a particular open lane.
The reviewed public records did not establish conditions at either
gate on 13 October. A site visit could test present-day layout and
time the stairways separately in each direction. Historical operation
requires evidence covering the study window.

### Request for the missing records

Draft for [Metro Trains Melbourne](https://www.metrotrains.com.au/corporate/contact-us/).
No request has been sent.

> I am checking a historical walking and train study for Tuesday 13 October
> 2026 between 07:00 and 10:00 Melbourne time. Could you confirm whether
> the stairs from Hyde Street and Irving Street to William Cooper Bridge
> and the stairs down to the McNab Avenue forecourt were open to the public?
> Were passengers able to enter Footscray platform 5 through the platforms
> 4/5 barriers and exit Flinders Street towards the steps under the clocks?
> A public station plan identifying those banks and any dated access,
> works or diversion notices would be helpful. Does the published walk
> time from platforms 8/9 to the Outer Concourse include passing the
> barriers? I am seeking station-level information only.

## Run and verify

From the project root in Anaconda Prompt, run the [comparison](../scripts/check_routing_cooper_bridge.py)
and its [tests](../tests/test_routing_cooper_bridge.py) with Python 3.12.
The default replay uses archived evidence and needs no JAR or network.

```bat
conda run --no-capture-output -n homereach python -B scripts\check_routing_cooper_bridge.py
conda run --no-capture-output -n homereach python -B -m pytest -q tests\test_routing_cooper_bridge.py
```

Use `--json` for the full report or `--csv` for the 240 pairs at
whole-minute starts. To rebuild from the original files, use an
environment with the project dependencies and pyosmium.

```bat
python -B scripts\check_routing_cooper_bridge.py --osm data\raw\routing\victoria-261001.osm.pbf --gtfs data\raw\transport\gtfs.zip --json
```

The original files and archived inputs produced identical JSON. A separate
calculation read the source street and train data, followed the directed
station paths with NetworkX and searched all 170 direct trains for the
day. It matched all 172,800 selections and durations (two origins, two
routes, six scenarios, 7,200 starts), the 12 paired summaries and the
240 CSV rows. A passing replay verifies the calculation under the stated
assumptions. It cannot verify how gates were operated.

Street geometry and derived map data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright),
available under [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/),
via [Geofabrik Victoria](https://download.geofabrik.de/australia-oceania/australia/victoria-261001.osm.pbf).
Train data derived from the State of Victoria, Department of Transport
and Planning, Transport Victoria [GTFS Schedule](https://opendata.transport.vic.gov.au/dataset/gtfs-schedule)
under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
