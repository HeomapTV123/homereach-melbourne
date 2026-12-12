# Keeping a transfer retry local to one passenger

**Linux and Windows passed on 12 December 2026.**
The synthetic experiment recovered all 76 eligible options while keeping the
earlier bus available to a passenger who could catch it. It loaded eight
original networks from files. Four retries used R5 scenario copies of those
networks, with no replacement timetables.

## The one-second difference

The onward bus leaves B_OUT at 01:22:07 on Wednesday 14 October 2026.
Boarding needs **more than 60 seconds**. The two passengers have different
walks to the same stop.

| Passenger | Arrival at B_OUT | Time to board | Observed outcome |
|---|---|---:|---|
| A transfers from the first bus at B_IN | 01:21:07 | 60 s | Reject the connection and try once for a later bus |
| B walks from a nearby street point | 01:21:06 | 61 s | Catch the 01:22:07 bus on the original network |

A's first bus arrives at 01:10:00. R5 uses 666 seconds for the transfer
while the independently measured walk takes 667 seconds. The existing
[boarding check](commute_boarding_boundary.md) rejects every option
using the tight bus. The [previous experiment](commute_alternatives.md)
recovered a later departure by building a new network. This experiment
tests whether the original can keep serving B during the retry.

## What the engine did

1. The [runner](../scripts/run_routing_query_isolation_test.py) stages just
   the eight original source timetables, their projected versions and one
   ledger. The same mixed and same-day service patterns run through all
   four scenarios. No retry feed is generated or read.
2. The [worker](../scripts/_routing_query_isolation_worker.py) runs the
   original two-ride search and checks all five legs of each option. A retry
   requires the exact boarding refusal for every option and a single
   unambiguous service instance on the second route. Accepted queries
   keep their first answer.
3. For a rejection, the worker runs B's one-ride search on the base network.
   It passes the exact feed-qualified trip ID to R5's
   [RemoveTrips](https://github.com/r5py/r5/blob/v7.5.1-r5py/src/main/java/com/conveyal/r5/analyst/scenario/RemoveTrips.java)
   through [Scenario.applyToTransportNetwork](https://github.com/r5py/r5/blob/v7.5.1-r5py/src/main/java/com/conveyal/r5/analyst/scenario/Scenario.java).
   R5 creates a separate network and transit layer and updates derived
   indexes. The worker discards stale Python layer wrappers on the copy.
4. Java reference checks verify that the copy shares the original edge and
   vertex stores, first pattern and surviving schedules. The affected
   pattern has a separate schedule list. The worker runs B again on the
   base network with the copy ready, retries A on the copy, then runs B a
   third time on the base. The worker retains the complete schedules and
   street transfers around the searches.
5. The [offline validator](../scripts/routing_query_isolation_oracle.py)
   reconstructs the surviving schedules from A's original projection.
   It checks each native trip index against the right timetable, replays
   the walking and boarding checks, and ranks feasible arrivals using the
   original services. For B it derives every path and empty sample from
   the actual base timetable and verifies the measured endpoint walks.
   Offline replay checks the recorded Java identity results. Only the live
   worker observes those references directly.

B's key sample leaves at 01:20:54 and walks 12 seconds to B_OUT. Its
native chain boards at 01:22:07, alights at 01:27:07 and reaches the
destination at 01:27:19. B is a separate native control with real planner
walks. The five-leg Python display and chronology checks apply to A.

## Results

| Scenario in each service family | A's first choice | A's private retry | Final options per family |
|---|---|---|---:|
| Tight, with two later buses | Reject 01:22:07 | Take 01:23:07 | 38 |
| Valid first choice | Take 01:22:08 | None needed | 38 |
| No feasible connection | Reject 01:22:07 | No path | 0 |
| R5 skips the early bus | Take 01:23:07 | None needed | 38 |

- A had 720 departure samples across eight initial searches and four
  retries. There were 380 returned options, 152 initial refusals and
  228 accepted options including 76 recoveries. Each recovery added
  exactly one minute. The other 76 refused options had no feasible bus.
  Counts refer to sampled departures, so many options share one trip.
- B had a separate 720 samples across 12 controls. All 96 paths and 624
  empty samples were checked. Each control retained the earlier bus at
  01:22:07 for one departure. Each set of three controls was identical.
- The eight original queries and ledgers matched the earlier Linux run
  exactly. After accounting for case and feed names, all four private
  retries matched the earlier fresh-network results, including every
  native state, geometry and corrected itinerary.

## Linux evidence

The [raw JSON](evidence/routing_query_isolation_linux_2026-12-12.json)
contains 6,952,680 bytes with SHA-256
`3829c02ea2f947a928bcce6ed1b491505865ac9c49b1b0b860c9fafcc97d375c`.
The [review](evidence/routing_query_isolation_review_2026-12-12.json)
records the independent comparison, regression suite and fingerprint
checks. The live run exited 0 in 14.830 seconds using Python 3.12.16,
r5py 1.1.7, R5 7.5.1 and Java 21.0.13.1. It verified 52 execution files
and 19 staged inputs. The 49 earlier execution files were unchanged.
The Linux test suite passed all 3,837 tests, including 177 new tests,
with zero skips. The unit tests use declared data and simulated workers.
The two Linux routing runs used the pinned JVM and R5 JAR.

The two warnings match the previous experiment. One concerns a deprecated
Shapely operation. The other reports no services for the civil date in a
feed projected onto the previous service day. The actual native request
date, active services and projected departure clocks were verified. A second
Linux run with CRLF sources and spaces in both paths differed only in its
start time and elapsed time.

## Windows verification

The [Windows checkpoint](evidence/routing_query_isolation_windows_checkpoint_2026-12-12.json)
records a successful run at `f4396c8`. The command exited 0 in 63.594
seconds with Python 3.12.16, r5py 1.1.7 and Java 21.0.10. The
[original Windows JSON](evidence/routing_query_isolation_windows_2026-12-12.json)
retains all 7,181,787 bytes and 229,606 CRLF line endings. Its SHA-256 is
`b69d1fab51924dcac390f5bc6ae6b2f6e6e8bd255dad57457a34d977a8be8ce0`.

The [platform comparison](evidence/routing_query_isolation_platform_comparison_2026-12-12.json)
matched all eight decisions, four retries and twelve controls. A reached
B_OUT at 01:21:07 and needed the later departure. B reached the same stop
one second earlier and caught the 01:22:07 bus in every control. Both
platforms recorded the same native paths and empty samples for all 1,440
departures. All 228 accepted five-leg options balanced exactly.

The comparison accounts for all 1,230 differing fields. Fourteen describe
the runtime or execution. The other 1,216 are BUS distance values across
760 original legs and 456 corrected copies. The largest difference was
below `1.17e-10` metres. The warnings matched. Both runs reported unchanged
inputs and successful cleanup.

Offline review discarded and recomputed 19 derived fields on each
platform, reproducing both parsed reports exactly. All 52 execution files
matched the commit. Regenerating the timetable archives and ledger and
hashing the street grid and an independent copy of the R5 JAR verified
all 19 staged inputs. The 177 focused tests passed again on Linux.

### Reproducing the Windows check

The checkpoint needs no repeat run. To reproduce it in Anaconda Prompt,
run each command on its own line.

```bat
cd /d "D:\My project\homereach_melbourne"
git switch feat/commute-location-review
git pull --ff-only origin feat/commute-location-review
git log -1 --oneline
git status --short --branch
dir scripts\run_routing_query_isolation_test.py
```

Save the full JSON outside the checkout. Check the exit code immediately.

```bat
set "HOMEREACH_ISOLATION_REPORT=D:\homereach-conda\tmp\routing-query-isolation-%RANDOM%-%RANDOM%.json"
conda run --no-capture-output --prefix "D:\homereach-conda\envs\homereach-routing" python -B scripts/run_routing_query_isolation_test.py --jar "D:\homereach-conda\r5-engine\r5-v7.5.1-r5py-all.jar" --work-root "D:\homereach-conda\tmp" --json > "%HOMEREACH_ISOLATION_REPORT%"
echo Exit code: %ERRORLEVEL%
dir "%HOMEREACH_ISOLATION_REPORT%"
```

For a nonempty report, print the summary and select the file for comparison.

```bat
conda run --no-capture-output --prefix "D:\homereach-conda\envs\homereach-routing" python -B -c "import json,sys; r=json.load(open(sys.argv[1],encoding='utf-8')); [print(k,r.get(k)) for k in 'status cases_passed retries_checked controls_checked control_paths_using_excluded_trip recovered_options no_feasible_cases query_isolation_verified projection_input_fingerprints_verified adapter_source_fingerprints_verified protected_inputs_unchanged temporary_workspace_removed problems'.split()]" "%HOMEREACH_ISOLATION_REPORT%"
explorer /select,"%HOMEREACH_ISOLATION_REPORT%"
```

Exit 0 means passed, 1 means failed and 2 means blocked. Keep the commit,
exit code and original report together. Compare all eight decisions, four
retries and twelve controls along with the detailed observations, input and
source hashes, protection and cleanup results.

## Scope and next check

All requests ran sequentially in an isolated process. The test establishes
that a private scenario can reuse street data and preserve another search
on this four-stop fixture. Each scenario still has copying and indexing
costs. The experiment does not establish thread safety, resource use at city
scale or correctness for mixed outcomes within one query.

The [mixed transfer experiment](commute_mixed_feasibility.md) now tests
a single search where one arrival can catch a bus and another must wait.
The Linux run retained every valid original option, including those where
the private search was slower or returned no path. The real Melbourne pilot
remains separate until the walking, date and timetable integration is ready.
No real datasets were read and no Melbourne journeys were computed.
Both `routing_ready` and `production_correction` remain `false`.
