# Repeated stop visits and loop journeys

## Result and purpose

This bounded experiment distinguishes repeated visits to the same physical
stop by their positions in the complete trip. It checks visit-specific
boarding and alighting rules, recovers legal timetable choices omitted by
the pinned native search, and preserves every travelled segment of a loop.

The Linux and Windows captures each cover **ten cases**, with **1,560 permitted candidates**,
**7,800 serialized legs**, **304 selected journeys** and **296 explicit empty
departure decisions**. Of the selected journeys, **152 use timetable choices
absent from the raw native paths**. These are synthetic results on the fixed
five-stop graph; they do not enable production routing.

Evidence:

- [Original Linux parent stdout](evidence/routing_loop_visits_linux_2026-12-20.json).
- [Linux implementation review and verification record](evidence/routing_loop_visits_review_2026-12-20.json).
- [Original Windows parent stdout](evidence/routing_loop_visits_windows_2026-12-20.json).
- [Complete platform comparison](evidence/routing_loop_visits_platform_comparison_2026-12-20.json).
- [Windows checkpoint review](evidence/routing_loop_visits_windows_checkpoint_2026-12-20.json).

The Windows capture is accepted after independent replay and complete
platform comparison. No repeat run is needed. The accepted
[stop-permission Windows checkpoint](commute_stop_permissions.md#windows-verification)
remains complete and needs no repeat run. PR #5 stays draft and unmerged,
with `routing_ready=false` and `production_correction=false`.

## Why a physical stop is not a stop visit

The [GTFS schedule reference](https://gtfs.org/documentation/schedule/reference/#stop_timestxt)
allows a trip to visit the same stop more than once. Its `stop_sequence`
values increase along the trip but need not be consecutive. A physical
`stop_id` therefore cannot identify the passenger's boarding or alighting
occurrence by itself.

The feeder keeps its complete pattern **D, A, B_IN, C**. The passenger boards
at A, position 1, and leaves at B_IN, position 2. A physical walking transfer
leads to B_OUT on the onward route. That route now has six visits:

| Native position | Source `stop_sequence` | Physical stop | Arrival seconds | Departure seconds |
|---:|---:|---|---:|---:|
| 0 | 10 | B_IN | 3,300 | 3,300 |
| 1 | 20 | B_OUT | 4,920 | 4,987 |
| 2 | 30 | D | 5,228 | 5,258 |
| 3 | 40 | B_OUT | 5,328 | 5,388 |
| 4 | 50 | D | 5,448 | 5,478 |
| 5 | 60 | C | 5,538 | 5,538 |

These are source service-day seconds. Projection onto the fixed date axis
preserves each occurrence and its civil clock. Native positions are
zero-based array positions, distinct from both physical stop indices and
the sparse source sequence values.

The five feasible onward intervals are `(1,2)`, `(1,4)`, `(1,5)`, `(3,4)` and
`(3,5)`. Boarding at position 3 and alighting at position 2 is invalid even
though position 2 and position 4 both refer to D.

## Cases and passenger rules

Each variant runs with a previous-service-day feeder and with same-day
services, producing ten separately loaded networks. All queries use the
same origin and destination. Each retains sixty departure samples, the
strict boarding margin of more than 60 seconds, a 667-second physical
transfer, the native 666-second transfer state, and one final 60-second pad.

All feeder actions are allowed. The onward vectors below follow positions
0 through 5; `0` means scheduled service and `1` prohibits that action.
Only explicit `0`/`1` values are supported. Conditional or malformed native
permission values fail the entire bounded check, including at unused visits.

Counts in this table are **per service-date family**:

| Variant | Pickup | Drop-off | Permitted candidates | Selected journeys | Selected onward interval |
|---|---|---|---:|---:|---|
| `open` | `000000` | `000000` | 325 | 38 | `(1,2)` |
| `late_pickup` | `010000` | `000000` | 130 | 38 | `(3,4)` |
| `late_dropoff` | `000000` | `001000` | 260 | 38 | `(1,4)` |
| `stay_aboard` | `000100` | `001001` | 65 | 38 | `(1,4)` |
| `no_pickup` | `010100` | `000000` | 0 | 0 | Empty decision |

The `stay_aboard` case is decisive. A passenger may board at the first
B_OUT visit, remain on the vehicle through the prohibited first D drop-off
and second B_OUT pickup, then leave at the second D visit. Intermediate
restrictions do not prohibit remaining aboard. The complete journey keeps
the loop's travel and dwell times.

For `late_dropoff`, boarding at the first B_OUT visit and boarding at the
second visit reach D at the same time. The established ranking chooses the
earlier boarding. Ranking remains destination arrival, ride count, boarding
times, scoped trip identities, boarding positions and alighting positions.

## What the native search actually returned

The report preserves **1,900 raw native paths**, comprising **1,140 logical
options counted separately within each departure sample** and **760 additional
raw paths repeating those within-sample identities**. Every case has 38
samples with five raw paths and 22 empty samples.
The first 27 feasible samples use the early feeder; the next 11 use the late
feeder. The raw onward inventory at each feasible sample is:

| Boarding position | Alighting position | Raw multiplicity |
|---:|---:|---:|
| 1 | 2 | 1 |
| 3 | 4 | 2 |
| 3 | 5 | 2 |

The pinned
[`McRaptorSuboptimalPathProfileRouter`](https://github.com/r5py/r5/blob/v7.5.1-r5py/src/main/java/com/conveyal/r5/profile/McRaptorSuboptimalPathProfileRouter.java)
keeps onboard incoming states and boarding-position maps keyed by those
states. In this fixture, returning to B_OUT appends the incoming state again
and replaces its mapped boarding position. Later visits retain duplicate
chains with the later boarding position. The earlier D observation has
already been created and retains the first boarding position. The pinned
[`SuboptimalDominatingList`](https://github.com/r5py/r5/blob/v7.5.1-r5py/src/main/java/com/conveyal/r5/profile/SuboptimalDominatingList.java)
does not remove equal-time duplicates through its strict time comparison.
These source observations explain the measured bounded inventory; they do
not establish a universal count for arbitrary loop networks.

Raw paths also retain the preceding native permission limitation:
**988 are permitted and 912 contain forbidden passenger actions**. The
Python adapter records every violation and excludes invalid logical choices
before materialization. It preserves all raw observations and their indices.

The report therefore distinguishes three findings:

- `loop_visits_verified=true`: the bounded Python completion, eligibility,
  geometry and selection checks pass.
- `native_duplicate_paths_observed=true`: repeated native identities were
  measured and retained.
- `native_stop_permissions_respected=false`: forbidden raw paths were
  measured and retained.

## Ordered geometry and provenance

The accepted four-stop adapter rejects this six-visit pattern. Its geometry
merge also cannot represent this loop-and-tail journey as one ordered
passenger path. The new materializer concatenates native hop coordinates in
travel order, removing only the shared boundary vertex between adjacent
hops. It validates the full pattern, every hop, continuity, route identity
and visit endpoint before producing passenger legs.

For `(1,4)`, the geometry is **B_OUT, D, B_OUT, D**. Repeated coordinates and
edges remain because the passenger travels them again. The distance sums
all three traversals; the ride clock includes intermediate dwell. Geometry
cache entries include pattern, trip, boarding position and alighting
position, so two visits to the same endpoint cannot reuse the wrong ride.

Each permitted candidate retains five legs: access walk, feeder bus,
physical transfer, onward bus and final walk. `native_path_indices` is a
list containing every matching raw index. A timetable-only choice has an
empty list. `native_identity_groups` preserves the raw first-seen order and
duplicate multiplicity; individual forbidden raw-path findings retain their
singular `native_path_index`.

Reversing schedule, permission-pattern and raw-chain order preserves logical
choices and selections. Index-based provenance changes with the observed
order while its identity and multiplicity remain intact. Empty selections
retain the full null-decision schema and an empty provenance list.

## Acceptance and verification

The original Linux parent stdout is retained verbatim: **16,769,859 bytes**, SHA256
`c99ef475f8c7f064cda3a1ae990105cf8c6433b06b057f3cf805df9988b3009d`.
The final run exited successfully after all five runtime sources were fixed.
It used r5py 1.1.7, the pinned R5 `v7.5.1-r5py` JAR, Java 21, a maximum
1 GiB heap and one Python routing job.

| Observation | Linux total |
|---|---:|
| Fresh networks / transit searches | 10 / 10 |
| Independent walking controls | 50 |
| Native departure samples | 600 |
| Raw paths / within-sample logical options / duplicate raw paths | 1,900 / 1,140 / 760 |
| Permitted / forbidden raw paths | 988 / 912 |
| Timetable-feasible choices before permissions | 3,250 |
| Permission exclusions | 1,690 |
| Permitted candidates / serialized legs | 1,560 / 7,800 |
| Permitted timetable additions beyond native identities | 1,028 |
| Selected journeys / empty decisions | 304 / 296 |
| Selected timetable choices | 152 |
| Selected later boardings / later alightings | 76 / 228 |
| Selected journeys travelling through the loop | 152 |

Five new runtime files provide fixture construction, adaptation, native
capture, process management and independent validation. The validator uses
literal visit positions, clocks, permission vectors and native multiplicity
declarations. It does not import the new fixture, adapter, worker or runner
to construct expected results. It reuses accepted lower-level calendar,
walking and lifecycle checks.

The capture binds **108 execution sources** and **23 inputs**: twenty GTFS
archives, their complete service-date sidecar, the fixed street graph and
the pinned JAR. The sidecar retains all 120 dated trip instances, 30 active
instances and 80 calendar decisions. Clearing all 22 derived fields and
separately resetting the two parent input/source flags, then rerunning
validation, reproduces the entire original parsed report exactly, with every
raw observation unchanged. Parent binding checks also verify the reviewed
input pins and current source bytes.

The new work preserves all **103 accepted execution sources**, **134 prior
evidence files**, every existing test and all dependency locks. Full test,
build, replay and independent-review results are recorded in the linked
verification record. A canonical capture is made after all five new runtime
files are final; the earlier diagnostic probe remains separate from accepted
evidence.

All **536 new focused tests** pass. The complete locked-environment suite
passes **6,575 tests with zero skips** in 346.09 seconds. The separate
standard-library raw audit performs **486,814 strict value comparisons**,
including every native state, exclusion, duplicate group, candidate, leg and
decision. Compilation, wheel build/install and dependency checks pass.

## Windows verification

**Accepted on 20 December 2026. No repeat Windows run is required.** The
[original supplied report](evidence/routing_loop_visits_windows_2026-12-20.json)
is preserved verbatim: **17,345,003 bytes**, **575,476 CRLF pairs**, no BOM or
bare LF, with SHA256
`c161dda65011a39c4919200043762bdb245b3e2a92d7754dd36d7faa724560dc`.

Both reports passed strict parsing, rejecting duplicate keys, non-finite
numbers and unpaired Unicode surrogates. Clearing all **22 derived fields**
and both parent binding flags, then replaying the frozen validators,
reconstructed each complete parsed report exactly, with scalar types,
float values and array order preserved. All ten cases passed. The existing
**158 oracle mutation tests passed in 61.53 seconds**, freshly run against
the uploaded Windows report, with no failures or skips.

The [complete comparison](evidence/routing_loop_visits_platform_comparison_2026-12-20.json)
visited **478,141 JSON value-node pairs** and found **2,876 differences**:

| Difference domain | Count | Assessment |
|---|---:|---|
| Serialized BUS `distance_m` | 2,860 | Maximum absolute difference `1.7462298274040222e-10` metres, below the existing `1e-6` metre tolerance |
| Runtime and execution metadata | 16 | Recorded platform, version, path, timing and compiled-helper metadata differences |

Every other compared value agrees exactly. This includes all **1,900 native
paths and 9,500 states**, 1,140 identity groups, 912 forbidden native-path
findings, 1,690 exclusions, 1,560 candidates, 7,800 leg clocks and geometry
coordinate sequences, and all 600 decisions. Both platforms select **304
journeys** and retain **296 empty decisions**. Of the selections, **152 are
timetable choices** and **152 travel through the loop**. Candidate identity,
permission eligibility, provenance and ordering match exactly.

The numeric-token audit checks all 236,402 pairs, including their original
spellings. It finds no differences hidden by ordinary numeric equality and
no signed-zero differences. A separate standard-library reconstruction
performs **487,513 strict value comparisons**. It reproduces every Windows
BUS distance exactly from previously accepted Windows segment lengths and
their ordered sums, without rounding or a tolerance in that reconstruction.

All **108 execution-source fingerprints** match the reviewed implementation
at `51f6459757d0f40253b07fd2a9c7689a89e2bb41`. All **23 input fingerprints**
match Linux and the actual local reference files. The fresh fixture audit
checks 20 archives, 160 CSV members and 760 rows, including all 280 source
and projected stop-time rows. Complete service ledgers agree on 120 dated
trip instances, 30 active instances and 80 calendar decisions.

This documentation/evidence update preserves all **108 runtime sources**,
**122 existing test files**, **seven lock/configuration files** and **136
prior evidence files**. The [checkpoint review](evidence/routing_loop_visits_windows_checkpoint_2026-12-20.json)
records the commands, bindings, comparisons and acceptance limits.

The user supplied the JSON without an original Windows terminal, exit-code
or checkout transcript. The review therefore makes no claim about the
original shell exit code or the cleanliness of that Windows checkout.
Cleanup, protected-input preservation and runtime restoration are recorded
report observations checked for consistency. PR #5 remains draft and
unmerged; `routing_ready=false` and `production_correction=false`.

### Reproduction

The commands below are retained for a deliberate future reproduction. The
accepted checkpoint needs no repeat run or environment reinstall. They use
the established **Anaconda Prompt**, routing environment and pinned JAR:

```bat
cd /d "D:\My project\homereach_melbourne"
git switch feat/commute-location-review
git pull --ff-only origin feat/commute-location-review
git log -1 --oneline
git status --short --branch

set "HR=D:\homereach-conda"
set "LOOP_VISITS=%HR%\tmp\routing-loop-visits-%RANDOM%-%RANDOM%.json"

conda run --no-capture-output --prefix "%HR%\envs\homereach-routing" python -B scripts/run_routing_loop_visits_test.py --jar "%HR%\r5-engine\r5-v7.5.1-r5py-all.jar" --work-root "%HR%\tmp" --json > "%LOOP_VISITS%"
set "LOOP_VISITS_EXIT=%ERRORLEVEL%"

echo Loop visits exit code %LOOP_VISITS_EXIT%
echo %LOOP_VISITS%
explorer /select,"%LOOP_VISITS%"
```

For a new reproduction, keep the original JSON and terminal output. It should have
exit code `0`, `status="passed"`, `cases_passed=10`,
`loop_visits_verified=true`, `native_duplicate_paths_observed=true`, and
`native_stop_permissions_respected=false`. The last two values describe
native observations and are expected. Summary values alone do not establish
acceptance; the complete report still needs source/input verification,
independent replay and comparison with Linux.

For an equivalent Linux reproduction:

```bash
python -B scripts/run_routing_loop_visits_test.py \
  --jar /path/to/r5-v7.5.1-r5py-all.jar \
  --work-root /path/to/external-existing-directory --json > routing-loop-visits.json
```

## Limits and subsequent work

This checkpoint covers five fictional physical stops, two scheduled
patterns, three active trips per case, two rides and one walking transfer
on the fixed date axis without a DST transition. It supports explicit scheduled/prohibited
stop actions and this declared repeated-stop pattern. It does not establish
general loop routing, frequency-service support, conditional service,
three-ride journeys or multiple physical transfers.

The Python file/socket guard is not a Java/native sandbox. No real Melbourne
data or commute was used. The accepted Linux and Windows captures complete
this bounded checkpoint. Select the next routing gap under a separate scope
and acceptance contract before broadening production routing.

The separate [three-ride, two-transfer experiment](commute_two_transfers.md)
now passes its twelve bounded cases on Linux and Windows. It adds a sixth physical stop,
two independently measured transfers, cancelled-service controls and an explicit
two-ride-cap control while preserving this completed loop checkpoint. Its
Windows checkpoint was independently reviewed and accepted on 21 December 2026.
