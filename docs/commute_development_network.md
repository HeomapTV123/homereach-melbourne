# Native network and link inspection for the development pair

## Purpose and status

This checkpoint follows the accepted [Windows input preparation](commute_development_inputs.md#accepted-windows-input-report).
It adds one bounded command that constructs the pinned native network from the
complete original Victoria PBF and entire metropolitan-train source feed, then
observes location identities and existing street links for the provisional
Footscray and Flinders references.

**The repeat Windows inspection passed.** The [first Windows report](evidence/routing_development_network_windows_failed_2026-12-21.json)
retains the failed route comparison. The [implementation review](evidence/routing_development_network_review_2026-12-21.json)
and [route comparison review](evidence/routing_development_network_route_review_2026-12-21.json)
document the original check and the fix. Production routing remains disabled
and PR #5 stays in draft.

## Accepted Windows inspection

The [Windows report](evidence/routing_development_network_windows_2026-12-21.json)
records a completed inspection in 167.125 seconds with no reported errors or
worker warnings. The [verification review](evidence/routing_development_network_windows_review_2026-12-21.json)
matched all 18 execution-source fingerprints to `d3754ec`, reconstructed the
worker input manifest and replayed the validation on the captured observations.
The report records successful input, runtime and source preservation checks
and temporary workspace cleanup. The command maps `passed` to exit code 0.
The upload did not include a separate terminal exit code.

| Routes in the metropolitan train feed | Declared | Loaded by R5 |
| --- | ---: | ---: |
| Trips on 13 October 2026 | 19 | 19 |
| Trips only on other dates | 7 | 7 |
| No trips on any date | 10 | 0 |
| **Total** | **36** | **26** |

All 26 route IDs and types matched exactly. The ten definitions without trips
fully explain the first count difference. The review lists their full IDs and
the seven IDs retained for other dates. The 40,556 source trips include 2,828
active on the selected date. R5 reported 40,556 schedules in 711 trip patterns.
Individual trip identities and times still need verification.

The two runs used the same reported dataset and engine fingerprints. Removing
the newly recorded native route inventory leaves identical observation data
in both reports, including both street graph counts, all selected locations
and both approach matches. The review workspace lacked the original Melbourne
archives, so the review used the Windows captures and the accepted input report.

### What the links establish

All 98 selected records had distinct stop vertices. Each had two opposite
pedestrian LINK edges of equal length. Their street ends occupied 94 distinct
vertices. Four pairs shared a street-side vertex. The review records the IDs
so that the walking check can examine possible shortcuts between levels or
through barriers. The boarding records include Flinders Street stop `26170`,
whose platform code is `Replacement bus` and which has 22 active trip records.
Keep that record separate when assessing rail access.

| Approach | Reference OSM way | Matched OSM way | Distance to edge | Reported distance to end along edge |
| --- | ---: | ---: | ---: | ---: |
| Footscray, McNab Avenue | 28615601 | 28615601 | 0 mm | 11 mm |
| Flinders Street, lower stair approach | 46325052 | 46324976 | 0 mm | 5 mm |

Both coordinates coincide with the end of the recorded edge geometry.
The table preserves the raw distances returned by the engine. At Flinders
Street, the [mapped stair way](commute_station_access_review.md#flinders-street)
starts at the reference point. The November extract omitted the way R5
matched there. The [additional December extract](commute_station_access_review.md#flinders-footway-and-turnstile-check)
shows that way `46324976` ends at the same OSM node where the steps start.
This resolves the way identity. The path through the station still needs
review.

## First Melbourne network build

The run on `026221d` took 164.734 seconds. The native worker completed and
reported 1,719,205 street vertices and 4,765,016 directed edges. All 2,859
source location identities matched. The early route error stopped the parent
validator before its selected-location and approach checks. Replaying those
checks separately on the original observations produced the following results.

| Station | Selected records with links | Boarding records with links | Boarding records with trips on 13 October | Approach distance to matched edge |
| --- | ---: | ---: | ---: | ---: |
| Footscray | 39 of 39 | 8 of 8 | 4 of 8 | 0 mm |
| Flinders Street | 59 of 59 | 14 of 14 | 12 of 14 | 0 mm |

The zero distances describe each approach point's position on its matched
street edge. Walking to a platform may still involve a substantial distance,
gates or stairs. No journey was requested or computed.

## Why the route comparison changed

The original validator compared 36 definitions in `routes.txt` with 26 native
routes. Only 19 source routes had active trips on the selected date. R5
[creates a route entry when processing a new trip pattern](https://github.com/r5py/r5/blob/v7.5.1-r5py/src/main/java/com/conveyal/r5/transit/TransitLayer.java#L254-L320).
A route with no trips cannot create an entry. A route with trips only on
another date still belongs in the comparison. The first report contained
40,556 native schedules and 40,556 source trips. Those equal totals cannot
identify which routes were retained or prove that every trip matched.

The revised parent records each declared ID, type and trip counts across the
whole feed and on the selected date in `input_preparation.train_feed.service.route_inventory`.
The worker records each [unscoped native route ID and type](https://github.com/r5py/r5/blob/v7.5.1-r5py/src/main/java/com/conveyal/r5/transit/RouteInfo.java#L18-L30)
in `worker.observation.catalog.route_inventory`. The parent requires an exact
ID and type match for all routes with at least one source trip on any date.
Missing, extra, duplicated or mistyped entries fail even if totals agree.
The complete source ZIP is passed to R5 unchanged. The original report lacks
these inventories. The [repeat run](#accepted-windows-inspection) supplies
both and confirms that every route with trips was present.

A fictional regression feed has four declarations, three routes with trips,
and two routes active on the selected date. The pinned engine loaded three
routes. The original comparison failed and the revised comparison passed on
the same input bytes.

## What the command observes

The parent command is
[`check_routing_development_network.py`](../scripts/check_routing_development_network.py).
It reuses `prepare_development_inputs` and loads the full temporary PBF plus the
unchanged `2/google_transit.zip` bytes staged as `train.gtfs.zip`. It does not
filter trips, stops, source tables, service dates or replacement labels.

The native worker records:

- The actual embedded Java version, reviewed JAR/class origin, pinned r5py
  loader/configuration source fingerprints, heap and temporary/cache settings.
- Complete source/native location counts, namespaces, ID-set fingerprints and
  missing/extra/duplicate identities, plus differences in native Stop fields.
- Each selected station record, boarding location and other descendant,
  retaining complete original fields, source ID, native scoped ID and index.
- The existing `streetVertexForStop` value, including `-1`, and raw linked
  vertex coordinates, incident-edge counts and LINK-edge records.
- Nondestructive `findSplit` observations for both exact approach coordinates,
  using WALK and the pinned 1,600-metre maximum radius. Absent candidates remain
  null. Returned native split/edge data are preserved without correction.
- Street vertex/directed-edge counts before and after observation. This is a
  count comparison, not a whole-graph content fingerprint or proof of access.

The observer independently rereads the complete staged `stops.txt`. The parent
validator binds its member digest to preparation evidence and independently
checks every selected row. The parent does not pretend that an ID-set digest
alone reconstructs all source rows. Every declared selected record is retained,
including unserved and replacement-bus boarding locations.

### Exact identities matter

The pinned loader creates native Stop records for **all 2,859 source locations**,
not only the 775 boarding-location subset. The current selected inventories
contain two stations, 22 boarding locations and 74 other descendants: 98 source
records in total. These are location records, not physical platform counts.

The staged source has no `feed_info.txt` override. Its native namespace derives
from the ZIP filename: `train.gtfs`. For example, source station `vic:rail:FSY`
becomes `train.gtfs:vic:rail:FSY`, while the project's logical source-feed ID
remains `2`. No last-colon split, nearest-station substitution or ID rewriting
is used. Native fixed coordinates use Java's truncation of `degrees * 10^7`;
the report compares those coordinates with the independently read CSV values.

## Loader limitations remain part of the result

The exact [r5py 1.1.7 constructor](https://github.com/r5py/r5py/blob/v1.1.7/src/r5py/r5/transport_network.py)
uses `allow_errors=False` and requests `GtfsTransferLoader` with `OSM_ONLY`.
The pinned [transfer loader](https://github.com/r5py/r5/blob/v7.5.1-r5py/src/main/java/com/conveyal/r5/transit/GtfsTransferLoader.java)
therefore leaves its source GTFS transfer map empty. The command verifies that
empty-map observation; it does not silently change modes or remove source rules.

| Source feature | This pinned loading path |
| --- | --- |
| Full source location records | Loaded and compared with the complete source catalog |
| Shapes | Requested by the native constructor; shape semantics are not certified |
| Source transfer rules | Retained in the ZIP but not applied under `OSM_ONLY` |
| Pathways and levels | Retained in the ZIP; not interpreted as station-routing semantics |
| Platform codes | Retained in the source inventory; not loaded into native Stop semantics |
| Replacement labels | Preserved separately from original route types; no mode inferred from the label |

All 36 source routes currently have route type `400`. The pinned
[TransitLayer](https://github.com/r5py/r5/blob/v7.5.1-r5py/src/main/java/com/conveyal/r5/transit/TransitLayer.java)
maps this type to `RAIL`, including routes labelled as replacement buses. This
inspection does not establish correct journey mode selection for those services.
The [GTFS feed reader](https://github.com/r5py/r5/blob/v7.5.1-r5py/src/main/java/com/conveyal/gtfs/GTFSFeed.java)
and [Stop reader](https://github.com/r5py/r5/blob/v7.5.1-r5py/src/main/java/com/conveyal/gtfs/model/Stop.java)
define the supported location fields and omitted station features.

A native LINK is a geometric engine connector. It does not establish a legal
public entrance, paid-barrier crossing, stair/lift connection or usable platform
walk. The existing native spatial index is observed as-is. Its known limitation
means a candidate is not certified globally nearest, and no candidate is not
proof that no physical street exists. The previous fictional index correction
is not imported or applied by this new path.

Network construction itself computes native street transfers and distance
tables. The observation pass performs no additional street routing or transit
journey search. No native-time correction or itinerary adapter is installed.

## Process, preservation and result meanings

One fresh `-I -B` Python worker uses the reviewed local R5 JAR, Python 3.12,
r5py 1.1.7 and Java 21. Its JVM heap is fixed at **4 GiB**, with a **900-second**
worker timeout and **16 MiB** JSON size limit. Heap size is not a cap on total
process memory. Config, cache and temporary directories are unique to the run;
a cached network is not reused. Seven relevant r5py source files are pinned,
and their bytes match the official PyPI wheel and conda-forge package.

Python writes and socket calls are constrained by the worker guard. That guard
is not a Java/native filesystem or network sandbox. All source, configuration,
original/staged input and execution-source preservation checks are explicit.
The parent keeps child observations nested so they cannot replace its scope,
provenance or cleanup results. Only context exit, cleanup and final byte checks
can finalize successful inspection. A readable result survives timeout/nonzero
exit for diagnosis, while the overall command still fails.

| Result | Meaning |
| --- | --- |
| Exit `0`, `status=passed`, `network_inspection_complete=true` | The bounded native inspection completed and its observations passed structural/source-binding checks. Unlinked locations and null approach candidates can still be present. |
| Exit `2`, `status=blocked` | A required original input, local JAR, runtime or dependency is absent. |
| Exit `1`, `status=failed` | Loading, observation, process execution, source binding, preservation or cleanup failed. |

`routing_ready=false`, `production_correction=false` and `journeys_computed=0`
remain fixed. `native_engine_started` and `native_network_loaded` are reported
as unknown (`null`) if a failed/killed worker supplies no readable state. A
successful diagnostic does not imply a successful access route or journey.

## Repeat Windows inspection after publication

Use the existing Anaconda Prompt / CMD routing environment and original files.
The command needs the same reviewed local JAR as the accepted synthetic runs.
It prepares and cleans its own temporary inputs; the redirected JSON remains
available for upload. Allow several minutes for a fresh build. There is no
need to repeat the separate input-only command.

```bat
cd /d "D:\My project\homereach_melbourne"
git switch feat/commute-location-review
git pull --ff-only origin feat/commute-location-review
git log -1 --oneline
git status --short --branch
set "HOMEREACH_ROUTING_ROOT=D:\homereach-conda"
set "HOMEREACH_DEVELOPMENT_NETWORK_REPORT=%TEMP%\routing-development-network-%RANDOM%-%RANDOM%.json"
conda run --no-capture-output --prefix "%HOMEREACH_ROUTING_ROOT%\envs\homereach-routing" python -B scripts\check_routing_development_network.py --jar "%HOMEREACH_ROUTING_ROOT%\r5-engine\r5-v7.5.1-r5py-all.jar" --work-root "%TEMP%" --json > "%HOMEREACH_DEVELOPMENT_NETWORK_REPORT%"
set "HOMEREACH_DEVELOPMENT_NETWORK_EXIT=%ERRORLEVEL%"
echo Exit code: %HOMEREACH_DEVELOPMENT_NETWORK_EXIT%
echo Report: %HOMEREACH_DEVELOPMENT_NETWORK_REPORT%
if exist "%HOMEREACH_DEVELOPMENT_NETWORK_REPORT%" explorer /select,"%HOMEREACH_DEVELOPMENT_NETWORK_REPORT%"
```

Retain the complete JSON and immediate exit code, including a failed or blocked
result. The command does not retry with permissive loading or substitute data.

## Follow-up walking inspection

The [Melbourne walking results](commute_station_walks.md#melbourne-results)
reproduced this inspection and added forward street searches. The optional
`--station-walks` flag checks access at Footscray and exit at Flinders Street
on the same fresh network. `--station-directions` includes those walks and
[checks escalator movement](commute_station_directions.md) on the original
paths and any alternatives. Omit both flags for the link inspection alone.
Access and level changes still require review before passenger estimates.
