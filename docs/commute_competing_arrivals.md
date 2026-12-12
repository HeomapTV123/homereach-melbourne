# When a later bus arrives sooner

**The first retry missed the earliest arrival for 22 sampled departures.**
A second private search recovered all 22 on Linux and Windows. The other 206 successful
journeys kept their original choices. These results cover six fictional
timetables.

## A one-second difference changes the right bus

The [mixed transfer experiment](commute_mixed_feasibility.md) had two
feeder buses. Passengers on the earlier feeder reached B_OUT at 01:21:06
after a 667-second walk. They had 61 seconds to board the 01:22:07 bus,
which reaches C at 01:27:07. The later feeder gave passengers exactly 60
seconds. That misses the strict boarding requirement in this experiment.

Both groups initially see that bus because R5 calculates a 666-second
transfer. After the physical check, the first private retry removes the
01:22:07 bus and returns the next departure at 01:23:07. This reaches C
at 01:28:07. The last departure at 01:23:37 serves the same stops.
Only its time at C changes across the three tests.

| Last bus ride | Arrival at C | Best bus for the later feeder | Second retry | Improved samples across both calendars |
|---|---|---|---|---:|
| 269 s | 01:28:06 | 01:23:37 | Yes | 22 |
| 270 s | 01:28:07 | 01:23:07 | No | 0 |
| 271 s | 01:28:08 | 01:23:07 | No | 0 |

On an arrival tie the experiment keeps the earlier departure. All
candidates share the same final walk and separate 60-second egress
allowance. In the faster case the arrival at the destination improves
from **01:29:19 to 01:29:18**. Each improvement is one second. The
purpose of this small difference is to test the decision boundary.

## What the experiment checks

The [fixtures](../scripts/routing_competing_arrivals_fixture.py) run each
timetable twice. The first family uses the previous service day's 25:04
and 25:05 feeders. The second uses 01:04 and 01:05 on the current service
day. Both run on the same civil clock on 14 October 2026.

The [worker](../scripts/_routing_competing_arrivals_worker.py) preserves
the original observations and the single-retry decisions. When the last
bus departs later and reaches the same terminal strictly earlier, the
worker creates another private network from the first private copy. It
removes the slower fallback there, so both earlier buses are absent in
that search. Only a missed transfer can use a replacement. The worker
compares the final walk arrival and copies all five observed legs of the
winning journey. It checks the original and first private network again
after the second search.

The [validator](../scripts/routing_competing_arrivals_oracle.py) checks
the original timetable and service identities, the surviving schedules
in each copy, every sampled path, transfer timing and the reported legs.
It independently ranks every feasible feeder and onward pair by arrival,
then by feeder and onward departure. All 14 searches have the same 60
sampled departure seconds. The validator rejects a different grid even
when the retries for that timetable agree with each other.

## Linux evidence

The [raw report](evidence/routing_competing_arrivals_linux_2026-12-12.json)
and [offline review](evidence/routing_competing_arrivals_review_2026-12-12.json)
record the two Linux runs and their checks. The original report has
10,812,811 bytes and SHA-256
`e6820527062c534ec5aa26efd9f56808dfb6f8a87e1e0376e784d5772bfe1d87`.

| Outcome | Per timetable | All six |
|---|---:|---:|
| Kept the valid 01:22:07 transfer | 27 | 162 |
| Recovered a missed transfer | 11 | 66 |
| Missed both feeders | 22 | 132 |
| Total sampled departures | 60 | 360 |
| Final itineraries | 38 | 228 |

Of the 66 recoveries, 22 used the faster last bus, 22 kept the earlier
bus on a tie and 22 kept it because it arrived first. An independent
review enumerated 2,160 candidate pairs, found 942 feasible pairs and
matched all 1,140 final legs to their observed sources. There were 840
native samples across six original and eight private searches, including
532 paths. These counts include repeated searches over the same window.

The second Linux run used CRLF source files and paths with spaces.
Only start and elapsed times differed. All 4,271 local tests passed,
including 152 for this experiment. All 61 execution sources and 15
staged inputs matched. The same two warnings appeared as in the previous
experiment. One concerns a deprecated Shapely operation. The other concerns
the date in a feed projected onto the previous service day. The validator
checked active services and original dates for each case.

## Windows verification

The [Windows checkpoint](evidence/routing_competing_arrivals_windows_checkpoint_2026-12-12.json)
records exit code 0 at `347cf04` on 12 December 2026. The run took
16.594 seconds with Python 3.12.16, r5py 1.1.7 and Java 21.0.10.
The [original Windows report](evidence/routing_competing_arrivals_windows_2026-12-12.json)
retains all 11,173,561 bytes and 361,868 CRLF line endings.
Its SHA-256 is
`a6273463e632f3d98d8a208521733d1b0c20aeb681daca4cf772f4c647764937`.

The two platforms agreed on 840 native departure samples across six
original searches and eight private searches. All 360 single-retry
decisions and all 360 final decisions matched. The independent review
enumerated 2,160 feeder and onward pairs and verified each of the 1,140
legs in the 228 final itineraries. The later departure saved one second
for 22 journeys. Another 22 kept the earlier departure on an arrival tie.

The [platform comparison](evidence/routing_competing_arrivals_platform_comparison_2026-12-12.json)
accounts for all 2,466 differing fields. Fourteen concern the runtime
or execution. The other 2,452 are repeated bus distance values across
raw, corrected and final rows. The maximum difference was below
`1.17e-10` metres. No service identity, departure time, wait, walking
geometry, arrival time or boarding decision changed.

Offline validation regenerated 12 derived fields for each platform and
reproduced both parsed reports exactly. All 61 execution files matched
the tested commit. All 15 staged inputs and six projection ledgers
matched after reconstruction. The two warnings matched Linux. Both
platforms reported unchanged inputs and successful cleanup. All
152 focused Linux tests for this experiment passed again.

### Reproducing the Windows check

The checkpoint is complete. No repeat run is needed.

Use Anaconda Prompt with the existing routing environment and reviewed
JAR. The commands below run both experiments on one checkout.
Run each line separately and retain both exit codes. If the pull fails,
resolve that before running the scripts.

```bat
cd /d "D:\My project\homereach_melbourne"
git switch feat/commute-location-review
git pull --ff-only origin feat/commute-location-review
git log -1 --oneline
git status --short --branch
set "HR=D:\homereach-conda"
set "RUN=%RANDOM%-%RANDOM%"
set "MIXED=%HR%\tmp\routing-mixed-feasibility-%RUN%.json"
set "ARRIVALS=%HR%\tmp\routing-competing-arrivals-%RUN%.json"
conda run --no-capture-output --prefix "%HR%\envs\homereach-routing" python -B scripts/run_routing_mixed_feasibility_test.py --jar "%HR%\r5-engine\r5-v7.5.1-r5py-all.jar" --work-root "%HR%\tmp" --json > "%MIXED%"
echo Mixed exit code %ERRORLEVEL%
conda run --no-capture-output --prefix "%HR%\envs\homereach-routing" python -B scripts/run_routing_competing_arrivals_test.py --jar "%HR%\r5-engine\r5-v7.5.1-r5py-all.jar" --work-root "%HR%\tmp" --json > "%ARRIVALS%"
echo Arrivals exit code %ERRORLEVEL%
echo %MIXED%
echo %ARRIVALS%
explorer /select,"%ARRIVALS%"
```

Exit code 0 means passed, 1 means failed and 2 means blocked. Save the
terminal output and both original JSON files. Both filenames share the
same random suffix. The mixed run should produce 206 final options. The
competing run should produce 228, including 22 improvements. Each report
should show six passed cases, unchanged inputs, successful cleanup and
an empty problems list.

## Limits

The check covers one fixed four-stop corridor with two ordered feeders,
one disputed onward bus and two fallbacks on a single pattern. It depends
on identical egress and later departures from the same stop. It does not
test a faster competitor to an already valid original, general multiple
routes, concurrent queries or performance at city scale. The additional
private search still scans the full six-minute window.

The experiment reads no real project datasets and computes no Melbourne
journeys. The app, production routing and all prior execution files are
unchanged. Both `routing_ready` and `production_correction` remain `false`.

The [next experiment](commute_valid_alternatives.md) checks whether
waiting for a later bus can improve an already feasible first choice.
