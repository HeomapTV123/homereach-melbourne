# Four-stop Python walking-transfer baseline

## Result and boundary

The separate Linux experiment on **9 December 2026** records a **failed Python
compatibility baseline**. Native routing satisfies all eight fictional cases:
both feasible journeys exist and all six calendar/connection controls stay
empty. The unchanged Python serializer returns the feasible journeys, but their
transfer timestamps, waits and boarding slack are inconsistent. Those two cases
remain failed. The failure is retained as evidence; no rows are repaired or
removed to produce a pass.

The [raw Linux report](evidence/routing_python_interstop_transfer_linux_2026-12-09.json)
contains the complete native states, Python rows and execution audits. The
[review record](evidence/routing_python_interstop_transfer_review_2026-12-09.json)
records independent replay, source/input preservation and automated validation.
**Windows comparison is pending.** The expected diagnostic exit code for the
observed baseline is **1**, with native acceptance **8/8** and Python acceptance
**6/8**. A green automated test suite verifies that this defect is detected; it
does not make the compatibility experiment pass.

This follows the completed [three-stop Windows checkpoint](commute_python_transfer_itinerary.md),
whose connection uses the same physical stop B. The new experiment has distinct
arrival and departure stops and an actual street walk between them. All older
two-stop, three-stop and twenty-case native execution sources, fixtures, raw
reports and acceptance guards remain unchanged. PR #5 stays draft and unmerged;
`routing_ready=false` and `production_correction=false` remain in effect.

## Fixed fictional network

```mermaid
flowchart LR
    A["A"] -->|"Bus AB"| BI["B_in"]
    BI -->|"Street walk"| BO["B_out"]
    BO -->|"Bus BC"| C["C"]
```

The fixture uses the committed fictional street grid near zero longitude and
latitude. None of these coordinates or timetable entries represents a Melbourne
journey. The XML is independently checked against SHA-256
`d6244955cb3a5e85fce78833749350bce47cf657b963374c74eb23ab78c64f3c`.

| Point | Longitude | Latitude | Role |
|---|---:|---:|---|
| Origin | 0.0061 | 0.018 | Short walk to A |
| `INTERSTOP_A` | 0.006 | 0.018 | Board first bus |
| `INTERSTOP_B_IN` | 0.012 | 0.018 | Alight first bus |
| `INTERSTOP_B_OUT` | 0.018 | 0.018 | Board second bus after walking |
| `INTERSTOP_C` | 0.030 | 0.018 | Alight second bus |
| Destination | 0.0299 | 0.018 | Short walk from C |

All four stops lie on original grid nodes. The loaded graph has **53 vertices,
176 directed edges, 84 street-edge pairs and four zero-length connector pairs**.
A separate guard checks every vertex, stop identity, connector, paired edge,
walking permission and forward geometry before replacing only the derived
spatial index. The graph fingerprint is checked again after restoring that
index. The older 51/172 and 52/174 guards still reject this graph.

The new `routing_interstop_transfer_fixture.py` owns eight exact source-table
manifest pins. It does not add entries to the older projector's whitelist. It
reuses deterministic calendar/clock/CSV/ZIP helpers only after checking their
fixed axis and verifying the new source bytes. Each source and projected ZIP is
written exclusively into the disposable workspace. The complete sidecar retains
active and excluded calendar decisions and original trip/service-date identities.

## Dates, walking limits and case design

The civil query is **14 October 2026 at 01:00**, with a six-minute departure
window. Original service dates span 12–15 October at a constant **UTC+11**,
with no daylight-saving transition. Daylight saving is active on these dates.
The temporary schedules are projected to **13 October at midnight**, so the
native query spans seconds **90000–90360**. Python and native request clocks are
aligned together. Maximum journey time is 30 minutes, maximum rides is two,
and walking speed is 1 metre per second.

The inherited machine scope label `fixed_non_dst_fixture_dates` is retained for
compatibility; its bounded guarantee here is a constant offset without a DST
transition, rather than dates in standard time.

The requested walking allowance is **15 minutes**, covering the real transfer.
Actual access and egress searches are separately bounded to **300 seconds**.
The existing guarded endpoint-search implementation is reused intact, including
its audit name `r5py-three-stop-endpoint-walk-bounds`; that name identifies the
implementation, while the separately checked graph has four stops. The observed
cached maps contain only **A for access** and **C for egress**, at **12 seconds
each**. These are computed street paths, not supplied constants. Consequently
an endpoint walk cannot bypass either required bus in this experiment.

The first bus runs **01:05–01:10** on the civil Wednesday. In mixed-day cases it
belongs to Tuesday service and has original GTFS times **25:05–25:10**. In
same-day cases it belongs to Wednesday service with times **01:05–01:10**. The
second bus belongs to Wednesday service. Its feasible timetable is
**01:23–01:28**. The too-short control uses **01:12–01:17**: it departs after the
first bus arrives, but its 120-second gap cannot cover the physical walk and
strict boarding slack.

| Case | Native acceptance | Python acceptance | Returned options |
|---|---|---|---:|
| `mixed_day_transfer` | Passed | Failed transfer chronology | 38 |
| `same_day_transfer` | Passed | Failed transfer chronology | 38 |
| `mixed_remove_first` | Passed, empty | Passed, empty | 0 |
| `mixed_remove_second` | Passed, empty | Passed, empty | 0 |
| `mixed_too_short_walk` | Passed, empty | Passed, empty | 0 |
| `same_day_remove_first` | Passed, empty | Passed, empty | 0 |
| `same_day_remove_second` | Passed, empty | Passed, empty | 0 |
| `same_day_too_short_walk` | Passed, empty | Passed, empty | 0 |

Each network retains 60 native departure samples. Together the positives retain
**76 native paths** and **76 complete Python options**, comprising **380 legs**:
152 BUS legs and 228 WALK legs. The observed option count is comparison data,
not a replacement for per-path validation.

## Native transfer generation and independent walking checks

The pinned network constructor associates transit stops with streets, builds
edge lists and transit indexes, and runs native `TransferFinder` in `OSM_ONLY`
mode. This happens before the scoped endpoint spatial-index replacement.
Transfer generation routes from linked integer stop vertices; the resulting
transfer lists are captured before and after the experiment and never replaced.
No artificial native transfer distances, access maps or egress maps are used.

The pinned native search cutoff is **1000 metres** and it keeps the closest
reachable stop for each target pattern. Therefore the recorded inventory also
contains relevant A–B_in connections, not just B_in–B_out; removal cases have
different generated inventories because their target patterns differ. The
independent oracle checks those complete inventories against the active
patterns and fictional street geometry.

The native B_in–B_out transfer is **666799 millimetres**. Native routing converts
that distance to **666 seconds** by integer division at 1 metre per second.
The independent point-to-point street query and the serialized transfer walk
both report **667 seconds** and **667.059 metres**. These are separately
recorded observations with a small, bounded difference; neither is overwritten
to agree with the other.

Four independent WALK controls run on each network, for **32 controls** overall:

| Control | Duration, seconds | Distance, metres |
|---|---:|---:|
| Origin to destination | 2645 | 2644.836 |
| Origin to A | 11 | 11.230 |
| B_in to B_out | 667 | 667.059 |
| C to destination | 11 | 11.384 |

These controls use a 90-minute walking allowance. Actual transit endpoint paths
remain the separately captured 12-second cached paths; their duration,
distance and geometry must match the serialized endpoint legs exactly. The
oracle derives reference paths from the pinned XML and checks forward endpoints,
street coverage, distance and duration independently. WALK tolerances remain
2 metres or 0.2% of reference length, whichever is larger. BUS distance tolerance
remains 2 metres or 0.5%, accounting for the pinned serializer's projected-CRS
distance calculation. The accepted fixture tolerance does not excuse incorrect
timestamps, waits or boarding slack.

Native transfer routing does not apply `maxWalkTime` in `doTransfers`, and the
Python transfer-path helper does not pass that allowance as a street-search
limit. This fixture's actual transfer and total walking are checked against the
declared allowance independently: Python walking totals **691 seconds**
(12 + 667 + 12), within the 900-second request. The result does not establish general engine
enforcement of a user-selected walking limit.

## Observed Python chronology defect

The native positive path is feasible: the first bus arrives at **01:10:00**,
the native transfer reaches B_out at **01:21:06**, and the second bus departs at
**01:23:00**. Its native boarding gap is **114 seconds**, above the strict
60-second slack. The independent 667-second physical walk also fits the
780-second connection when begun at the first bus's arrival.

The unchanged Python serializer produces this different chronology in every
positive option:

| Event or field | Observed value | Consequence |
|---|---|---|
| First bus arrives | 01:10:00 | Transfer start reference |
| Transfer WALK departs | 01:11:00 | Adds 60 seconds before walking |
| Transfer WALK duration | 667 seconds | Arrives at 01:22:07 |
| Transfer WALK reported wait | 59 seconds | Differs from its 60-second chronological gap |
| Second bus departs | 01:23:00 | Only 53 seconds after the displayed walk ends |
| Second bus reported wait | 114 seconds | Exceeds the displayed gap by 61 seconds |
| Egress WALK departs | 01:29:00 | Adds 60 seconds after the 01:28 bus arrival; wait field is zero |

The pinned `TripPlanner` source explains these values. Let `a` be first-bus
arrival, `d` the native transfer duration, `w` the rerouted Python WALK duration,
and `b` the second-bus departure. It sets transfer departure to `a + 60`, transfer
wait to `d - w + 60`, and next-bus wait to `b - (a + d)`. Here `d=666` and
`w=667`, giving a transfer wait of 59 seconds and a bus wait of 114 seconds,
although the displayed gap before the bus is only 53 seconds.

The raw sum of travel durations and returned waits happens to equal total
elapsed time. That aggregate equality hides compensating errors: the extra
minute allocated between transfer-related waits offsets the unreported egress
minute. Accounting for the separate 60-second egress pad in addition to these
raw reported waits overcounts elapsed time by 60 seconds. The conservation
equation remains valid when waits match their chronological gaps; these raw
fields do not meet that premise. Acceptance therefore
checks each chronological boundary, strict boarding slack and explicit padding,
as well as whole-journey accounting. This baseline fails those checks even when
an aggregate total appears plausible.

The worker retains the upstream source hashes for `trip_planner.py` and the
previously exercised serializers, and separately pins `transfer_leg.py`,
`direct_leg.py` and `transport_network.py`. It verifies the relevant live method
and class bindings before use. `TransferLeg` inherits its geometry and duration
extraction from `DirectLeg`; no returned field is repaired by this experiment.

## Evidence and validation

The launcher fingerprints **35 execution sources** and **19 staged inputs**:
the reviewed JAR, street PBF, eight original GTFS files, eight projected GTFS
files and the complete sidecar. The parent independently binds every returned
projection digest and full ledger to those staged bytes, and every graph audit
to the adapter source. It rejects attempts by child evidence to replace
parent-owned provenance or lifecycle fields.

The retained Linux JSON is **1,243,714 bytes**, SHA-256
`5787f4cf299771823aedcf9a8c15846e21e86f3731b44506cb76301eb76122a8`.
Its **13.602-second** execution is an observed duration, not a performance
benchmark. Git attributes preserve the raw report's exact bytes.

Each native control receives the aligned planner's actual cached endpoint maps.
Its request, costs, active-service bits and all native state chains are captured
without modifying routing. Python then runs its unchanged transit serialization
on the same planner. The oracle separately validates native feasibility and
Python acceptance. Original BUS identity is explicitly inferred from a unique
match to the independently validated native schedule and service-instance
ledger; the serializer itself does not return the original service date.

The retained run verifies unchanged original and staged inputs, restored clock,
endpoint, leg-isolation, origin, geometry and index scopes, and successful
temporary-workspace removal. The review replays the validator after clearing
derived diagnostics and recomputes parent bindings without rerunning the native
engine. Automated tests exercise the failed baseline and corrupted calendars,
paths, chronology, native chains, fingerprints and lifecycle boundaries. Full
suite results and exact artifact hashes are recorded in the review JSON.

The locked Linux CI environment passes **2,520 tests**, including **261 new
tests**: 53 fixture/projection, 46 adapter, 126 oracle and 36 lifecycle/provenance
cases. The full test suite records 50.244 seconds, with no failures, errors or
skips. All 89 Python sources in `src`, `app` and `scripts` compile. These test
counts describe automated regression checks, not a coverage percentage or a
passing native compatibility result.

Two upstream warnings remain visible: the Shapely transform deprecation and
the initial Wednesday GTFS-coverage warning before projected-clock alignment.
The independently checked native catalog, active-service bits and aligned
request snapshots establish the actual routing date. Neither warning is used
to excuse the serialized timing failures.

## Windows comparison

Use the existing routing environment and reviewed JAR. Run these commands in
**Windows CMD** after updating the feature branch:

```bat
cd /d "D:\My project\homereach_melbourne"
git switch feat/commute-location-review
git pull --ff-only origin feat/commute-location-review
git log -1 --oneline
set "HOMEREACH_INTERSTOP_REPORT=D:\homereach-conda\tmp\routing-interstop-%RANDOM%-%RANDOM%.json"
conda run --no-capture-output --prefix "D:\homereach-conda\envs\homereach-routing" python -B scripts/run_routing_interstop_transfer_test.py --jar "D:\homereach-conda\r5-engine\r5-v7.5.1-r5py-all.jar" --work-root "D:\homereach-conda\tmp" --json > "%HOMEREACH_INTERSTOP_REPORT%"
echo Exit code: %ERRORLEVEL%
echo Report saved at: "%HOMEREACH_INTERSTOP_REPORT%"
conda run --no-capture-output --prefix "D:\homereach-conda\envs\homereach-routing" python -B -c "import json,sys; r=json.load(open(sys.argv[1],encoding='utf-8')); print('Overall:',r['status']); print('Native cases passed:',r.get('native_cases_passed')); print('Python cases passed:',r.get('python_cases_passed')); [print(c['id'],'native=',c.get('native_status'),'python=',c.get('python_status'),'itineraries=',c.get('options_checked')) for c in r.get('case_diagnostics',[])]; print('Projection fingerprints:',r.get('projection_input_fingerprints_verified')); print('Adapter fingerprints:',r.get('adapter_source_fingerprints_verified')); print('Inputs unchanged:',r.get('protected_inputs_unchanged')); print('Temporary workspace removed:',r.get('temporary_workspace_removed')); print('Problems:',r.get('problems',[]))" "%HOMEREACH_INTERSTOP_REPORT%"
```

The Linux reference exits **1** with overall `failed`, **8 native cases passed**,
**6 Python cases passed**, both fingerprint checks `True`, unchanged inputs and
successful cleanup. The two positive cases report transfer-chronology problems;
the six negative controls remain empty. Retain the terminal output and the
**complete JSON file** for the Windows review. A matching known failure is useful
cross-platform evidence, but it is not a passing itinerary checkpoint.

## Next development boundary

First compare the complete Windows baseline against these Linux native states,
raw rows, diagnostics and fingerprints. After that comparison, a separately
reviewed experimental correction can address the transfer serializer's civil
chronology, waits, integer rounding and boarding slack. Preserve this failed
baseline and the earlier accepted checkpoints while testing any correction.

This experiment covers only the fixed fictional dates without a DST transition and one street
connection. It does not establish station accessibility, platform interchange,
disconnected-street behavior, arbitrary feed periods, overlapping service
instances, midnight-spanning query windows, DST or real Melbourne routing.
