# Transfers with different final walking distances

**Linux and Windows now pass all six cases, retaining 780 complete candidate
journeys and selecting the same 228 destination arrivals.**

This synthetic experiment combines the complete two-bus candidate set with
two different terminal stops. A bus that reaches its terminal later can still
reach the passenger's destination earlier after the final walk is included.

[Linux observations](evidence/routing_transfer_final_walk_linux_2026-12-17.json) ·
[Windows observations](evidence/routing_transfer_final_walk_windows_2026-12-17.json) ·
[Windows checkpoint review](evidence/routing_transfer_final_walk_windows_checkpoint_2026-12-17.json) ·
[Complete platform comparison](evidence/routing_transfer_final_walk_platform_comparison_2026-12-17.json) ·
[Original Linux review](evidence/routing_transfer_final_walk_review_2026-12-17.json)

## The bounded question

The previous transfer experiment gave every onward bus the same terminal
and final walk. This experiment adds stop D to the same fictional street
grid. The first onward bus ends at D; the second continues to C. The three
destinations lie between D and C, a few metres apart. Their real street
walking paths make the later bus one second slower, tied, or one second
faster at the destination.

| Leg | Departure | Arrival | Stops |
|---|---|---|---|
| Early feeder | 01:04:00 | 01:09:59 | A to B_IN |
| Late feeder | 01:05:00 | 01:10:00 | A to B_IN |
| Physical transfer walk | After feeder arrival | 667 seconds later | B_IN to B_OUT |
| First onward bus | 01:22:08 | 01:27:08 | B_OUT to D |
| Second onward bus | 01:23:07 | 01:28:08 | B_OUT to C |

The access walk takes 12 seconds. Each boarding requires **more than 60
seconds** after the preceding physical walk finishes. The final walk starts
after the same explicit 60-second padding used by the accepted itinerary
experiments. All displayed clock times are civil times on 14 October 2026.

The request allows 40 minutes in total and 20 minutes of walking. The
endpoint searches are separately limited to 300 seconds for access and
420 seconds for egress. These bounds reach only A from the origin and only
C and D from the destination. They include the physical transfer and longer
final walks. The complete source-date ledger covers the enlarged horizon
through 01:46:00, including the six-minute departure window.

## Measured destination choices

The walking speed is one metre per second. R5's street lengths are recorded
in millimetres and the itinerary uses whole-second walking durations. The
full walking geometry and distance are retained for every option.

| Destination longitude | Walk from D | Walk from C | Finish via D | Finish via C | Selected onward bus |
|---:|---:|---:|---|---|---|
| 0.027266 | 363 s | 304 s | 01:34:11 | 01:34:12 | First bus to D |
| 0.027270 | 364 s | 304 s | 01:34:12 | 01:34:12 | First bus to D, by the boarding-time tie break |
| 0.027275 | 364 s | 303 s | 01:34:12 | 01:34:11 | Second bus to C |

At the last destination, the second bus reaches its stop 60 seconds later
but its walk is 61 seconds shorter. Selecting by terminal arrival alone
would therefore finish one second late. This occurs in 76 reachable
departure samples across the two service calendars. The middle destination
produces 76 ties, all resolved by the documented deterministic order.

The ranking is destination arrival, first boarding, onward boarding and
the two scoped trip IDs. Native provenance does not receive ranking
priority. The selected reference identifies a complete five-leg itinerary:
access walk, feeder, transfer walk, onward bus and final walk.

## Coverage and native provenance

The same six-minute window is observed at 60 native departure samples for
each of the six queries. Two calendars distinguish a feeder operating after
midnight on the previous service date from a feeder on the same civil
service date. Both retain their original date identities after projection.

| Observation | Per query | All six queries |
|---|---:|---:|
| Departure samples | 60 | 360 |
| Native paths captured | 76 | 456 |
| Feasible two-bus candidates | 130 | 780 |
| Additional timetable pairs | 54 | 324 |
| Serialized candidate legs | 650 | 3,900 |
| Selected journeys | 38 | 228 |
| Explicit empty decisions | 22 | 132 |

For each query, 27 samples can board either feeder and have four pairs;
11 can board only the later feeder and have two pairs. The remaining 22
cannot board either feeder. R5 returns two native paths for each reachable
sample, one to each terminal. Each path keeps its actual index and dated
trip identity. Reversing their list changes only those reference indexes.

Every selected winner in this run is among the captured native paths. The
324 extra pairs preserve the other feasible feeder combinations. The
experiment establishes complete enumeration, correct final-walk selection
and support for multiple native paths per sampled departure.

There are two native networks, six native transit searches and 30
independent walking controls. The worker reads no single-service controls,
creates no alternative timetable copies and performs no fallback transit
searches. It constructs trips directly from the captured schedules and
cached walking paths without calling the upstream `transit_paths` property.

## Verification and reproducibility

The [fixture](../scripts/routing_transfer_final_walk_fixture.py) stages two
original feeds, two projected feeds and their canonical sidecar. The
[runner](../scripts/run_routing_transfer_final_walk_test.py) binds them to
the pinned R5 JAR and street input, giving seven staged-input hashes.
Its 83 execution-source hashes include all 77 historical sources unchanged.

The [independent oracle](../scripts/routing_transfer_final_walk_oracle.py)
reconstructs the original calendars and all active and inactive service-date
instances without importing the new fixture, adapter or worker. It validates
every native chain, candidate leg, geometry, boarding, wait, final walk,
explicit padding interval and selection. The oracle derives its summary
counts from these observations instead of trusting a previous verdict.

The separate five-stop index scope checks the complete graph: 54 vertices,
178 directed edges, 84 street pairs and five zero-length transit connectors.
It restores the original index even when routing raises. The graph, native
catalog and street transfers must stay unchanged. Each passenger also
records the actual access/egress bounds, native walking limits, request
clocks and cached endpoint paths before and after routing.

The regression tests cover strict boarding boundaries, journey and walking
limits for each terminal, inactive services, missing paths, multiple native
chains, order independence, input tampering, independent validator faults,
process failure and temporary-workspace cleanup. The original Linux review
records the fresh native run and complete suite. The separate Windows
checkpoint review completes the platform comparison and authenticated
SonarCloud triage; the original prepublication review remains unchanged.

The final Linux command passed in 11.359 seconds. All **176 new focused
tests** passed, followed by the complete suite: **4,840 passed in 143.84
seconds**, with no failures or skips. Python compilation, the offline wheel
build and dependency consistency checks also passed. Clearing all 13 derived
report fields and replaying the validator reproduced the complete parsed
report exactly. The original 4,806,091-byte JSON is retained unchanged, with
SHA-256 `0dbcceb404da57a8aae0638fc8828347786593d7a47d5f850649efb1c44beef5`.

The expected service-date warning is retained. The source feed is projected
onto 13 October while the initial civil request is on 14 October; the
request is then aligned to the extended-hour axis. The validator checks
both calendars and the entire alignment instead of suppressing the warning.

## Windows verification

The complete Windows report supplied on **17 December 2026** passes review
against the execution sources at commit `75e7664a`. **No repeat Windows run
or environment reinstall is required.**

The original JSON is preserved byte for byte: **4,973,707 bytes**, including
167,949 CRLF line endings, with SHA-256
`2c370c15b10a7e0801b7c1fc478555be545a2288ab93c14e7c4e295e3422a306`.
All 83 source fingerprints match both the committed sources and the Linux
report. The two original feeds, two projected feeds and calendar sidecar
were independently regenerated; their hashes, the verified JAR and the
street fixture match all seven recorded input fingerprints.

All 13 derived fields were removed before replaying the independent oracle.
It reproduced the entire parsed Windows report exactly. The parent source
and input checks also passed after clearing their verification flags. Each
platform records six passing cases, 360 departure samples, 456 native paths,
780 candidates, 3,900 legs, 324 additional timetable pairs, 228 selections,
132 empty decisions, 76 destination ties and 76 one-second improvements over
ranking by terminal arrival alone.

The complete recursive comparison checks 113,318 leaf pairs. It finds exactly
**1,576 differences**: 1,560 BUS distance values and 16 runtime or timestamp
fields. The maximum bus-distance difference is
`1.1641532182693481e-10` metres, below the existing `1e-6` metre tolerance.
All 2,340 walking legs, native paths, candidate identities, selected journeys,
clock values, graph observations, geometries and service-date ledgers agree
exactly. No other numerical differences are normalized or ignored.

The report records Python 3.12.16, r5py 1.1.7, Java 21.0.10 and a 50.25-second
run. Linux records 11.359 seconds in a different environment; these timings
are not a controlled performance comparison. The early runtime inventory is
a prerequisites snapshot. Its engine-not-started fields precede the later
engine section and native observations, which record the running JVM.

Only the JSON was supplied for this checkpoint. The review does not assert
an observed Windows terminal exit code or a clean original Windows checkout.
The source hashes establish execution-source identity. Workspace removal and
protected-input preservation are recorded by the parent runner; the review
does not recreate or directly inspect the removed Windows workspace.

## Quality checks after publication

The [GitHub Actions job for runtime commit `75e7664a`](https://github.com/HeomapTV123/homereach-melbourne/actions/runs/50097580424/job/154460243319)
passed all **4,840 tests in 114.07 seconds**. After authenticated review of
the three historical findings, the [SonarCloud check on that same commit](https://github.com/HeomapTV123/homereach-melbourne/runs/154461092067)
also passes. Reliability, security and maintainability are A; the public gate
API reports 2.5% new duplicated lines against a 3% limit. The automatic
analysis does not report measured test coverage.

The [triage record](commute_test_scaffolding.md#completed-reliability-review)
explains why the findings are false positives. Resolving them changed issue
statuses only. The 83 runtime sources, quality thresholds and rule settings
are retained. These observations refer to the runtime commit; the subsequent
evidence-publication commit receives its own CI and analysis checks.

## Reproducing the Windows check

The following commands are retained for reproducibility. The accepted upload
already completes this check. Use the existing routing environment and JAR
in Anaconda Prompt; no reinstall is required.

```bat
cd /d "D:\My project\homereach_melbourne"
git switch feat/commute-location-review
git pull --ff-only origin feat/commute-location-review
git log -1 --oneline
git status --short --branch
```

After a successful pull, run each following line separately.

```bat
set "HR=D:\homereach-conda"
set "FINAL_WALK=%HR%\tmp\routing-transfer-final-walk-%RANDOM%-%RANDOM%.json"
conda run --no-capture-output --prefix "%HR%\envs\homereach-routing" python -B scripts/run_routing_transfer_final_walk_test.py --jar "%HR%\r5-engine\r5-v7.5.1-r5py-all.jar" --work-root "%HR%\tmp" --json > "%FINAL_WALK%"
echo Transfer final walk exit code %ERRORLEVEL%
echo %FINAL_WALK%
explorer /select,"%FINAL_WALK%"
```

Exit code 0 means passed, 1 means failed and 2 means blocked. Preserve the
original JSON and terminal output. Expected totals are six cases, 780
candidates, 3,900 legs, 456 native options, 324 added pairs, 228 selected
journeys, 132 empty decisions, 76 destination ties and 76 cases where
ranking by stop arrival alone would lose one second.

## Scope and remaining work

This is a fictional five-stop, one-transfer experiment with two scheduled
trips per corridor and a fixed non-DST date range. It does not establish
general network coverage, frequency-service support or arbitrary transfer
counts. Real Melbourne datasets are not read and real Melbourne journeys
are not computed. `routing_ready=false` and `production_correction=false`
remain in force; PR #5 remains draft and unmerged.

The next bounded question is how a direct bus competes with a complete
one-transfer journey in the same fictional query. That experiment should
define a tie policy across different ride counts before implementation and
check both three-leg and five-leg itineraries. The present checkpoint does
not yet establish that combined choice.
