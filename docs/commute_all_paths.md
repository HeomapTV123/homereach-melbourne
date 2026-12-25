# Keeping both buses in a single search

**Python kept all 195 journeys on Windows and Linux.** The previous combined
search produced 114 Python itineraries. This experiment recovered all
81 missing local buses. Of those, 27 got the passenger to the door one
second sooner, 27 tied the express and 27 arrived one second later.

[Linux report](evidence/routing_all_paths_linux_2026-12-13.json) ·
[Linux review](evidence/routing_all_paths_review_2026-12-13.json) ·
[Earlier Windows and Linux controls](commute_final_walk.md#windows-verification)

## Why the missing journeys mattered

In the [earlier experiment](commute_final_walk.md), two native paths could
share the same departure second. The pinned r5py 1.1.7 planner stored one
state per departure in a dictionary. A second state replaced the first.

The [worker](../scripts/_routing_all_paths_worker.py) stages only
`both.gtfs.zip`. It runs one native R5 transit search per destination
and passes every chain from that search to the
[adapter](../scripts/routing_all_paths_adapter.py). It never calls the
upstream `transit_paths` property. The adapter builds an r5py trip for
each chain using independent copies of the actual access and egress walks,
the scheduled bus and its travelled geometry. The original trip table
serializer writes all three legs for every option.

Each destination has 60 sampled starts. At 27 starts both buses are
available, at 11 only the express is available, and at 22 neither is
available. That gives 65 options, 38 selections and 22 explicit empty
decisions per destination. The last walk includes the itinerary's common
60-second allowance once, between alighting and starting to walk.

| Destination longitude | Express walk | Local walk | Winner when both run | Local selected | Express selected |
|---:|---:|---:|---|---:|---:|
| 0.009266 | 363 s | 304 s | Express by 1 s | 0 | 38 |
| 0.009270 | 364 s | 304 s | Local on earlier boarding | 27 | 11 |
| 0.009275 | 364 s | 303 s | Local by 1 s | 27 | 11 |

## Trace a decision in the report

In `networks[0].queries[2]`, the passenger starts at 08:00:04. The express
reaches its stop at 08:09, a minute ahead of the local. Its walk takes
61 seconds longer. After the allowance the local finishes at 08:16:03
and the express at 08:16:04. The decision refers to local option 0.
The express remains available as option 1.

- `native_control.samples` holds the sole search, including empty starts.
- `candidates` gives each option a destination-local number. Options
  sort by start, then boarding time, then the feed-scoped trip ID.
  Option `n` occupies rows `3*n`, `3*n+1` and `3*n+2` in `rows`.
- `decisions` contains one entry per start. Earliest arrival at the door
  wins. Ties favour earlier boarding, then the scoped trip ID. A null
  option means the passenger missed both buses.

The [independent check](../scripts/routing_all_paths_oracle.py) reconstructs
each feasible chain from the timetable, boarding rule and street lengths.
Only after selection do [tests](../tests/test_routing_all_paths.py)
compare every candidate and winning reference with the two earlier
single-service calendars on each platform. Times, geometry and waits
matched. The only tolerance in this comparison is 0.0000000002 metres
for Windows bus distances.

A second Linux run used CRLF sources and paths containing spaces. Only
start and elapsed times changed. In a separate live test, reversing the
order of paths before conversion changed none of the 585 legs, 195 options
or 180 decisions. [Offline tests](../tests/test_routing_all_paths_adapter.py)
repeat that reversal without Java.

## Windows verification

**Windows and Linux selected the same 60 express and 54 local journeys.**
The [original Windows report](evidence/routing_all_paths_windows_2026-12-13.json)
passed at `a6cc90b` with exit code 0, no warnings and no problems. All
three destinations used the combined timetable alone. Both runs recorded
unchanged protected inputs and successful cleanup.

The [Windows review](evidence/routing_all_paths_windows_checkpoint_2026-12-13.json)
verified all 73 execution files against the tested commit, checked three
input fingerprints and reproduced 15 derived fields in each report. An
independent calculation matched all 195 candidates and 114 selections
against the earlier single-service controls on each platform. Reversing
the Windows path lists in an offline replay preserved every option, leg
and decision.

The [platform comparison](evidence/routing_all_paths_platform_comparison_2026-12-13.json)
records 195 bus distance differences below `1.75e-10` metres and 16
differences in runtime or execution metadata. Every native chain,
geometry, walking time, wait and arrival matched exactly. All 330 focused
tests and the full suite of 4,601 tests passed on Linux.

## Next check for transfers

The [earlier transfer experiment](commute_valid_alternatives.md) shows
why retaining every native path is only part of the solution. Across
eight synthetic timetables, the original searches returned one path for
each of 304 reachable starts and none for the other 176. Applying the
667-second transfer walk and the strict boarding rule gives four feasible
bus pairs at 216 starts and two at 88 starts. That makes **1,040 feasible
pairs**, of which 736 were absent from the original search results.

The [transfer candidate experiment](commute_transfer_candidates.md) now
distinguishes paths returned by R5 from pairs reconstructed from the timetable.
Its first Linux verification matched all 304 winners. The comparison
checks each pair against its service date and physical walking times.
It matches the 304 winners and 1,520 selected legs with the earlier
controls, including 76 one-minute improvements, 76 one-second improvements
and 152 unchanged journeys. The 176 unreachable starts remain empty.

## Reproducing the Windows check

The Windows review is complete. No repeat run is required. To reproduce
the experiment, use Anaconda Prompt and pull the branch.

```bat
cd /d "D:\My project\homereach_melbourne"
git switch feat/commute-location-review
git pull --ff-only origin feat/commute-location-review
git log -1 --oneline
git status --short --branch
```

After a successful pull, use the existing routing environment and JAR.
Run each line separately so the exit code belongs to the routing command.

```bat
set "HR=D:\homereach-conda"
set "ALLPATHS=%HR%\tmp\routing-all-paths-%RANDOM%-%RANDOM%.json"
conda run --no-capture-output --prefix "%HR%\envs\homereach-routing" python -B scripts/run_routing_all_paths_test.py --jar "%HR%\r5-engine\r5-v7.5.1-r5py-all.jar" --work-root "%HR%\tmp" --json > "%ALLPATHS%"
echo All paths exit code %ERRORLEVEL%
echo %ALLPATHS%
explorer /select,"%ALLPATHS%"
```

Exit code 0 means passed, 1 means failed and 2 means blocked. Keep the
original JSON and terminal output. A pass should show 3 native queries,
0 single-service searches, 195 options, 585 legs and 114 selections.

## Scope

The test uses a fictional four-stop network on one Tuesday with scheduled
buses and a single ride. It does not establish completeness for transfers,
other modes or real Melbourne journeys. The installed r5py package,
application and production router are unchanged. Both `routing_ready` and
`production_correction` remain false.
