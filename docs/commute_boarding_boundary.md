# Four-stop boarding boundary

**Linux and Windows passed all six fictional cases on 11 December 2026.**
The physical boarding rule requires **more than 60 seconds** after walking.
At exactly 60 seconds, R5 returned a connection in both service-day scenarios.
The physical check rejected every one of those options.

This experiment follows the [113-second chronology checkpoint](commute_python_interstop_chronology.md).
It uses separate timetables and preserves the earlier fixtures, failures and
corrections. It leaves `routing_ready=false` and `production_correction=false`.
No real Melbourne datasets were read and no Melbourne journeys were computed.

## What one second changes

The first bus arrives at B_IN at **01:10:00**. The native street transfer to
B_OUT measures 666,799 mm. At the fixed speed R5 uses 666 whole seconds,
reaching B_OUT at **01:21:06**. The independent point-to-point walk measures
667.059 m and takes **667 seconds**, reaching B_OUT at **01:21:07**. The
physical check subtracts that arrival time from the second bus departure.

| Case | Second bus departs | Native gap | Physical gap | Native paths | Original options | Rejected | Accepted |
|---|---|---:|---:|---:|---:|---:|---:|
| `mixed_gap_59` | 01:22:06 | 60 s | 59 s | 0 | 0 | 0 | 0 |
| `mixed_gap_60` | 01:22:07 | 61 s | 60 s | 38 | 38 | 38 | 0 |
| `mixed_gap_61` | 01:22:08 | 62 s | 61 s | 38 | 38 | 0 | 38 |
| `same_day_gap_59` | 01:22:06 | 60 s | 59 s | 0 | 0 | 0 | 0 |
| `same_day_gap_60` | 01:22:07 | 61 s | 60 s | 38 | 38 | 38 | 0 |
| `same_day_gap_61` | 01:22:08 | 62 s | 61 s | 38 | 38 | 0 | 38 |
| **Total** | | | | **152** | **152** | **76** | **76** |

A passing case means that the observations and the expected decision agree.
With 59 seconds left, both rides are active and the native gap equals its
strict limit. There is no path to assess. The independent walk and schedule
still establish the physical gap. At 60 seconds, success requires a specific
physical refusal for each original option and zero corrected copies. At 61
seconds, success requires one valid copy for every original option.

These results expose a limitation in using native paths alone to make
boarding decisions. They say nothing about whether an alternative connection
can be found after a refusal. There is only one scheduled connection per
case. This diagnostic does not search again, change a departure or alter R5.

## Timetables and controls

The [fixture generator](../scripts/routing_boarding_boundary_fixture.py)
creates six source GTFS archives and six projected archives in separate
case namespaces. Each source starts from a positive
[four-stop timetable](commute_python_interstop_transfer.md#fixed-fictional-network).
Only the feed version and the second ride's timestamps vary from its template.
Both rides take 300 seconds. Each case builds a fresh network on the same
fictional street grid. There are no supplied transfer costs.

- In the mixed-day cases the first ride runs at 25:05–25:10 on the 13 October
  service. Its civil times are 01:05–01:10 on 14 October 2026. The second ride
  belongs to the 14 October service.
- In the same-day cases both rides belong to 14 October. The first ride runs
  at 01:05–01:10 on that date.
- The temporary [service-instance projection](commute_service_instance_projection.md)
  anchors both rides to 13 October. The civil search starts at 01:00 on
  14 October, covering a six-minute departure window, with a 30-minute trip
  limit, a 15-minute walking limit and at most two BUS rides. Service dates
  12–15 October have a constant Australia/Melbourne offset of UTC+11.
  Daylight saving is active throughout, with no transition.

Each network has four separate WALK controls for the direct route, access,
transfer and egress. The direct walk takes 2,645 seconds. The planner's
cached endpoint costs are 12 seconds each, including the stop connection.
The standalone endpoint controls each take 11 seconds. Native feasibility
uses the actual cached costs. The existing fixed-graph index correction,
300-second endpoint search bounds, projected clock, street-origin and
geometry checks and cached-leg isolation are applied and restored in the
disposable worker. Graph fingerprints, generated transfer lists, service
catalogs, request settings and endpoint walks are checked for changes.

## How the checks work

1. The [runner](../scripts/run_routing_boarding_boundary_test.py) fingerprints
   44 execution sources, including all 39 previously reviewed sources.
   It stages 15 inputs in a new workspace outside the checkout. These are
   the reviewed R5 JAR, street PBF, 12 archives and one projection ledger.
   The [worker](../scripts/_routing_boarding_boundary_worker.py) rebuilds the
   projections and verifies the archives and ledger before starting R5.
2. The worker records a separate native feasibility control and the original
   `DetailedItineraries` rows. It reads the already completed planner cache
   and compares every serialized row with the original Trip snapshots.
   It then calls the [existing chronology check](../scripts/routing_interstop_chronology_adapter.py)
   on each original Trip. Accepted copies use the Trip table serializer.
   The original frame and cache remain intact. This experiment adds no
   replacement of the planner's transit property.
3. A physical refusal must match the existing boarding error exactly. Any
   other exception, partial acceptance within a fixed case, missing option
   or changed planner binding fails the experiment. Each query retains its
   original `rows` and a `boarding_assessment` with explicit refusals,
   permitted changes, corrected rows and object attributes.
4. The [native validator](../scripts/routing_boarding_boundary_native.py)
   checks independent timetable declarations, archive and table fingerprints,
   active service identities, all walking controls and each native state
   chain. There are 60 ordered, distinct samples per query. The first bus
   requires the sample time plus the 12-second access cost and 60 seconds
   of slack to be strictly earlier than 01:05. The second bus must also
   satisfy its native gap. The observed 38 paths in a positive case follow
   from these samples. The validator derives the count from each run.
5. The [physical validator](../scripts/routing_boarding_boundary_oracle.py)
   compares the complete native departure inventory to the original options.
   It computes the physical gap independently, including for cases with no
   path, and checks the requested outcome against every original and copied
   leg. Service identities are inferred by unique matches to validated native
   schedules. The original itinerary table alone cannot supply a trip ID.
   Parent checks bind the results to the staged inputs and source files,
   protect the original inputs and verify workspace removal.

### Time accounting

The pinned serializer starts the transfer at 01:11:00 and reports 59 seconds
of wait. Its displayed arrival is 01:22:07. This leaves a displayed gap of
zero or one second in the two cases with native paths. The original second
BUS wait is 61 or 62 seconds. Every original option reproduces the four
[known timing failures](commute_python_interstop_transfer.md), including
a 60-second overcount when the final egress allowance is included.

For each accepted option the transfer starts at 01:10:00, its wait becomes
zero and the second BUS wait becomes 61 seconds. Its internal WALK arrival
becomes 01:21:07. These are the only three serialized fields and one internal
arrival allowed to change. The 60-second interval before final egress retains
zero reported wait and is counted once as an explicit allowance.

The accepted copies keep 691 seconds of walking and 600 seconds aboard buses.
Travel plus reported waits plus the egress allowance matches elapsed time
exactly, ranging from 1,479 to 1,696 seconds. Each copy preserves the
original elapsed time, schedule, service dates, geometry and distances.

## Linux evidence

The [complete Linux report](evidence/routing_boarding_boundary_linux_2026-12-11.json)
has 3,004,903 bytes with LF endings. Its SHA-256 is
`c483047d830b1bde6862fe03dda032e76a9f23802a53e0b9bf689fbe9d2384e7`.
The run exited 0 in 14.265 seconds with Python 3.12.16, r5py 1.1.7,
Java 21.0.13.1 and the reviewed R5 7.5.1 JAR. Its two warnings also appear
in the earlier Linux chronology run. One concerns a deprecated Shapely
operation. The other concerns service on the civil date in the temporary
single-date feed. The recorded native request, active service bits and
projected schedule provide the service checks.

The [offline review](evidence/routing_boarding_boundary_review_2026-12-11.json)
reproduced all 13 derived fields, the complete parsed report, 44 source
fingerprints and 15 input fingerprints. Separate timetable reconstruction
matched all 12 archive and 96 table digests. An independent replay of the
observations checked the 360 samples, 24 WALK controls, 760 original legs,
380 accepted legs, 304 original BUS identity matches, 152 accepted BUS
identity matches, 228 serialized edits and 76 internal arrival changes.
The 151 previously tracked files in the application, source, scripts and
tests directories and all 63 earlier evidence files match `b0b1e98`.

The locked Linux suite passed **3,359 tests in 59.61 seconds**, with no
failures, errors or skips. The 439 new tests cover fixtures (52), native
validation (91), physical decisions (169), worker behavior (54) and the
runner (73). All 98 Python sources compiled and both environments passed
`pip check`. The unit suite uses declared observations and simulated runtime
objects. The retained report comes from a separate run with the actual JVM.

## Windows verification

The [Windows checkpoint](evidence/routing_boarding_boundary_windows_checkpoint_2026-12-11.json)
records commit `5a791fb` and exit code **0** from the terminal. The
[original Windows report](evidence/routing_boarding_boundary_windows_2026-12-11.json)
retains all 3,101,250 bytes, including 96,487 CRLF line endings. Its SHA-256 is
`79952eef9a1c438b36e6b4bd3e46690ba6adf9414303c8271c0c08b3c8182591`.
The run took 33.078 seconds. Both warnings match Linux.

The offline review removed 13 derived fields from each report and reran the
validators and parent checks on the retained observations. It reproduced both
parsed reports exactly. All 44 source hashes matched the commit. Rebuilding the
12 timetable archives and projection ledger and hashing the street PBF and a
separate copy of the R5 JAR accounted for all 15 input hashes. Both runs
reported unchanged protected inputs and successful workspace cleanup.

The [platform comparison](evidence/routing_boarding_boundary_platform_comparison_2026-12-11.json)
lists all 470 differing fields. Fourteen concern runtime metadata and execution
times. The other 456 record BUS distance rounding on 304 original legs and
152 accepted copies. The largest difference was below `1.17e-10` metres.
All 360 departure samples, 24 walking controls, service bindings, geometries,
timings and boarding decisions matched exactly. The independent calculation
confirmed 228 serialized edits and 76 internal WALK arrival changes. For all
76 accepted options the corrected time budget balanced to the second.

### Reproducing the Windows run

No repeat run is needed for this checkpoint. To reproduce it in Command
Prompt, use the existing routing environment and confirm the runner exists.

```bat
cd /d "D:\My project\homereach_melbourne"
git switch feat/commute-location-review
git pull --ff-only origin feat/commute-location-review
git log -1 --oneline
dir scripts\run_routing_boarding_boundary_test.py
```

Run the experiment once, saving the original JSON outside the checkout.

```bat
set "HOMEREACH_BOARDING_REPORT=D:\homereach-conda\tmp\routing-boarding-boundary-%RANDOM%-%RANDOM%.json"
conda run --no-capture-output --prefix "D:\homereach-conda\envs\homereach-routing" python -B scripts/run_routing_boarding_boundary_test.py --jar "D:\homereach-conda\r5-engine\r5-v7.5.1-r5py-all.jar" --work-root "D:\homereach-conda\tmp" --json > "%HOMEREACH_BOARDING_REPORT%"
echo Exit code: %ERRORLEVEL%
dir "%HOMEREACH_BOARDING_REPORT%"
```

For a nonempty report, inspect the summary and select the original file.

```bat
conda run --no-capture-output --prefix "D:\homereach-conda\envs\homereach-routing" python -B -c "import json,sys; r=json.load(open(sys.argv[1],encoding='utf-8')); print('Status',r['status'],'native',r.get('native_cases_passed'),'physical',r.get('physical_cases_passed')); [print(d['id'],d['status'],d.get('native_path_count'),d.get('outcome'),d.get('accepted_options'),d.get('rejected_options')) for d in r.get('case_diagnostics',[])]; print('Problems',r.get('problems',[])[:6])" "%HOMEREACH_BOARDING_REPORT%"
explorer /select,"%HOMEREACH_BOARDING_REPORT%"
```

Retain the commit, exit code and full original JSON for comparison. A
successful run exits 0, passes six native and six physical checks, verifies
both sets of fingerprints, protects the inputs, removes the workspace and
reports no problems. Expected physical refusals belong in the case records.
Exit 1 indicates failure and exit 2 a blocked run. An empty redirected file
contains no evidence.

## Remaining work

The [alternative connection experiment](commute_alternatives.md) now
checks the bus at equality alongside two later valid departures. On Linux,
R5 returned only the tight connection on the first search. One retry on a
fresh fixture recovered the earliest feasible later bus. Windows verification
of the alternative experiment is pending. General feeds, arbitrary dates,
overlapping instances, midnight-spanning windows, DST transitions, disconnected
streets, platform access, accessibility and production routing still require
separate validation. PR #5 remains draft.
