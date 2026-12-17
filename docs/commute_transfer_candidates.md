# Checking every feasible two-bus pair

**The Linux and Windows experiments retain 1,040 complete journeys and select
the same 304 winners as the earlier transfer controls.** The active timetables
added 736 alternatives beyond the original R5 results. Those alternatives
improved 152 choices, including 76 one-minute savings and 76 one-second
savings.

[Linux report](evidence/routing_transfer_candidates_linux_2026-12-15.json) ·
[Verification review](evidence/routing_transfer_candidates_review_2026-12-15.json) ·
[Earlier Windows and Linux results](commute_valid_alternatives.md#windows-verification)

## Why another step was needed

The [single-ride experiment](commute_all_paths.md) preserved every native
path through Python conversion. With a transfer, the original searches
returned one pair per reachable start even when the timetable allowed
several. Copying those paths into Python left the additional pairs
unexplored.

This experiment reuses the eight reviewed timetables. Each has two first
buses from A to B_IN and two onward buses from B_OUT to C. A passenger
walks 12 seconds to A, 667 seconds between the transfer stops and 12 seconds
from C to the destination. The final walk starts 60 seconds after alighting.

The [worker](../scripts/_routing_transfer_candidates_worker.py) calls R5
once per timetable to capture the native departure grid and paths. The
[adapter](../scripts/routing_transfer_candidates_adapter.py) enumerates
the active scheduled pairs. Both boardings require more than 60 seconds
after the preceding walk. It also checks the request's 30-minute journey
limit and 15-minute walking limit.

For each pair, the adapter constructs a five-leg r5py trip using the live
bus geometry and independent copies of the actual walking paths. It
serializes every candidate with the pinned r5py table serializer. Earliest
arrival at the destination wins. Equal arrivals favour the earlier first
boarding, then the earlier onward boarding, then the scoped trip IDs.

## What the counts mean

Each timetable uses the same 60 sampled starts in a six-minute window.

| Starts per timetable | Feasible choices per start | Candidate journeys |
|---:|---:|---:|
| 27 | Both first buses and both onward buses | 108 |
| 11 | Later first bus and both onward buses | 22 |
| 22 | Neither first bus | 0 |
| **60** | | **130** |

Across eight timetables there are 480 starts, 1,040 candidates and 5,200
serialized legs. The 304 winning references point to 1,520 of those legs.
The remaining 176 decisions explicitly contain no journey.

The four arrival comparisons each run under both a previous-day feeder
calendar and a same-day feeder calendar.

| Later onward bus compared with the first | Selected onward bus | Winning journeys | Saving per journey |
|---|---|---:|---:|
| Arrives 60 seconds earlier | Later bus | 76 | 60 s |
| Arrives 1 second earlier | Later bus | 76 | 1 s |
| Arrives at the same time | First bus | 76 | 0 s |
| Arrives 1 second later | First bus | 76 | 0 s |

The eight native calls each happen once inside guarded planner construction.
No private retry network is created. The four walking controls per timetable
plus cached endpoint and transfer paths use street routing. The earlier
[valid-transfer guide](commute_valid_alternatives.md#when-to-run-another-search)
now explicitly distinguishes its calendar evaluations from its underlying
R5 transit calls. Query counts alone do not establish a performance saving.

## Follow one recovered journey

At 01:00:04 on 14 October, the passenger in the mixed-calendar express
case can catch the first bus at 01:04. It reaches B_IN at 01:09:59. The
667-second walk ends at B_OUT at 01:21:06.

The earlier onward bus leaves at 01:22:08 and finishes its ride at
01:27:08. The later bus leaves at 01:23:07 and finishes at 01:26:08.
Including the allowance and final walk gives destination arrivals of
01:28:20 and 01:27:20. The later bus saves a minute.

The same-day feeder case has the same civil clocks. The original trip
and service date remain distinguishable through their projected IDs.
A departure recorded as 25:04 on the preceding service day is never
treated as 01:04 on that same date.

## Read the evidence

Each item in `queries` describes one complete network observation.

- `native_control.samples` preserves every captured R5 chain and empty start.
- `candidates` identifies all feasible pairs. The `origin` field is
  `native` when the same pair occurs in that start's R5 result, with
  `native_path_index` pointing to it. An added pair has `origin` set to
  `timetable` and a null native reference. Every candidate's legs are
  constructed from scheduled clocks and physical walking paths.
- `rows` holds all five legs for each candidate. Candidate `n` occupies
  rows `5*n` through `5*n+4`.
- `decisions` references the winning complete candidate at each start.
  An unreachable start has a null option and an empty trip list.

The [independent validator](../scripts/routing_transfer_candidates_oracle.py)
checks original and projected service dates, active schedules, the native
samples, full geometry and timing for every candidate, and all winner
references. Prior control reports are used only in subsequent verification.
They are not inputs to the routing worker.

Tests also exercise exactly 60 seconds versus 61 seconds of boarding slack,
a transfer that would appear feasible with R5's 666-second estimate,
the full destination-arrival limit and inactive services. Reordered schedules
must preserve choices. Native reference indices follow the captured path
list even when multiple native paths are returned for one start.

A repeat Linux run uses CRLF source files and paths containing spaces.
The service-date warning remains expected because the synthetic feed is
projected onto 13 October while the requested civil departure is on
14 October. The validator checks every service date and the subsequent
request alignment. This checkpoint does not suppress the warning.

## Windows verification

The full Windows report supplied on **17 December 2026** passes review
against implementation `dd5b936f76e2681231dcd261fe12851e4fd6736b`.
**No repeat Windows run or environment reinstall is required.**

[Original Windows JSON](evidence/routing_transfer_candidates_windows_2026-12-17.json) ·
[Checkpoint review](evidence/routing_transfer_candidates_windows_checkpoint_2026-12-17.json) ·
[Complete platform comparison](evidence/routing_transfer_candidates_platform_comparison_2026-12-17.json)

The original **6,033,485 bytes**, including **206,280 CRLF line endings**,
are retained unchanged with SHA-256
`47291826dde4ea3fa32a6d49944a747e11ceb5c21b1926a730656ee0dc120b70`.
The JSON does not identify a Git HEAD or attest to a clean checkout, and
no terminal transcript was supplied in this chat. Its **77 normalized
execution-source hashes** all match the frozen implementation and Linux
report. All **19 staged-input hashes** agree. Offline regeneration also
reproduces the eight original feeds, eight projected feeds and shared
sidecar, including all eight service-date ledgers.

Clearing and replaying all **16 derived fields** reproduces both reports
exactly, without changing any raw observation. A separate audit using only
Python's standard library reconstructs every feasible pair and deterministic
winner from the recorded schedules, original service dates and measured
walks. For each platform it checks **480 departure samples, 1,040 complete
candidates, all 5,200 leg chronologies and geometries, 304 native chains and
128 service-date instances**. All 304 winners and 176 empty decisions agree.
The **152 improvements** consist of 76 one-minute savings and 76 one-second
savings. Ties use the documented boarding-time and trip-ID order; native
provenance itself has no ranking priority.

The complete comparison records **2,096 parsed differences**. Of these,
**2,080** are BUS distance fields, with maximum absolute difference
`1.1641532182693481e-10` metres. The other **16** concern execution times,
interpreter locations and runtime versions. All other values match exactly,
including native samples, candidate identities, calendar projections,
geometries, walking costs, waits, timestamps, winners and before/after input
observations. Original values and acceptance tolerances are unchanged.

The final engine section records a started JVM and verified classpath. The
runtime inventory is the earlier prerequisite snapshot. The expected
service-date warning matches Linux. The recorded Windows and Linux elapsed
times come from separate environments and do not establish a performance
comparison. This review replays retained observations; it does not rerun R5
or recreate the removed Windows workspace.

## Reproducing the Windows check

For an optional reproduction, use the existing routing environment and JAR
in Anaconda Prompt.

```bat
cd /d "D:\My project\homereach_melbourne"
git switch feat/commute-location-review
git pull --ff-only origin feat/commute-location-review
git log -1 --oneline
git status --short --branch
```

After a successful pull, run each following line separately.

```bat
set "HR=D:\homereach-conda"
set "TRANSFERS=%HR%\tmp\routing-transfer-candidates-%RANDOM%-%RANDOM%.json"
conda run --no-capture-output --prefix "%HR%\envs\homereach-routing" python -B scripts/run_routing_transfer_candidates_test.py --jar "%HR%\r5-engine\r5-v7.5.1-r5py-all.jar" --work-root "%HR%\tmp" --json > "%TRANSFERS%"
echo Transfer candidates exit code %ERRORLEVEL%
echo %TRANSFERS%
explorer /select,"%TRANSFERS%"
```

Exit code 0 means passed, 1 means failed and 2 means blocked. Preserve the
original JSON and the terminal output. The expected summary is 8 cases,
1,040 candidates, 5,200 legs, 736 added alternatives, 304 selected journeys,
152 improvements and 176 empty decisions.

## Scope

This experiment covers exactly one transfer between two scheduled bus
corridors on a fictional four-stop grid. Its enumeration is bounded to
two buses per corridor. It does not establish coverage for larger
networks, frequency services, additional transfers or Melbourne commutes.
Production routing remains disabled. The original evidence and all
earlier source files are preserved.
