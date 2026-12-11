# Bounded Python itinerary integration on projected service instances

## Result and scope

The separate Python itinerary experiment passes **all twelve fictional cases on
Linux and Windows**: eight positive timetable/calendar cases and four negative controls. The
actual pinned `r5py.DetailedItineraries` pipeline returns **326 complete
WALK/BUS/WALK itineraries**, comprising **978 legs**, plus one
independent direct-walking control. The
[complete Linux report](evidence/routing_python_itinerary_projection_linux_2026-11-29.json)
and [supplied Windows report](evidence/routing_python_itinerary_projection_windows_2026-12-06.json)
retain the returned rows, walking geometry, request snapshots, projection ledger
and independently recomputed diagnostics. The
[full Windows review](#full-windows-report-review) confirms the same acceptance
result and records the small BUS-distance difference separately from runtime
metadata. No repeat run or environment reinstall is needed for this checkpoint.

This establishes correct civil dates, leg order, waiting times and duration
accounting for the exact projected **two-stop fixture** with the existing scoped
walking corrections. `production_correction` and `routing_ready` remain `false`.
No Melbourne dataset is read and no Melbourne journey is computed. PR #5 stays
in draft.

The earlier experiments retain their separate results:

| Experiment | Retained result | Acceptance boundary |
|---|---|---|
| [Original serialized service-day baseline](commute_routing_service_day_check.md) | Failed: eight of twelve cases pass. | The original timetable and ordinary civil-date request miss four preceding-service-day positive cases. |
| [Native service-instance projection](commute_service_instance_projection.md) | Twenty of twenty cases pass on Linux and Windows. | Native timetable/calendar and mixed-day transfer search under artificial endpoint costs; Python serialization was not invoked. |
| This Python itinerary integration | Twelve of twelve cases pass on Linux and Windows. | Actual Python itinerary serialization and existing walking acceptance on the bounded two-stop projected fixture. |

The new pass does not overwrite either retained baseline or extend the
three-stop transfer result to physical walking.

The [independent checkpoint review](evidence/routing_python_itinerary_projection_review_2026-11-29.json)
compares the previously passing controls with the original serialized Linux
baseline. That baseline retained **174 complete itineraries**, with four
positive and four negative cases passing. The new run preserves those eight
case outcomes and adds **152 itineraries** across the four recovered preceding-day
positives. Seven passing controls retain identical raw rows; Wednesday's ordinary
control changes option numbering/order only. Its complete alternatives and
sample-start times match after ignoring the option label.

## Aligning the native and Python clocks

The existing [projection helper](../scripts/routing_service_day_projection.py)
retains original calendar decisions and service dates while placing active trip
instances on the common native anchor **Tuesday, 2026-10-13**. Its source archive
remains unchanged. The new worker stages only the service-day fixture, its
projected archive and its complete sidecar ledger.

The [pinned source review](commute_service_day_selection_review.md) identifies a
second requirement: `TripPlanner.transit_paths` adds native timetable seconds to
midnight from its Python request. Both bases must therefore describe the same
anchor. Changing only Java request fields can give a returned itinerary the
wrong calendar date.

The [clock adapter](../scripts/routing_itinerary_projection_adapter.py) aligns
exactly one cloned `TripPlanner` request per query. It retains the original civil
query in its audit, sets the clone's Python timestamp base to
`2026-10-13T00:00:00`, and expresses the native query interval as extended seconds
from that same midnight. The following intervals are present in the retained
report:

| Original civil query | Native request date | Native interval, seconds | Interpretation on the common anchor |
|---|---|---:|---|
| Tuesday 2026-10-13 08:00 | 2026-10-13 | 28,800–29,160 | Tuesday 08:00–08:06 |
| Wednesday 2026-10-14 01:00 | 2026-10-13 | 90,000–90,360 | Tuesday service clock 25:00–25:06 |
| Wednesday 2026-10-14 09:00 | 2026-10-13 | 118,800–119,160 | Tuesday service clock 33:00–33:06 |
| Thursday 2026-10-15 01:00 | 2026-10-13 | 176,400–176,760 | Tuesday service clock 49:00–49:06; negative control |

Every query uses the same Python midnight. Native offsets are never wrapped
modulo one day. Wednesday's ordinary service and Tuesday's extended-hour service
keep their distinct original identities in the projected timetable.

The context temporarily wraps the planner constructor in the fresh worker
process. It verifies the installed source fingerprints and original method
bindings, checks the fixed query settings, and restores the constructor on exit,
including when routing raises. The disposable cloned request keeps its aligned
clock; the original civil query remains separately recorded. Request snapshots
before alignment, after alignment and after routing expose the actual clock
fields and unchanged nonclock settings.

The pinned transit search and Python itinerary/table serializers execute
unchanged. Returned dates, waits, durations and geometry are retained as
observed; the experiment does not repair output rows after serialization. The
existing cached-leg isolation and scoped walking corrections remain active.

## Independent acceptance

The [new runner](../scripts/run_routing_itinerary_projection_test.py) first calls
the unchanged service-day validator. That preserves the original requirements
for a complete WALK/BUS/WALK sequence, sampling within the original civil query
window, exact bus dates and clocks, a five-minute bus ride, consistent waits and
the pinned sixty-second egress pad. Each positive case also runs the existing
walking-geometry and walking-duration checks against the independent direct
walk. Negative controls must return no itinerary, including no walking fallback.

The [projection itinerary oracle](../scripts/routing_itinerary_projection_oracle.py)
then checks the complete projection/calendar ledger, actual native timetable
catalog, active services and aligned request snapshots. Original trip/calendar
expectations come from the independently declared service-instance oracle. The
native catalog must remain unchanged across routing. A case counts as passed
only when both the existing civil/walking checks and the new projection checks
pass.

**Original trip identity is inferred explicitly.** The pinned serialized rows
expose agency, route and stops, but do not return a trip ID or original service
date. For each returned bus leg, the oracle requires a unique match of its
route, endpoints and civil clocks to the independently validated native
schedule. The diagnostic labels this provenance
`inferred_unique_match_to_independently_validated_native_schedule` and retains
the original trip, route, service and service date alongside the projected IDs
and native schedule indices. These are derived identity bindings, not additional
fields emitted by the serializer. Missing or ambiguous matches fail acceptance.

Every complete itinerary also has an independent duration-accounting record:

```text
elapsed time = access travel + bus travel + egress travel
             + bus waiting time + 60-second egress pad
```

The pad remains visible as the pinned integration's behavior. It is not silently
added to a walking duration or misreported as a returned wait field.

For example, the retained `previous_service_25h` option 0 contains:

| Returned leg | Civil departure | Travel duration | Returned wait |
|---|---|---:|---:|
| Access WALK | Wednesday 2026-10-14 01:00:27 | 12 seconds | 0 seconds |
| BUS, `SD_AFTER_25` | Wednesday 2026-10-14 01:05:00 | 300 seconds | 261 seconds |
| Egress WALK | Wednesday 2026-10-14 01:11:00 | 12 seconds | 0 seconds |

Access ends at 01:00:39; the bus arrives at 01:10:00; egress ends at 01:11:12.
The observed elapsed duration is **645 seconds**, equal to **324 seconds of
travel + 261 seconds of waiting + 60 seconds of padding**. The independent
schedule binding identifies original trip `SD_TRIP_25` on service date
**2026-10-13**, whose original clock is 25:05–25:10. The actual serialized dates
remain Wednesday, 2026-10-14.

## Observed Linux and Windows cases

The following case outcomes and complete-itinerary counts match both reports.

| Case | Result | Complete itineraries |
|---|---|---:|
| `daytime_control` | Passed | 38 |
| `next_date_daytime_control` | Passed | 38 |
| `daytime_calendar_addition` | Passed | 38 |
| `daytime_calendar_removal` | Passed | 0 |
| `midnight_crossing` | Passed | 60 |
| `previous_service_24h` | Passed | 38 |
| `previous_service_25h` | Passed | 38 |
| `previous_service_32h` | Passed | 38 |
| `calendar_addition` | Passed | 38 |
| `calendar_removal` | Passed | 0 |
| `same_date_must_not_wrap` | Passed | 0 |
| `inactive_date` | Passed | 0 |
| **Total** | **12/12 passed** | **326** |

These are observed alternative counts. Acceptance requires positive coverage and
checks every returned itinerary; it does not require exactly 38 or 60 options or
claim exhaustive departure coverage.

The independent direct walk returns **2,645 seconds** and **2,644.836 metres** on
the fixed fictional street network. Its timestamp is the pinned WALK-only
output `NaT`; transit civil-date checks are not applied to that control. Returned
access and egress walks each take twelve seconds, with distances **11.1 metres**
and **11.254 metres** and their retained coordinates. These durations come from
the actual walking pipeline with the reviewed corrections. The artificial
endpoint-cost model from the native-only experiment is not used.

## Runtime, provenance and regression checks

The Linux execution uses r5py **1.1.7**, reviewed R5 **v7.5.1-r5py**, Java
**21.0.13.1**, one Python routing job and a **1 GiB** Java heap. The report retains
**24 execution-source fingerprints** and **five staged-input fingerprints**:
the JAR, street fixture, original timetable, projected timetable and sidecar.
Each scoped clock audit also retains the five installed Python source pins
covering request construction and itinerary serialization.

The worker reconstructs the projection and verifies all staged timetable and
ledger bytes before importing native dependencies. The parent independently
binds the complete returned ledger to the sidecar it staged, rechecks source and
input immutability, and removes its disposable workspace. The retained Linux
report records verified projection fingerprints, unchanged protected inputs,
successful cleanup, restored adapters and no problems.

The retained Linux report is **1,928,405 bytes**, SHA-256
`9b7652f8aed98cbe51c879954c261857a3451313fec95a0c80db2e9124655c32`.
At implementation checkpoint `0eb3610`, the recorded complete local regression
suite passed **1,946 tests in 41.36 seconds**,
including **155 new tests**: 62 clock-adapter tests, 62 independent-oracle tests
and 31 runner/process tests. This historical implementation result is separate
from the offline Windows evidence review below.

Focused regression tests cover clock alignment and restoration, original-date
identity, missing positives and unexpected negative results, malformed
itineraries, waits and duration accounting, walking acceptance, source and
sidecar tampering, process failures and trusted parent metadata. Unit tests use
declared examples and fake runtime objects; the separately retained Linux run
establishes actual engine and serializer behavior. Test counts do not measure
code coverage.

Warnings are retained in the full report. They include the installed Shapely
transformation deprecation and calendar-coverage warnings for October 14/15 from
the initial ordinary civil-date request construction. The scoped adapter then
aligns the planner's cloned request to October 13; the recorded Python/native
request snapshots and independent date checks verify that actual routing axis.
The same warnings appear in both platform reports. They are not suppressed or
used as substitutes for result validation.

## Full Windows report review

The full supplied `routing-itinerary-30694-25097.json` was reviewed on
**6 December 2026** and is preserved byte-for-byte in
the [Windows evidence](evidence/routing_python_itinerary_projection_windows_2026-12-06.json).
It is **1,994,968 bytes**, with **66,492 CRLF line endings** and SHA-256
`07377c0bb8bbc717de1578516c2e3fd1733e5b430b99f6597dae0fc1c75917e4`.
The [Windows checkpoint](evidence/routing_python_itinerary_projection_windows_checkpoint_2026-12-06.json)
records the supplied terminal evidence, and the
[platform comparison](evidence/routing_python_itinerary_projection_platform_comparison_2026-12-06.json)
retains the detailed offline review against frozen implementation
`0eb36106c1ee534434e83f683d1aa567c58e890d`.

| Evidence | Windows/Linux comparison |
|---|---|
| Case outcomes | All twelve pass: eight positives and four negatives, with no query errors or validator problems. |
| Complete itineraries | Both retain 326 itineraries and 978 WALK/BUS/WALK legs, with identical option/segment inventories and civil clocks. |
| Returned query fields | All fields, including walking and BUS geometry, agree except the 326 BUS `distance_m` values described below. |
| Walking control | The complete independent direct-walking record agrees, including geometry, distance and duration. |
| Projection and native catalog | Complete calendar decisions, original-date ledger, before/after catalog and active-service bits agree. |
| Identity and accounting diagnostics | All 326 inferred identity bindings and 326 duration-accounting records agree exactly. |
| Execution-source fingerprints | All 24 match Linux and the frozen implementation's Git blobs; only source-text CRLF-to-LF normalization is used for this source comparison. |
| Staged-input fingerprints | All five match, covering the engine, streets, original timetable, projected timetable and complete sidecar. |
| Independent validator replay | Both reports reproduce the full pass and all stored derived diagnostics exactly after those diagnostics are cleared and recomputed. |

There are **341 parsed differences** in total. Exactly **326** are BUS-distance
values: Linux records `2674.2445432959166` metres and Windows records
`2674.2445432960913` metres. The maximum absolute difference is
**1.7462298274040222e-10 metres**. The BUS geometry coordinates and all other
returned query fields match. The original numerical values remain in their
respective reports; neither report is normalized to conceal this difference.

The other **15 parsed differences** concern start/elapsed time and runtime or
compiler metadata. Actual reported versions are:

| Component | Windows | Linux |
|---|---|---|
| Python | 3.12.16 | 3.12.14 |
| Java | 21.0.10 | 21.0.13.1 |
| pandas | 3.0.3 | 3.1.1 |
| NumPy | 2.3.5 | 2.5.4 |

Both runs use r5py **1.1.7**, the same reviewed R5 JAR, one Python routing job
and a **1 GiB** Java heap. The compiled walking-helper class fingerprint also
matches. Their recorded elapsed times are **28.219 seconds** on Windows and
**8.562 seconds** on Linux. These separate executions are not a controlled
performance benchmark.

The offline review used the unchanged validator sources from the frozen
implementation. It restored the worker's pre-parent `completed` status on deep
copies and removed stored derived diagnostics before replaying the existing
service-day/walking validator, the independent projection itinerary oracle and
the parent-owned fingerprint-binding checks. Every validator returned no
problems, and the recomputed diagnostics exactly reproduce both retained
reports. The original reports retain their final `passed` status.

The original timetable, projected timetable and complete sidecar were also
regenerated in a disposable local directory using the frozen implementation.
All three fingerprints reproduce the corresponding staged hashes in both
reports. The street fixture was rehashed and the recorded JAR hash matches its
reviewed pin. The review did not download or load the JAR, import a native
routing runtime, rerun the engine or alter the user's installed environment.

The supplied terminal associates the Windows run with `0eb3610`, and its 24
execution-source hashes independently match that commit. The JSON does not
embed a Git commit or attest to an otherwise clean working tree. Unchanged-input,
adapter-restoration and temporary-cleanup fields retain what the original
Windows execution reported; the review does not recreate that removed temporary
workspace. The preserved failed baseline and production-readiness boundary
remain unchanged.

## Bounds and next checkpoint

The projection still accepts only the reviewed fictional source, fixed original
service-date span **2026-10-12 through 2026-10-15**, declared civil query instants
and original source-time cap **32:47:00**. These Melbourne-timezone dates have a
constant UTC+11 offset. This experiment does not establish general DST handling,
arbitrary feed periods, overlapping recurring trip instances or query windows
that span midnight.

Walking acceptance concerns the fixed two-stop fictional street fixture with
the reviewed corrections. It does not certify real station entrances, public
access, accessibility or three-stop physical transfers. The separate native
mixed-day transfer result remains useful evidence within its own stated model.
Production routing remains unvalidated.

The separate [three-stop Python transfer experiment](commute_python_transfer_itinerary.md)
now supplies its own bounded Linux and Windows acceptance: **8/8 cases**, **76 complete
WALK/BUS/BUS/WALK itineraries**, **304 legs** and **32 independent walking
controls**. A separate graph guard accepts exactly three declared connectors;
actual endpoint searches are bounded to five minutes. Both ordered rides,
original service-date bindings, civil chronology, waits and complete duration
accounting are checked independently. The connection stays at the same stop B
with zero transfer walking. A short street probe through B does not establish
walking between separate stops, platforms or stations. Its
[full Windows review](commute_python_transfer_itinerary.md#full-windows-report-review)
at `1674d2f` reproduces all derived diagnostics, with matching 30 source and
19 input fingerprints. Query fields and geometry agree except negligible
rounding in 152 BUS distances; 14 other differences concern runtime metadata.

All 24 execution sources of this two-stop checkpoint remain unchanged. A fresh
Linux regression on 2026-12-08 reproduces all twelve outcomes, 326 itineraries,
complete raw query arrays, projection diagnostics and source/input fingerprints.
Only execution time and runtime inventory fields differ from the retained
Linux reference. The separate [four-stop walking-transfer baseline](commute_python_interstop_transfer.md)
now records the same failed compatibility result on Linux and Windows: all eight native cases pass,
but both feasible Python positives have inconsistent transfer chronology and
boarding slack, while all six negative controls stay empty. Native states and
all five-leg options remain intact. Its [full Windows review](commute_python_interstop_transfer.md#full-windows-report-review)
reproduces every derived diagnostic and all 304 findings, with matching 35 source
and 19 input hashes. Native observations and geometry match exactly; differences
are confined to negligible BUS-distance rounding and runtime metadata. The
separate [transfer-chronology correction](commute_python_interstop_chronology.md)
passes all eight native and corrected Python cases on Linux and Windows.
It preserves all 76 options and native observations and reproduces the 304
original failures. The [Windows correction review](commute_python_interstop_chronology.md#full-windows-report-review)
verified all 21 derived fields. No repeat runs or environment changes are needed.
The [boarding boundary experiment](commute_boarding_boundary.md) passed all six
Linux cases around the strict 60-second threshold. Windows verification of those
new cases is pending. Both readiness flags remain `false`.

## Windows reproducibility command

The full Windows report has been reviewed successfully. The command below is
retained for reproducibility with the existing environment and reviewed JAR;
it is not a request to rerun this completed checkpoint. Run it from
**Windows CMD** after updating the feature branch:

```bat
cd /d "D:\My project\homereach_melbourne"
git switch feat/commute-location-review
git pull --ff-only origin feat/commute-location-review
git log -1 --oneline
set "HOMEREACH_ITINERARY_REPORT=D:\homereach-conda\tmp\routing-itinerary-%RANDOM%-%RANDOM%.json"
conda run --no-capture-output --prefix "D:\homereach-conda\envs\homereach-routing" python -B scripts/run_routing_itinerary_projection_test.py --jar "D:\homereach-conda\r5-engine\r5-v7.5.1-r5py-all.jar" --work-root "D:\homereach-conda\tmp" --json > "%HOMEREACH_ITINERARY_REPORT%"
echo Exit code: %ERRORLEVEL%
echo Report saved at: "%HOMEREACH_ITINERARY_REPORT%"
conda run --no-capture-output --prefix "D:\homereach-conda\envs\homereach-routing" python -B -c "import json,sys; r=json.load(open(sys.argv[1],encoding='utf-8')); print('Overall:',r['status']); print('Cases passed:',r.get('cases_passed')); print('Positive cases:',r.get('positive_cases_passed')); print('Negative cases:',r.get('negative_cases_passed')); [print(c['id'],c['status'],'itineraries=',c['options_checked']) for c in r.get('case_diagnostics',[])]; print('Projection catalog:',r.get('projection_catalog_verified')); print('Projection fingerprints:',r.get('projection_input_fingerprints_verified')); print('Inputs unchanged:',r.get('protected_inputs_unchanged')); print('Temporary workspace removed:',r.get('temporary_workspace_removed')); print('Problems:',r.get('problems',[]))" "%HOMEREACH_ITINERARY_REPORT%"
```

Both retained executions meet acceptance: exit code **0**, overall `passed`, **12** cases passed,
**8** positive cases and **4** negative cases. Projection catalog verification,
projection fingerprint verification, unchanged inputs and temporary-workspace
removal are all `True`, with `Problems: []`.

For any future rerun, retain its command output, checkout commit and **complete
JSON file named by `Report saved at`**. A terminal summary alone does not contain
the rows, walking geometry, source fingerprints or request snapshots required
for a new comparison.
