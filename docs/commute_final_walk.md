# Which bus gets the passenger to the door first?

**The express reached its stop a minute earlier and still lost 27 journeys
by one second.** On this fictional network, R5 returned both routes for all
27 departures. The Python itinerary table kept only the express. Ranking
every native path by the end of the final walk found the faster local bus.

The [previous experiment](commute_valid_alternatives.md) compared trips
that shared a final stop. This experiment uses one ride and two different
stops to isolate the effect of the walk.

## One timetable, three destinations

The [timetable](../scripts/routing_final_walk_fixture.py) runs on Tuesday
13 October 2026. A passenger walks 12 seconds to C. The local leaves C
at 08:04 and reaches B_IN at 08:10. The express leaves at 08:05 and
reaches A at 08:09. Each destination is on the street between A and B_IN.
Only the destination moves. The table shows the result when the passenger
can catch either bus.

| Extra walking after the express | Express walk | Local walk | Express finish | Local finish | Choice |
|---:|---:|---:|---:|---:|---|
| 59 s | 363 s | 304 s | 08:16:03 | 08:16:04 | Express |
| 60 s | 364 s | 304 s | 08:16:04 | 08:16:04 | Local on a tie |
| 61 s | 364 s | 303 s | 08:16:04 | 08:16:03 | Local |

Finish times include the 60 seconds that the Python itinerary adds
between alighting and starting the walk. R5 already includes the walking
cost in its final state. The [worker](../scripts/_routing_final_walk_worker.py)
ranks those states by arrival, breaks ties by earlier boarding and adds
the common allowance once. The result is independent of chain order.

The fixed six-minute window starts at 08:00. The experiment requires
more than 60 seconds to board after the access walk. At each destination,
27 sampled departures can catch either bus, 11 can catch only the express
and 22 miss both. The three destinations reuse the same 60 departure
seconds, giving 180 comparisons and 114 reachable journeys.

## What the Python result leaves out

With both services active, the native control captured **195 paths**.
The Python planner returned **114 itineraries**, one per reachable
departure and destination pair. It chose the express every time. Of the
81 omitted locals, 27 were slower, 27 tied and 27 finished sooner. The
27 ties count separately from the 27 time losses.

In the pinned r5py 1.1.7 implementation, `TripPlanner.transit_paths`
builds a dictionary keyed by departure time. Assigning another state
to the same key replaces the earlier entry. This is consistent with the
observed losses. The native control and Python call each run a search
with the same request and cached walks. They do not share a captured
Java state object.

Two more calendars activate the local alone and the express alone.
The [independent validator](../scripts/routing_final_walk_oracle.py)
rebuilds the feasible paths from the timetable, fixed street lengths
and boarding rule. It checks every native state, the original Python
rows and both single-service controls. In the report, each
`case_diagnostics[].selected_controls` entry points to the complete
three-leg option in the named control at that destination. The original
combined Python rows remain intact.

**A pass verifies the experiment and the native ranking.** The single-service
calendars provide diagnostic evidence. They are not a production workaround.
The [single-search follow-up](commute_all_paths.md) preserved both
itineraries on Linux and reproduced all 114 choices from the combined
calendar alone. The original experiment below remains reproducible.

## Linux verification

The [original report](evidence/routing_final_walk_linux_2026-12-12.json)
and [review](evidence/routing_final_walk_review_2026-12-12.json) cover
nine queries across three calendars and three destinations. Their 540
native samples include 390 paths. The Python runs produced 309 itineraries
and 927 legs across all calendars. These totals include the controls.

The full Linux suite passed 4,552 tests, including 102 for this experiment.
The second Linux run used CRLF source files and paths containing spaces.
Only start time and elapsed time differed. Both runs reported a Shapely
deprecation warning. All five inputs and all 69 execution files verified.

## Windows verification

**The same 81 local alternatives disappeared on Windows and Linux.**
The [original Windows report](evidence/routing_final_walk_windows_2026-12-12.json)
passed all three destinations. At the third destination the omitted local
arrived one second earlier on 27 departures. At the middle destination the
two routes tied on 27 departures. The local won those ties because it left
first. These ties do not count as time losses.

The [Windows review](evidence/routing_final_walk_windows_checkpoint_2026-12-12.json)
matched all 114 choices to complete three-leg control itineraries, including
60 express and 54 local journeys. All 69 execution files matched `d6f7692`.
The review verified all five inputs and reproduced the 13 derived fields in
each report. The terminal showed the intended filename but omitted the
final-walk invocation and exit code. The review leaves the exit code unknown.
The original JSON and the independent replay both passed.

The [platform comparison](evidence/routing_final_walk_platform_comparison_2026-12-12.json)
records 309 bus distance differences below `1.75e-10` metres and 16 runtime
or execution differences. All 540 native departure samples across the three
calendars matched, including every chain and final walking cost. Both runs
recorded the same warning, unchanged inputs and successful cleanup. All
281 focused Linux tests for the two experiments passed.

### Acceptance criteria for the single-search experiment

Use the combined timetable alone for each destination. Keep every distinct
native path through conversion to Python. Expect 65 candidate itineraries
per destination across the 60 sampled departure times. Compare them with
the existing independent controls only after selection.

- Preserve both buses for 27 departures, only the express for 11, and
  empty results for 22 at each destination.
- Match the 114 winning itineraries across all three destinations,
  including each route identity, walk, wait, geometry and arrival.
- Apply the final 60-second allowance once. Reversing the order of the
  native paths must leave every choice unchanged.
- Retain the current baseline so the 81 omissions can be reproduced.

### Reproducing both Windows runs

Both reviews are complete. No repeat run is needed.

Run the following in Anaconda Prompt. Use the existing routing environment
and JAR. Check that the pull succeeded before running the experiments.

```bat
cd /d "D:\My project\homereach_melbourne"
git switch feat/commute-location-review
git pull --ff-only origin feat/commute-location-review
git log -1 --oneline
git status --short --branch
```

Run each line separately to capture the exit codes and report paths.

```bat
set "HR=D:\homereach-conda"
set "RUN=%RANDOM%-%RANDOM%"
set "VALID=%HR%\tmp\routing-valid-alternatives-%RUN%.json"
set "WALK=%HR%\tmp\routing-final-walk-%RUN%.json"
conda run --no-capture-output --prefix "%HR%\envs\homereach-routing" python -B scripts/run_routing_valid_alternatives_test.py --jar "%HR%\r5-engine\r5-v7.5.1-r5py-all.jar" --work-root "%HR%\tmp" --json > "%VALID%"
echo Valid transfers exit code %ERRORLEVEL%
conda run --no-capture-output --prefix "%HR%\envs\homereach-routing" python -B scripts/run_routing_final_walk_test.py --jar "%HR%\r5-engine\r5-v7.5.1-r5py-all.jar" --work-root "%HR%\tmp" --json > "%WALK%"
echo Final walk exit code %ERRORLEVEL%
echo %VALID%
echo %WALK%
explorer /select,"%WALK%"
```

Exit code 0 means passed, 1 means failed and 2 means blocked. Keep the
terminal output and both original JSON files with the same random suffix.
The valid-transfer check expects eight cases and 304 journeys. The final
walk check expects three destinations, 114 journeys, 27 ties and 27 losses
from comparing stop arrivals alone. Compare the Python omissions and lost
time separately across platforms.

## Limits

The fixed grid uses four stops, scheduled buses, a five-minute access
limit, a seven-minute final walk limit and a single service day.
The small distance changes test rounding boundaries. They cannot establish
real pedestrian accuracy. No Melbourne datasets or journeys were used.
The app and production router are unchanged. Both `routing_ready` and
`production_correction` remain `false`.
