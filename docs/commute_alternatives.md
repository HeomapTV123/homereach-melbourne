# Choosing a later bus after a rejected transfer

**All 12 searches passed on Linux on 11 December 2026 and on Windows on
12 December 2026.** Both runs reached the same eight final decisions.
On both service-day patterns R5 returned only the bus leaving at 01:22:07,
even with two feasible later buses in the timetable. The transfer walk ended
at 01:21:07. The [physical boarding rule](commute_boarding_boundary.md)
requires more than 60 seconds, so the first connection failed.

A single retry on a fresh copy of the fictional network omitted the refused
trip. R5 then returned the 01:23:07 bus, the earlier of the two valid options.
All 76 recovered journeys arrived exactly one minute later than the rejected
journeys. Where no feasible alternative existed the retry returned no path.

## What was measured

The fixed four-stop street grid, 666-second native transfer, independently
measured 667-second walk, 60-second boarding threshold and 30-minute journey
limit carry forward from the boarding experiment. Each bus ride takes 300
seconds. All second buses use the same route and stops, with distinct trip
IDs and departure times. Their order of departure equals their order of
arrival. A number in the table gives seconds remaining **after** the walk.

| Case in each family | Scheduled gaps | R5 first choice | Retry choice | Final result per family |
|---|---|---|---|---|
| `tight` | 60, 120, 150 | 60, rejected | 120 | 38 recovered |
| `valid` | 61, 120 | 61, accepted | No retry | 38 accepted |
| `none` | 59, 60 | 60, rejected | No path | 0 accepted |
| `native_skip` | 59, 120 | 120, accepted | No retry | 38 accepted |

In the mixed family the first bus runs at 25:05 on the 13 October service.
In the same-day family it runs at 01:05 on the 14 October service. Both
arrive at 01:10 on 14 October 2026. Every second bus runs on the 14 October
service. The existing [service projection](commute_service_instance_projection.md)
keeps the original service dates and places the native request on one clock.

Eight initial queries generated **304 options**. Four accepted queries
account for 152 options. The other four rejected all 152 original options.
Two of the four retry queries recovered 76 options. The remaining two
established that the other 76 had no feasible connection. Across the 12
searches, 380 original options comprised 1,900 individual legs. There were **228 accepted options in total**, including the 76
recoveries. Each option refers to a sampled departure. This count depends
on the departure grid and does not represent unique scheduled buses.

## How the retry works

1. The [generator](../scripts/routing_alternatives_fixture.py) creates eight
   initial timetables and four paired controls. The controls omit only the
   second trip at equality. Stable trip IDs identify the surviving services
   even when their native trip indexes change.
2. The [worker](../scripts/_routing_alternatives_worker.py) verifies all
   staged bytes before launching the JVM. It records every native chain and
   the complete unmodified itinerary output. The existing chronology check
   assesses copies. A retry requires the exact physical refusal for every
   option and one shared refused service instance. Any other error stops the
   experiment. The worker checks the surviving services before building a
   fresh network. It never moves a bus or modifies the original network.
3. The [native validator](../scripts/routing_alternatives_native.py) checks
   every active schedule, including unused alternatives, against separate
   clock declarations. It checks all 60 samples per search, including
   departures too late to catch the first bus. The expected native choice
   uses the strict boarding rule and actual native walking costs. Only the
   selected schedules enter the earlier single-connection chain checks.
4. The [physical validator](../scripts/routing_alternatives_oracle.py)
   verifies all five legs, original timing defects, corrections, refusals,
   service identities and observed departure times. It checks the original
   and retry sample grids match exactly. It independently ranks the feasible
   arrivals on the **original** timetable and requires an observed accepted
   itinerary for every recovery. Inferred bus identities retain the full
   trip IDs and service dates. The 60-second egress allowance is counted once.

A simple filter on the original options would lose the later connection in
the tight case. This experiment establishes recovery by rebuilding a tiny
network after excluding a specific trip. It leaves the R5 algorithm, project
application, earlier validators and earlier evidence unchanged.

## Linux evidence

The [raw report](evidence/routing_alternatives_linux_2026-12-11.json)
contains 6,423,814 bytes with LF endings and SHA-256
`6d1f89160a6912c80a0dfcef29dd9b546d67a3b55c72157517e2895d4e77c2e3`.
The [offline review](evidence/routing_alternatives_review_2026-12-11.json)
records the independent calculations, input checks and regression results.
The JVM run exited 0 in 19.796 seconds with Python 3.12.16, r5py 1.1.7,
R5 7.5.1 and Java 21.0.13.1. Both warnings match the previous Linux
boarding report. The Shapely warning concerns a deprecated operation. The
service warning refers to the civil date of the single-date projection.
Active service bits, actual schedules and aligned native requests were checked.

- All 720 native samples, 380 paths, 48 walking controls and 1,900 original
  legs passed the independent review. All 228 corrected itineraries balanced
  exactly, with elapsed times from 1,479 to 1,755 seconds.
- Offline replay reproduced all 16 derived fields and the entire parsed
  report. All 49 execution source and 27 staged input fingerprints matched.
  These include 24 archives, the projection ledger, street grid and R5 JAR.
- A second Linux run used CRLF text sources and spaces in the checkout and
  work paths. Only the start time and elapsed time differed.
- The Linux suite passed **3,660 tests** in 64.80 seconds with zero skips,
  failures or errors. The 301 new tests use declared observations or simulated
  workers. The retained run used the real JVM.

## Windows verification

The [Windows checkpoint](evidence/routing_alternatives_windows_checkpoint_2026-12-12.json)
records commit `42c2da3` and exit code **0** from the supplied terminal.
The [original Windows report](evidence/routing_alternatives_windows_2026-12-12.json)
preserves all 6,639,923 bytes, including 216,629 CRLF line endings. Its
SHA-256 is `18d42e645caf30b25a27131fd5c6c7738e1548fefef9bf785676a4f57a2f6662`.
The run took 54.407 seconds with Python 3.12.16, r5py 1.1.7 and Java 21.0.10.
Both warnings match Linux.

Offline replay removed 16 derived fields and reran the validators and parent
checks on the retained observations. It reproduced both parsed reports
exactly. All 49 source hashes matched the commit. Rebuilding the 24 timetable
archives and projection ledger and hashing the street grid and a separate
copy of the R5 JAR verified all 27 input hashes. Both runs reported unchanged
inputs and successful cleanup.

The [platform comparison](evidence/routing_alternatives_platform_comparison_2026-12-12.json)
lists all 1,230 differences. Fourteen concern runtime and execution metadata.
The other 1,216 record BUS distance rounding on 760 original legs and 456
corrected copies. The largest difference was below `1.17e-10` metres.
All 720 native samples, 48 walking controls, service identities, geometries,
timings and retry decisions matched exactly. Independent calculations on
both reports rechecked all 152 refusals. The 76 recoveries selected the
earliest feasible bus in the original timetable. The other 76 had no
feasible connection. All 228 accepted itineraries balanced to the second.

### Reproducing the Windows run

This checkpoint needs no repeat run. To reproduce it, use Command Prompt
with the existing routing environment and confirm the runner exists.

```bat
cd /d "D:\My project\homereach_melbourne"
git switch feat/commute-location-review
git pull --ff-only origin feat/commute-location-review
git log -1 --oneline
git status --short --branch
dir scripts\run_routing_alternatives_test.py
```

Keep the original output outside the checkout. Capture the exit code on
the line immediately following the run.

```bat
set "HOMEREACH_ALT_REPORT=D:\homereach-conda\tmp\routing-alternatives-%RANDOM%-%RANDOM%.json"
conda run --no-capture-output --prefix "D:\homereach-conda\envs\homereach-routing" python -B scripts/run_routing_alternatives_test.py --jar "D:\homereach-conda\r5-engine\r5-v7.5.1-r5py-all.jar" --work-root "D:\homereach-conda\tmp" --json > "%HOMEREACH_ALT_REPORT%"
echo Exit code: %ERRORLEVEL%
dir "%HOMEREACH_ALT_REPORT%"
```

For a nonempty report, inspect the outcome and select the JSON for comparison.

```bat
conda run --no-capture-output --prefix "D:\homereach-conda\envs\homereach-routing" python -B -c "import json,sys; r=json.load(open(sys.argv[1],encoding='utf-8')); print(r['status'],r.get('cases_passed'),r.get('retries_checked'),r.get('recovered_options'),r.get('no_feasible_cases')); [print(d['id'],d['outcome'],d['selected_trip_id'],d['options']) for d in r.get('decisions',[])]; print(r.get('problems',[])[:6])" "%HOMEREACH_ALT_REPORT%"
explorer /select,"%HOMEREACH_ALT_REPORT%"
```

Exit 0 means passed, 1 means failed and 2 means blocked. Preserve the commit,
exit code and full report. A pass requires all 12 searches, eight decisions,
four verified retry pairs, both fingerprint checks, unchanged inputs,
successful cleanup and no problems. Compare the full sample inventories,
trip choices, geometry, timings, refusal records and runtime metadata across
platforms. The Linux option totals are observations. The validator derives
feasibility from each run.

## Scope and next check

The [shared-network experiment](commute_query_isolation.md) subsequently
reproduced all four retries on Linux and
[Windows](commute_query_isolation.md#windows-verification) using private R5
scenarios. A second passenger could still catch the original bus in all 12
control searches.

The fresh-network experiment covers one onward route with equal ride times and a single
refused service per query. It leaves mixed outcomes, multiple routes,
overtaking, competing transfers, DST changes, general feeds and platform
access open. It reads no real datasets and computes no Melbourne journeys.
Both `routing_ready` and `production_correction` remain `false`. PR #5 stays draft.
