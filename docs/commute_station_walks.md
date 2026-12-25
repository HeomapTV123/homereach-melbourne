# Directed station walking check

**Windows and Linux agree on the street paths. Physical access remains unresolved.**
The [earlier network inspection](commute_development_network.md#accepted-windows-inspection)
verified the street links. The walking check follows them in the passenger's
direction of travel. One route runs against a mapped escalator and two level
probes return to the same vertex. Do not use these results as journey times.
Production routing remains disabled.

The [direction check](commute_station_directions.md) preserves all 22
original walks. The [Windows and Linux comparison](commute_station_directions.md#windows-verification)
confirmed the same stairs and forward escalator alternatives for platform 9.
The baseline below preserves the original path.

## Melbourne results

On 22 December 2026 the [original Windows report](evidence/routing_station_walks_windows_2026-12-22.json)
passed in 164.235 seconds. The upload contained no separate terminal exit
code. The recorded status maps to exit 0. A fresh Linux run exited 0 in
169.180 seconds. Neither reported errors or worker warnings. Both reported
successful cleanup. No repeat Windows run is needed.

The [comparison](evidence/routing_station_walks_comparison_2026-12-22.json)
uses commit [`d23939f`](https://github.com/HeomapTV123/homereach-melbourne/commit/d23939fc4b8a75be1f289c73222a4f1582d816b8).
The 20 execution-source fingerprints, 12 preparation-source fingerprints,
seven r5py pins, JAR and original inputs matched. The review reconstructed
the Windows worker manifest and replayed the parent validation. The new
network observation matched the accepted link inspection. The two hosts
produced identical network observations, raw searches, directed geometry
and reviewed paths, including all 330 edge traversals over 153 distinct
directed edges. The [independent review](evidence/routing_station_walks_review_2026-12-22.json)
records each stop, service count, distance, step way and turnstile match.

| Direction | Paths returned | With active trips | Paths with steps or escalators | Paths touching a mapped turnstile |
| --- | ---: | ---: | ---: | ---: |
| Footscray access | 8 of 8 | 4 | 4 | 2 |
| Flinders Street exit | 14 of 14 | 12 | 13 | 12 |

### Which paths matter for this commute

The train feed contains **170 distinct scheduled trips** with Footscray
before Flinders Street on 13 October 2026. All use Footscray platform 5
(`26508`). Its access path covers 66.589 m. The table shows the corresponding
exits. The morning count uses scheduled Footscray departures from 07:00
inclusive to 09:00 exclusive, Melbourne time.

| Flinders platform | Stop | Full day | Morning | R5 exit distance | First escalator relative to mapped movement |
| --- | --- | ---: | ---: | ---: | --- |
| 8 | `12205` | 93 | 14 | 142.094 m | With |
| 9 | `12204` | 75 | 12 | 142.448 m | Against |
| 10 | `12203` | 2 | 0 | 167.733 m | With |

The review applied Tuesday service and date exceptions to the complete
metropolitan train feed, checked the 98 selected stop records and read
all 688,380 stop-time rows. It counted distinct active trip IDs having
both stops in increasing numeric `stop_sequence`. A separate SQL join
reproduced the counts. These describe service in the schedule. They do
not establish passenger use, missed connections or a feasible departure
from the approach. All 22 active trips at stop `26170` have the replacement
bus route label. None contributes to the 170.

### Platform 9 direction conflict

The original PBF lists escalator way `1420649124` in node order
`13055350539` to `13055350540`. Its [`conveying=forward` tag](https://wiki.openstreetmap.org/wiki/Key:conveying)
describes movement in that order. The 15.072 m R5 edge `4406981` has
exactly the opposite endpoints. The tag alone cannot confirm operating
conditions on the service date. Hold this exit out of passenger estimates.

The platform 8 and 9 paths share their entire suffix from street vertex
`623750`. The PBF shows a candidate connection from the platform 9 side
along footway `1159871374` to the base of escalator `1420649122`. That
escalator leads in its tagged direction to corridor `1420649123`. The
station feed also lists separate steps and escalator pathways between
stop `12204` and `vic:rail:FSS_DP5`. It does not assign a specific OSM way.
The [follow-up searches](commute_station_directions.md#platform-9) tested
both connections with the original platform 9 stop link. The baseline
keeps the original path.

### Shared level probe

Both directions between Degraves St DP 4 (`vic:rail:FSS_dDP4`, Level −1)
and Platform 1 lift (`vic:rail:FSS_LI7`, Level 0) report 10.460 m. The two
stop links account for 3.651 m and 0.489 m. The remaining 6.320 m is the
same indoor footway walked out and back. Edges `4420509` and `4420508`
return to vertex `1636546`. Its coordinates match elevator node
`13104592760`. A return to that coordinate provides no evidence of lift
travel. None of the 22 boarding paths visits this shared vertex.

The [GTFS pathway records](https://gtfs.org/documentation/schedule/reference/#pathwaystxt)
describe a direct bidirectional lift with 120 seconds of traversal time.
Summing the supplied times on the directed station graph also gives a
96-second alternative via platform 1, with 90 seconds of stairs and six
seconds of walkway. Removing stairs, escalators and lifts disconnects
the pair in both directions. These are pathway records, not measured
journey times. OSM and GTFS levels have no assumed numeric equivalence.

### Gate and source checks

The full PBF review covered all 79 non-LINK ways in the paths and their
359 referenced nodes. It also checked adjacent ways separately. The
earlier two OPL extracts agreed with the original PBF on all 24 distinct
nodes and eight ways. A turnstile match requires its exact coordinate in
the path geometry on the corresponding way.

- Footscray node `6208159034` appears on the walks to platforms 4 and 5.
  It sits inside edge `1502690` on way `241661382`. The initial two-gate
  diagnostic covered Flinders Street only. The original JSON is unchanged.
- Flinders node `6738750072` appears on 12 paths, including all three exits
  above. Each also descends the final nine mapped steps. The platform 1
  exit takes the steps without touching either reviewed Flinders gate.
- The selected GTFS records contain 63 Footscray and 157 Flinders pathways.
  Only Footscray has explicit fare or exit gate modes in this subset.
  An absent gate flag cannot establish an unrestricted path.

Street evidence © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright),
[ODbL](https://opendatacommons.org/licenses/odbl/1-0/), from the
[1 October Victoria extract](https://download.geofabrik.de/australia-oceania/australia/victoria-261001.osm.pbf)
provided by Geofabrik. Timetable and pathways derived from the State of
Victoria, Department of Transport and Planning, Transport Victoria
[GTFS Schedule](https://opendata.transport.vic.gov.au/dataset/gtfs-schedule),
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

## What the command checks

| Direction | Expected records from the accepted inspection | Records with trips on 13 October 2026 |
| --- | ---: | ---: |
| McNab Avenue approach to each Footscray boarding record | 8 | 4 |
| Each Flinders Street boarding record to the lower stair approach | 14 | 12 |

All 22 records stay in the report. The second row includes stop `26170`,
whose platform code is `Replacement bus` and whose 22 active trips must
remain separate from the rail assessment. A trip count alone says nothing
about boarding permission at a particular departure.

The command uses the existing [development network runner](../scripts/check_routing_development_network.py).
The `--station-walks` flag adds two modules to the inspection workflow.
Both are included in the 20 execution-source fingerprints. The parent
and worker still check input bytes, loader settings and graph counts.
The existing 15-minute worker timeout, 4 GiB heap, 16 MiB worker report
limit and workspace cleanup apply. Omit both walking flags for a link-only inspection.

1. The [planner](../scripts/routing_station_walks.py) pairs each source stop key with
   its own station and service count. It requires an exact, unique street endpoint
   at the reference coordinate. The raw offsets of 11 mm and 5 mm **along**
   the two matched edges are preserved. Both perpendicular offsets were zero.
   An interior split or a missing link never triggers a nearest-stop fallback.
2. The [native worker](../scripts/routing_station_walks_native.py) uses a fresh
   forward `StreetRouter` for each distinct start vertex. It minimises distance
   in millimetres with a 1,600 m search limit, including stop links. This is a
   diagnostic bound, independent of the earlier coordinate lookup and of any
   future walking budget. It follows native back pointers to the requested
   origin and keeps the directed edge sequence.
3. The parent rebuilds the requests from the prepared inventory and observed
   links. It checks target coverage, direction, vertex and edge identities,
   pedestrian permissions, geometry endpoints, distance sums and unchanged
   counts. The [pinned traversal rules](https://github.com/r5py/r5/blob/v7.5.1-r5py/src/main/java/com/conveyal/r5/streets/EdgeStore.java#L655-L717)
   add 1 mm for a zero-length edge and prohibit consecutive LINK edges. Both
   the native cost and raw edge-length sum are retained.

## Reading the report

The original link inspection remains in `worker.observation`. For each row of
`station_walks.walks`, follow `edge_indices` in order through the deduplicated
`worker.station_walks.edges` table, keyed by `edge_index`. Its geometry uses
longitude, latitude order. Edge and vertex numbers belong to that build only.

| Status | Meaning |
| --- | --- |
| `path_found` | R5 returned a directed path within the bound and the parent replayed its edges. |
| `no_path_within_limit` | The search returned no state at this target. A longer or differently mapped path remains possible. |
| `unlinked_stop` | The source record lacks a native stop vertex. |
| `missing_split` or `no_exact_endpoint` | The approach did not yield a usable exact endpoint. No search used a substituted coordinate. |
| `same_vertex` | The two endpoint IDs coincide. No search or walk was inferred. |

Review `stairs_edges`, `reviewed_way_ids`, `turnstile_coordinate_matches`,
`shared_street_vertices`, `repeated_vertices` and `immediate_reversals` before
interpreting a distance. The [Flinders extract](commute_station_access_review.md#flinders-footway-and-turnstile-check)
covers only two known Myki nodes. A match requires the exact coordinate on
the corresponding mapped corridor. Touching that coordinate cannot establish
passage through a gate. An empty list cannot establish a gate-free path.
The engine's `STAIRS` flag and the mapped stair way are separate observations.

The prior build had four pairs of records sharing a street-side vertex.
Only one pair had two distinct, nonempty GTFS levels, `vic:rail:FSS_dDP4`
on Level −1 and `vic:rail:FSS_LI7` on Level 0. The check rediscovers shared
vertices and probes both directions between such records. Inspect
`station_walks.cross_level_probes` separately from the boarding records.
On the accepted inventory this gives 22 station walks, two extra probes
and 17 distinct forward searches. A shared vertex alone cannot establish
a physical connection between levels. The loader does not apply GTFS
pathway, level or transfer rules to these street searches.

## Windows run

These instructions reproduce the completed diagnostic.

Use Anaconda Prompt in CMD mode with the same reviewed originals and
JAR used for the [network inspection](commute_development_network.md).
The repository uses `data\raw\routing\victoria-261001.osm.pbf` and
`data\raw\transport\gtfs.zip`. Allow several minutes for a fresh build.

```bat
cd /d "D:\My project\homereach_melbourne"
git switch feat/commute-location-review
git pull --ff-only origin feat/commute-location-review
git log -1 --oneline
git status --short --branch
set "HOMEREACH_ROUTING_ROOT=D:\homereach-conda"
set "HOMEREACH_WALK_REPORT=%TEMP%\routing-station-walks-%RANDOM%-%RANDOM%.json"
conda run --no-capture-output --prefix "%HOMEREACH_ROUTING_ROOT%\envs\homereach-routing" python -B scripts\check_routing_development_network.py --station-walks --jar "%HOMEREACH_ROUTING_ROOT%\r5-engine\r5-v7.5.1-r5py-all.jar" --work-root "%TEMP%" --json > "%HOMEREACH_WALK_REPORT%"
set "HOMEREACH_WALK_EXIT=%ERRORLEVEL%"
echo Exit code: %HOMEREACH_WALK_EXIT%
echo Report: %HOMEREACH_WALK_REPORT%
if exist "%HOMEREACH_WALK_REPORT%" explorer /select,"%HOMEREACH_WALK_REPORT%"
```

A successful inspection has exit code `0`, `status=passed` and
`station_walks_complete=true` after input checks and cleanup. Some targets
may still be unreachable. Exit `2` indicates a missing prerequisite. Exit
`1` indicates a failed check. Keep the immediate exit code and complete
JSON in every case. The unique report stays in the Windows temporary
directory after the command removes its own working files. The JSON can
include local paths, Windows details and package versions.

## Reproducible checks

Run the ordinary Python tests without starting Java. To exercise the
[fictional grid probe](../tests/probe_routing_station_walks.py) separately
in the pinned routing environment, run the second command with the same JAR.

```bat
python -B -m pytest tests\test_routing_station_walks.py tests\test_routing_development_network_runner.py
python -I -B tests\probe_routing_station_walks.py --jar "%HOMEREACH_ROUTING_ROOT%\r5-engine\r5-v7.5.1-r5py-all.jar"
```

On 22 December 2026 the Linux grid runs returned the following observations
using r5py 1.1.7, Java 21 and the reviewed R5 7.5.1-r5py JAR.

| Fictional record | Nearby references | More distant references |
| --- | ---: | ---: |
| West, served | 1,333.608 m | No path within the limit |
| West, unused | 666.811 m | 1,333.608 m |
| West, off-grid | Unlinked | Unlinked |
| East, served | 666.811 m | No path within the limit |

On the grid the cross-level probes took a street edge and its reverse
between stop links, returning to the same shared vertex. The report
retains the loop for review. These fictional outcomes test the worker
and replay logic. The Melbourne observations and their limitations are
recorded [above](#melbourne-results).
