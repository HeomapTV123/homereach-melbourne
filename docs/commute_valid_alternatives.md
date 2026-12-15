# When waiting for a later bus saves time

**A passenger could board the first bus and still arrive a minute sooner
by waiting 59 seconds for the next one.** On this fictional corridor, R5
returned the first onward bus for all 304 reachable departures. Checking
the second bus improved 152 journeys and kept the other 152 unchanged.

The [previous experiment](commute_competing_arrivals.md) compared
fallback buses after a missed transfer. Here every original transfer
passes the physical boarding check. A rule that retries only after
a missed connection would miss every improvement in this test.

## The two buses

After a 667-second walk from B_IN, passengers reach B_OUT at 01:21:06
or 01:21:07. They have 62 or 61 seconds to board the 01:22:08 bus.
Both satisfy the strict requirement of more than 60 seconds. That bus
reaches C at 01:27:08. A 60-second allowance and a 12-second walk put
passengers at the destination at **01:28:20**.

The second bus leaves B_OUT at 01:23:07. Only its arrival time at C
varies. The table counts both service calendars together.

| Second bus reaches C | Second bus journey ends | Choice | Journeys | Private searches |
|---|---|---|---:|---:|
| 01:26:08 | 01:27:20 | Wait and save 60 seconds | 76 | 2 |
| 01:27:07 | 01:28:19 | Wait and save 1 second | 76 | 2 |
| 01:27:08 | 01:28:20 | Board the first bus on a tie | 76 | 0 |
| 01:27:09 | 01:28:21 | Board the first bus and save 1 second | 76 | 0 |

The [eight timetables](../scripts/routing_valid_alternatives_fixture.py)
repeat the four comparisons with previous-day feeders at 25:04 and
25:05, then with current-day feeders at 01:04 and 01:05. They share
the same civil clock on 14 October 2026. Of 60 sampled departures
per timetable, 27 catch the early feeder, 11 catch the late feeder
and 22 miss both. The last group accounts for all 176 samples without
a journey. No retry changed which departures could reach the destination.

## When to run another search

The [worker](../scripts/_routing_valid_alternatives_worker.py) checks
the active schedules once per timetable. The two buses have the same
boarding stop, terminal and final walk, so the later bus can improve
the journey only if it reaches C strictly earlier.

For each promising timetable the worker removes the first onward trip
from a private copy of the network and searches the full six-minute
window again. It pairs observations by departure second, checks the
feeder identity and compares the end of the final walk. It copies all
five observed legs of a faster journey. A tie keeps the original.

The [validator](../scripts/routing_valid_alternatives_oracle.py)
independently checks service dates, active trips, walking and boarding
times, and the private network observations. It ranks every feasible
pair by arrival, then feeder departure and onward departure. It also
checks the cases where the worker skipped a search.

Each calendar evaluation performs two R5 transit calls. One captures the
native observation and the other constructs the original Python table.
The report's `native_queries_attempted` counts the observation calls.

| Search policy | Original evaluations | Private evaluations | Total evaluations | R5 transit calls | Faster journeys missed |
|---|---:|---:|---:|---:|---:|
| Keep every valid first choice | 8 | 0 | 8 | 16 | 152 |
| Check the timetable first | 8 | 4 | 12 | 24 | 0 |
| Evaluate both calendars in every case | 8 | 8 | 16 | 32 | 0 |

The selective run matched all 480 departure decisions and all 1,520
final legs from a separate comparison that evaluated both calendars in
every case. It added four calendar evaluations to accepting the first
choice and used 25% fewer evaluations than always retrying. These counts
do not establish a runtime saving.

## Linux evidence

The [raw report](evidence/routing_valid_alternatives_linux_2026-12-12.json)
records eight original searches and four private searches. They produced
720 native samples and 456 paths, including repeat observations. The
[review](evidence/routing_valid_alternatives_review_2026-12-12.json)
summarizes the two control runs and the independent checks. The audit
examined 1,920 feeder and onward pairs and found 1,040 feasible pairs.

The original report is 10,153,150 bytes. Its SHA-256 is
`7412bfda0f2d215c89b0a7096e0f98a45e15d96dd1d987dfa8a39dc6367fb131`.
An isolated Linux repeat used CRLF line endings in all 65 execution
files and paths with spaces. Only start time and elapsed time differed.
The review rebuilt all 19 inputs and eight projection ledgers.
All 4,450 tests passed, including 179 for this experiment.

Two warnings also appeared in the preceding experiment. One concerns
a deprecated Shapely operation. The other concerns the civil date in
a feed projected onto the previous service day. The validator checked
the active services against their original dates.

## Windows verification

**Windows and Linux agreed on all 480 departure decisions.** The
[Windows report](evidence/routing_valid_alternatives_windows_2026-12-12.json)
passed all eight cases at `d6f7692`. The supplied terminal recorded exit
code 0. Of the 304 journeys, 76 saved a minute and 76 saved a second.
The other 152 kept the original bus. The two searches per calendar that
could not improve arrival were skipped on both platforms.

The [independent review](evidence/routing_valid_alternatives_windows_checkpoint_2026-12-12.json)
checked 1,920 possible pairs, found 1,040 feasible pairs and traced all
1,520 final legs to observed options. Replaying both reports reproduced
all 13 derived fields per report. All 65 execution files matched the
tested commit. Rebuilding the fixtures verified the eight projection
ledgers and all 19 input hashes, including the pinned engine and streets.

The [platform comparison](evidence/routing_valid_alternatives_platform_comparison_2026-12-12.json)
accounts for 2,432 bus distance fields and 14 runtime or execution fields.
The largest distance difference was below `1.17e-10` metres. Every sampled
native path, geometry, departure, walking time and arrival agreed. The
warnings matched those described above. Both reports recorded unchanged
inputs and successful cleanup.

### Reproducing the Windows run

The review is complete. No repeat run is needed.

Use Anaconda Prompt with the existing
routing environment and reviewed JAR. Run each line separately. Check
that the pull succeeded before starting the experiment.

```bat
cd /d "D:\My project\homereach_melbourne"
git switch feat/commute-location-review
git pull --ff-only origin feat/commute-location-review
git log -1 --oneline
git status --short --branch
set "HR=D:\homereach-conda"
set "VALID=%HR%\tmp\routing-valid-alternatives-%RANDOM%-%RANDOM%.json"
conda run --no-capture-output --prefix "%HR%\envs\homereach-routing" python -B scripts/run_routing_valid_alternatives_test.py --jar "%HR%\r5-engine\r5-v7.5.1-r5py-all.jar" --work-root "%HR%\tmp" --json > "%VALID%"
echo Exit code %ERRORLEVEL%
echo %VALID%
explorer /select,"%VALID%"
```

Exit code 0 means passed, 1 means failed and 2 means blocked. Keep
the original JSON and terminal output, including the commit and exit
code. A passing run should show eight cases, four retries, four skipped
searches, 152 improvements, 152 retained journeys and 304 final options.
Both fingerprint checks, input protection and cleanup should pass.

## Limits

This test assumes two ordered feeders and two scheduled onward trips on
one pattern. The [final walk experiment](commute_final_walk.md) tests two different
stops and finds 27 cases where the earlier stop arrival loses. Its
[Windows instructions](commute_final_walk.md#windows-verification) run both checks.
The experiment uses synthetic data, reads no real project datasets and
computes no Melbourne journeys. Production routing and the
app are unchanged. Both `routing_ready` and `production_correction`
remain `false`.
