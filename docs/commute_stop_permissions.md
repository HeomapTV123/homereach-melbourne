# GTFS boarding and alighting permissions

## Result and purpose

The bounded Python eligibility experiment passes all **16 cases on Linux and
Windows**. Each capture preserves **1,216 raw native paths**, identifies
**760 paths with forbidden boarding or alighting actions**, and excludes
**1,300 ineligible timetable alternatives before materialization**. The remaining **780 complete candidates**
contain **3,900 legs**, with **304 selected journeys** and **656 explicit empty
departure decisions**.

Both captures report these findings explicitly:

- `stop_permissions_verified=true`: the Python guard, its complete permitted
  candidate inventory and its exclusions pass the independent validator.
- `native_stop_permissions_respected=false`: the pinned native search returned
  paths that violate the declared pickup/drop-off rules.

The Windows checkpoint was accepted on **20 December 2026** and needs no repeat
run. The accepted
[intermediate-position transfer checkpoint](commute_transfer_positions.md#windows-verification)
remains complete. PR #5 stays draft and unmerged, with `routing_ready=false`
and `production_correction=false`.

Evidence:

- [Original Linux parent stdout](evidence/routing_stop_permissions_linux_2026-12-20.json).
- [Linux implementation review and verification record](evidence/routing_stop_permissions_review_2026-12-20.json).
- [Original Windows parent stdout](evidence/routing_stop_permissions_windows_2026-12-20.json).
- [Complete platform comparison](evidence/routing_stop_permissions_platform_comparison_2026-12-20.json).
- [Windows checkpoint review](evidence/routing_stop_permissions_windows_checkpoint_2026-12-20.json).

## Why this checkpoint is needed

The preceding transfer fixture allowed boarding and alighting at every stop.
That established positions, clocks and geometry, but could not show that the
candidate completion step respected a service restriction. A timetable can
contain a stop that a passenger may ride through without being permitted to
board or leave there.

The [GTFS schedule reference](https://gtfs.org/documentation/schedule/reference/#stop_timestxt)
defines `pickup_type` and `drop_off_type` separately. Value `0`, or an empty
field, means regularly scheduled service for that action; `1` means the action
is unavailable. Values `2` and `3` require an arrangement with the agency or
driver. This checkpoint deliberately uses **explicit `0`/`1` values** and
rejects conditional values, malformed values and missing native permissions,
including at unused positions. It does not implement the arrangements needed
for conditional service.

The pinned [R5 `TripPattern`](https://github.com/r5py/r5/blob/v7.5.1-r5py/src/main/java/com/conveyal/r5/transit/TripPattern.java)
retains pickup/drop-off arrays at every complete pattern position. Its
[`PickDropType` enum](https://github.com/r5py/r5/blob/v7.5.1-r5py/src/main/java/com/conveyal/r5/transit/PickDropType.java)
maps the scheduled and prohibited actions to `SCHEDULED` and `NONE`.
Source inspection of
[`McRaptorSuboptimalPathProfileRouter`](https://github.com/r5py/r5/blob/v7.5.1-r5py/src/main/java/com/conveyal/r5/profile/McRaptorSuboptimalPathProfileRouter.java)
found no pickup/drop-off check in this pinned search path. Both native
captures confirm the consequence in these fixtures. The experiment leaves
that native implementation unchanged and retains the invalid observations.

## Fixed journey and cases

Both service-date families retain the preceding five-stop graph, complete
four-stop patterns, two feeder trips, one onward trip and physical walking
transfer. All original schedules, calendars, identities, shape distances and
unmodified CSV tables remain byte-identical to the accepted basis. Only the
permission fields and feed-version labels change.

Pattern positions below are zero-based native positions. They differ from
global stop indices and from the source CSV's stop-sequence values.

| Ride | Complete stop pattern | Actual boarding | Actual alighting |
|---|---|---|---|
| Feeder | D, A, B_IN, C | A, position 1 | B_IN, position 2 |
| Onward | B_IN, B_OUT, D, C | B_OUT, position 1 | D, position 2, or C, position 3 |

Every variant runs once with a previous-service-day feeder and once with
same-day services, giving sixteen independently loaded networks. Each query
retains sixty departure samples. The first boarding uses the existing strict
60-second margin; the physical transfer takes 667 seconds, while its native
state advances by 666 seconds. The early and late feeders leave 121 and 61
seconds before the onward departure. A single 60-second final pad remains.

The following counts are **per service-date family**:

| Variant | Changed passenger rule | Forbidden native paths | Excluded alternatives | Permitted candidates | Selected journeys |
|---|---|---:|---:|---:|---:|
| `open` | All actions allowed | 0 | 0 | 130 | 38 |
| `no_first_pickup` | Cannot board the feeder at A | 76 | 130 | 0 | 0 |
| `no_first_dropoff` | Cannot leave the feeder at B_IN | 76 | 130 | 0 | 0 |
| `no_onward_pickup` | Cannot board the onward bus at B_OUT | 76 | 130 | 0 | 0 |
| `no_D_alight` | Cannot board or leave the onward bus at D | 38 | 65 | 65 | 38 |
| `no_C_alight` | Cannot leave the onward bus at C | 38 | 65 | 65 | 38 |
| `no_final_alight` | Cannot leave the onward bus at D or C | 76 | 130 | 0 | 0 |
| `unrelated_rules` | Restrict unused positions and opposite actions | 0 | 0 | 130 | 38 |

The full vectors below follow the complete pattern order in the ride table;
each digit is the literal GTFS value at that position. Both feeder trips use
identical vectors, preserving one feeder pattern.

| Variant | Feeder pickup | Feeder drop-off | Onward pickup | Onward drop-off |
|---|---|---|---|---|
| `open` | `0000` | `0000` | `0000` | `0000` |
| `no_first_pickup` | `0100` | `0000` | `0000` | `0000` |
| `no_first_dropoff` | `0000` | `0010` | `0000` | `0000` |
| `no_onward_pickup` | `0000` | `0000` | `0100` | `0000` |
| `no_D_alight` | `0000` | `0000` | `0010` | `0010` |
| `no_C_alight` | `0000` | `0000` | `0000` | `0001` |
| `no_final_alight` | `0000` | `0000` | `0000` | `0011` |
| `unrelated_rules` | `1011` | `1101` | `1011` | `1100` |

The D restriction changes the preferred destination alight to C. The C
restriction changes it to D. Together they change **152 selected journeys**;
the permitted arrival is one second later than the forbidden alternative.
In the D-restricted case, **76 selected journeys** travel through D, preserving
its geometry and dwell. The restriction applies to boarding/alighting there,
so it does not invalidate staying on the bus.

## Implementation and retained observations

The new implementation comprises five files under `scripts/`:

- `routing_stop_permissions_fixture.py` creates the sixteen source feeds,
  sixteen projections and complete service-date sidecar.
- `routing_stop_permissions_adapter.py` checks the full permission inventory,
  classifies raw paths, filters timetable alternatives, and invokes the frozen
  materializer only for permitted choices.
- `_routing_stop_permissions_worker.py` captures complete native enum vectors
  before and after each query and retains all raw native chains.
- `routing_stop_permissions_oracle.py` reconstructs expected permissions,
  exclusions, allowed rows, decisions and totals independently of the new
  fixture, adapter, worker and runner.
- `run_routing_stop_permissions_test.py` binds the staged inputs and execution
  sources to the report and manages the isolated worker process.

Every raw path still undergoes the preceding clock, service, identity and
position checks, including paths that permissions would forbid. An invalid
native clock cannot disappear behind the permission filter.

`native_permission_findings` records every forbidden raw native chain in its
observed order. `excluded_candidates` records every timetable-feasible choice
that fails a used action. Each reason identifies the ride, action, pattern,
trip, complete-pattern position and global stop. The raw native inventory is
never replaced by a filtered inventory.

Eligibility checks four actions: feeder pickup, feeder drop-off, onward
pickup and onward drop-off. Restrictions on opposite actions or unused
positions do not remove otherwise permitted journeys. Unsupported conditional
permission values fail the entire bounded check instead of being converted
to regular service.

Permitted options receive compact option numbers and five-row spans. The
existing six-key ranking remains destination arrival, ride count, boarding
times, scoped trip identities, boarding positions and alighting positions.
Empty departures retain the complete null-decision schema. Reversing schedule,
permission-pattern and native-chain order preserves semantic eligibility and
selection; only index-based provenance may change.

## Acceptance evidence

The original Linux JSON is retained verbatim, with SHA256
`5191ef0a82a77face5d52e46f11fefbe50de65b028d78fb04fbc78d5a37a1940`
and **10,638,629 bytes**. It was captured after the five new execution files
were finalized. Its worker used r5py 1.1.7, R5 `v7.5.1-r5py`, Java 21 and a
maximum 1 GiB heap, with one Python routing job.

Both accepted platform captures have the following totals:

| Observation | Total |
|---|---:|
| Fresh native networks / transit searches | 16 / 16 |
| Independent walking controls | 80 |
| Native departure samples | 960 |
| Raw native paths | 1,216 |
| Permitted / forbidden raw native paths | 456 / 760 |
| Timetable-feasible alternatives before permissions | 2,080 |
| Permission exclusions | 1,300 |
| Permitted candidates / serialized legs | 780 / 3,900 |
| Permitted timetable additions beyond native paths | 324 |
| Selected journeys / empty decisions | 304 / 656 |
| Previously feasible departures eliminated by permissions | 304 |
| Selected alights changed by permissions | 152 |
| Selected journeys through restricted D | 76 |

All 304 selected journeys also occur among the permitted native paths in this
fixture. The 324 added timetable candidates establish complete enumeration;
they do not improve the best permitted native arrival here. The 656 empty
decisions include 352 departures already outside the usable timetable and
304 departures eliminated by permissions.

The Linux implementation capture binds **103 execution sources** and **35 staged inputs**:
32 GTFS archives, the sidecar, streets and the reviewed JAR. That implementation
stage preserved all **98 preceding runtime sources** and **129 preceding
evidence files**. These are the historical Linux-stage preservation counts.
The later Windows review freezes the full 103-source implementation and 131
existing evidence files, as recorded below. The sidecar
retains 192 original dated trip instances, 48 active instances and 128
calendar decisions. Independent archive review checked all 256 CSV members
and 1,088 rows before accepting the new literal pins.

The independent validator rebuilds all 18 derived fields from the raw
observations. Clearing them and replaying reproduces the entire parsed report.
Parent input/source flags are also cleared and reconstructed. Focused tests
exercise conditional values, missing/forged permission inventories, invalid
raw clocks, omitted findings, orphaned rows, source/input changes, process
failure, timeouts, oversized output and restoration of runtime bindings.
The linked review records exact commands, test counts, build checks and logs.

The Linux implementation-stage locked local suite passed **6,039 tests**,
including **545 new focused tests**, with no failures or skips. Package
build/install, dependency consistency and Python compilation also passed at
that stage. These test counts are not a coverage measurement. The linked Linux
review records those historical checks; the separate Windows validation is
recorded below.

The temporary workspace was removed and protected inputs remained unchanged.
No fallback transit search, scenario copy or separate control network was used.
The recorded service-date warning occurs before the accepted request rebasing;
the validator retains it and checks the rebased clocks and active services.

## Windows verification

**Accepted on 20 December 2026. No repeat Windows run is required.** The
[original supplied report](evidence/routing_stop_permissions_windows_2026-12-20.json)
is preserved verbatim: **10,996,928 bytes**, **358,631 CRLF pairs**, no BOM or
bare LF, with SHA256
`beaed39f0e0a7aaf70b68e826e4b5e883d88f58a4372168cd7cecbc10ea0913f`.

Both reports passed strict parsing, which rejects duplicate keys, non-finite
values and unpaired Unicode surrogates. Clearing all **18 derived fields** and
replaying the frozen oracle reconstructed the complete parsed Windows report
exactly, including types.
All 16 cases passed, with the same guard and native compatibility flags
as Linux. The existing **164 oracle tests passed in 36.88 seconds**, freshly
run against the uploaded Windows file, with no failures or skips.

The [complete comparison](evidence/routing_stop_permissions_platform_comparison_2026-12-20.json)
visited **299,444 JSON value-node pairs** and found **1,576 differences**:

| Difference domain | Count | Assessment |
|---|---:|---|
| Serialized BUS `distance_m` | 1,560 | Maximum absolute difference `1.1641532182693481e-10` metres, below the existing `1e-6` metre tolerance |
| Runtime and execution metadata | 16 | Recorded platform, version, path, timing and compiled-helper metadata differences |

Every other compared value agrees exactly. This includes all 1,216 native
paths and their 6,080 states, full permission vectors before and after routing,
all 760 native findings, 1,300 exclusions, candidate identities, leg clocks,
geometry coordinates, walking observations, 960 decisions and every derived
diagnostic. All 780 candidates use permitted boarding and alighting actions;
all 304 selected journeys bind to permitted recorded native chains.

All **103 execution-source fingerprints** match the reviewed implementation
at `c3d29bd4caf3fd7025e71383aab00ae3c39b7c73`, and all **35 staged-input
fingerprints** match Linux. The complete projection ledgers agree, including
192 original dated instances, 48 active instances and 128 calendar decisions.
This Windows documentation/evidence update preserves all **103 runtime
sources**, **every existing test** and **131 prior evidence files**. The
[checkpoint review](evidence/routing_stop_permissions_windows_checkpoint_2026-12-20.json)
records the verification scope and commands.

The user supplied the JSON without an original Windows terminal, exit-code
or checkout transcript. The review therefore makes no claim about the original
shell exit code or the cleanliness of that Windows checkout. Cleanup,
protected-input preservation and runtime restoration are recorded report
observations checked for consistency.
PR #5 remains draft and unmerged; `routing_ready=false` and
`production_correction=false`.

### Reproduction

The following commands are retained for a deliberate future reproduction;
the accepted checkpoint needs no repeat run or environment reinstall. They
use the established Anaconda Prompt, routing environment, local JAR and
external temporary directory:

```bat
cd /d "D:\My project\homereach_melbourne"
git switch feat/commute-location-review
git pull --ff-only origin feat/commute-location-review
git log -1 --oneline
git status --short --branch

set "HR=D:\homereach-conda"
set "STOP_PERMISSIONS=%HR%\tmp\routing-stop-permissions-%RANDOM%-%RANDOM%.json"

conda run --no-capture-output --prefix "%HR%\envs\homereach-routing" python -B scripts/run_routing_stop_permissions_test.py --jar "%HR%\r5-engine\r5-v7.5.1-r5py-all.jar" --work-root "%HR%\tmp" --json > "%STOP_PERMISSIONS%"
set "STOP_PERMISSIONS_EXIT=%ERRORLEVEL%"

echo Stop permissions exit code %STOP_PERMISSIONS_EXIT%
echo %STOP_PERMISSIONS%
explorer /select,"%STOP_PERMISSIONS%"
```

Retain the original JSON and terminal output from any new run. A successful
new run should report exit code `0`, `status="passed"`, `stop_permissions_verified=true`,
`native_stop_permissions_respected=false`, and `cases_passed=16`. The false
native flag records the measured upstream limitation. The supplied original
has already passed the complete raw comparison and source/input verification
described above; summary values alone do not establish acceptance.

For an equivalent Linux run:

```bash
python -B scripts/run_routing_stop_permissions_test.py \
  --jar /path/to/r5-v7.5.1-r5py-all.jar \
  --work-root /path/to/external-existing-directory --json > routing-stop-permissions.json
```

## Limits and subsequent work

This experiment covers two scheduled service-date families, five fictional
stops, two complete patterns, three active trips per case, at most two rides
and one physical transfer on the fixed date axis without a DST transition. It supports explicit
scheduled/prohibited stop actions only. Conditional pickup/drop-off service,
frequency service, repeated-stop loops, multiple physical transfers and a
general production itinerary engine remain outside this checkpoint.

The Python file/socket guard is not a Java/native sandbox. No real Melbourne
dataset or commute was used, and this result does not enable production
routing. The accepted Linux and Windows captures complete this bounded
checkpoint. Further routing capabilities require a separate scope and
acceptance contract.

The subsequent [repeated-stop loop experiment](commute_loop_visits.md) now
checks visit-specific permissions and ordered loop geometry under a separate
ten-case contract. Its Linux and Windows captures are now accepted after
independent replay and complete platform comparison. The accepted evidence
above remains unchanged.
