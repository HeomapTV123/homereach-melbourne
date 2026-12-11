# Bounded three-stop Python transfer itineraries

## Result and scope

The separate three-stop experiment passes **all eight fictional cases on Linux
and Windows**, with both executions dated 2026-12-08. The mixed-service-day and
same-day positives each return 38 complete
**WALK / BUS / BUS / WALK** itineraries. Together they contain **76 itineraries**,
**304 legs**, **152 BUS identity bindings** and **76 duration accounts**. All six
calendar-removal or impossible-connection controls return no itinerary. Four
independent WALK queries per network add **32 walking controls**.

The [complete Linux report](evidence/routing_python_transfer_itinerary_linux_2026-12-08.json)
and [supplied Windows report](evidence/routing_python_transfer_itinerary_windows_2026-12-08.json)
retain every returned row, geometry, request snapshot, original/projection
ledger and native catalog. The
[independent review](evidence/routing_python_transfer_itinerary_review_2026-12-08.json)
records validator replay, deterministic input regeneration, source checks and
the preserved two-stop baseline. The [full Windows review](#full-windows-report-review)
reproduces acceptance against frozen implementation `1674d2f` and records the
small BUS-distance differences separately from runtime metadata. This completed
checkpoint needs no repeat run or environment reinstall.

Both buses use the **same physical stop B**. The scheduled connection has
**zero physical transfer walking** and **300 seconds of waiting**. A separate
short WALK probe along the street through B checks the street path; it does not
represent a crosswalk, station entrance, platform change or nonzero transfer.

`routing_ready` and `production_correction` remain `false`. PR #5 stays in draft.
Only the fixed fictional fixtures near (0, 0) are used. No Melbourne dataset is
read and no Melbourne journey is computed. General dates, DST, arbitrary feeds
and real station transfers remain outside this acceptance.

## Separate implementation and preserved checkpoints

The [fixture module](../scripts/routing_transfer_itinerary_fixture.py) stages the
eight unchanged original transfer archives, eight temporary projected archives
and one complete sidecar. It reuses the reviewed fixed-date projection and
preserves original source bytes. The
[worker](../scripts/_routing_transfer_itinerary_worker.py) builds a separate
network for each case and invokes actual pinned `r5py.DetailedItineraries`.
The [runner](../scripts/run_routing_transfer_itinerary_test.py) owns runtime
preflight, protected-input fingerprints, a fresh subprocess, bounded output and
temporary-workspace cleanup.

The [new adapter](../scripts/routing_transfer_itinerary_adapter.py) contains three
scoped operations: a separately guarded three-stop spatial index, actual
endpoint-search limits, and alignment of one cloned planner request. It reuses
the reviewed cached-leg isolation, street-origin and walking-geometry corrections.
It does not modify the native transit algorithm, Python serializers or returned
rows. It does not supply artificial cost maps or replace native transfer lists.

All 24 execution sources of the published
[two-stop Python checkpoint](commute_python_itinerary_projection.md) remain
unchanged. Its fresh Linux regression on 2026-12-08 passes 12/12 cases and returns
the same 326 itineraries, complete raw query arrays, projection diagnostics and
source/input hashes as its retained November 29 report. Differences are confined
to start time, elapsed time and runtime inventory. All 24 execution sources of
the [twenty-case native checkpoint](commute_service_instance_projection.md) also
remain unchanged; that completed native checkpoint was not rerun for this work.

The preserved failed native baseline still records its artificial endpoint-cost
model and missing mixed-day path. This new result has its own implementation,
evidence and acceptance boundary.

## Fixed request and original service identities

The original civil query is **Wednesday 2026-10-14 at 01:00:00** in the fixture's
`Australia/Melbourne` timezone. It has a six-minute sampling window, a
30-minute journey limit, a five-minute walking limit, two permitted rides and
a walking speed of **1 metre per second**. The query requests BUS transit with
WALK access and egress.

Both the native request and Python timestamp base use the common projection
anchor **Tuesday 2026-10-13 at 00:00:00**. Native `fromTime=90000` and
`toTime=90360` represent the original Wednesday 01:00–01:06 interval without
wrapping the clock modulo one day. The original civil query is retained in the
audit. Constructor bindings are restored after the scoped query; the disposable
cloned request intentionally retains its aligned anchor.

| Ride | Original mixed-day service date and clock | Expected serialized civil interval |
|---|---|---|
| A to B, `TRANSFER_AB` | Tuesday 2026-10-13, 25:05–25:10 | Wednesday 2026-10-14, 01:05–01:10 |
| B to C, `TRANSFER_BC` | Wednesday 2026-10-14, 01:15–01:20 | Wednesday 2026-10-14, 01:15–01:20 |

The same-day control attaches both trips to Wednesday while preserving those
civil intervals. The independent oracle checks the original calendars, full
projection ledger, actual native timetable catalog and active-service bitset.
Native catalogs and street-transfer inventories must match before and after
routing. On this exact fixture, the native street-transfer lists are naturally
empty and remain untouched; same-stop B transfers remain available.

The serializer returns route, agency and stop fields but does not emit original
trip IDs or service dates. Each BUS leg must have one unique match to an
independently validated native schedule. Its derived diagnostic explicitly uses
`inferred_unique_match_to_independently_validated_native_schedule` and records
the original and projected identities. These bindings are inferences supported
by schedule validation, not additional fields emitted by the serializer.

## Three-stop walking contract

The separate graph guard requires the committed fictional grid's **49 street
vertices and 84 undirected street pairs**, plus three declared zero-length stop
connector pairs. The complete network must have **52 vertices and 174 directed
edges**. It checks every street pair, coordinate, geometry, walking permission,
link flag and stop connector. The old two-stop 51-vertex/172-edge guard is
unchanged. Only the derived spatial index is replaced and restored; complete
graph fingerprints must match across the scope.

| Stop | Longitude | Latitude |
|---|---:|---:|
| A | 0.006 | 0.018 |
| B | 0.018 | 0.018 |
| C | 0.030 | 0.018 |

Pinned r5py 1.1.7 consumes `TripPlanner.MAX_ACCESS_TIME` and `MAX_EGRESS_TIME`
when it searches for endpoint stops. A request's five-minute walking setting
does not itself change those one-hour class limits. The new scope temporarily
sets both actual search limits from **3,600 to 300 seconds**, then restores the
original objects. Installed source fingerprints and method bindings are checked.
The native request's `maxWalkTime=5` and `streetTime=30` are also observed.

The independent street XML proves that only A is within the access bound and
only C is within the egress bound. The actual cached search costs and geometry
confirm A-only access and C-only egress in every case. The rationale for excluding
long walking alternatives follows from the pinned source and fixture geometry;
this experiment did not run an unbounded comparison arm.

Each network also runs these four separate WALK-only controls with a 90-minute
time/walking allowance, outside the transit endpoint-bound and clock scopes:

| Control | Origin (lon, lat) | Destination (lon, lat) | Observed duration | Observed distance |
|---|---|---|---:|---:|
| Direct | (0.0061, 0.018) | (0.0299, 0.018) | 2,645 s | 2,644.836 m |
| Access point probe | (0.0061, 0.018) | (0.006, 0.018) | 11 s | 11.230 m |
| Street probe through B | (0.0179, 0.018) | (0.0181, 0.018) | 22 s | 22.352 m |
| Egress point probe | (0.030, 0.018) | (0.0299, 0.018) | 11 s | 11.384 m |

WALK-only timestamps are the pinned serializer's `NaT`; these controls validate
geometry and walking duration, not a transit departure date. The actual cached
and serialized endpoint paths each take **12 seconds**, with distances of
**11.1 m access** and **11.254 m egress**. These endpoint-stop searches are
distinct from the point-to-point controls; the oracle checks each against the
independent street reference rather than requiring equal rounding between them.

The [independent oracle](../scripts/routing_transfer_itinerary_oracle.py) derives
paths from the committed street XML, whose normalized SHA-256 is
`d6244955cb3a5e85fce78833749350bce47cf657b963374c74eb23ab78c64f3c`.
It requires forward endpoints within two metres and geometry on the proved
street path. WALK distance and duration at one metre per second must agree with
the reference within `max(2 m, 0.002 × reference length)`; reported distance must
also agree with raw geometry. BUS geometries independently follow A–B and B–C,
with two-metre endpoint/path/length checks. BUS reported distance has a separate
`max(2 m, 0.005 × reference length)` allowance for the serializer's projected-CRS
measurement versus the oracle's spherical measurement.

Every returned access/egress geometry, distance and duration must additionally
equal its actual cached endpoint path exactly. Snapshots deep-copy geometry,
so a later cached-path mutation cannot alter the earlier evidence in place.

## Civil chronology and complete duration accounting

Each positive option must contain exactly four ordered legs: WALK, BUS A–B,
BUS B–C, WALK. Sampling must start inside the original six-minute civil window.
Each boarding must satisfy the pinned strict rule
`departure > preceding arrival + 60 seconds`. Returned BUS waits must equal the
chronological gaps. The second BUS wait is 300 seconds at B, with no physical
transfer-walking leg.

The final WALK begins 60 seconds after the second bus arrives. The pinned
serializer reports zero waiting on that WALK, so the oracle exposes the pad
separately:

```text
elapsed time = all four travel durations + both returned BUS waits
             + 60-second egress pad
```

For mixed-day option 0, the retained raw rows are:

| Leg | Civil departure on 2026-10-14 | Travel | Returned wait |
|---|---|---:|---:|
| Access WALK | 01:00:27 | 12 s | 0 s |
| BUS A–B | 01:05:00 | 300 s | 261 s |
| BUS B–C | 01:15:00 | 300 s | 300 s |
| Egress WALK | 01:21:00 | 12 s | 0 s |

The journey ends at 01:21:12. Its **1,245 seconds** elapsed equal **624 seconds
travel + 561 seconds waiting + 60 seconds padding**. Both original service dates
remain distinct in the independently inferred identity bindings.

## Observed Linux and Windows cases

The following outcomes and complete-itinerary counts match both retained reports.

| Case | Outcome | Complete itineraries |
|---|---|---:|
| `mixed_day_transfer` | Passed | 38 |
| `same_day_transfer` | Passed | 38 |
| `mixed_remove_first` | Passed, no journey | 0 |
| `mixed_remove_second` | Passed, no journey | 0 |
| `mixed_impossible_connection` | Passed, no journey | 0 |
| `same_day_remove_first` | Passed, no journey | 0 |
| `same_day_remove_second` | Passed, no journey | 0 |
| `same_day_impossible_connection` | Passed, no journey | 0 |
| **Total** | **8/8 passed** | **76** |

Counts are observations, not an assertion of exhaustive departure coverage.
Acceptance requires each positive journey and checks every returned option;
it does not require exactly 38 alternatives. Any returned journey fails a
negative case, including a walking fallback or a partial one-bus alternative.

## Runtime, evidence and regression verification

The retained Linux execution uses Python **3.12.16**, r5py **1.1.7**, the reviewed
R5 **v7.5.1-r5py** JAR, Java **21.0.13.1**, one Python routing job and a **1 GiB**
heap. The engine JAR SHA-256 is
`d50be106cadd7b636cfc0e209052767d7df570629f79fdf98ecd5cf5d2d89be7`.
Runtime audits also check classpath, temporary directory and absence of default
configuration files. The Python file/network guard is not a Java/native sandbox.

The report records **30 execution-source hashes** and **19 staged-input hashes**:
the JAR, street PBF, eight original GTFS archives, eight projected archives and
the complete sidecar. The parent binds every ledger to its staged archive hashes
and the complete sidecar bytes, and binds each three-stop index audit to the
actual adapter source. Protected inputs remain unchanged and the temporary
workspace is removed. All scoped methods, bounds and indexes report restoration.

The Linux native execution exits **0**, reports no problems and takes **17.584 seconds**
in this run. The raw report is **704,377 bytes**, with SHA-256
`519c7d7895828d295e7b6c02d2e3b441326410446f88954eee3779e16e5ad930`.
Its bytes are preserved with a `-text` Git attribute. The independent review
replays acceptance after removing stored derived diagnostics, compares the
recomputed results, rehashes execution sources and regenerates all 17 timetable
and sidecar files. The report contains a fresh December 8 execution; no missing
earlier report was reconstructed as execution evidence.

At implementation checkpoint `1674d2f`, the full local regression suite passed
**2,259 tests in 61.45 seconds**, including
**313 new tests**: 42 adapter checks, 135 oracle checks and 136 fixture/runner/worker
checks. The locked CI environment contains the locally built project wheel.
The new tests use declared observations and fake runtimes with network/native
imports guarded; the separate raw native report establishes actual engine and
serializer behavior. Passing test counts are not a code-coverage measurement.

Two upstream warnings remain visible: the Shapely transform deprecation and the
initial Wednesday GTFS-coverage warning before the scoped projected-clock
alignment. The independent native catalog, active-service bits and actual
aligned request snapshots are still required for acceptance.

## Full Windows report review

The [Windows checkpoint record](evidence/routing_python_transfer_itinerary_windows_checkpoint_2026-12-08.json)
and [complete platform comparison](evidence/routing_python_transfer_itinerary_platform_comparison_2026-12-08.json)
review the supplied terminal and full JSON against frozen implementation
`1674d2f7c4720ef600531c16c6af31fc3e8bb554`. Windows exits **0** and passes all
eight cases. Its **76 complete itineraries**, **304 legs**, **32 walking controls**,
**eight clock audits**, **152 inferred original trip/service-date bindings** and
**76 duration accounts** satisfy the unchanged validator.

The **727,304-byte** original Windows report is preserved unchanged, including
its **23,021 CRLF line endings**, with SHA-256
`2dc15a1c674dc7f5994e54b2150b63ea99a2556390de7c0ce48008d3736ec552`.
The retained Linux report remains **704,377 bytes**, SHA-256
`519c7d7895828d295e7b6c02d2e3b441326410446f88954eee3779e16e5ad930`.
Git attributes preserve both reports' exact bytes.

The comparison contains exactly **166 parsed differences**: **152 BUS distance
values** and **14 runtime/execution metadata fields**. The BUS distances are:

| Route | Affected rows | Linux distance, metres | Windows distance, metres | Absolute difference, metres |
|---|---:|---:|---:|---:|
| A–B | 76 | `1337.1296151324498` | `1337.129615132508` | `5.820766091346741e-11` |
| B–C | 76 | `1337.1149281634666` | `1337.114928163583` | `1.1641532182693481e-10` |

Every other returned query field matches exactly, including all geometry
coordinates, WALK distances/durations, civil timestamps, waits, leg order and
option identifiers. All walking controls, actual cached endpoint paths,
clock/request snapshots, graph/index audits, walking bounds, native catalogs,
native transfer inventories and active-service bits match. The six negative
query records match in full. All derived diagnostics and eight complete
projection ledgers are identical. The original distance values and acceptance
tolerances remain unchanged.

All **30 execution-source hashes** agree with Linux and the frozen Git blobs
after CRLF-to-LF normalization. All **19 staged-input hashes** agree. The offline
review removes stored case diagnostics and pass counts, resets the replay status
to `completed`, and runs the unchanged oracle and both parent fingerprint-binding
checks. Both reports reproduce their complete passes and every derived field,
without changing raw observations. Regeneration reproduces all **17 original,
projected and sidecar files**; the available JAR and street PBF also match their
pins. The review's disposable directory is removed. The native engine was not
rerun for this review.

Both reports use Python **3.12.16**, r5py **1.1.7**, the same reviewed JAR,
a **1 GiB** heap and one Python routing job. Windows records Java **21.0.10**,
pandas **3.0.3** and NumPy **2.3.5**; Linux records Java **21.0.13.1**, pandas
**3.1.1** and NumPy **2.5.4**. The other differences concern start/elapsed times,
environment paths/platform identity and helper compiler-version metadata.
The helper class fingerprint itself matches. The observed **33.688-second
Windows** and **17.584-second Linux** durations are not a controlled performance
benchmark. Both reports retain the same two warnings described above.

The supplied terminal associates the Windows run with `1674d2f`; the JSON does
not embed a Git commit or attest to an otherwise clean original working tree.
Its source fingerprints independently match that implementation. Input-invariance,
scope-restoration and cleanup fields retain checks reported during the original
execution; replay does not recreate the removed Windows workspace. This review
adds documentation and evidence only. Production readiness remains `false`.

## Separate four-stop baseline and next checkpoint

The [four-stop walking-transfer baseline](commute_python_interstop_transfer.md)
has now been captured on Linux and Windows. It retains this completed three-stop contract
unchanged, but uses separate B_in and B_out stops, a generated native transfer
of 666799 millimetres and a 667-second physical street walk. All eight native
cases pass; the unchanged Python serializer fails both feasible positives while
the six negative controls stay empty. Its next-bus wait is 114 seconds despite
only 53 seconds between the displayed walk arrival and bus departure. The
displayed connection also fails strict boarding slack.

The failed report preserves all native states and five-leg Python options.
The four-stop contract adds explicit transfer-boundary checks; the earlier
aggregate duration formula alone cannot establish acceptance. Compensating
per-leg errors can make a raw total appear correct.
The [full Windows four-stop review](commute_python_interstop_transfer.md#full-windows-report-review)
now reproduces all diagnostics and 304 problems at frozen implementation
`926e484`, with matching 35 source and 19 input hashes. Every native observation
and geometry matches; differences are confined to negligible rounding in 152
BUS distances and 14 runtime/execution metadata fields. The separate
[transfer-chronology correction](commute_python_interstop_chronology.md) now
passes all eight native and corrected Python cases on Linux and Windows.
The [Windows correction review](commute_python_interstop_chronology.md#full-windows-report-review)
confirmed the same 76 options and native observations and reproduced all
304 original failures. This three-stop checkpoint and the failed four-stop
baseline remain unchanged. No repeat runs are needed for those checkpoints.
The [boarding boundary experiment](commute_boarding_boundary.md) passed six
Linux cases and awaits Windows verification. General feed periods, overlapping
instances, midnight-spanning windows,
DST, station/public access and real Melbourne routing remain separate acceptance
work. PR #5 stays draft and unmerged, with both readiness flags `false`.

## Windows checkpoint

The full Windows report has been reviewed successfully. No repeat run or
environment reinstall is required. The command below remains available for
reproducibility with the existing environment and reviewed JAR, from
**Windows CMD** after updating the feature branch:

```bat
cd /d "D:\My project\homereach_melbourne"
git switch feat/commute-location-review
git pull --ff-only origin feat/commute-location-review
git log -1 --oneline
set "HOMEREACH_TRANSFER_ITINERARY_REPORT=D:\homereach-conda\tmp\routing-transfer-itinerary-%RANDOM%-%RANDOM%.json"
conda run --no-capture-output --prefix "D:\homereach-conda\envs\homereach-routing" python -B scripts/run_routing_transfer_itinerary_test.py --jar "D:\homereach-conda\r5-engine\r5-v7.5.1-r5py-all.jar" --work-root "D:\homereach-conda\tmp" --json > "%HOMEREACH_TRANSFER_ITINERARY_REPORT%"
echo Exit code: %ERRORLEVEL%
echo Report saved at: "%HOMEREACH_TRANSFER_ITINERARY_REPORT%"
conda run --no-capture-output --prefix "D:\homereach-conda\envs\homereach-routing" python -B -c "import json,sys; r=json.load(open(sys.argv[1],encoding='utf-8')); print('Overall:',r['status']); print('Cases passed:',r.get('cases_passed')); print('Positive cases:',r.get('positive_cases_passed')); print('Negative cases:',r.get('negative_cases_passed')); [print(c['id'],c['status'],'itineraries=',c['options_checked']) for c in r.get('case_diagnostics',[])]; print('Projection fingerprints:',r.get('projection_input_fingerprints_verified')); print('Adapter fingerprints:',r.get('adapter_source_fingerprints_verified')); print('Inputs unchanged:',r.get('protected_inputs_unchanged')); print('Temporary workspace removed:',r.get('temporary_workspace_removed')); print('Problems:',r.get('problems',[]))" "%HOMEREACH_TRANSFER_ITINERARY_REPORT%"
```

Both retained executions meet acceptance: exit **0**, overall `passed`, **8** cases passed, **2** positive
and **6** negative cases, both fingerprint checks `True`, unchanged inputs,
successful cleanup and `Problems: []`. The observed counts are useful comparison
data, not a hard-coded cross-platform option-count requirement.

For any future rerun, retain the checkout commit, terminal output and the **complete JSON file named
by `Report saved at`**. The full report is needed to compare actual rows,
geometry, native catalogs, original-date ledgers, scoped request audits and
source/input fingerprints. A terminal summary alone cannot complete that review.
