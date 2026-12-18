# Direct buses and one-transfer journeys

**Linux and Windows pass all six cases, retaining the same 654 complete
candidates and selecting the same 264 journeys.** A direct bus and a journey
with one walking transfer compete in the same fictional query. The complete
Windows report has been independently verified; no repeat run is needed.

[Linux observations](evidence/routing_direct_transfer_linux_2026-12-18.json) ·
[Windows observations](evidence/routing_direct_transfer_windows_2026-12-18.json) ·
[Windows checkpoint review](evidence/routing_direct_transfer_windows_checkpoint_2026-12-18.json) ·
[Complete platform comparison](evidence/routing_direct_transfer_platform_comparison_2026-12-18.json) ·
[Original Linux review](evidence/routing_direct_transfer_review_2026-12-18.json)

## The bounded question

The [previous experiment](commute_transfer_final_walk.md) compared two-bus
journeys ending at different stops. This experiment replaces the first
onward service with a direct bus from A to D. The other choice still uses a
feeder from A to B_IN, a physical walk to B_OUT, and an onward bus to C.
All five stops and the street graph are unchanged.

| Service or walk | Departure | Arrival | Stops |
|---|---|---|---|
| Early feeder | 01:04:00 | 01:09:59 | A to B_IN |
| Late feeder | 01:05:00 | 01:10:00 | A to B_IN |
| Direct bus | 01:05:30 | 01:27:08 | A to D |
| Physical transfer walk | After feeder arrival | 667 seconds later | B_IN to B_OUT |
| Onward bus | 01:23:07 | 01:28:08 | B_OUT to C |

Displayed times are civil times on **14 October 2026**. The access walk takes
12 seconds. Each boarding requires **more than 60 seconds** after the
preceding physical walk finishes. Every complete journey includes exactly
one explicit 60-second interval before its final walk. The direct journey
has three serialized legs; the transfer journey has five.

The request allows 40 minutes overall, 20 minutes of walking and at most
two rides. Access and egress searches are separately limited to 300 and
420 seconds. Two calendars preserve either a previous-day extended-hour
feeder or a same-day feeder. Their original service-date identities remain
visible after projection onto the fixed 13 October time axis.

## Destination results and the tie rule

The three destinations span about one metre between C and D. The measured
walking paths use the existing one-metre-per-second fixture setting.

| Destination | Longitude | Walk from D | Walk from C | Direct finish | Transfer finish | Winner when both are catchable |
|---|---:|---:|---:|---|---|---|
| Direct faster | 0.027266 | 363 s | 304 s | 01:34:11 | 01:34:12 | Direct |
| Tied | 0.027270 | 364 s | 304 s | 01:34:12 | 01:34:12 | Direct, fewer rides |
| Transfer faster | 0.027275 | 364 s | 303 s | 01:34:12 | 01:34:11 | Transfer |

The ranking is explicit and recorded in every report:

1. Earliest arrival at the passenger's destination, including the final walk.
2. Fewer public-transport rides when destination arrival is equal.
3. The tuple of boarding times.
4. The tuple of scoped, dated trip IDs.

Native provenance has no ranking priority. Candidates have a separate
stable enumeration order by ride count, boarding times and scoped IDs.
Their position in that inventory does not determine the winner.

There are **76 departure samples with equal direct and transfer destination
arrivals** across the two calendars. All
choose the direct bus even though the feeder leaves earlier. At the third
destination, the transfer reaches its terminal 60 seconds later but has a
61-second shorter final walk. It wins by one second in 76 samples. Ranking
only the bus's arrival at its stop would select the slower direct journey
in those samples.

The direct bus leaves 30 seconds after the late feeder. In another **36
samples**, the transfer is no longer boardable and the direct journey is
the only option. This includes six samples for each destination and
calendar. It remains selected there even at the destination labelled
`transfer_faster`; that label describes the comparison when both choices
are available.

## Complete candidates and native provenance

Each query observes 60 native departure samples within the six-minute
window beginning at 01:00. There are six queries: three destinations for
each of the two calendars.

| Observation | Per query | All six queries |
|---|---:|---:|
| Departure samples | 60 | 360 |
| Native paths captured | 82 | 492 |
| Complete candidates | 109 | 654 |
| Direct candidates | 44 | 264 |
| Transfer candidates | 65 | 390 |
| Additional timetable pairs | 27 | 162 |
| Serialized candidate legs | 457 | 2,742 |
| Selected journeys | 44 | 264 |
| Explicit empty decisions | 16 | 96 |

For each query, 27 samples admit the direct bus and both feeder choices;
11 admit the direct bus and only the late feeder; six admit only the direct
bus; and 16 admit neither. Across all queries, **188 selected journeys are
direct and 76 use a transfer**.

R5 captures 44 direct paths and 38 transfer paths per query. Each retains
its actual observed path index and complete dated trip identity. The
additional 27 timetable pairs preserve the other feasible feeder choice.
Every winning option in this fixture is already among the captured native
paths. The extra candidates establish complete enumeration here; they do
not demonstrate an improvement over the best captured native arrival.

The adapter uses cumulative row offsets for the mixed three-leg and
five-leg options. The independent oracle checks every serialized leg,
candidate boundary and selected reference. Reversing the native path list
and timetable order preserves candidate content and selection; only the
observed native reference indexes change.

The worker constructs two native networks and performs six transit searches
plus 30 independent walking controls. It performs no fallback transit
searches, creates no alternative-timetable scenarios, and reads no
single-service control networks. Materializing the complete candidates
does not access the upstream `transit_paths` property or trigger another
transit search.

## Why the native walking-transfer inventory changes

The street graph has the same fingerprint as the accepted five-stop
experiment: 54 vertices, 178 directed edges, 84 street pairs and five
zero-length transit connectors. Its routing index is corrected and
restored through the same frozen scope. That graph identity does not imply
an identical timetable-derived transfer list.

In the pinned R5 version,
[`TransferFinder.findTransfers` and `retainClosestStopsOnPatterns`](https://github.com/r5py/r5/blob/v7.5.1-r5py/src/main/java/com/conveyal/r5/transit/TransferFinder.java)
retain the nearest reachable stop for each route pattern. The
[`TransitLayer` transfer-distance limit](https://github.com/r5py/r5/blob/v7.5.1-r5py/src/main/java/com/conveyal/r5/transit/TransitLayer.java)
is 1,000 metres. Adjacent stops on this fixture are 666,799 millimetres
apart; the next stops along the street are outside that limit.

After the former B_OUT-to-D service is replaced by A-to-D, B_OUT and C
belong to the same onward pattern. Both are equally distant from D.
R5's strict improvement comparison retains the first encountered tied
target. Both observed platforms retain C. The independent checker derives the
permissible nearest-target sets from the three independently defined
corridors and accepts exactly one of B_OUT or C at D. It rejects both
together, missing required targets, duplicates, incorrect distances,
unreachable targets and any change during a passenger query. It also
binds each observed pattern to its independently dated corridor.

The first diagnostic run exposed the new checker's inherited assumption that the
previous timetable's transfer list would remain identical. The new check
verifies R5's rule while retaining the full graph and before/after checks.
The canonical evidence is from a fresh run after that correction. Review
also fixed the attempted-walking-query counter so a failed first control
is counted; an injected failure demonstrated the issue and its regression
test now passes.

## Verification and reproducibility

The [fixture](../scripts/routing_direct_transfer_fixture.py) stages two
original GTFS feeds, two projected feeds and one canonical calendar
sidecar. Together with the pinned JAR and street fixture, all seven input
fingerprints were independently regenerated or hashed. The
[parent runner](../scripts/run_routing_direct_transfer_test.py) binds
the result to **88 execution-source files**, including all **83 historical
sources unchanged byte for byte**.

The [oracle](../scripts/routing_direct_transfer_oracle.py) imports no new
fixture, adapter, worker or routing engine. It reconstructs the dated
services and feasible direct/transfer combinations independently and checks
all native states, physical boarding times, waits, walking geometry,
destination arrivals and tie decisions. Removing its 18 derived fields and
replaying it reproduced the entire parsed report exactly. Clearing and
replaying the two parent fingerprint flags did the same.

The final Linux native parent command passed with **exit code 0 in 10.022 seconds**.
Its original stdout is retained unchanged: **3,886,222 bytes**, SHA-256
`500193390805dd18fe9bda348f576aa1348ceacd97bb8ca81f9c06255b3aff5b`.
The parent records unchanged protected inputs and successful temporary
workspace cleanup. No direct-transfer workspace remained after the run.

All **148 new focused tests** passed, followed by the full suite:
**4,988 passed in 147.15 seconds**, with no failures or skips. Python
compilation, an offline wheel build and hash-verified installation, and
dependency consistency checks passed. Independent review reconstructed
every candidate and winner from literal clocks and found no remaining
material correctness issue. Postpublication CI and analysis are checked
on the published commit; the review linked above records the completed
local verification before publication.

The expected service-date warning is retained. The initial civil request
uses 14 October and the synthetic feed is projected onto 13 October before
alignment to the extended-hour axis. The complete calendar and request
alignment are checked. The process guard constrains Python file and socket
access; it is not a Java/native sandbox.

## Windows verification

The complete Windows JSON supplied on **18 December 2026** passes against
runtime commit `d15a6c4c929c1fa26eabd7211932d6aca99c19ce`. The original upload
is preserved byte for byte: **4,021,565 bytes**, including **135,675 CRLF
line endings**, with SHA-256
`937d4d9b3d78916b0afeb4be0c4507c3fffef9206668a4cddb7cc81792425394`.
Strict parsing confirms unique object keys and finite numeric values.

All **88 execution-source fingerprints** match the committed runtime and
Linux report. The 83 earlier sources remain unchanged. Independently
regenerating both original feeds, both projected feeds and the calendar
sidecar, then hashing the verified JAR and street input, reproduces all
seven input fingerprints and the complete service-date ledgers. All 32
original service-date instances, including eight active instances, are
checked.

Removing all 18 derived fields and replaying the independent oracle
reproduces the entire parsed Windows report exactly. Clearing and replaying
the two parent fingerprint flags does the same. A separate reconstruction
from literal timetable clocks checks every candidate and winner, including
the 76 tied samples and 36 samples where only the direct bus is catchable.

The complete recursive comparison examines **91,770 scalar leaf pairs**.
It finds exactly **796 differences**: 780 transfer-journey BUS distance
values and 16 runtime or timestamp fields. The maximum distance difference
is `1.1641532182693481e-10` metres, below the existing `1e-6` metre tolerance.
All 264 direct BUS legs agree exactly, including distance. There are no
unexplained differences, structural changes or dictionary-order changes.
The two scalar-type differences are Windows conda metadata strings where
the Linux virtual environment records `null`.

All **1,698 complete WALK legs**, **2,742 geometries and timing triples**,
**654 candidate references**, **360 decisions**, **492 native paths** and
**30 walking controls** match exactly. The calendars, graph/index lifecycle,
walking bounds, cached paths and native catalogs also match. Both platforms
retain D-to-C in the native transfer inventory; no tied-target normalization
was needed. The comparison lists every differing value and applies no broad
numeric normalization.

Windows records Python 3.12.16, r5py 1.1.7, Java 21.0.10 and **45.219 seconds**.
Linux records 10.022 seconds in a different environment; these timings are
not a controlled performance comparison. The early runtime inventory is a
prerequisites snapshot. Its engine-not-started fields precede the later
worker observations, which record the running JVM.

Only the JSON was supplied. This review does not assert an observed Windows
terminal exit code or a clean original Windows checkout. Execution-source
identity is established by the hashes. The parent report records successful
workspace removal and unchanged protected inputs; this review does not
recreate or directly inspect the removed Windows workspace.

The fresh checkpoint regression check passed **all 148 focused tests in
7.21 seconds**. Runtime and test files are unchanged, so this review uses
the supplied native observations without a redundant native rerun. The
[GitHub Actions job for runtime commit `d15a6c4`](https://github.com/HeomapTV123/homereach-melbourne/actions/runs/50220945603/job/154888073290)
passed **4,988 tests in 123.99 seconds**, and its
[SonarCloud analysis](https://github.com/HeomapTV123/homereach-melbourne/runs/154888501779)
passes with no new issues and 2.46% new duplicated lines against the existing
3% limit. The evidence-publication commit receives its own checks. The
original Linux report and prepublication review are retained unchanged;
this Windows review supersedes that earlier pending-Windows state.

## Reproducing the Windows check

These commands are retained for reproducibility. The accepted upload
already completes this check; **no repeat Windows run or environment
reinstall is required**. Use the existing routing environment and verified
JAR in Anaconda Prompt when reproducing it.

```bat
cd /d "D:\My project\homereach_melbourne"
git switch feat/commute-location-review
git pull --ff-only origin feat/commute-location-review
git log -1 --oneline
git status --short --branch
```

After a successful pull, run each following line separately:

```bat
set "HR=D:\homereach-conda"
set "DIRECT_TRANSFER=%HR%\tmp\routing-direct-transfer-%RANDOM%-%RANDOM%.json"
conda run --no-capture-output --prefix "%HR%\envs\homereach-routing" python -B scripts/run_routing_direct_transfer_test.py --jar "%HR%\r5-engine\r5-v7.5.1-r5py-all.jar" --work-root "%HR%\tmp" --json > "%DIRECT_TRANSFER%"
echo Direct transfer exit code %ERRORLEVEL%
echo %DIRECT_TRANSFER%
explorer /select,"%DIRECT_TRANSFER%"
```

Exit code 0 means passed, 1 means failed and 2 means blocked. Preserve the
original JSON and terminal output. Expected totals are six passing cases,
654 candidates, 2,742 legs, 492 native options, 162 added timetable pairs,
264 selected journeys and 96 empty decisions. Among the selections, 188
are direct and 76 use a transfer; the report also checks 76 ties and 36
direct-only samples.

## Scope and remaining work

This remains a fictional five-stop experiment with two scheduled feeders,
one direct bus, one onward bus and at most one walking transfer. It uses a
fixed non-DST service-date range. General networks, additional transfer
counts, frequency services and production date handling remain outside
this checkpoint. No real Melbourne datasets are read and no Melbourne
journeys are computed. `routing_ready=false` and
`production_correction=false` remain in force. PR #5 stays draft and
unmerged. The Windows/Linux comparison for this bounded direct-versus-transfer
checkpoint is complete. Broader routing behavior requires separate fixtures
and evidence.
