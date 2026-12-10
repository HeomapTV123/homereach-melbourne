# Four-stop Python transfer-chronology correction

## Result and boundary

The fictional four-stop experiment at `ec4139f` passed on **Linux (9 December
2026)** and **Windows (10 December 2026)**. Both platforms passed
**8/8 native cases and 8/8 corrected Python cases** with zero current problems.
The two feasible cases retained 38 complete five-leg options each. All six
negative cases stayed empty. Each run also reproduced the original **6/8 Python
result and all 304 problems** from the [failed baseline](commute_python_interstop_transfer.md).
The [full Windows review](#full-windows-report-review) is complete.

Earlier implementations and evidence remain frozen. PR #5 stays draft and
unmerged, with `routing_ready=false` and `production_correction=false`.

The candidate preserves the existing eight cases, native route search,
generated transfer distances, actual access/egress paths, physical walking
geometry and original service-date identities. It applies a separate Python
adapter to copies of completed upstream itineraries. Both the original and
corrected observations are retained in the new report.

## What changes

The pinned r5py 1.1.7 planner gives the transfer WALK an extra minute before
departure, while computing the next BUS wait from the native transfer state.
The generated native transfer is 666799 millimetres, converted to 666 seconds
at the fixed walking speed. The actual point-to-point Python WALK takes
667 seconds. These two observations remain separate and unchanged.

For the feasible fixed timetable, the observed correction is:

| Field or event | Original serialization | Candidate serialization |
|---|---:|---:|
| First BUS arrival | 01:10:00 | 01:10:00 |
| Transfer WALK departure | 01:11:00 | 01:10:00 |
| Transfer WALK duration | 667 seconds | 667 seconds |
| Transfer WALK arrival | 01:22:07 | 01:21:07 |
| Transfer WALK reported wait | 59 seconds | 0 seconds |
| Second BUS departure | 01:23:00 | 01:23:00 |
| Second BUS reported wait | 114 seconds | 113 seconds |
| Physical gap before second BUS | 53 seconds | 113 seconds |
| Final egress departure | 01:29:00 | 01:29:00 |
| Final egress reported wait | 0 seconds | 0 seconds |

Only three serialized fields change per positive option: segment 2
`departure_time`, segment 2 `wait_time_seconds`, and segment 3
`wait_time_seconds`. The transfer object's internal arrival timestamp also
changes consistently with its departure and unchanged duration. Every other
serialized field, option order, sample departure, BUS timetable, route/stop
identity, geometry, distance and travel duration must remain identical.

Let `a` be the first BUS arrival, `w` the actual physical transfer duration,
and `b` the second BUS departure. The candidate sets transfer departure to `a`,
transfer wait to zero, transfer arrival to `a + w`, and following BUS wait to
`b - (a + w)`. It requires that physical gap to be **strictly greater than
60 seconds**. It never substitutes the native floor-rounded duration for `w`.

## Explicit final egress padding

The existing final egress begins 60 seconds after the second BUS arrives. The
candidate preserves that endpoint row, including its zero wait, exactly.
The retained interval is a separately declared **60-second egress pad**:

`elapsed = travel + reported waits + explicit egress pad`

For ordinary adjacent legs, reported waiting must equal the chronological gap.
For final egress, the declared rule is `gap = wait + explicit pad`, with zero
wait and a 60-second pad. The pad is neither physical walking nor an additional
reported wait. It is included once in complete duration accounting.

The original baseline's compensating timing errors remain visible in the
uncorrected observations. Its raw travel-plus-wait sum happens to equal elapsed
time, but its local waits disagree with timestamps; adding the explicitly
declared egress pad then overcounts by a minute. The independent validator
continues to reject that original output.

## Scoped adapter and ownership

The new [adapter](../scripts/routing_interstop_chronology_adapter.py) wraps the
pinned `TripPlanner.transit_paths` cached property inside the disposable worker.
The existing graph, bounded endpoint-search and projected-clock guards enter
first. The wrapper calls the original property function once. That function
performs native routing, builds upstream legs and removes duplicate trips
without modification.

After the complete upstream list has been obtained, the adapter retains its
observations and creates separate Trip objects, leg lists and leg objects.
Only those copies receive the declared chronology changes. Existing cached
endpoint legs and all original trip objects remain unchanged. The original
Trip and leg table serializers then serialize the corrected copies.

The guard checks the pinned upstream source files and live bindings, one
Python routing job, the fixed network/request, exact supported leg classes,
complete five-leg order, supported attributes and coherent original values.
Access and egress are subclasses of TransferLeg upstream, so the correction
distinguishes the exact interstop TransferLeg class from those endpoints.
Nested or conflicting scopes are rejected. The original cached-property
descriptor is restored on normal exit and on exceptions.

Full before/after row snapshots retain the same records used by the existing
diagnostic. Additional leg snapshots retain attributes omitted by that table,
including feed identity and explicit object arrival timestamps. The candidate
checks complete attribute inventories, independent object ownership and
unchanged geometry objects; the independent oracle checks the resulting
before/after values rather than relying only on boolean audit claims.

This is an opt-in, process-local experiment for a single disposable planner.
It does not install a patch into the user's environment or change the native
router, generated transfers or the frozen baseline runner.

## Independent acceptance and provenance

The new [oracle](../scripts/routing_interstop_chronology_oracle.py) reuses the
unchanged `validate_interstop_transfer` validator for the corrected observations.
No existing walking, timetable, identity, boarding-slack or duration tolerance
is weakened. The separate correction checks enforce the complete before/after
inventory and the exact permitted field changes.

The oracle also constructs an original-output view from the retained raw rows
and replays the unchanged baseline validator. Its derived original diagnostics
and problems are recomputed. A successful candidate therefore records a
corrected pass alongside the independently reproduced original failure.

Native feasible departure samples, original Python options, corrected Python
options and correction records must agree completely. No infeasible option may
be dropped, duplicated, reordered or relabelled to obtain a pass. The accepted
option count follows the actual native departure inventory rather than a
hardcoded expected count. All six calendar/short-connection controls require
empty original and corrected output, with complete scope-restoration evidence.

The [parent runner](../scripts/run_routing_interstop_chronology_test.py) extends
the frozen 35-source inventory with the four new execution modules, for
**39 source fingerprints**. It stages the same **19 inputs**: the pinned JAR,
street PBF, eight original timetable archives, eight projections and their
complete sidecar. Existing parent-owned projection and graph bindings are
retained, and the new adapter audit is bound to its parent-owned source hash.
Child evidence cannot replace parent-owned provenance or lifecycle fields.

## Validation record

The [complete Linux report](evidence/routing_python_interstop_chronology_linux_2026-12-09.json)
retains the original and corrected observations together. Its **2,760,660 bytes**
and **87,423 LF line endings** are preserved exactly, with SHA-256
`86dc7dc1c08a8096e096dda529b9046cc2203822422d7a2c1eabfcc41b521297`.
The run exited **0** and recorded 16.124 seconds, an execution observation rather
than a controlled performance benchmark.

Across eight networks, it retains **480 native samples, 76 native paths,
76 original and 76 corrected Python options, 380 legs per output arm,
32 independent WALK controls and eight clock audits**. Exactly **228 serialized
fields** change, three for each of 76 options. All 152 BUS legs retain their
schedule-backed original trip/service-date identity bindings. Complete duration
accounts verify 691 seconds of physical walking, the corrected 113-second
transfer boarding gap and the explicitly accounted 60-second final egress pad.

All **39 execution-source fingerprints** and **19 input fingerprints** verify.
Original and staged inputs remain unchanged, and the temporary workspace is
removed. The report retains restored graph, clock, endpoint-limit, leg-isolation,
origin, geometry and chronology scopes. The unchanged raw output remains a
failed baseline; the corrected arm passes the same existing acceptance checks.

The [independent review](evidence/routing_python_interstop_chronology_review_2026-12-09.json)
clears and exactly reproduces all **21 derived oracle/parent fields**, with no
parent-binding problems. Offline regeneration reproduces all **17 timetable and
sidecar files**, and the available JAR and street PBF match their recorded pins.
All eight complete original query records match the frozen Linux baseline after
substituting the retained raw rows and removing only the new correction audit.
Every original case diagnostic and all 304 problems match both frozen platforms.
All **58 prior evidence files** remain byte-identical to the preceding checkpoint.

A separate comparison, without importing the candidate modules, enumerates all
228 changed table fields and 76 corresponding object-arrival changes. Its row
arithmetic independently reproduces every corrected duration account. Elapsed
times range from 1,531 to 1,748 seconds, within the 1,800-second limit. Engine
versions, helper metadata, warnings and original walking/leg-isolation audits
match the baseline. The six remaining metadata differences concern interpreter
paths, the suggested inventory command, start/elapsed times and omission of the
failed baseline's empty log-tail field. Neither independent review reruns the
native engine or changes raw evidence.

The locked Linux regression suite passes **2,920 tests in 55.03 seconds**, with
no failures, errors or skips. It includes **400 new tests**: 114 adapter tests,
206 independent oracle tests and 80 lifecycle/provenance tests. All **93 Python
sources** compile without writing bytecode, and dependency consistency checks
pass. Test counts are not coverage percentages or substitutes for native
execution evidence.

Boundary tests use explicitly declared observations, independently of retained
native execution. They check physical boarding gaps immediately below, at and
above 60 seconds, integer millimetre-to-second conversion, and the case where
native slack is 61 seconds but a one-second-longer physical walk leaves only
60 seconds. The candidate must reject that mismatch without changing native
costs, moving the BUS timetable or silently removing an option.

The actual eight-case fixture has a 113-second corrected transfer gap. Its
native run does not establish engine behavior on every slack boundary. The
declared boundary tests and the actual native evidence are reported separately.

## Full Windows report review

The supplied terminal records a fast-forward from `6c790e9` to
`ec4139f9a9d1aa9c6ab5ade846ecc91c950f65a9` and exit code **0**. The
[complete Windows report](evidence/routing_python_interstop_chronology_windows_2026-12-10.json)
preserves all **2,847,943 bytes** of `routing-interstop-chronology-26788-24017.json`,
including **87,423 CRLF line endings**. Its SHA-256 is
`7aaace33ab667400f282afb0087a003bfca17b2aa01579ff5cb1e6833a9aec3e`.
Git attributes protect those bytes. The [checkpoint](evidence/routing_python_interstop_chronology_windows_checkpoint_2026-12-10.json)
records the terminal, fingerprints, case results and regression checks. The
[platform comparison](evidence/routing_python_interstop_chronology_platform_comparison_2026-12-10.json)
records every differing field and independent Windows duration calculation.

| Observed result | Linux | Windows |
|---|---:|---:|
| Native / corrected Python / chronology cases passed | 8 / 8 / 8 | 8 / 8 / 8 |
| Original Python cases passed | 6 | 6 |
| Original / corrected problems | 304 / 0 | 304 / 0 |
| Native samples / feasible paths | 480 / 76 | 480 / 76 |
| Mixed-day / same-day options | 38 / 38 | 38 / 38 |
| Options across six negative controls | 0 | 0 |
| Rows per original or corrected view | 380 | 380 |
| Independent WALK controls | 32 | 32 |
| Inferred BUS trip and service-date bindings | 152 | 152 |

### Replay and timing

For both reports the review removed all 21 derived fields listed in the
comparison, reset status to `completed`, cleared the problem list and ran
`validate_result` followed by the parent binding checks. All fields were
reproduced exactly, with no binding errors. Replaying the Windows observations
in worker-before-parent order gave the same complete parsed result. Removing
only the correction audit and substituting its original rows reproduced each
platform's eight frozen baseline queries in full. The original diagnostics and
304 messages also match both earlier baselines.

All 39 source fingerprints match the Git blobs at `ec4139f` after normalizing
CRLF to LF. Offline regeneration reproduced the 16 timetable archives and
sidecar, including all eight projection ledgers. The committed street PBF and
a separately obtained copy of the pinned R5 release JAR matched their recorded
hashes. All 19 input fingerprints match both platforms and both baselines.

Independent row calculations found exactly three table changes per option and
one corresponding internal WALK arrival change. All 76 departures match the
native feasible inventory. All 152 BUS identities have unique schedule and
projection matches. Each option retains **1,291 seconds of travel**, including
**691 seconds of walking**. Corrected waits total 180–397 seconds. Adding the
60-second final egress allowance once gives **1,531–1,748 seconds elapsed**,
unchanged from the original timestamps. All 76 accounting errors are zero.

### Platform differences

There are **470 differences** across the complete parsed reports. Of these,
**456** are the same **152 BUS distances** recorded in each of three arrays
(`rows`, `chronology_correction.raw_rows` and `chronology_correction.corrected_rows`).
These are 152 distinct legs across the 76 options.

| Route | Distinct legs | Linux metres | Windows metres | Absolute difference in metres |
|---|---:|---:|---:|---:|
| A to B_IN | 76 | `668.5666471481375` | `668.5666471481957` | `5.820766091346741e-11` |
| B_OUT to C | 76 | `1337.1149281634666` | `1337.114928163583` | `1.1641532182693481e-10` |

Every other query field agrees exactly, including all native states, geometry,
walking distances, times, waits, service bindings and scope audits. All six
negative query records match in full. No numeric value or tolerance was changed.
The other **14** differences concern environment identity, paths, versions,
the suggested inventory command and execution times. Both runs used Python
3.12.16 and r5py 1.1.7. Windows used Java 21.0.10, pandas 3.0.3 and NumPy 2.3.5.
Linux used Java 21.0.13.1, pandas 3.1.1 and NumPy 2.5.4. The helper class hash
and both upstream warnings match. The observed 32.984 seconds on Windows and
16.124 seconds on Linux were measured on different systems.

### Scope of the review

The reports record successful restoration of the index, endpoint limit, clock
and chronology scopes in all eight queries, plus leg isolation, walking origin
and geometry restoration. Protected inputs remained unchanged and the Windows
runner removed its temporary workspace. The terminal associates the run with
the commit. The JSON cannot establish that the entire Windows checkout was clean.
This review rechecked the retained observations without rerunning Windows or R5.

A fresh Linux regression run on an isolated archive of `ec4139f` passed
**2,920 tests in 78.26 seconds** with zero failures, errors or skips.
The locked installation, offline project wheel build and install, dependency
check and compilation of 93 Python sources passed. All 151 tracked files under
`app`, `src`, `scripts` and `tests` matched the frozen tree and stayed unchanged.
This checkpoint adds documentation and evidence only. All 60 prior evidence
files retain their original bytes.

## Windows verification

**No repeat run or environment reinstall is needed.** For reproducibility,
the command below uses Windows CMD, the existing routing environment and the
reviewed local JAR.

```bat
cd /d "D:\My project\homereach_melbourne"
git switch feat/commute-location-review
git pull --ff-only origin feat/commute-location-review
git log -1 --oneline

set "HOMEREACH_CHRONOLOGY_REPORT=D:\homereach-conda\tmp\routing-interstop-chronology-%RANDOM%-%RANDOM%.json"
conda run --no-capture-output --prefix "D:\homereach-conda\envs\homereach-routing" python -B scripts/run_routing_interstop_chronology_test.py --jar "D:\homereach-conda\r5-engine\r5-v7.5.1-r5py-all.jar" --work-root "D:\homereach-conda\tmp" --json > "%HOMEREACH_CHRONOLOGY_REPORT%"
echo Exit code: %ERRORLEVEL%
echo Report saved at: "%HOMEREACH_CHRONOLOGY_REPORT%"

conda run --no-capture-output --prefix "D:\homereach-conda\envs\homereach-routing" python -B -c "import json,sys; r=json.load(open(sys.argv[1],encoding='utf-8')); print('Overall:',r['status']); print('Native cases passed:',r.get('native_cases_passed')); print('Corrected Python cases passed:',r.get('python_cases_passed')); print('Original Python cases passed:',r.get('original_python_cases_passed')); [print(c['id'],'native=',c.get('native_status'),'python=',c.get('python_status'),'itineraries=',c.get('options_checked')) for c in r.get('case_diagnostics',[])]; print('Original problem count:',len(r.get('original_problems',[]))); print('Projection fingerprints:',r.get('projection_input_fingerprints_verified')); print('Adapter fingerprints:',r.get('adapter_source_fingerprints_verified')); print('Chronology fingerprints:',r.get('chronology_source_fingerprints_verified')); print('Inputs unchanged:',r.get('protected_inputs_unchanged')); print('Temporary workspace removed:',r.get('temporary_workspace_removed')); print('Problems:',r.get('problems',[]))" "%HOMEREACH_CHRONOLOGY_REPORT%"
```

For any future comparison retain the complete JSON, terminal summary and exit
code. The verified result is exit **0**, `status=passed`, native **8/8**,
corrected Python **8/8**, original Python **6/8**, original problem count **304**,
all fingerprint/protection/cleanup flags true, and an empty current `problems`
list. Retaining the original failure is an explicit part of the successful
candidate result.

## Remaining boundary

The candidate covers one fixed fictional street transfer, the same eight
calendar/connection cases, two BUS rides and the fixed 14 October 2026 civil
query. Service dates have constant UTC+11 with daylight saving active and no
DST transition. Real Melbourne datasets read and Melbourne journeys computed
remain zero.

The next proposed experiment uses a separate fictional timetable with **59, 60
and 61 seconds** between physical WALK arrival and second BUS departure. Compare
the native path inventory with the strict physical boarding rule in each case.
In particular, a 666-second native cost can leave 61 seconds while a 667-second
physical walk leaves only 60. Preserve the native result and record rejection
of an insufficient physical gap without dropping options or changing the
timetable to force acceptance. Keep the existing eight-case fixtures frozen.

General feeds, overlapping service instances, arbitrary dates,
midnight-spanning query windows, DST transitions, disconnected streets, station
or platform access, accessibility and production routing require separate
acceptance. Both readiness flags remain false.
