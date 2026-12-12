# Keeping valid transfers when only some departures need a retry

**Linux and Windows passed all six synthetic cases on 12 December 2026.**

One search returned both valid and missed transfers to the **same bus**.
The selector retained 184 original options and recovered 22 more. The final
206 itineraries each use five observed legs. A second search could have
delayed 54 valid journeys by a minute and lost another 54 entirely if its
results had replaced the originals.

## Why a single second matters

The [previous experiment](commute_query_isolation.md) separated two
passengers on a shared network. This one tests different departure times
within one six-minute query. Two feeder buses serve the same stops. The
earlier one leaves a minute sooner but arrives only one second sooner.
Both require the same 667-second walk from B_IN to B_OUT.

| Feeder leaves A | Arrives B_IN | Reaches B_OUT | Time before 01:22:07 | Physical decision |
|---|---|---|---:|---|
| 01:04:00 | 01:09:59 | 01:21:06 | 61 s | Keep the 01:22:07 bus |
| 01:05:00 | 01:10:00 | 01:21:07 | 60 s | Reject and look for a later bus |

R5 uses 666 seconds for the transfer and initially offers the 01:22:07
bus to both groups. The [physical check](commute_boarding_boundary.md)
requires more than 60 seconds after the measured walk. This is a rule of
the pinned experiment. It does not establish the transfer policy of a
Melbourne station.

## The six timetables

Each row runs twice. In the mixed service-day family, the feeders run at
25:04 and 25:05 on the 13 October service. In the same-day family, they
run at 01:04 and 01:05 on the 14 October service. Onward buses use the
14 October service in both families. Every onward ride takes five minutes.

| Case per family | Onward departures | Retained | Recovered | Missed with no fallback | No feeder | Final |
|---|---|---:|---:|---:|---:|---:|
| Recovery | 01:22:07, 01:23:07, 01:23:37 | 27 | 11 | 0 | 22 | 38 |
| Exhausted | 01:22:05, 01:22:07 | 27 | 0 | 11 | 22 | 27 |
| All valid | 01:22:08, 01:23:07 | 38 | 0 | 0 | 22 | 38 |
| **Both families combined** | **360 original departure samples** | **184** | **22** | **22** | **132** | **206** |

In each recovery case, the private search returned 38 options on the
01:23:07 bus. Only 11 replaced a rejected option. In each exhausted case,
the retry returned no paths. The original 27 valid journeys still survived.
The all-valid cases never triggered a retry. Each count represents sampled
departures, so several options can share a bus.

## How the selection is checked

1. The [fixture generator](../scripts/routing_mixed_feasibility_fixture.py)
   builds six source feeds and six service-date projections. The
   [runner](../scripts/run_routing_mixed_feasibility_test.py) stages the
   ledger, street grid and reviewed R5 JAR alongside those feeds.
2. The [worker](../scripts/_routing_mixed_feasibility_worker.py) observes
   the full native search and original Python itineraries. It applies the
   frozen boarding check separately to each trip and records which raw
   options produced corrected copies. Only an exact boarding refusal is
   eligible. Other errors fail the run.
3. The [selector](../scripts/routing_mixed_feasibility_selection.py)
   identifies a single feed-qualified trip shared by valid and rejected
   journeys. The worker excludes it in one private R5 scenario and searches
   the **whole original window** again. The selector joins by departure
   second because option numbers and native trip indexes can change.
   It keeps accepted originals and uses the retry only for refusals.
   Each output records its source, service identities and final row index.
4. The [independent validator](../scripts/routing_mixed_feasibility_oracle.py)
   reconstructs all active and inactive clocks, schedules, walks, native
   chains and corrected legs. For each sample it ranks every physically
   possible pair on the original timetable by arrival, breaking ties with
   the earlier feeder. It compares each final row with the corresponding
   observed copy, allowing only option renumbering. The tests also reverse
   serialization order and challenge the selector with changed grids,
   duplicate journeys and a slower but physically valid private result.

## Linux evidence

The [original report](evidence/routing_mixed_feasibility_linux_2026-12-12.json)
contains 6,429,132 bytes with SHA-256
`6471a35b6ea8ca420ebf60b814f5ee1e7c48385a20376607221e915deae5cda5`.
The [review](evidence/routing_mixed_feasibility_review_2026-12-12.json)
records offline replay, an independent enumeration of the possible journeys,
the repeated run and regression results.

The live run exited 0 in 14.546 seconds using Python 3.12.16, r5py 1.1.7,
R5 7.5.1 and Java 21.0.13.1. Across all 360 original and 240 private samples,
the independent review verified 304 native paths. All 1,030 final legs
matched their sources. Every recovered journey arrived 60 seconds later
than the rejected one. Elapsed times ranged from 1,479 to 1,696 seconds.
All 206 itineraries balanced exactly with the separate 60-second egress
allowance counted once.

All 57 execution files and 15 staged inputs matched. Earlier checks remain
unchanged. A second Linux run used CRLF sources and spaces in both paths.
Only start and elapsed times differed. Both runs recorded the same two
warnings as the preceding experiment. One concerns a deprecated Shapely
operation. The other concerns the civil date in a feed projected to the
previous service day. The checks verified native dates and active services.
All 4,119 local tests passed, including 282 new tests for this experiment.

## Windows verification

The [Windows checkpoint](evidence/routing_mixed_feasibility_windows_checkpoint_2026-12-12.json)
records exit code 0 at `347cf04` on 12 December 2026. The run took
16.062 seconds with Python 3.12.16, r5py 1.1.7 and Java 21.0.10.
The [original Windows report](evidence/routing_mixed_feasibility_windows_2026-12-12.json)
retains all 6,648,442 bytes and 219,972 CRLF line endings.
Its SHA-256 is
`86fec4c84c7e3231dd69216162be93e78659eb343c843e60f5e0b185142ea06a`.

The two platforms agreed on 600 native departure samples across six
original searches and four private retries. Of 360 original departures,
184 kept their first connection and 22 recovered a later one. Another
22 had no feasible connection and 132 missed both feeders. The checks
matched all 206 final itineraries and 1,030 legs. In particular, the
retry could have delayed 54 valid options and lost another 54. All 108
kept the original service.

The [platform comparison](evidence/routing_mixed_feasibility_platform_comparison_2026-12-12.json)
accounts for all 1,554 differing fields. Fourteen concern the runtime
or execution. The other 1,540 are repeated bus distance values across
raw, corrected and final rows. The maximum difference was below
`1.17e-10` metres. No service identity, departure time, wait, walking
geometry, arrival time or boarding decision changed.

Offline validation regenerated 12 derived fields for each platform and
reproduced both parsed reports exactly. All 57 execution files matched
the tested commit. All 15 staged inputs and six projection ledgers
matched after reconstruction. The two warnings matched Linux. Both
platforms reported unchanged inputs and successful cleanup. All
282 focused Linux tests for this experiment passed again.

### Reproducing the Windows check

The checkpoint is complete. No repeat run is needed.

Use Anaconda Prompt. Run each command on its own line.

```bat
cd /d "D:\My project\homereach_melbourne"
git switch feat/commute-location-review
git pull --ff-only origin feat/commute-location-review
git log -1 --oneline
git status --short --branch
dir scripts\run_routing_mixed_feasibility_test.py
```

Save the original JSON and read the exit code immediately.

```bat
set "HOMEREACH_MIXED_REPORT=D:\homereach-conda\tmp\routing-mixed-feasibility-%RANDOM%-%RANDOM%.json"
conda run --no-capture-output --prefix "D:\homereach-conda\envs\homereach-routing" python -B scripts/run_routing_mixed_feasibility_test.py --jar "D:\homereach-conda\r5-engine\r5-v7.5.1-r5py-all.jar" --work-root "D:\homereach-conda\tmp" --json > "%HOMEREACH_MIXED_REPORT%"
echo Exit code: %ERRORLEVEL%
```

Exit 0 means passed, 1 means failed and 2 means blocked. For a nonempty
report, print the summary and select the file for comparison.

```bat
conda run --no-capture-output --prefix "D:\homereach-conda\envs\homereach-routing" python -B -c "import json,sys; r=json.load(open(sys.argv[1],encoding='utf-8')); [print(k,r.get(k)) for k in 'status cases_passed retries_checked retained_options recovered_options no_feasible_options no_native_samples final_options ignored_retry_options mixed_feasibility_verified projection_input_fingerprints_verified adapter_source_fingerprints_verified protected_inputs_unchanged temporary_workspace_removed problems'.split()]" "%HOMEREACH_MIXED_REPORT%"
explorer /select,"%HOMEREACH_MIXED_REPORT%"
```

Preserve the commit, exit code and complete report to compare each original,
private and final option on the two platforms.

## Limits and next check

The experiment uses one two-ride corridor with a unique path per sampled
departure, two non-overtaking feeders and a single disputed onward trip.
It runs sequentially. A retry still incurs a scenario copy and a full
window search. The [competing arrivals check](commute_competing_arrivals.md)
tested different ride times. The first retry missed 22 better arrivals.
A second private search recovered those journeys in the new experiment.
The [combined Windows commands](commute_competing_arrivals.md#windows-verification)
run both experiments on one checkout.

No real project data or Melbourne journeys were used. The app and production
routing remain unchanged. Both `routing_ready` and `production_correction`
remain `false`.
