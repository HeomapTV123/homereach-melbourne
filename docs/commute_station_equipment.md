# Lift and escalator alternatives on William Cooper Bridge

**Taking an escalator up and the stairs down saves six seconds in the
timetable model.** That changes the train and finish for just 156 of
7,200 starts (2.2%) at each sidewalk. The other 7,044 starts tie. The
advantage disappears under a different assumption about where the
escalator approach begins. Retain the [stairs comparison](commute_cooper_bridge.md)
as the reference until the approaches and running directions are verified.

![Median commute and time to reach platform 5 for all nine ways up and down the bridge from each sidewalk](evidence/routing_station_equipment_2026-12-24.svg)

[All results and paths](evidence/routing_station_equipment_2026-12-24.json) ·
[Whole-minute examples](evidence/routing_station_equipment_2026-12-24.csv) ·
[Additional map records](evidence/routing_station_equipment_osm_2026-12-24.json)

## What a different route changes

This experiment keeps both public sidewalk starts, Footscray platform 5
and the lower steps beneath the Flinders Street clocks fixed. Each
alternative uses the same [direct train rules](commute_research_pilot.md)
for Tuesday 13 October 2026, Melbourne time. We compare one departure
per second from 07:00:00 through 08:59:59. The model requires more than
60 s on the platform and picks the earliest finish within one hour.

Times in the table are **median whole trips in minutes and seconds**.
The first two choices describe Footscray. The third describes the
ascent from the train at Flinders Street. All rows include the final
nine steps down. Times assume available equipment and open fare gates.

| Up to bridge | Down to McNab | Up from train | Hyde Street | Railway Place |
| --- | --- | --- | ---: | ---: |
| Stairs | Stairs | Escalator | 29:36 | 32:24 |
| Escalator | Stairs | Escalator | **29:30** | **32:18** |
| Escalator | Escalator | Escalator | 29:36 | 33:12 |
| Lift | Lift | Escalator | 31:34 | 33:56 |
| Lift | Lift | Lift | 32:16 | 34:38 |
| Stairs | Stairs | Stairs | 30:00 | 32:48 |

The difference between the sidewalks comes from the position of the
descending escalator. Reaching it from Irving Street adds a walk past
the stair landing. Two escalators leave the Hyde Street time to platform
5 unchanged at 10:12. From Railway Place they increase it from 13:00
to 13:48. In that case 1,248 starts (17.3%) finish later, while 5,952
still catch the same train.

**At 08:00 from Railway Place**, the two escalators reach the platform
at 08:13:48. That leaves 72 s before the 08:15 train. The two lifts
reach it at 08:14:32, leaving only 28 s. The model takes the 08:18
instead. With the escalator ascent at Flinders Street the finish moves
from 08:31:42 to 08:33:42. Taking the lift there moves it to 08:34:24.

## Where the walking clock starts and stops

[Metro's Footscray guide, pp. 4–6](https://ds12k1658w1f2.cloudfront.net/wp-content/uploads/2021/06/Footscray-Station-virtual-tour-DAT-TOC-update-January-21.docx.pdf)
describes stairs, lifts and escalators from both sides and the McNab
forecourt. The [map checks](../scripts/routing_equipment_map.py) trace
each connection at street level and on the deck independently. Using
the same lift node on both levels requires a directed lift pathway in
the [station calculation](../scripts/routing_station_equipment.py).

| Start | Stairs or escalator entrance | Walk to entrance | Lift entrance | Walk to lift |
| --- | --- | ---: | --- | ---: |
| Hyde Street | EN11 | 467.184 m | LI4 | 501.591 m |
| Railway Place via Irving Street | EN4 | 641.998 m | LI1 | 649.439 m |

The street clock uses 1 m/s, rounded up once. The Hyde lift walk follows
the earlier prefix to node `12888161651` and adds 34.407 m. A different
500.934 m approach crosses two service ways at nodes `10209020947` and
`12908836153`. Neither node is tagged as a crossing and one service way
has private access. We excluded that shortcut. From Railway Place the
lift walk branches earlier at `12885987592` and replaces the end of the
Irving Street walk with a 17.913 m connection. The Irving lift node
has no explicit level tag. Its ground and deck links support a candidate
connection. The lift's operation and exact asset identity remain unknown.

The [GTFS pathway records](https://gtfs.org/documentation/schedule/reference/#pathwaystxt)
give 30 s per Footscray staircase, 24 s per escalator and 60 s per lift.
The descent choices lead to different links to EN9. From EN7 the walk
takes 12 s, from EN8 it takes 18 s and from LI3 it takes 36 s. Each
route uses the directed 30 s entry to `26508` once. The search excludes
intermediate platforms, exit gates and walkways that change levels.
Mapped station segments check connectivity and do not receive a second
walking cost.

**Direction is conditional.** On the October map, ways `51335779`,
`1392028869` and `1392282720` carry
[`conveying=yes`](https://wiki.openstreetmap.org/wiki/Key:conveying),
which leaves the operating direction unspecified. Incline indicates the
order of the mapped endpoints. The train feed permits the modelled
directions, including the reverse traversal from DP8 to EN8. Neither
source establishes the direction in service that morning.

## How much the assumptions matter

EN11 and EN4 each supply parallel stair and escalator paths. We start
their GTFS times at the same entrance used in the original bridge
study. Two further runs extend the street walk to the mapped escalator
base before adding the published escalator time. This may count part of
the approach twice, so we keep these runs separate.

| Changed assumption | Hyde Street median | Railway Place median |
| --- | ---: | ---: |
| Time the extra approach, escalator up and stairs down | 29:37 | 32:25 |
| Time the extra approach, escalators both ways | 29:43 | 33:19 |
| Add 30 s at each of three lifts | 33:46 | 36:08 |

The extra approach measures 7.471 m from EN11's mapped reference
and 6.134 m from EN4's. Rounding the entire street walk adds seven
seconds in both cases. With stairs down, the nominal six-second
improvement becomes a one-second disadvantage. That changes the
finish for 26 starts per origin. The extra lift wait is hypothetical.
The timetable does not isolate actual queueing time.

## Can the whole journey avoid stairs?

**No verified step-free journey reaches this fixed endpoint.**
[Metro's Flinders Street guide, pp. 3–5 and 14–15](https://ds12k1658w1f2.cloudfront.net/wp-content/uploads/2021/06/Flinders-St.-Station-DAT-TOC-version-update-Jan-21.docx.pdf)
describes lift and escalator access to the concourse, stairs under
the clocks and level entry on Swanston Street.

| Arrival platform | Escalator route | Stair route | Lift route |
| --- | ---: | ---: | ---: |
| 8 or 9 | 66 + 84 + 12 = 162 s | 90 + 84 + 12 = 186 s | 120 + 72 + 12 = 204 s |
| 10 | 66 + 102 + 12 = 180 s | 90 + 102 + 12 = 204 s | 120 + 102 + 12 = 234 s |

Only platforms 8 and 9 occur among the 38 candidate trains. Platform 10
is a separate coverage check. The map links the shared lift node
`5856680745` to both platform outlines and to the concourse. The
[forward escalator](commute_station_directions.md#platform-9) on
`1420649122` serves these platforms. The opposite escalator is excluded.

The [paid boundary review](commute_station_boundaries.md) still applies.
The mapped routes pass the clocks gate and finish at node `591431019`.
No extra gate cost is assumed. The review has no measurement of that
cost. The lift route uses LI5 to CN1 for platforms 8 and 9. Its gate
crossing remains inferred, as on the DP5 route.

We also screened destinations sEN2 and sEN3 on Swanston Street. After
a lift ascent the feed changes from level 1 to 0 on an ordinary walkway
to either exit. The stricter search cannot verify this transition.
The report shows these paths only as diagnostics. **The GTFS exits are
different endpoints and are excluded from the commute totals.**

### Returning to the same finish without the clocks stairs

We traced the map from the top of the shared platforms 8/9 lift via
each candidate exit marker, then along footways to the original finish
at `591431019`. These distances follow consecutive nodes. The offset to
the GTFS point is a separate diagnostic and contributes no walking cost.

| Feed exit | Map marker | Offset | Lift to marker | Marker to finish | Turnstile on trace |
| --- | --- | ---: | ---: | ---: | --- |
| sEN2 | `13316343402` | 3.424 m | 80.254 m | 43.152 m | `6738695240` |
| sEN3 | `13306187130` | 3.329 m | 35.328 m | 95.463 m | None identified |
| sEN3 | `13306187131` | 9.237 m | 36.457 m | 86.776 m | None identified |

The [sEN2 fare boundary review](commute_station_sen2.md) checks the
three paths against the mapped fences. Both sEN3 paths intersect
fences without a shared gate node. The corridor on way `1420649145` crosses the mapped
barrier line `717565131` at the turnstile before reaching the marker.
Ways `1163237368` and `46324976` continue towards the foot of the clocks
stairs. The map has no stairs on these three traces, but some
links lack explicit levels. Confirm the gate direction, ground levels,
kerbs and continuous public passage before timing any of them as a
step-free journey.

## Reproduce the comparison

From the repository root in Anaconda Prompt, use the core Python 3.12
environment. The [offline check](../scripts/check_routing_station_equipment.py)
reads archived inputs. It needs no R5 JAR or new Windows capture.

```bat
conda run --no-capture-output -n homereach python -B scripts\check_routing_station_equipment.py
conda run --no-capture-output -n homereach python -B -m pytest -q tests\test_routing_station_equipment.py
```

Use `--json` for the full results and `--csv` for the six displayed
choices at each whole minute. Each profile name lists bridge ascent,
bridge descent and Flinders ascent in that order. The JSON also gives
absolute offsets between map and feed points as diagnostic distances.
They have no added time. To compare against the original files, use
a Python environment with the project dependencies and pyosmium.

```bat
python -B scripts\check_routing_station_equipment.py --osm data\raw\routing\victoria-261001.osm.pbf --gtfs data\raw\transport\gtfs.zip --json
```

The raw and archived inputs produced identical JSON. There are 27
combinations and three sensitivity runs per sidewalk. A separate read
of the original OSM and GTFS files checked the mapped links, rebuilt
the directed station costs and searched the day's 170 direct trains.
It matched 432,000 train choices and durations, 60 paired summaries and
all 1,440 CSV rows. Each selection digest covers comma-separated start,
status, trip ID and duration in seconds in chronological order with LF
line endings. The [tests](../tests/test_routing_station_equipment.py)
check that a missing link, changed direction or new operating evidence
requires review.

Street geometry and derived map data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright)
under [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/),
via [Geofabrik Victoria](https://download.geofabrik.de/australia-oceania/australia/victoria-261001.osm.pbf).
Train data derived from the State of Victoria, Department of Transport
and Planning, Transport Victoria [GTFS Schedule](https://opendata.transport.vic.gov.au/dataset/gtfs-schedule)
under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
