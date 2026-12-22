# Directed station walking check

**Ready for the first Melbourne run.** The [accepted Windows inspection](commute_development_network.md#accepted-windows-inspection)
verified street links at the two stations. This optional check asks which
boarding records the pinned R5 street graph can reach in the passenger's
direction of travel. It performs no transit search, estimates no journey
time and leaves production routing disabled.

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
limit and workspace cleanup apply. Omit the flag for a link-only inspection.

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
and replay logic. The Melbourne distances, barriers and physical station
access still require separate evidence.
