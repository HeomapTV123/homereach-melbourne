# Intermediate boarding and alighting with a walking transfer

**All six Linux cases pass: 780 complete candidate journeys, 3,900 legs,
228 selected journeys and 132 explicit empty samples.** Each passenger
boards both buses after their first stop, leaves the feeder before its last
stop, and chooses between an intermediate or terminal onward alight.
Windows verification is the next checkpoint. The accepted
[intermediate-stop Windows checkpoint](commute_intermediate_stops.md#windows-verification)
remains complete and needs no repeat run.

[Original Linux observations](evidence/routing_transfer_positions_linux_2026-12-18.json) ·
[Independent review](evidence/routing_transfer_positions_review_2026-12-18.json)

## The bounded question

This experiment combines the previously verified intermediate-stop
identities with one physical walking transfer. It retains the fictional
five-stop street graph, including its exact source and graph fingerprints.
There are two feeder trips on one complete pattern and one onward trip on
another. The complete patterns stay in the feed and native network:

| Pattern | Complete stop order | Passenger ride | Pattern positions |
|---|---|---|---|
| Feeder | D → A → B_IN → C | A → B_IN | 1 → 2 |
| Onward, alight at D | B_IN → B_OUT → D → C | B_OUT → D | 1 → 2 |
| Onward, alight at C | B_IN → B_OUT → D → C | B_OUT → D → C | 1 → 3 |

The physical transfer is B_IN → B_OUT. Global stop indices remain
A=0, B_IN=1, B_OUT=2, C=3 and D=4. Pattern positions and global indices
serve different purposes: onward alight position 2 identifies global D=4.

Every candidate contains WALK, BUS, WALK, BUS, WALK. Its identity includes
both scoped dated trip IDs, both boarding positions and both alighting
positions. Two candidates using the same buses remain distinct when one
leaves the onward bus at D and the other continues to C.

## Timetables and the one-second transfer boundary

The following civil times are on **14 October 2026**. The late feeder's
complete timetable is exactly 60 seconds later than the early feeder's.

| Feeder position | Stop | Early arrival | Early departure |
|---:|---|---|---|
| 0 | D | 00:55:00 | 00:55:00 |
| 1 | A | 01:03:30 | 01:04:00 |
| 2 | B_IN | 01:09:59 | 01:10:29 |
| 3 | C | 01:50:00 | 01:50:00 |

| Onward position | Stop | Arrival | Departure |
|---:|---|---|---|
| 0 | B_IN | 00:55:00 | 00:55:00 |
| 1 | B_OUT | 01:22:00 | 01:23:07 |
| 2 | D | 01:27:08 | 01:27:38 |
| 3 | C | 01:28:08 | 01:28:08 |

The origin at longitude 0.0061, latitude 0.018 has a measured 12-second
access walk to A. Boarding requires **more than 60 seconds** after the
passenger is ready. Boarding uses the stop's departure clock; alighting
uses its arrival clock.

The native transfer inventory records a 666,799-millimetre street distance.
At one metre per second, the raw native transfer state advances by 666
seconds. The separately measured, serialized physical walk takes 667
seconds. Both values are retained and checked in their respective roles.

| Feeder | Alight at B_IN | Finish physical transfer | Onward departure | Onward wait |
|---|---|---|---|---:|
| Early | 01:09:59 | 01:21:06 | 01:23:07 | 121 s |
| Late | 01:10:59 | 01:22:06 | 01:23:07 | 61 s |

The late connection is one second above the strict boarding margin.
Using the feeder's departure instead of arrival adds its 30-second dwell
and incorrectly loses that connection. Using the onward stop's arrival
instead of departure also changes feasibility. A regression test moves
the onward departure one second earlier: the native 666-second chain
still has 61 seconds, while the physical walk leaves exactly 60 seconds
and must be excluded.

Each feeder passenger ride lasts **359 seconds**. The onward ride lasts
**241 seconds to D** or **301 seconds to C**. D's 30-second dwell belongs
to a ride continuing to C and is excluded when the passenger leaves at D.
Each journey has exactly one explicit 60-second interval before its final
walk; it is not added between buses.

The unused D and B_IN prefixes depart before the query. Feeder C suffixes
at 01:50/01:51 exceed the latest native request horizon of 01:46.
These complete timetable rows remain observable while the passenger
journeys use their interior segments.

## Complete shapes and travelled geometry

The feeder doubles back from D to A before continuing through B_IN to C.
The new fixture supplies complete `shape_dist_traveled` columns in both
`shapes.txt` and `stop_times.txt`, using matching cumulative metres:

| Pattern | Cumulative metres at its four stops |
|---|---|
| Feeder | 0.000, 2000.397, 2667.196, 4667.593 |
| Onward | 0.000, 666.799, 1333.598, 2000.397 |

The pinned engine's
[TransitLayer shape-position code](https://github.com/r5py/r5/blob/v7.5.1-r5py/src/main/java/com/conveyal/r5/transit/TransitLayer.java)
uses complete distance columns to bind stops to the intended locations
along a shape. Without those columns, independent nearest-point matching
can assign a later stop to an earlier overlapping feeder segment.
[TripPattern.getHopGeometries](https://github.com/r5py/r5/blob/v7.5.1-r5py/src/main/java/com/conveyal/r5/transit/TripPattern.java)
then extracts the recorded segment between each adjacent pair of stops.

Every query captures all three full native hops per pattern before and
after routing. The oracle checks their exact endpoints, including unused
prefixes and suffixes. Serialized feeder geometry is only A → B_IN;
onward geometry is B_OUT → D or B_OUT → D → C. The interior D vertex
remains present in C-bound geometry. The cache key includes pattern,
trip, boarding position and alighting position.

## Service dates, query bounds and transfer pruning

Both feeders use FIRST service; the onward bus uses SECOND. In `mixed`,
FIRST belongs to 13 October with extended source clocks and SECOND to
14 October with ordinary clocks. In `same_day`, both belong to 14 October
with ordinary clocks. The two source families produce the same civil
journeys while preserving original dated identities.

The independent ledger reconstructs **24 original dated trip instances
and six active instances** across 12–15 October. The source-clock cap is
93,060 seconds; observed family maxima are 93,060 and 6,660 seconds.
Projection uses the fixed 13 October extended-hour axis. The dates do not
cross a daylight-saving transition.

There are three destinations per family, 60 native departure samples
within six minutes from 01:00, a 40-minute journey limit, a 20-minute
walking budget and at most two rides. Planner access and egress limits
remain 300 and 420 seconds. Only A is reachable for access, and D/C are
the eligible final-walk stops under those limits. Independent controls
also verify the transfer and direct walk.

The street graph remains 54 vertices, 178 directed edges, 84 street pairs
and five zero-length stop connectors. R5's
[TransferFinder](https://github.com/r5py/r5/blob/v7.5.1-r5py/src/main/java/com/conveyal/r5/transit/TransferFinder.java)
retains nearest stops per pattern. The new complete patterns therefore
have their own independently derived transfer inventory:

| Origin | Permitted retained targets |
|---|---|
| A | B_IN |
| B_IN | A and B_OUT |
| B_OUT | Either B_IN alone or D alone |
| C | D |
| D | Either C alone or B_OUT and C |

There are exactly four permitted complete inventories. At B_OUT both
patterns encounter the same two equal-distance neighbours, so their tie
choices are correlated. Retaining both B_IN and D there would be invalid.
The intended B_IN → B_OUT link is present in every permissible inventory.
Linux retained B_OUT → D and D → C; every before/after inventory agrees.

## Destination selection and complete alternatives

The final walks determine which onward alight wins. These arrivals include
the one 60-second final interval and the physical egress walk:

| Destination | Longitude | Walk from D | Walk from C | Finish via D | Finish via C | Selected stop |
|---|---:|---:|---:|---|---|---|
| `d_faster` | 0.027266 | 363 s | 304 s | 01:34:11 | 01:34:12 | D |
| `tied` | 0.027270 | 364 s | 304 s | 01:34:12 | 01:34:12 | D |
| `c_faster` | 0.027275 | 364 s | 303 s | 01:34:12 | 01:34:11 | C |

Ranking compares destination arrival, ride count, the boarding-time tuple,
the scoped-trip-ID tuple, boarding positions and alighting positions, in
that order. Native provenance has no ranking priority. Earlier feeders
win when both catch the same onward journey. Within the same bus pair,
D wins a complete destination tie because onward alight position 2
precedes position 3.

| Observation | Per query | All six queries |
|---|---:|---:|
| Departure samples | 60 | 360 |
| Native paths captured | 76 | 456 |
| Complete candidates | 130 | 780 |
| Additional timetable candidates | 54 | 324 |
| Serialized candidate legs | 650 | 3,900 |
| Selected journeys | 38 | 228 |
| Explicit empty decisions | 22 | 132 |
| Only the late feeder is catchable | 11 | 66 |

Per query, 27 samples permit both feeders and both onward alights,
11 permit the late feeder's two alights, and 22 permit neither feeder.
The native engine captures two onward alights through the first catchable
feeder. Additional timetable candidates retain the later feeder when both
are feasible. Every selected winner already appears in the native output;
the added candidates establish complete enumeration.

Across the six queries, 152 selected journeys leave at D and 76 at C.
There are **76 distinct-alight destination ties** and **162 feeder ties**.
These counters describe different decisions and can overlap. Counting
every repeated arrival as an alighting tie would wrongly include two
feeders arriving through the same onward alight. Another **76 decisions
choose C one second earlier at the destination**; ranking only by the
bus's stop arrival would get those decisions wrong.

## Verification and integrity

The Linux parent command exited 0 in 9.012 seconds. Its original JSON
stdout is retained byte-for-byte at 5,441,239 bytes, SHA-256
`28fe6eba404ac898dad5e0ab38f4f845f29a0dba4e2f8aa8b6a47a2b9e29f50a`.
The complete execution inventory contains 98 sources with aggregate hash
`9a4f24f45e80f6de1f35c393ac4f4d6c0f7e08a8e27b111f795a213e9bad23a7`.
All 93 preceding sources and 123 historical evidence files are unchanged.
Seven staged inputs bind the engine, streets, four GTFS archives and
service-date sidecar.

Independent reviewers reconstructed the timetable and inspected every
CSV member of the four archives before the native run. The oracle imports
no new fixture, adapter, worker or runner to supply expected results.
Removing all 20 derived fields and replaying reconstructs the entire
parsed report exactly. A separate literal audit checks all native chains,
candidates, leg clocks, travelled geometry and winners without using the
new implementation for expectations.

The worker builds two networks, performs six native transit searches and
30 independent walking controls, and performs no fallback/scenario
search. Measured correction counters are 48 routers/origins, 54 registered
states, 12 reversed egress states, 54 walking geometry segments and 3,900
snapshotted legs. Native catalogs, full hops, generated transfers, request
clocks, walking bounds and cached endpoint paths agree before and after.
Temporary workspaces are removed and original runtime bindings restored.

The retained warning about no services on 14 October comes from the
original civil request before its explicitly audited rebase to the
13 October projected axis. Both projected service bits are active on that
axis, and their original service dates remain in the checked ledger.

The [review record](evidence/routing_transfer_positions_review_2026-12-18.json)
records **287 focused tests and 5,494 full-suite tests passing**, plus
successful compilation, offline wheel build/install and dependency
consistency checks. The full suite passed in 173.93 seconds. Remote CI and
analysis must be read on the published commit; this prepublication review
does not assert a future gate result.

### Shared test helpers

The first publication's remote test job also passed all 5,494 tests. Its
quality analysis reported 3.362132% duplicated lines against the existing
3% limit. Repeated fixture parsing, worker-lifecycle assertions and parent
report setup are consolidated in the existing test helper modules. Each
experiment retains its own timetable, source pins, expected totals and
failure cases. The quality threshold and analysis scope are unchanged.

This maintenance changes test support only. All 98 execution sources and
the original native capture remain byte-for-byte unchanged, so the
verified routing observations retain the same source binding. The
[test-helper verification record](evidence/routing_transfer_positions_test_helpers_review_2026-12-18.json)
records assertion-parity review, fresh tests and preserved evidence.

## Windows verification

Use the existing Anaconda Prompt and routing environment:

```bat
cd /d "D:\My project\homereach_melbourne"
git switch feat/commute-location-review
git pull --ff-only origin feat/commute-location-review
git log -1 --oneline
git status --short --branch
```

After a successful pull, run the following lines in the same prompt:

```bat
set "HR=D:\homereach-conda"
set "TRANSFER_POSITIONS=%HR%\tmp\routing-transfer-positions-%RANDOM%-%RANDOM%.json"

conda run --no-capture-output --prefix "%HR%\envs\homereach-routing" python -B scripts/run_routing_transfer_positions_test.py --jar "%HR%\r5-engine\r5-v7.5.1-r5py-all.jar" --work-root "%HR%\tmp" --json > "%TRANSFER_POSITIONS%"

echo Transfer positions exit code %ERRORLEVEL%
echo %TRANSFER_POSITIONS%
explorer /select,"%TRANSFER_POSITIONS%"
```

Retain the original JSON and terminal output. Expected successful fields
include `status="passed"`, `transfer_positions_verified=true`,
`cases_passed=6`, `candidate_options=780`, `candidate_legs=3900`,
`final_options=228` and `no_path_samples=132`. Windows results remain
unclaimed until the supplied original is verified against these source
and input fingerprints and compared with the Linux observations.

## Limits

This is a fixed synthetic five-stop experiment with two complete patterns,
three scheduled trips per family, one physical transfer and two onward alights.
It does not establish general multi-transfer routing, frequency-based
service, arbitrary service dates, or daylight-saving behaviour. No real
Melbourne data or journey was processed. The Python file/socket guard is
not a Java/native sandbox. `routing_ready=false` and
`production_correction=false`; PR #5 remains draft and unmerged.
