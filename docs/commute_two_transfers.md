# Three rides with two physical walking transfers

## Result and purpose

The bounded experiment passes all twelve cases on Linux and Windows. It preserves **720
departure samples, 228 native paths and 1,596 native states**. The passenger
adapter accepts **76 complete journeys with 532 serialized legs** and records
**152 native paths rejected at a physical transfer boundary**. It retains an
explicit empty decision for the remaining 644 sampled departures.

The [complete Linux capture](evidence/routing_two_transfers_linux_2026-12-20.json)
and [Linux implementation review](evidence/routing_two_transfers_review_2026-12-20.json)
bind these outcomes to the source code, original and projected timetables,
street fixture and pinned engine. The [Windows verification](#windows-verification)
accepts the original Windows capture against the same execution sources and inputs.

This extends the accepted [repeated-stop checkpoint](commute_loop_visits.md)
with a separate three-ride contract. The original implementation and evidence
remain unchanged. `routing_ready=false` and `production_correction=false`:
these are fictional journeys used to verify composition of two transfers.

## The complete journey

The original fictional street PBF is unchanged. A sixth physical stop is added
at an existing grid vertex. All stops have latitude `0.018`:

| Stop | Longitude | Passenger role |
| --- | ---: | --- |
| A | 0.006 | First boarding |
| B_IN | 0.012 | First alighting; start of transfer one |
| B_OUT | 0.018 | End of transfer one; middle boarding |
| D | 0.024 | Middle alighting; start of transfer two |
| C | 0.030 | End of transfer two; last boarding |
| E | 0.036 | Last alighting |

The full identifiers have the `INTERSTOP_` prefix. Physical corridor order
places D before C; native stop indices follow lexical IDs and therefore place
C before D. Trip roles and physical stop identity are bound explicitly, so
neither ordering is used as a substitute for the other.

The native graph has **55 vertices and 180 directed edges**: 49 original grid
vertices, 84 original street pairs and six zero-length pedestrian connector
pairs. The new scope checks every original edge and connector, rebuilds only
the derived spatial index, and verifies graph preservation and restoration.
The restored graph fingerprints agree before and after every query.

The passenger starts at `(0.0061, 0.018)` and finishes at `(0.0359, 0.018)`.
The valid timetable is:

| Segment | Start | Finish | Duration or boarding margin |
| --- | --- | --- | --- |
| First BUS, A to B_IN | 01:05:00 | 01:10:00 | 300 seconds |
| Transfer one, B_IN to B_OUT | 01:10:00 | 01:21:07 | 667 seconds walking |
| Middle BUS, B_OUT to D | 01:22:08 | 01:27:08 | 61-second margin, then 300 seconds riding |
| Transfer two, D to C | 01:27:08 | 01:38:15 | 667 seconds walking |
| Last BUS, C to E | 01:39:16 | 01:44:16 | 61-second margin, then 300 seconds riding |
| Final allowance and egress | 01:44:16 | 01:45:28 | One 60-second allowance and a 12-second endpoint walk |

The seven serialized legs are `WALK / BUS / WALK / BUS / WALK / BUS / WALK`.
Each walking leg is copied before passenger clocks are assigned; cached legs
remain unchanged. Each transfer starts at its own preceding BUS arrival.
The final 60-second allowance appears once, after the third ride. It is not
inserted between rides or hidden in either physical transfer duration.

The complete walking sum is **1,358 seconds**: 12 + 667 + 667 + 12. Both
cached endpoint costs are 12 seconds. Separate point-to-point walking controls
round to 11 seconds; those controls do not replace the cached endpoint costs.
Both transfer controls measure 667.059 metres and 667 seconds, with distinct
directed geometries. Equal durations do not make the two paths interchangeable.

The first accepted sample leaves at 01:00:04 and arrives at 01:45:28, taking
2,724 seconds. The last accepted sample leaves at 01:03:41, taking 2,507 seconds
to the same arrival. These are sampled synthetic results, not a guarantee for
every possible departure instant.

## Service dates and cases

Both families query the civil morning of **14 October 2026**. In `mixed`, the
first ride belongs to the original service date 13 October and uses source
times `25:05:00` and `25:10:00`. The other two rides belong to 14 October. In
`same_day`, all three rides belong to 14 October; the first source clocks are
`01:05:00` and `01:10:00`.

Projection uses the accepted 13 October anchor. Every source retains its full
twelve dated trip instances and twelve calendar decisions across 12–15 October,
including inactive instances. This fixed span is DST-active with a constant
UTC+11 offset and does not cross a daylight-saving transition. It does not
establish a general DST conversion policy.

There are ten independently bound source/projected feed pairs. The final two
queries reuse each family's valid network with a lower ride cap. The results
below are **per service-date family**:

| Case | Change | Native paths | Accepted passenger journeys |
| --- | --- | ---: | ---: |
| `valid` | Both physical margins are 61 seconds | 38 | 38 |
| `first_boundary` | Middle BUS moves one second earlier, leaving 60 seconds after transfer one | 38 | 0 |
| `second_boundary` | Last BUS moves one second earlier, leaving 60 seconds after transfer two | 38 | 0 |
| `remove_middle` | Calendar exception removes the middle service | 0 | 0 |
| `remove_last` | Calendar exception removes the last service | 0 | 0 |
| `two_rides` | Valid feed, maximum two rides | 0 | 0 |

Each case retains all 60 sampled departure offsets. After the first BUS can
no longer be boarded, the sample remains in the report with an empty decision.
No candidate completion can override a two-ride request or restore a cancelled
service.

## Native timing and missing transfer edges

The pinned native router uses a strict boarding rule: departure must be
**greater than** the preceding state's time plus 60 seconds. Its generated
street transfers are 666,799 millimetres. At the declared one-metre-per-second
walking speed, the native integer conversion gives 666 seconds. The independently
serialized physical walk takes 667 seconds.

That difference makes the two boundaries discriminating. Native timing admits
the connection, but the measured walk leaves exactly 60 seconds and the
passenger choice is rejected. The raw seven-state path remains untouched. Each
rejection records its sample, raw path index, scoped trip identities, transfer
index, ready time, departure time and actual margin.

Cancelling MIDDLE also removes the generated B_IN-to-B_OUT transfer edge;
cancelling LAST removes D-to-C. The physical street paths still exist. The
adapter allows an absent native edge only when its receiving role is absent,
retains that absence as `None`, and emits no complete journey. It never fills
the missing native duration with a constant or with the measured physical
duration. An available receiving role still requires its generated edge.

These observations agree with the pinned R5 source:

- [`McRaptorSuboptimalPathProfileRouter`](https://github.com/r5py/r5/blob/v7.5.1-r5py/src/main/java/com/conveyal/r5/profile/McRaptorSuboptimalPathProfileRouter.java)
  limits transit rounds with `maxRides`, applies the strict boarding slack and
  converts transfer distance to integer walking seconds.
- [`TransferFinder`](https://github.com/r5py/r5/blob/v7.5.1-r5py/src/main/java/com/conveyal/r5/transit/TransferFinder.java)
  retains transfer targets serving the available patterns.
- The [GTFS Schedule reference](https://gtfs.org/documentation/schedule/reference/)
  defines extended service-day times, ordered stop visits and calendar
  exceptions. Every source stop action here is explicitly scheduled (`0`).

The new experiment uses three simple two-stop patterns and sparse source
sequences 10 and 20. Its native positions are 0 and 1. The earlier loop and
permission experiments remain separate accepted regression coverage.

## Linux implementation verification

The canonical Linux process exited **0**, reported no problems, and completed
in **19.828 seconds** (20.095 seconds measured by the parent). The source
fingerprints before and after execution agree. The report binds **114 execution
sources** and **23 inputs**: the pinned engine, unchanged street PBF, twenty
GTFS archives and the complete projection sidecar.

An independent standard-library audit checks every source/projected CSV row,
archive member and complete dated ledger: **20 archives, 164 CSV members, 568
rows, 120 dated instances and 120 calendar decisions**, using 12,051 strict
comparisons. A second audit, importing no repository implementation, reconstructs
every native chain, passenger decision and serialized leg. It passes **63,225
strict comparisons**, including the complete source/input bindings.

The execution checks exact walking-search counters as well as restoration:
12 queries × (5 independent controls + 2 endpoint searches + 2 physical transfer
searches) = **108 walking routers**, initialized origins, registered states and
constructed segments. The reverse endpoint work rebuilds **24 states**. The
native transit search count remains twelve; no fallback query is performed.

The full regression suite passes **7,219 tests, with zero failures and zero
skips**, in 358.11 seconds. This includes **644 new checks** for the fixture,
adapter, independent oracle, six-stop scope, worker and runner, together with
all preceding checkpoints. Compilation covers 168 Python files; package build,
local wheel installation and dependency consistency are also checked in the
verification review.
All 108 previously accepted execution sources, 139 historical evidence files,
122 prior files under `tests/` and the existing dependency/CI configuration are
preserved.

The original Linux report is 2,445,934 bytes with SHA-256:

```text
f41103fcbd683b2105e6219d38cfed6470c7bf4a03e9cb7e77bd645477d19e58
```

## Windows verification

**Accepted on 21 December 2026.** The original Windows capture from published
commit `2a0b574e9415b55ab5ca0a7a6ea8b34520039547` passes all twelve cases. The
supplied terminal shows that commit, a clean branch up to date with GitHub,
and immediate process exit **0**. The recorded native execution took **15.61
seconds**; this is an observation, not a controlled performance comparison.

[Original Windows JSON](evidence/routing_two_transfers_windows_2026-12-21.json)
· [Complete checkpoint review](evidence/routing_two_transfers_windows_checkpoint_2026-12-21.json)
· [Every platform difference](evidence/routing_two_transfers_platform_comparison_2026-12-21.json)

The **2,528,103-byte** upload retains all **82,112 CRLF line endings**, with
SHA-256 `c2079725c5fb5020ef6c33754807d114e5025f433aadff4a38c407db7e4d5528`.
Its raw bytes and values are preserved. Both platforms retain 720 sampled
departures, 228 native paths, 1,596 native states, 152 boundary-path rejections,
76 complete passenger journeys, 532 legs and 644 explicit empty decisions.

The complete comparison enumerates **244 differences**: 228 BUS distance
values and 16 runtime/execution metadata fields. Each of the three ride roles
accounts for 76 distance values. The largest absolute difference is
**1.1641532182693481e-10 metres**, below the unchanged strict **1e-6 metre**
tolerance. All other query fields agree exactly, including every native path,
geometry coordinate, WALK distance and duration, timestamp, wait, service
identity, request limit, cancellation result and rejection finding. The
generated helper-class fingerprint and complete projection ledgers also agree.

Removing all fourteen derived fields and resetting both parent-verification
flags reproduces the entire original report on each platform with **69,523
strict typed comparisons**. Raw observations remain unchanged. A separate
standard-library reconstruction checks **67,196 assertions/comparisons** across
all native chains, passenger decisions and seven-leg journeys. Both 667-second
physical transfers, both strict boarding boundaries and the single final
60-second allowance pass independently.

All **114 execution-source fingerprints** match the exact published Git blobs
and Linux. All **23 declared input fingerprints** agree. Offline regeneration
reproduces twenty GTFS archives and the sidecar; a separate literal audit
checks all **164 CSV members, 568 rows, 120 dated instances and 120 calendar
decisions**, with **22,501 strict comparisons**. The 21 regenerated inputs and
local street PBF were reread. The reported JAR fingerprint matches the accepted
pin; the JAR binary was unavailable in the refreshed review workspace and was
not reread or executed during this review.

The review ran offline replay and independent audits without changing runtime
code, tests or dependencies. The published implementation's
[GitHub Actions run](https://github.com/HeomapTV123/homereach-melbourne/actions/runs/50634452051/job/156240444300)
passed **7,219 tests in 417.51 seconds**, and its
[Sonar quality gate](https://github.com/HeomapTV123/homereach-melbourne/runs/156240829237)
passed on the same feature head. These are the existing implementation checks;
the full pytest suite and native engine were not rerun for this capture review.
All 114 execution sources, 128 prior files under `tests/` and 141 earlier
evidence files remain unchanged. **No repeat Windows run is needed.**

## Windows reproduction

The accepted capture completes this verification step. For a future
reproduction, update the existing checkout and reuse the working
`homereach-routing` environment and the same verified engine JAR.

From Windows Command Prompt, with the routing environment active and the
repository as the current directory:

```bat
set "HOMEREACH_TWO_TRANSFERS_REPORT=%TEMP%\routing-two-transfers-%RANDOM%-%RANDOM%.json"
python -B scripts\run_routing_two_transfers_test.py --jar "<existing verified R5 JAR path>" --work-root "%TEMP%" --json > "%HOMEREACH_TWO_TRANSFERS_REPORT%"
set "HOMEREACH_TWO_TRANSFERS_EXIT=%ERRORLEVEL%"
echo Exit code: %HOMEREACH_TWO_TRANSFERS_EXIT%
echo Report: %HOMEREACH_TWO_TRANSFERS_REPORT%
```

Replace the JAR placeholder with the already verified local file. The actual
JAR must still match the pinned fingerprint. Keep the immediate exit-code
output and upload the complete original JSON, preserving its bytes.

Expected high-level fields are `status=passed`, `two_transfers_verified=true`,
`cases_passed=12`, `native_samples=720`, `native_options=228`,
`native_states=1596`, `rejected_native_options=152`, `candidate_options=76`,
`candidate_legs=532`, `final_options=76` and `no_path_samples=644`.
`native_physical_transfers_respected=false` records the expected native boundary
limitation; it is not an experiment failure. `routing_ready` remains false.

Summary fields alone do not establish Windows acceptance. The complete report
must be checked against source/input fingerprints, independently replayed and
compared with Linux, including all paths, geometry and original service dates.

For Linux, the equivalent command is:

```bash
python -B scripts/run_routing_two_transfers_test.py \
  --jar /path/to/r5-v7.5.1-r5py-all.jar \
  --work-root /path/to/existing-external-directory --json > routing-two-transfers.json
```

## Limits and subsequent work

This checkpoint covers six fictional physical stops, three scheduled two-stop
patterns, at most one active trip per role, two distinct physical transfers and
the fixed date axis. It does not establish arbitrary ride counts, general
transfer networks, conditional or frequency service, general loops, DST
transitions or production routing on the Melbourne dataset.

The Python file/socket guard is not a Java/native sandbox. The native transit
algorithm and generated transfer tables are unchanged. The accepted Linux
and Windows captures complete this bounded checkpoint. Broader routing support
requires its own explicit contract; production routing remains disabled.
