# How the walk to Footscray Station changes the commute

**The Nicholson Street sidewalk gave the most starts within 30 minutes.**
Its selected walk and direct train reached the lower steps at Flinders
Street within that budget for 5,964 of 7,200 start times (82.8%). Hyde
Street met it for 72 starts (1.0%) and Railway Place for none. Each result
describes one public point, one walking route and one scheduled morning.

This first comparison timed the footways only. The [William Cooper Bridge
study](commute_cooper_bridge.md) uses published stair times for two shorter
routes and tests how the train choice changes. Both studies assume usable
gates. The sample cannot establish the best route from a home or describe
typical travel for a street, suburb or rental property.

![Three public sidewalks, the selected footways, two untimed bridge alternatives and the share of morning starts within 30 and 40 minutes](evidence/routing_footscray_residential_2026-12-23.svg)

[Map geometry and OSM IDs](evidence/routing_footscray_walks_2026-12-23.geojson)
· [Summary and detailed examples](evidence/routing_footscray_residential_2026-12-23.json)
· [Whole-minute baseline data](evidence/routing_footscray_residential_2026-12-23.csv)

## Morning results

Tuesday 13 October 2026, Melbourne time. Give equal weight to each second
from 07:00:00 through 08:59:59. The [station control](commute_research_pilot.md)
is the previously reviewed McNab Avenue approach. A walk ends at the node
just before the Footscray fare gate. Each elapsed time also includes entry
to platform 5, waiting, the train and the walk out of Flinders Street.

| Starting point | Mapped walk | Walk time | Median trip | 90th percentile | Within 30 min | Within 35 min | Within 40 min | Within 45 min |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| McNab Avenue control | 35.6 m | 0:36 | 20:30 | 24:18 | 100% | 100% | 100% | 100% |
| Nicholson Street | 430.1 m | 7:11 | 27:05 | 30:53 | 82.8% | 100% | 100% | 100% |
| Hyde Street | 791.5 m | 13:12 | 33:06 | 36:54 | 1.0% | 72.7% | 100% | 100% |
| Railway Place | 1,204.4 m | 20:05 | 39:59 | 43:40 | 0% | 0% | 50.5% | 98.3% |

Durations use minutes and seconds. A budget includes its endpoint. Each
share uses all 7,200 starts, including any that lack a feasible train.
We found a train within one hour for every start in this comparison.
The percentiles describe variation across scheduled departure times.
They do not measure punctuality or the likelihood that a person leaves
at a particular time. The CSV samples only the 120 whole minutes per
point for inspection. All reported shares use the full second grid.

### What happens at 08:00?

| Start at 08:00 | Ready on platform 5 | Board | Arrive by rail | Finish at the steps | Total |
| --- | --- | --- | --- | --- | ---: |
| McNab Avenue control | 08:01:06 | 08:07 | 08:21 | 08:23:42 | 23:42 |
| Nicholson Street | 08:07:41 | 08:10 | 08:23 | 08:25:42 | 25:42 |
| Hyde Street | 08:13:42 | 08:15 | 08:29 | 08:31:42 | 31:42 |
| Railway Place | 08:20:35 | 08:22 | 08:34 | 08:36:42 | 36:42 |

At 07:00, Nicholson Street and Hyde Street both select the 07:15 train
and finish at 07:31:42. The longer walk from Hyde Street uses 6 min 01 s
that the Nicholson Street traveller spends waiting. At 08:00, that same
walking difference puts the travellers on separate trains.

## Where the walks begin

The three starts are sidewalk nodes in the 1 October 2026 Victoria street
extract. Nicholson Street uses a bus stop on the sidewalk as a public
landmark. The traveller walks to the train in every case. No private
addresses, home locations, rent values or bus rides enter the calculation.

| Sidewalk | OSM node | Longitude, latitude (WGS84) | Straight line to gate approach | Nearest mapped residential land | Crossing nodes (signal nodes) |
| --- | --- | --- | ---: | ---: | ---: |
| Nicholson Street | [9591490250](https://www.openstreetmap.org/node/9591490250) | 144.8989325, −37.8039076 | 372.3 m | 23.2 m | 3 (0) |
| Hyde Street | [13751814167](https://www.openstreetmap.org/node/13751814167) | 144.9007512, −37.8062045 | 507.6 m | 0.8 m | 6 (4) |
| Railway Place | [13816381486](https://www.openstreetmap.org/node/13816381486) | 144.9070843, −37.7985250 | 561.7 m | Inside | 11 (4) |

The links open current OSM objects. The archived snapshot controls this
study. Residential land is a proxy for nearby housing. No origin required
snapping to a different point.

### Reproducible selection

1. Verify the [pinned Victoria file](../config/routing_development_references.json).
   Keep complete candidate ways whose first node lies inside longitude
   144.875 to 144.926 and latitude −37.821 to −37.782. Assemble the
   [Footscray boundary](https://www.openstreetmap.org/relation/2399653)
   separately from all ten outer ways. Require the entire route to fall
   inside the suburb or on its boundary.
2. Use connected, bidirectional `highway=footway` segments with ground
   level or no explicit level. Include footway bridges and mapped crossings.
   Screen out restricted access, unsupported directions, elevators, fare
   gates and other barriers except kerbs. Join only at shared node IDs.
   Measure each segment on the WGS84 ellipsoid, round to millimetres and sum.
3. Run Dijkstra's algorithm from unpaid node `2492542319`. Reject a
   candidate if its shortest walk shares a road node without a mapped
   crossing. Select sidewalk nodes outside crossing ways and away from
   barrier nodes. Require a named road within 12 m and a closed residential
   land-use way within 25 m. Measure these two proximity checks in WGS84
   / UTM zone 55S (EPSG:32755).
4. Within 50 m of the 400, 800 and 1,200 m walk targets, the screen left
   1, 6 and 20 candidates respectively. Choose the smallest absolute
   difference and break ties by node ID. This selection uses no train
   times. Neither the street inventory nor the sample is exhaustive.
5. Each selected route ends via node `12888161631`, bypassing the old
   McNab start. Replace the 35.575 m control walk with the full new walk.
   Apply the [30 s gate path](commute_station_entrances.md) exactly once.
   The [physical review](commute_station_boundaries.md) leaves both gates'
   operation and the 0.493 m and 1.350 m map discrepancies unresolved.

### How assumptions change the results

Use 1 m/s for the street walk, round up once to whole seconds and require
more than 60 s before boarding. Waiting includes this margin. Compare the
38 direct train departures from 07:00 to before 10:00 to find the earliest
finish within 3,600 s. This includes trains after 09:00 for later starts.
Keep the same platform exit times and fixed final stairs as the station
control. Assume gates operate and trains run to schedule.

| Median trip | 0.8 m/s | 1.0 m/s | 1.4 m/s | 1.0 m/s plus 20 s per signal node |
| --- | ---: | ---: | ---: | ---: |
| Nicholson Street | 28:52 | 27:05 | 25:02 | 27:05 |
| Hyde Street | 36:24 | 33:06 | 29:20 | 34:26 |
| Railway Place | 44:57 | 39:59 | 34:15 | 41:18 |

The signal test adds 80 s before boarding at Hyde Street and Railway Place.
Each changes trains for 2,080 starts (28.9%) relative to its own baseline.
Several mapped nodes can belong to one intersection. The 20 s per node
is a hypothetical delay. It does not describe observed signal phases,
independent waits or safe crossing conditions.

A separate search also admits pedestrian streets, paths, fixed steps,
level transitions and cycleways explicitly open to pedestrians. The route
from Nicholson Street stays the same length. The alternatives from Hyde
Street (569.6 m) and Railway Place (735.5 m) use William Cooper Bridge and
the stairs on way `51335781`. These lengths omit vertical effort. The
dashed map segments show where these alternatives leave the timed paths.
The [stair timing comparison](commute_cooper_bridge.md#how-the-stair-times-enter-the-calculation)
retains these original walks as controls. The whole journey involves
stairs even on the footway routes.

## Run and verify

The [comparison](../scripts/check_routing_footscray_residential.py) reads
the archived geometries and the previous train report by default. Run
from the project root in Anaconda Prompt with the core environment.

```bat
conda run --no-capture-output -n homereach python -B scripts\check_routing_footscray_residential.py
conda run --no-capture-output -n homereach python -B -m pytest -q tests\test_routing_footscray_residential.py
```

Append `--json` or `--csv` to the first command to export results. To
recheck the original inputs, supply either or both options below. Rebuilding
the map needs the optional Python package `osmium` (tested with 4.4.0).
The standard replay needs no new dependencies, Java run or live network.

```bat
python -B scripts\check_routing_footscray_residential.py --osm data\raw\routing\victoria-261001.osm.pbf --gtfs data\raw\transport\gtfs.zip --json
```

The [walk search](../scripts/routing_footscray_walks.py) rebuilds the selected
GeoJSON features and the schedule check re-reads the active service day.
A missing input or dependency returns 2. A failed verification returns 1.
On 23 December 2026, the replay and full rebuild produced identical JSON.
A separate NetworkX calculation matched all five path lengths. An
independent search of the 170 direct trains for the day matched all
115,200 train choices and elapsed times (four starting points, four
scenarios and 7,200 seconds), all 16 summaries and all 480 CSV rows.

Street geometry and derived map data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright),
available under [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/),
via [Geofabrik Victoria](https://download.geofabrik.de/australia-oceania/australia/victoria-261001.osm.pbf).
Timetable data derived from the State of Victoria, Department of Transport
and Planning, Transport Victoria [GTFS Schedule](https://opendata.transport.vic.gov.au/dataset/gtfs-schedule)
under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
