# Boarding and alighting within a bus route

**Linux passes all six cases, retaining 1,176 complete candidates and
selecting 324 journeys.** Passengers board at an intermediate stop and can
leave the same bus at either of two later stops. Windows verification is
pending for this new step. The
[previous direct-versus-transfer Windows checkpoint](commute_direct_transfer.md#windows-verification)
is accepted and needs no repeat run.

[Linux observations](evidence/routing_intermediate_stops_linux_2026-12-18.json) ·
[Independent review](evidence/routing_intermediate_stops_review_2026-12-18.json)

## The bounded question

The [preceding experiment](commute_direct_transfer.md) compared a direct bus
with a two-bus journey. This experiment keeps its fictional five-stop street
graph and introduces one complete bus pattern, A → B_IN → B_OUT → D → C.
The passenger starts at longitude 0.0121, latitude 0.018, beside B_IN.
There is one ride per journey and no walking transfer.

The early trip's civil timetable is on **14 October 2026**. Every late-trip
arrival and departure is **60 seconds later**.

| Route position | Stop | Global stop index | Early arrival | Early departure | Dwell |
|---:|---|---:|---|---|---:|
| 0 | A | 0 | 01:03:00 | 01:03:00 | 0 s |
| 1 | B_IN | 1 | 01:04:00 | 01:05:30 | 90 s |
| 2 | B_OUT | 2 | 01:10:00 | 01:11:00 | 60 s |
| 3 | D | 4 | 01:27:08 | 01:27:38 | 30 s |
| 4 | C | 3 | 01:28:08 | 01:28:08 | 0 s |

Route positions follow the bus pattern; global indices follow the unchanged
stop table A, B_IN, B_OUT, C, D. D's position 3 maps to global index 4;
C's position 4 maps to global index 3. Confusing these attaches a journey
to the wrong stop.

The measured access walk takes 12 seconds. Boarding uses B_IN's
**departure**, with more than 60 seconds required after access finishes.
Alighting uses the chosen stop's **arrival**. The B_OUT dwell belongs to
both rides; D's dwell belongs only to the ride continuing to C. Travel time
is therefore **1,298 seconds to D** or **1,358 seconds to C**. Platform
waiting before departure remains a separate value.

Every journey has WALK, BUS, WALK legs and one explicit 60-second interval
before its final walk. Bus geometry is B_IN → B_OUT → D or B_IN → B_OUT →
D → C, excluding the untravelled prefix and suffix. Complete trips and the
full shape remain in the feed.

## Calendars and passenger limits

Two source calendars produce the same civil journeys. In `mixed`,
`INTERSTOP_MULTI_EARLY` belongs to service `INTERSTOP_FIRST` on 13 October,
using extended clocks from 25:03:00 through 25:28:08. The late trip belongs
to `INTERSTOP_SECOND` on 14 October, using ordinary 01:xx clocks. In
`same_day`, both services belong to 14 October with ordinary clocks.

Projection preserves original service-date identities on the fixed
13 October extended-hour axis. The ledger checks 12–15 October:
**16 original trip instances and four active instances across both
families**, including inactive dates. The source-clock cap is 91,688 seconds.
These fixed non-DST dates limit the calendar claim.

Three queries per calendar sample six minutes from 01:00, allowing 40
minutes overall, 20 minutes walking and one ride. Access is limited to 300
seconds; egress to 420. Independently checked street distances isolate
B_IN for access and D/C for egress; the direct walk exceeds the budget.

## Destination arrivals and the position tie rule

The destinations are approximately one metre apart. These early-trip
arrivals include the measured final walk and 60-second interval, using
one-metre-per-second walking.

| Destination | Longitude | Walk from D | Walk from C | Finish via D | Finish via C | Selected alight |
|---|---:|---:|---:|---|---|---|
| `d_faster` | 0.027266 | 363 s | 304 s | 01:34:11 | 01:34:12 | D |
| `tied` | 0.027270 | 364 s | 304 s | 01:34:12 | 01:34:12 | D |
| `c_faster` | 0.027275 | 364 s | 303 s | 01:34:12 | 01:34:11 | C |

Late-trip finishes are exactly one minute later. Ranking compares six
keys, in order:

1. Destination arrival, including the final walk.
2. Number of rides.
3. Tuple of boarding times.
4. Tuple of scoped, dated trip IDs.
5. Tuple of boarding positions.
6. Tuple of alighting positions.

For a same-trip D/C tie, the first five keys agree. D wins because position
3 precedes position 4. Across both calendars, **108 successful samples
exercise this tie**. Another **108 samples select C one second earlier** at
the destination even though the bus reaches C 60 seconds after D. Choosing
only by the bus's stop arrival would get those 108 decisions wrong.

## Complete alternatives and native provenance

Literal timetable calculations predicted these counts. Independent review
of every raw native observation, candidate and serialized leg confirmed them.

| Observation | Per query | All six queries |
|---|---:|---:|
| Departure samples | 60 | 360 |
| Native paths captured | 108 | 648 |
| Complete candidates | 196 | 1,176 |
| Additional timetable candidates | 88 | 528 |
| Serialized candidate legs | 588 | 3,528 |
| Selected journeys | 54 | 324 |
| Explicit empty decisions | 6 | 36 |
| Samples where only the late trip is catchable | 10 | 60 |

Per query, 44 samples permit both trips and both alights, ten permit only
the late trip's two alights, and six permit neither trip. All 324 selected
journeys board at B_IN; **216 alight at D and 108 at C**. There are 588
complete candidates for each alighting stop.

R5 records both alights on the first catchable trip. Additional candidates
retain the later trip when both are boardable. Every winner already has
native provenance; the additions establish complete enumeration without
improving the best captured native arrival.

Identity includes the scoped trip ID and both positions, keeping same-trip
segments distinct. Native candidates retain their observed path index;
provenance has no ranking priority. Reversing schedules and native paths
preserves candidate content and selection; indices follow the reordered
native list.

The worker builds two networks, with six transit searches and 18 walking
controls. Materialization copies cached walks and reuses the frozen
geometry cache keyed by trip and both positions, with no additional
transit search. Cached walks, request clocks, walking limits and native
catalogs agree before and after each query.

## Transfer pruning on the unchanged graph

The graph remains **54 vertices, 178 directed edges, 84 street pairs and
five zero-length stop connectors**, with the same graph fingerprint.
Changing its route patterns can still change the generated transfer list.
The previously reviewed
[nearest-stop-per-pattern rule](commute_direct_transfer.md#why-the-native-walking-transfer-inventory-changes)
now applies to one pattern containing every stop. Each adjacent street
distance is 666,799 millimetres; the next neighbor exceeds the 1,000-metre
transfer-search bound.

| Origin | Allowed closest target | Observed Linux target |
|---|---|---|
| A | B_IN | B_IN |
| B_IN | A or B_OUT | B_OUT |
| B_OUT | B_IN or D | D |
| D | B_OUT or C | C |
| C | D | D |

One target is retained per origin. The three interior ties permit **eight
complete inventories**, with exact before/after agreement required within
each query. Additional, missing, duplicated or unreachable targets and
incorrect distances fail. These entries are network evidence; passenger
journeys use one ride.

## Verification and reproducibility

The [fixture](../scripts/routing_intermediate_stops_fixture.py) supplies two
original feeds, two projected feeds and one projection sidecar. Together
with the pinned JAR and street input, the parent checks seven input
fingerprints. The [runner](../scripts/run_routing_intermediate_stops_test.py)
binds **93 execution sources: all 88 historical sources unchanged byte for
byte, plus five new sources**.

The [independent oracle](../scripts/routing_intermediate_stops_oracle.py)
imports no new fixture, adapter, worker or routing engine. It reconstructs
original dates, dwell clocks, every feasible segment, native states,
travelled geometry and all selections. Its **17 derived fields** comprise
verification status, passing-case count, diagnostics and 14 totals.
Separate review checked every candidate against literal clocks and
independently projected geometry distances.

The final Linux parent command passed with **exit code 0 in 8.838 seconds**.
Its original stdout is preserved unchanged: **5,204,830 bytes**, SHA-256
`928e5701137cd4ed7a9594d82a97619abf713bd4bca5d0aabbc1e86998efe767`.
It records matching input/source fingerprints, unchanged protected inputs
and successful temporary-workspace cleanup.

All **219 new focused tests passed**. The complete project suite then
passed **5,207 tests in 147.92 seconds**, with no failures or skips.
Compilation, an offline wheel build and hash-verified installation, and
dependency consistency checks also passed.

Removing and recomputing all 17 derived fields reproduced the entire parsed
report exactly. Clearing and replaying both parent fingerprint flags did
the same. All seven staged inputs were regenerated or independently hashed;
the original 88 execution sources and all 118 historical evidence files
remain byte-for-byte unchanged. A separate literal-clock reconstruction
checked every candidate, native reference and winner. No intermediate-stop
temporary workspace remained after the run. Postpublication CI and analysis
are checked on the published commit; the linked review records completed
local verification before publication.

The expected service-date warning remains recorded because the initial
civil request uses 14 October while the projected feed uses 13 October.
The request alignment and original service calendars are checked. The
process guard restricts Python file and socket operations; it is not a
Java/native sandbox.

## New Windows checkpoint

Windows verification is pending for this experiment only. Use the existing
routing environment and verified JAR in Anaconda Prompt; no reinstall or
repeat of the accepted direct-transfer checkpoint is needed.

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
set "INTERMEDIATE_STOPS=%HR%\tmp\routing-intermediate-stops-%RANDOM%-%RANDOM%.json"
conda run --no-capture-output --prefix "%HR%\envs\homereach-routing" python -B scripts/run_routing_intermediate_stops_test.py --jar "%HR%\r5-engine\r5-v7.5.1-r5py-all.jar" --work-root "%HR%\tmp" --json > "%INTERMEDIATE_STOPS%"
echo Intermediate stops exit code %ERRORLEVEL%
echo %INTERMEDIATE_STOPS%
explorer /select,"%INTERMEDIATE_STOPS%"
```

Exit code 0 means passed, 1 failed and 2 blocked. Preserve the original JSON
and terminal output. Expect six passing cases and the complete counts
listed above, including 108 ties and 60 late-only samples.

## Scope

This remains a fictional five-stop, two-trip experiment with a single ride,
fixed calendars and bounded walking searches. No real Melbourne datasets
are read or Melbourne journeys computed. `routing_ready=false` and
`production_correction=false` remain in force. PR #5 stays draft and
unmerged; general networks, frequency services, additional rides and
production calendar handling require separate evidence.
