# Checking escalator direction on station walks

**Flinders Street platform 9 has two alternative paths in the street graph.**
Both start at the same platform stop, pass the same mapped Myki turnstile
and finish via the same exit stairs. The check preserves the
[original paths](commute_station_walks.md) and leaves production routing
disabled. It computes no passenger times.

## Platform 9

The Windows and Linux runs on 22 December 2026 used the full reviewed
Victoria street extract and the metropolitan train feed for 13 October 2026. The first
path runs against the direction tagged on escalator way `1420649124`.
The alternatives came from new forward R5 searches between the original
vertices `1715495` and `282339` for stop `2:12204`.

| Path | Distance | Change | What the search did |
| --- | ---: | ---: | --- |
| Original | 142.448 m | — | Traversed escalator edge `4406981` in reverse of its mapped movement |
| Adjacent stairs | 142.470 m | +0.022 m | Excluded `4406981` and took footway `1159871374` to steps `185737817` |
| Forward escalator | 145.123 m | +2.675 m | Also excluded the new stair edge `1263484` and followed footway `1159871374` to escalator `1420649122` |

All three paths use the original directed stop link `4757596`. They share
the same last 16 edges from vertex `623750`, including turnstile node
`6738750072` and exit stair edge `531247`. The last alternative adds no
new fixed stairs. It still uses those exit stairs. The 22 mm difference
is a sum of encoded street lengths. It says little about real walking
effort, vertical travel or elapsed time.

The [service review](commute_station_walks.md#which-paths-matter-for-this-commute)
found 75 of 170 scheduled Footscray to Flinders Street trips at platform 9,
including 12 of 26 morning departures. The original directions on platform 8
and 10 agree with their mapped escalators. Footscray platform 5 still
touches gate node `6208159034` on its 66.589 m access path.

## All 22 boarding records

| Screen | Original passed the screen | Alternative found | No path within 1,600 m |
| --- | ---: | ---: | ---: |
| Respect mapped escalator directions | 17 | 5 | 0 |
| Exclude mapped conveyors and edges touching lifts | 8 | 12 | 2 |

One original walk opposed mapped movement. Four used `conveying=yes`
without a direction, at Footscray stops `15519`, `15520` and `22240`
and Flinders Street stop `12202`. All five yielded alternatives.
The stricter screen returned no path within the bound for Flinders
platforms 2 and 4 (`11213` and `11215`). Touching an elevator node can
occur on the same level. Excluding every such edge can remove a usable
approach. These two results cannot establish that the platforms are
inaccessible.

The two [cross-level probes](commute_station_walks.md#shared-level-probe)
remain separate. Returning to the same vertex does not demonstrate a
change of level. No screen verifies actual escalator operation, fare
permissions, a step-free route or agreement with GTFS station pathways.
The [gate and level check](commute_station_pathways.md) compares those
paths with the train feed. Entrance identity and fare access still need
evidence before combining walking and train legs.

## How the check works

1. `--station-directions` includes `--station-walks`. The
   [worker](../scripts/routing_station_directions_native.py) opens the
   temporary OSM index built from the verified PBF and records source node
   order, coordinates, `highway`, `barrier` and
   [`conveying`](https://wiki.openstreetmap.org/wiki/Key:conveying) tags.
   It leaves the two original level probes and the baseline walks intact.
2. The [direction rules](../scripts/routing_station_directions.py) compare
   directed edge geometry with the source way. Each point must match a
   unique node and follow consecutive positions on a way tagged `forward`
   or `backward`. The tolerance of one unit in the seventh decimal place
   accommodates native coordinate truncation. Unclear geometry, a conflict
   or an unspecified movement direction triggers another search. A missing
   `conveying` tag or `no` means no movement recorded in this extract.
3. Each search uses a copy of the incoming and outgoing adjacency lists
   with only the excluded directed edges removed. R5 still minimises
   distance over forward WALK paths up to 1,600 m. The worker checks the
   affected original rows and graph counts. The parent replays requests,
   exclusions, geometry endpoints, path connectivity, stop links and
   distance sums. An altered stop link fails the check. Repeated vertices,
   exhausted attempts and unreached targets yield no accepted candidate.
4. `direction` excludes conflicting and unresolved movements.
   `unpowered` also excludes all other recorded conveyors and edges
   touching mapped lifts. If a definite conflict yields a detour with
   additional fixed stairs, `no_added_steps` screens those new stairs
   and lift edges while retaining any original exit stairs. Each policy
   rechecks its alternatives and allows at most 16 additional searches
   per stop. No stop or escalator ID selects an alternative in the code.

## Evidence and replay

The [Linux evidence](evidence/routing_station_directions_linux_2026-12-22.json)
contains the execution fingerprints, run status, all new raw observations
and derived results. The process exited 0 after 182.672 seconds, with no
worker warnings. The 22 additional searches used 40 new directed edges.
The graph retained 1,719,205 vertices and 4,765,016 directed edges.
All input and source checks passed and the temporary workspace was removed.
A second clean Linux build exited 0 after 209.989 seconds. Its network
observation, raw searches, direction evidence and reviewed paths all
matched the first build. All 21 edges on the forward escalator path
matched the earlier hand-traced candidate in order.

The evidence uses the [original Windows report](evidence/routing_station_walks_windows_2026-12-22.json)
for the unchanged `worker.observation`, `worker.station_walks` and
`station_walks` objects. Each matched the Linux run exactly. A separate
decode of the raw PBF matched the order and relevant tags on all 102 ways
in the boarding paths and alternatives, plus the coordinates and relevant
tags of 408 distinct nodes. A separate path replay checked edge continuity,
stop links, direction and distance.

## Windows verification

The [original Windows direction report](evidence/routing_station_directions_windows_2026-12-22.json)
passed in 193.734 seconds. It recorded no errors or worker warnings.
The input preservation and temporary workspace checks passed. The
runner maps this status to exit 0. The upload did not include a
separate terminal exit code.

The [comparison](evidence/routing_station_directions_comparison_2026-12-22.json)
verified the 22 execution source files and 12 preparation source files
against [the running revision](https://github.com/HeomapTV123/homereach-melbourne/commit/79ca65665132b70705f07f6b81d6efb47dfb39e5).
Reconstructing the Windows worker manifest reproduced its exact digest.
The original network observation, raw walks and 22 boarding paths
matched the baseline. Both the raw direction observations and the
reviewed results matched Linux exactly, including all 22 additional
searches and both platform 9 alternatives. The two bounded searches
without a route were the same on both platforms.

The train inventory was regenerated from the original feed, including
all 688,380 stop-time rows. Replaying the [gate and level check](commute_station_pathways.md)
with the new Windows observations reproduced every result for all 274
entrance and platform pairs. Physical access remains unverified.

The offline tests check the report hashes and replay both hosts' evidence.
The second command checks the fictional grid with the pinned JAR in the
routing environment.

```bat
python -B -m pytest tests\test_routing_station_directions.py tests\test_routing_station_walks.py tests\test_routing_development_network_runner.py
python -I -B tests\probe_routing_station_walks.py --station-directions --jar "%HOMEREACH_ROUTING_ROOT%\r5-engine\r5-v7.5.1-r5py-all.jar"
```

## Windows comparison

The comparison is complete. These commands reproduce it if needed.

Use Anaconda Prompt in CMD mode with the [same local inputs](commute_station_walks.md#windows-run).
The following command includes the original walk inspection. Only one
fresh network build is needed.

```bat
cd /d "D:\My project\homereach_melbourne"
git switch feat/commute-location-review
git pull --ff-only origin feat/commute-location-review
git log -1 --oneline
git status --short --branch
set "HOMEREACH_ROUTING_ROOT=D:\homereach-conda"
set "HOMEREACH_DIRECTION_REPORT=%TEMP%\routing-station-directions-%RANDOM%-%RANDOM%.json"
conda run --no-capture-output --prefix "%HOMEREACH_ROUTING_ROOT%\envs\homereach-routing" python -B scripts\check_routing_development_network.py --station-directions --jar "%HOMEREACH_ROUTING_ROOT%\r5-engine\r5-v7.5.1-r5py-all.jar" --work-root "%TEMP%" --json > "%HOMEREACH_DIRECTION_REPORT%"
set "HOMEREACH_DIRECTION_EXIT=%ERRORLEVEL%"
echo Exit code: %HOMEREACH_DIRECTION_EXIT%
echo Report: %HOMEREACH_DIRECTION_REPORT%
if exist "%HOMEREACH_DIRECTION_REPORT%" explorer /select,"%HOMEREACH_DIRECTION_REPORT%"
```

Retain the immediate exit code and JSON, including failed runs. Success
requires exit 0, `status=passed` and `station_directions_complete=true`
after preservation checks and cleanup. Compare both `worker.station_directions`
and `station_directions` with the Linux evidence. The JSON can contain
local paths, Windows details and package versions.

Street data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright)
under [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/), from the
[Victoria extract](https://download.geofabrik.de/australia-oceania/australia/victoria-261001.osm.pbf)
provided by Geofabrik. Timetable data derived from the State of Victoria,
Department of Transport and Planning, Transport Victoria
[GTFS Schedule](https://opendata.transport.vic.gov.au/dataset/gtfs-schedule)
under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
