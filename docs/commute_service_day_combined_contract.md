# Combined service-day transfer: regression contract

## Decision and evidence boundary

This contract is exercised by the preserved failing
[three-stop native transfer baseline](commute_service_day_transfer_check.md) and
a separate [bounded service-instance projection](commute_service_instance_projection.md).
The baseline preserves the original dates and clocks. The candidate explicitly
creates temporary projected schedules, retains the original service-date mapping,
and recovers one native mixed-day transfer. Its Linux and fully reviewed Windows
runs also preserve the other seven transfer cases and the twelve original
timetable/calendar expectations under an artificial endpoint-cost model. All
20 native case records, nine projection ledgers and source/input fingerprints
match across platforms. The broader integration requirements below remain open.

The separate [two-stop Python itinerary experiment](commute_python_itinerary_projection.md)
now passes all twelve cases on Linux and Windows, retaining actual walking geometry and
duration checks, civil timestamps, waits and complete duration accounting.
Its 326 serialized itineraries have explicitly inferred original trip/date
bindings to an independently validated native timetable. The
[full Windows review](commute_python_itinerary_projection.md#full-windows-report-review)
at `0eb3610` reproduces the complete pass with matching source/input fingerprints
and all derived diagnostics. Every returned query field and geometry agrees
except negligible BUS-distance rounding; runtime and execution metadata also
differ. The completed checkpoint needs no native rerun or environment reinstall.

The separate [three-stop Python transfer experiment](commute_python_transfer_itinerary.md)
now passes all eight cases on Linux and Windows through actual Python serialization and
bounded street searches. It retains 76 complete WALK/BUS/BUS/WALK itineraries,
304 legs and 32 independent walking controls. Both buses connect at the same
physical B stop, so physical transfer walking is zero; a separate street probe
through B checks the street path only. Its
[full Windows review](commute_python_transfer_itinerary.md#full-windows-report-review)
at `1674d2f` replays the complete pass and all diagnostics, with matching
30 execution-source and 19 staged-input fingerprints. All returned query fields
and geometry match except negligible rounding in 152 BUS distances; 14 other
differences concern runtime and execution metadata. No repeat run is needed.

The [paired anchor probe](commute_service_day_anchor_probe.md) passes on Linux
and in the fully reviewed Windows report at `c8f8130`. All seven pairs, 840
samples, 190 native paths and 570 state snapshots match; source/input hashes and
validator replay agree. Runtime versions and execution metadata differ. The
original service-day compatibility baseline remains failed and `routing_ready`
remains `false`.

The discriminating test requires both service dates in one continuous journey.
Selecting yesterday recovers the extended-time trips but loses the current-day
control. Joining completed answers from separate single-date searches does not
construct a transfer between those searches.

## Minimal discriminating timetable

Create a distinct fictional fixture with stops A, B and C. Use the same fixed
non-DST dates and `Australia/Melbourne` timezone as the anchor experiment. Query
from A to C on Wednesday 2026-10-14 shortly before 01:05, with sufficient access
time for the first ride. Retain a bounded sampling window and all sample keys.

| Ride | Service instance | Original timetable | Independent expected civil interval |
|---|---|---|---|
| A to B | Tuesday 2026-10-13 | 25:05:00 to 25:10:00 | Wednesday 2026-10-14 01:05 to 01:10 |
| B to C | Wednesday 2026-10-14 | 01:15:00 to 01:20:00 | Wednesday 2026-10-14 01:15 to 01:20 |

The intended path has two five-minute rides and a five-minute scheduled gap at
B. This is not a claimed total door-to-door duration: access, transfer rules and
egress must be specified and checked separately. Preserve each trip's original
service date and timetable seconds alongside any explicitly derived civil time.
The [GTFS Schedule reference](https://gtfs.org/documentation/schedule/reference/#stop_timestxt)
defines times beyond 24:00:00 within a service day; the fixed-date example above
does not establish a general DST conversion policy.

## Required controls and assertions

| Case | Required assertion |
|---|---|
| Mixed-service-day positive | One native path contains A-to-B and B-to-C in order, with their different original service dates, correct trip/stop identities and expected civil clocks. |
| Same-day transfer control | The same physical two-ride layout and civil timetable succeeds with both rides attached to Wednesday. This isolates ordinary transfer support from service-day handling. |
| Mixed-day removal of first ride | A Tuesday calendar exception removes A-to-B; the required two-bus chain must be absent. |
| Mixed-day removal of second ride | A Wednesday calendar exception removes B-to-C; the required two-bus chain must be absent. |
| Mixed-day impossible connection | B-to-C departs before A-to-B arrives; the required chain must be absent. |
| Same-day removal of first ride | A Wednesday calendar exception removes A-to-B from the otherwise working transfer; the required chain must be absent. |
| Same-day removal of second ride | A Wednesday calendar exception removes B-to-C from the otherwise working transfer; the required chain must be absent. |
| Same-day impossible connection | Both Wednesday services are active, but B-to-C departs before A-to-B arrives; the required chain must be absent. |

The three same-day negative cases make the controls informative even while the
mixed-day positive fails. Each case has its own GTFS archive and fresh network,
so the same-day control cannot contribute an alternative trip to the mixed-day
case.

Declare expected calendars, original service-instance identities, timetable
values and civil timestamps independently of returned engine results and of the
fixture generator. Check each native state and the complete ordered chain.
Explicitly specify transfer walking/slack rules, and verify that the positive
case has enough time under them. A walking shortcut or one-bus result cannot
satisfy the required two-bus positive assertion. For negative cases, distinguish
absence of the required chain from absence of every possible journey.

Retain the actual sampled offsets, native paths and query errors. Report observed
path counts without requiring the earlier probe's count of 38 or claiming full
departure coverage. A positive must recover a feasible declared journey; empty
output cannot count as success. The same-day control must pass before attributing
a missing mixed-day path to date selection.

## Fixture and implementation constraints

The current [service-day fixture](../scripts/routing_service_day_fixture.py),
[anchor validator](../scripts/routing_service_day_anchor.py),
[worker](../scripts/_routing_service_day_anchor_worker.py) and
[street-index correction](../scripts/routing_street_index_correction.py) are
deliberately bounded to two stops and one ride. Preserve those fixtures,
fingerprints and guards. Increasing the ride limit alone does not supply a
reviewed third stop, its connector or a transfer oracle.

The preserved native baseline selects the explicitly transit-only boundary:
artificial access to A and egress from C each cost twelve seconds; no other stop
is present in those maps. Interstop street transfers are temporarily replaced
with empty lists, with before/during/after snapshots and restoration checks.
The same-stop transfer at B remains available. Each boarding must satisfy the
pinned native rule `departure > preceding arrival + 60 seconds`.

The reviewed fictional street file still supports network construction, but this
experiment does not validate its three-stop walking linkage, geometry, walking
duration or public station access. Existing walking corrections are not enabled.
The native transit algorithm is unchanged; the deliberately altered transfer
table is an explicit fixture-model assumption, not a service-day repair.

Inspect native state chains before testing normal Python itinerary serialization.
The [source review](commute_service_day_selection_review.md) identifies a separate
midnight-base risk in serialization. A native search pass must not be promoted
to an end-to-end itinerary pass until returned dates, chronology, waits, transfer
durations and walking legs have independent checks.

## Later integration acceptance

The minimal fixture is a discriminating regression, not the complete production
contract. A general integration must also preserve the original twelve-case
expectations and cover overlapping service instances, midnight-spanning query
windows, calendar exceptions on both dates, date/DST boundaries and the full
source time range. Preserve the frozen source GTFS and its audited fingerprints.

Keep the work in the draft feature PR. The fixed-date native projection and
separate two-stop Python itinerary experiment are bounded prototypes. General
combined-service-day integration and real Melbourne routing remain separate
acceptance steps.

The new three-stop serialized experiment defines separate acceptance for the
fixed 52-vertex/174-directed-edge graph, actual access and egress paths, direct
walking and a short walking probe through B. It bounds the upstream endpoint
searches to 300 seconds, preserves native transfer lists and checks both
ordered rides, inferred original service-date identities, civil timestamps,
waits and complete duration accounting. The same-stop B connection requires no
physical transfer walk. Nonzero transfer geometry, station access and platform
connections remain outside this fixture's acceptance.

The separate [four-stop walking-transfer baseline](commute_python_interstop_transfer.md)
now retains complete Linux and Windows native/Python observations with two distinct B
stops. Native acceptance is 8/8; Python acceptance is 6/8 because both feasible
positives violate transfer chronology and strict boarding slack. The native
666-second transfer and rerouted 667-second WALK are checked independently;
their generated costs are never injected or replaced. A negative control with a
120-second positive connection gap proves that departing after the first bus arrives is
insufficient when walking is required. Raw aggregate travel plus waits balances
despite per-leg contradictions, so totals alone cannot establish acceptance.

The [full Windows review](commute_python_interstop_transfer.md#full-windows-report-review)
reproduces all native cases, derived diagnostics and 304 problems at `926e484`.
All 35 source and 19 input hashes match. Raw observations agree except negligible
rounding in 152 BUS distances; 14 other differences concern runtime/execution
metadata. The separate [transfer-chronology correction](commute_python_interstop_chronology.md)
passes all eight native and corrected Python cases on Linux and Windows.
Both runs preserve 76 options and the original native observations and
reproduce all 304 original failures. The [Windows correction review](commute_python_interstop_chronology.md#full-windows-report-review)
confirms a physical boarding gap and reported wait of 113 seconds and a
separate 60-second final egress allowance. The independent
[boarding boundary experiment](commute_boarding_boundary.md) passed six Linux
cases at physical gaps of 59, 60 and 61 seconds. At equality R5 returned paths
and the physical check rejected each one. Windows verification of the six cases
is pending. The accepted two-stop, same-stop three-stop and twenty-case native
fixtures and both four-stop reports remain frozen. PR #5 stays
draft, with both readiness flags `false`. Broader source periods, overlapping
instances, midnight-spanning windows, disconnected streets and DST need further
contracts.
