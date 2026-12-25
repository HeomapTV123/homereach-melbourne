# Footscray to Flinders Street by direct train

**The median modelled trip took 20 min 30 s** from the McNab Avenue approach
at Footscray to the lower steps beneath the clocks at Flinders Street. On
Tuesday 13 October 2026, 90% of the modelled morning starts took at most
**24 min 18 s**. Durations ranged from 16 min 49 s to 25 min 48 s.

This research assumes both stations' gates were usable. The
[physical review](commute_station_boundaries.md) remains partial. These
figures describe a fixed timetable and two provisional reference points.
They cannot establish actual travel times, accessibility or the commute
from a rental property. Passenger estimates and routing remain disabled.

The [Footscray sidewalk comparison](commute_footscray_residential.md)
uses this calculation as its control. It replaces the McNab Avenue walk
with three routes near residential land and tests commute budgets.

![Modelled trip duration by street start. Each of the 27 slopes covers starts that select the same train. The highlighted 08:00 start takes 23 minutes 42 seconds.](evidence/routing_research_commute_2026-12-23.svg)

[Full results and train selection windows](evidence/routing_research_commute_2026-12-23.json)
· [Whole-minute starts for all seven scenarios](evidence/routing_research_commute_2026-12-23.csv)

## Four example departures

Times use the [pilot configuration](../config/routing_pilot.json) and
Melbourne local time. Start means leaving the street reference. Finish
means reaching the lower stair reference after leaving the train.

| Start | Ready on platform 5 | Depart Footscray | Arrive Flinders Street | Finish | Elapsed |
| --- | --- | --- | --- | --- | ---: |
| 07:00 | 07:01:06 | 07:05 | 07:19 | 07:21:42 | 21 min 42 s |
| 07:30 | 07:31:06 | 07:35 | 07:49 | 07:51:42 | 21 min 42 s |
| 08:00 | 08:01:06 | 08:07 | 08:21 | 08:23:42 | 23 min 42 s |
| 08:30 | 08:31:06 | 08:35 | 08:49 | 08:51:42 | 21 min 42 s |

### Why seven seconds matter at 08:00

The model requires at least 61 seconds on the platform. Reaching it at
08:01:06 leaves 54 seconds before the 08:02 departure. The last eligible
street start for that train is 07:59:53. Leaving at 08:00 gives the
following breakdown.

| Segment | Time |
| --- | ---: |
| Street walk to the entrance | 36 s |
| Footscray entrance EN9 to platform 5 | 30 s |
| Wait for the 08:07 departure | 5 min 54 s |
| Train to platform 8 | 14 min |
| Platform to the lower steps | 2 min 42 s |
| **Total** | **23 min 42 s** |

At 1.4 m/s the street walk takes 26 seconds. The same start leaves
64 seconds before the 08:02 train. It arrives at 08:14 and the model
finishes at 08:16:42, seven minutes earlier. Just four seconds of extra
entry delay would remove that advantage.

## How often does the result change?

Each second from 07:00:00 through 08:59:59 counts once, giving 7,200
possible starts per scenario. All seven scenarios found a train within
one hour for every start. We vary one assumption at a time. The last
column counts starts that select a different train from the baseline.

| Assumption | Median | 90th percentile | Changed train |
| --- | ---: | ---: | ---: |
| Baseline | 20 min 30 s | 24 min 18 s | — |
| Street walk at 0.8 m/s | 20 min 39 s | 24 min 27 s | 234 (3.25%) |
| Street walk at 1.4 m/s | 20 min 20 s | 24 min 08 s | 260 (3.61%) |
| More than 30 s before boarding | 20 min 00 s | 23 min 48 s | 780 (10.83%) |
| Extra 60 s at entry | 21 min 30 s | 25 min 18 s | 1,560 (21.67%) |
| Extra 60 s at exit | 21 min 30 s | 25 min 18 s | 0 |
| Stairs in place of the escalator | 20 min 54 s | 24 min 42 s | 0 |

Entry and exit delays have the same median effect here. An entry delay
can cost a train, while an exit delay moves each finish one minute later.
Both delays are hypothetical. No observed gate delay is available.

**Sampling matters.** On the 120 whole-minute starts the baseline median
is 20 min 42 s and the 90th percentile is 24 min 42 s. The faster walk
changes trains for 26 of 120 starts (21.67%). Departures fall on whole
minutes, so this grid repeatedly lands close to the boarding cutoff.
Sampling every second gives 260 of 7,200 (3.61%). Neither grid measures
how often real passengers arrive. Percentiles describe variation across
start times on one scheduled day. We use the ordinary median and the
nearest-rank 90th percentile among feasible trips.

## Calculation and evidence

1. **Check the service day.** Verify the pinned GTFS archive and apply the
   weekly calendar and exceptions for feed 2. Among 2,828 active trips and
   688,380 source stop-time rows, 170 trains call at Footscray then Flinders
   Street with regular pickup and drop-off. Pair stops by trip and numeric
   stop sequence. The 26 departures from 07:00 to before 09:00 arrive at
   platform 8 (14 trains) or 9 (12 trains). The rides take 12 to 14 minutes.
2. **Walk to the train.** Start at OSM node `2311217158`. Retain only
   35.575 m of the 66.589 m native walk to avoid counting station access
   twice. Round up to whole seconds at the [fixture speed](commute_python_interstop_transfer.md)
   of 1 m/s. Add the 30 s GTFS entry path to stop `26508`. See the
   [entrance and overlap review](commute_station_entrances.md).
3. **Check boarding.** Require departure strictly more than 60 s after
   reaching the platform. Applying the earlier [transfer rule](commute_boarding_boundary.md)
   to first boarding is a research assumption. The wait already includes
   that allowance. Adding it a second time would inflate the trip.
4. **Leave the station.** Follow the [screened directions](commute_station_directions.md)
   and [GTFS station paths](commute_station_pathways.md). For platforms 8
   and 9, allow 66 s on the escalator or 90 s on the stairs, then 84 s
   across the concourse and 12 s down the final stairs to sEN1. Platform
   10 would add 18 s across the concourse. Both alternatives involve fixed
   stairs. The finish reference is OSM node `591431019`.
5. **Choose the earliest finish.** Compare all eligible direct trains.
   Break ties by departure then trip ID. Limit the complete trip to 3,600 s.
   Search departures until just before 10:00, giving 38 candidates. The
   baseline uses 27 of them. Starts from 08:55:54 to 08:59:59 take the
   09:05 train, arriving at 09:19 and finishing at 09:21:42.

The 0.493 m and 1.350 m entrance discrepancies have no assigned travel
cost. The exit gate appears on the street map without a separate GTFS
gate duration. Its additional cost is unknown. The baseline adds no extra
seconds there. Confirm the gate lanes, their operation on the service
date and any additional crossing time before considering passenger use.
The calculation reuses archived walks. It does not run a new R5 search or
model disruptions, fares, transfers, rental scores or a step-free route.

## Reproduce the calculation

From the repository root in Anaconda Prompt, use the core environment and
the original archive at `data/raw/transport/gtfs.zip`. Supply `--gtfs`
with a different file path if needed. No new Java run or upload is required.

```bat
conda run --no-capture-output -n homereach python -B scripts\check_routing_research_commute.py
conda run --no-capture-output -n homereach python -B -m pytest -q tests\test_routing_research_commute.py
```

Append `--json` to the first command for the full report or `--csv` for
840 whole-minute rows. The JSON records the input hashes, all candidate
trains, inclusive baseline start intervals and CSV hash. Exit code 0
indicates a completed calculation, 2 a missing input or usage error, and
1 a failed data check. The [tests](../tests/test_routing_research_commute.py)
can replay the [calculation](../scripts/routing_research_commute.py)
from the archived train subset without the original ZIP.

For the 23 December 2026 review a separate calculation read the raw
calendar, exceptions, train calls and pathways. It searched all 170 direct
services for each start. All 50,400 train choices and total durations
agreed with the bounded search, as did every field of the 840 CSV rows.

Street data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright)
under [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/), via
Geofabrik's Victoria extract of 1 October 2026. Train data derived from
the State of Victoria, Department of Transport and Planning, Transport
Victoria [GTFS Schedule](https://opendata.transport.vic.gov.au/dataset/gtfs-schedule)
under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
Field definitions follow the [GTFS Schedule reference](https://gtfs.org/documentation/schedule/reference/).
