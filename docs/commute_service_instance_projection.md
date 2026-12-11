# Bounded service-instance projection: native routing experiment

## Result and scope

The new fictional native experiment recovers a continuous two-bus journey that
uses Tuesday's `25:05` service followed by Wednesday's `01:15` service. All
**20 cases pass on Linux and Windows**: eight transfer cases and the twelve
original service-day timetable/calendar expectations. Each run retains
**1,200 samples, 402 native paths and 1,282 native state snapshots**. The complete
[Linux evidence](evidence/routing_service_instance_projection_linux_2026-11-29.json)
and [supplied Windows evidence](evidence/routing_service_instance_projection_windows_2026-11-29.json)
have identical native observations, projection ledgers and source/input hashes.
The [full report review](#full-windows-report-review) records the validator replay
and the remaining runtime metadata differences.

This is a separate, bounded native experiment. The original uncorrected
[transfer baseline](commute_service_day_transfer_check.md) still fails its
mixed-day positive, and the original
[serialized service-day baseline](commute_routing_service_day_check.md) remains
failed. The new twelve-case arm uses artificial endpoint costs; it has not
established that the existing walking and Python itinerary pipeline now passes.
`routing_ready` and `production_correction` remain `false`. No Melbourne dataset
is read and no Melbourne journey is computed.

The full supplied Windows transfer baseline has now been reviewed. Its eight
native cases, source/input fingerprints and all 152 state snapshots match Linux.
The [platform comparison](evidence/routing_service_day_transfer_platform_comparison_2026-11-29.json)
retains the exact evidence boundary. That uncorrected baseline is separate from
the passing projection candidate reviewed here.

## What changes

The [projection helper](../scripts/routing_service_day_projection.py) accepts
only the nine frozen fictional source archives: one shared service-day fixture
and eight isolated transfer fixtures. It checks the exact member set and table
bytes against literal reviewed fingerprints before preparing an output.

For every original service date from **2026-10-12 through 2026-10-15**, it applies
the original weekday calendar and any date exception. Every decision is retained,
including inactive and removed services. Each active trip instance receives a
date-specific trip/service identity and a copy of its stop times measured from
the common native anchor, **Tuesday 2026-10-13**. The source ZIP is unchanged.
All derived archives and the mapping are written exclusively into the disposable
workspace and removed after verification.

The mixed-day positive therefore loads these two active native schedules into
one network:

| Ride | Original service date | Original service clock | Projected clock on Tuesday anchor | Civil time |
|---|---|---|---|---|
| A to B | Tuesday 2026-10-13 | 25:05–25:10 | 25:05–25:10 | Wednesday 01:05–01:10 |
| B to C | Wednesday 2026-10-14 | 01:15–01:20 | 25:15–25:20 | Wednesday 01:15–01:20 |

The native request date is the same anchor, with the query clock also expressed
on that axis. Wednesday 01:00 is `90000` seconds; the Thursday inactive-date
control is `176400` seconds. No modulo-day wrapping occurs. The original trip,
route, service, service date, raw stop times and derived civil times remain in
the sidecar. Removed services do not enter the projected native timetable.

The unchanged `McRaptorSuboptimalPathProfileRouter` searches the complete
projected network once per case. Returned native back-pointer chains provide the
access state, ordered BUS states and egress state. Results are not joined from
separate date searches, and the worker does not edit engine-returned clocks.
The Python transit itinerary serializer is not invoked.

The [GTFS Schedule reference](https://gtfs.org/documentation/schedule/reference/#field-types)
defines extended service-day times using a local-noon-minus-twelve-hours epoch;
[calendar exceptions](https://gtfs.org/documentation/schedule/reference/#calendar_datestxt)
apply to their specified original date. These fixed Melbourne dates have a
constant UTC+11 offset. The helper explicitly checks that fixed span and rejects
unreviewed inputs and query instants; it is not a general DST conversion.

## Independent acceptance

The [oracle](../scripts/routing_service_day_projection_oracle.py) declares its
own original schedules, calendars, service-date identities and source hashes.
It does not obtain expected trips or clocks from the projection implementation
or the native results. It checks:

- The complete calendar and trip-instance ledgers, including exclusions and the
  Monday lookback; exact original source hashes and the projected calendar.
- Every projected native stop, service and schedule, including original-date
  mapping, timetable seconds and the actual active-service bitset.
- The anchored request, all 60 sampled departure keys per case and each complete
  native back-pointer chain. Missing positive journeys fail acceptance.
- Continuous stop order, original trip/service-date identity, exact ride clocks,
  and the pinned native rule that each boarding is strictly later than the
  preceding state plus 60 seconds. Negative controls reject returned paths.
- Unchanged request, catalog and artificial-cost snapshots; restoration of the
  original interstop-transfer object and inventory.

The parent separately binds returned source/projected hashes to its own staged
input hashes. A successful worker exit alone cannot produce a passing result.
Source/input mutation, provenance mismatch, failed cleanup or a missing case
fails the experiment.

## Observed Linux and Windows case results

Each case builds a fresh native network and retains 60 samples. Counts below
match both retained runs; the oracle does not require a positive to have exactly
38 paths or claim exhaustive departure coverage.

| Case | Result | Native paths |
|---|---|---:|
| `mixed_day_transfer` | Passed | 38 |
| `same_day_transfer` | Passed | 38 |
| `mixed_remove_first` | Passed | 0 |
| `mixed_remove_second` | Passed | 0 |
| `mixed_impossible_connection` | Passed | 0 |
| `same_day_remove_first` | Passed | 0 |
| `same_day_remove_second` | Passed | 0 |
| `same_day_impossible_connection` | Passed | 0 |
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

The shared native-worker extraction was also checked by rerunning the
uncorrected transfer baseline. Its eight native case arrays, diagnostics and
input hashes exactly match the previously retained Linux baseline: seven cases
pass, the mixed-day positive fails, and the same-day control has 38 paths. See
the [new baseline run](evidence/routing_service_day_transfer_shared_worker_linux_2026-11-29.json)
and [candidate comparison](evidence/routing_service_instance_projection_comparison_2026-11-29.json).

## Recorded validation checkpoint

The retained Linux native run uses r5py **1.1.7**, reviewed R5 **v7.5.1-r5py** and Java
**21.0.13.1**, with a **1 GiB** heap and one Python routing job. Its **24 execution
source hashes** match the reviewed checkout; its **21 staged input hashes** cover
the engine, streets, nine original archives, nine projections and the sidecar.
Both the parent validator and independent oracle replay the retained report
successfully. Original source archive hashes agree with the earlier baseline
reports. The raw candidate report is **1,072,503 bytes**, SHA-256
`d2526b2b8f40f5d5f04dab126af512f8c3eaed2fbf429af3b05dbeac2d808448`.

At implementation checkpoint `c1df946`, the complete local regression suite
passed: **1,791 tests in 37.85 seconds**.
This includes **213 new tests** for frozen source validation, projection ledgers,
calendar/date identity, native path mutations, process boundaries, fingerprint
binding and restoration on failure. Unit tests use declared observations and
fake native objects; the separate retained native run establishes actual engine
behavior. Test counts do not measure code coverage.

## Full Windows report review

The supplied `routing-projection-22767-19470.json` is preserved byte-for-byte in
[Windows evidence](evidence/routing_service_instance_projection_windows_2026-11-29.json).
It is **1,110,162 bytes**, with **37,587 CRLF line endings** and SHA-256
`8368e756c09d965e51fa0646742d220c5bdc45db4b5f78058218bb2491292323`.
A per-file Git attribute preserves those original bytes. The
[Windows checkpoint](evidence/routing_service_instance_projection_windows_checkpoint_2026-11-29.json)
records the supplied CMD output, and the
[platform comparison](evidence/routing_service_instance_projection_platform_comparison_2026-11-29.json)
records the detailed offline review.

| Evidence | Windows/Linux comparison |
|---|---|
| Execution-source fingerprints | All 24 match each other and frozen commit `c1df946`; source comparison normalizes CRLF to LF only. |
| Staged-input fingerprints | All 21 match, including the engine, streets, nine source archives, nine projected archives and sidecar. |
| Projection audits | All nine complete calendars, exclusions, original-date identities and timetable mappings match. |
| Native observations | All 20 case records, 1,200 samples, 402 path instances and 1,282 state snapshots match exactly after JSON parsing. |
| Derived diagnostics | Both reports reproduce 20 total passes, eight transfer passes, twelve service-day passes and no problems. |
| Request/planner pins and execution scope | Match the reviewed sources and declared native-only scope. |

The review used unchanged validator modules from `c1df946`, independently checked
against their Git blobs. Deep copies restored the worker's pre-parent status
`completed` and removed all four stored diagnostic fields before replay. The
parent validator, independent case oracle, native runtime validator and staged
projection binding checks all return no problems on both reports. Recomputed
diagnostics exactly match the retained results; the original reports retain
their final `passed` status.

The nine source archives, nine projected archives and sidecar were also
regenerated in a disposable local directory using those frozen modules. All
19 hashes match both reports. The sidecar reconstructed from each report's
projection ledger matches its staged hash; the street bytes and engine hash
match their reviewed pins. The review directory was removed. This offline
review did not rerun the native routing engine.

Exactly **14 parsed differences** concern start/elapsed time and runtime
metadata. Windows reports Python **3.12.16**, Java **21.0.10**, pandas **3.0.3**
and NumPy **2.3.5**; Linux reports Python **3.12.14**, Java **21.0.13.1**, pandas
**3.1.1** and NumPy **2.5.4**. Both retain r5py **1.1.7**, the same reviewed R5
JAR, a **1 GiB** heap and one Python routing job. No native observation or
projection-ledger difference is present.

The supplied terminal associates the Windows run with `c1df946`; its 24 source
fingerprints independently match that commit. The JSON does not embed a Git
commit or attest to an otherwise clean working tree. Cleanup and unchanged-input
fields retain the checks reported during the original Windows run; this review
does not recreate its removed temporary workspace. No rerun or environment
reinstall is needed for this completed checkpoint.

## Explicit bounds and remaining work

Access and egress each cost an artificial twelve seconds at the declared endpoint
stop. The scoped interstop-transfer lists are empty; the transfer at B stays at
the same stop. These costs do not establish street distance, walking geometry,
station access, accessibility or real transfer feasibility.

Only the exact fictional inputs, fixed date span and declared query instants are
accepted. The source-time cap is **32:47:00**, checked across all original rows,
including inactive trips. A conservative six-minute query window plus thirty
minutes of journey time determines the required date coverage. The source-date
ledger covers that horizon and its one-day lookback. Any active service before
the fixed anchor is rejected instead of receiving a negative projected time.

Date-specific IDs preserve identity in this experiment. Multiple active instances
of the same original trip on overlapping dates, midnight-spanning sampling
windows, broader feed periods, DST transitions and the general source-time range
still need separate coverage. The artificial-cost native pass does not validate
normal Python itinerary dates, waiting times, walking legs or production routing.
Keep PR #5 in draft while those boundaries are addressed.

The separate [Python itinerary integration](commute_python_itinerary_projection.md)
now passes the existing **twelve-case, two-stop** service-day fixture on Linux and Windows,
with **326 complete serialized itineraries** and the existing walking checks.
It aligns the Python timestamp base and native projected offsets, retains the
original civil query, and checks dates, chronology, waits and duration accounting.
Trip/service-date identity is explicitly inferred from a unique match to the
independently validated native timetable because the serializer does not emit
those fields. This has its own retained evidence; it does not broaden the
twenty-case native checkpoint above. The
[full Windows itinerary review](commute_python_itinerary_projection.md#full-windows-report-review)
at `0eb3610` reproduces the pass, with matching 24 execution-source and five
staged-input fingerprints, complete calendars/catalogs and all derived
diagnostics. Returned fields and geometry agree except negligible BUS-distance
rounding; the remaining differences concern runtime and execution metadata.
That serialized checkpoint needs no repeat run or environment reinstall.
The [source review](commute_service_day_selection_review.md)
explains the one-day timestamp error that changing only native request fields
can introduce.

The separate [three-stop Python transfer experiment](commute_python_transfer_itinerary.md)
now passes **8/8 cases on Linux and Windows**, retaining **76 complete four-leg itineraries**,
**304 legs** and **32 WALK controls**. Its own topology guard and actual
five-minute endpoint searches support independently checked access/egress,
ordered rides, civil chronology, original service-date bindings and full
duration accounting. It uses unchanged native transfer lists and a same-stop B
connection with zero physical transfer walking. The short street probe through
B does not validate a nonzero station or platform transfer. The
[full Windows review](commute_python_transfer_itinerary.md#full-windows-report-review)
at `1674d2f` reproduces its complete pass and all derived diagnostics, with
matching 30 source and 19 input fingerprints. Every returned query field and
geometry matches except negligible rounding in 152 BUS distances; 14 other
differences concern runtime and execution metadata.

All 24 execution sources of this twenty-case native checkpoint remain unchanged;
its earlier accepted Linux/Windows reports retain their original scope. The
completed Windows checkpoints need no repeat run or environment reinstall.
The separate [four-stop walking-transfer baseline](commute_python_interstop_transfer.md)
now preserves those fixtures and guards while recording native acceptance 8/8
and Python acceptance 6/8 on Linux and Windows. Both feasible positives expose inconsistent
serialized transfer waits and insufficient displayed boarding slack; all six
negative controls stay empty. Its [full Windows review](commute_python_interstop_transfer.md#full-windows-report-review)
reproduces all 304 findings and derived diagnostics at `926e484`, with matching
35 source and 19 input hashes. Native observations, geometry and clocks match;
only negligible BUS-distance rounding and runtime metadata differ. The failed
baseline remains retained. The separate
[transfer-chronology correction](commute_python_interstop_chronology.md) passes
all eight native and corrected Python cases on Linux and Windows.
The [Windows correction review](commute_python_interstop_chronology.md#full-windows-report-review)
verified all 76 options, unchanged native observations and all 304 original
failures. The [boarding boundary experiment](commute_boarding_boundary.md)
passed all six Linux cases, including the expected refusal of connections
with exactly 60 seconds after the walk. Windows verification of those cases,
production routing and general date and DST handling remain open.

## Windows verification

The full Windows report has been reviewed successfully; no repeat run is needed.
The command below remains available for reproducibility with the existing routing
environment and reviewed JAR. Run from **Windows CMD** after updating the feature
branch:

```bat
cd /d "D:\My project\homereach_melbourne"
git switch feat/commute-location-review
git pull --ff-only origin feat/commute-location-review
git log -1 --oneline
set "HOMEREACH_PROJECTION_REPORT=D:\homereach-conda\tmp\routing-projection-%RANDOM%-%RANDOM%.json"
conda run --no-capture-output --prefix "D:\homereach-conda\envs\homereach-routing" python -B scripts/run_routing_service_day_projection_test.py --jar "D:\homereach-conda\r5-engine\r5-v7.5.1-r5py-all.jar" --work-root "D:\homereach-conda\tmp" --json > "%HOMEREACH_PROJECTION_REPORT%"
echo Exit code: %ERRORLEVEL%
echo Report saved at: "%HOMEREACH_PROJECTION_REPORT%"
conda run --no-capture-output --prefix "D:\homereach-conda\envs\homereach-routing" python -B -c "import json,sys; r=json.load(open(sys.argv[1],encoding='utf-8')); print('Overall:',r['status']); print('Cases passed:',r.get('cases_passed')); print('Transfer cases:',r.get('transfer_cases_passed')); print('Service-day cases:',r.get('service_day_cases_passed')); [print(c['id'],c['status'],'paths=',c['native_paths_checked']) for c in r.get('case_diagnostics',[])]; print('Projection fingerprints:',r.get('projection_input_fingerprints_verified')); print('Inputs unchanged:',r.get('protected_inputs_unchanged')); print('Temporary workspace removed:',r.get('temporary_workspace_removed')); print('Problems:',r.get('problems',[]))" "%HOMEREACH_PROJECTION_REPORT%"
```

Both retained candidates exit **0**, with `20` total cases passed, `8` transfer
cases, `12` service-day cases, verified projection fingerprints, unchanged
protected inputs and successful cleanup. A future rerun should retain its full
JSON for comparison; a terminal summary alone is not the complete evidence.
