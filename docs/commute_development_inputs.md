# Inputs for the Footscray–Flinders development journey

## Purpose and current status

The new development-input command connects the existing provisional location
review to the original Melbourne datasets. It verifies the actual source bytes,
resolves the exact GTFS station and platform identities, and prepares complete
temporary inputs for a later native network inspection.

**The Windows source preparation is accepted.** The original uploaded
[Windows report](evidence/routing_development_inputs_windows_2026-12-21.json)
records a pass in 15.313 seconds; the
[independent review](evidence/routing_development_inputs_windows_review_2026-12-21.json)
confirms its source bindings and inventory consistency. The original Melbourne
OSM and GTFS archives remain absent from the implementation workspace, so the
local real-input command still correctly reports `blocked`. The subsequent
[Windows network inspection](commute_development_network.md) built the
Melbourne network and failed its route comparison. No journey was computed.

This follows the accepted [three-ride checkpoint](commute_two_transfers.md).
Its purpose is now real-input integration. It does not extend any fixture-only
walking correction to an arbitrary network or change the application's routing
readiness. PR #5 remains draft and unmerged.

## The input contract

The command reads the existing [development references](../config/routing_development_references.json)
and the [pilot configuration](../config/routing_pilot.json). The latter retains
its null `street_network` and `locations` fields. There is no second editable
routing configuration and no replacement source download.

| Input | Required identity and treatment |
| --- | --- |
| Original Victoria streets | `data/raw/routing/victoria-261001.osm.pbf`, 241,895,835 bytes; SHA-256 `5e775844a1b4424dc3c549e601c4a014f4d2816fe7f0ea3fda7d1b39fb966cc0` |
| Original complete transport archive | `data/raw/transport/gtfs.zip`; SHA-256 `c88af3abcaf0872e45196dcc1d5af9bc20a82c54a00a9dfef46c809ec2e34814`; all eight expected outer members must remain present |
| Source selected for this stage | The entire `2/google_transit.zip` metropolitan-train operational feed, copied without repacking or filtering |
| Development reference manifest | Canonical-LF SHA-256 `ad6a3010f95d2756e6f92c3063a23304a5ba72aad4c68cd15bfa1cd34395a339` |
| Recorded OSM object evidence | The accepted 22-node, seven-way OPL record, with canonical-LF SHA-256 `f12daf766bad7e9d7ced70f2eb02c65f9e7bcaa58f75c782441e428f2a933a87` |
| Historical timetable evidence | The original [Windows timetable report](evidence/routing_timetable_windows_2026-11-22.json), raw SHA-256 `eea15e02ba4b255939a4be7c20954323d43436e629bd53218a4f60bf13a2ab49` |
| Civil context | 13 October 2026, `Australia/Melbourne`; the configured 07:00, 07:30, 08:00 and 08:30 departure anchors are retained as metadata |

The OSM source is dated 1 October 2026. These mixed-vintage inputs remain
separate from the application's 2025Q3 rent snapshot.

### Exact reference and platform identities

| Role | Provisional OSM point | Source GTFS station |
| --- | --- | --- |
| Origin | Footscray McNab Avenue approach, node `2311217158`, latitude `-37.8019695`, longitude `144.9018732` | Feed `2`, `vic:rail:FSY` |
| Destination | Flinders Street lower stair approach, node `591431019`, latitude `-37.8177265`, longitude `144.9671961` | Feed `2`, `vic:rail:FSS` |

Coordinates, observed tags and supporting-way membership must agree with the
accepted OPL record. The destination must remain the first, lower endpoint of
upward stair way `46325052`; its upper endpoint is `13293687371`. The command
does not repeat the original PBF object extraction. A matching full PBF hash
and matching historical OPL record are reported as two separate provenance
checks.

Each GTFS reference must identify its exact station record. The reader retains
all direct boarding-platform children, including blank `location_type` values
that denote boarding stops, and records other declared station descendants.
It validates the stop hierarchy and every required or supplied coordinate,
preserving every original field alongside parsed coordinate values. Unserved platforms remain
in the inventory. Nothing selects a nearest station, substitutes a platform
for an approach point, or infers public access from proximity.

These distinctions follow the [GTFS stop and parent definitions](https://gtfs.org/documentation/schedule/reference/#stopstxt).
The [station access review](commute_station_access_review.md) remains the source
for the provisional interpretation and unresolved barriers, levels and access.

## Complete source preservation and the new inventory

The selected input is a **metropolitan-train source feed**, which also contains
services labelled as replacement buses. It is not filtered to rail routes,
active trips, the morning window, the two stations, or the study LGAs.

The accepted timetable audit records 40,556 source trips and 688,380 stop-time
rows in this feed. On 13 October it found 2,828 active trips and 49,389 active
rows, including 52 trips whose route short name identifies a replacement bus.
That label is recorded separately from each route's original type; it is not
a statement that there are 52 routes or that every labelled service has a
particular mode. The complete source has 2,859 location records and 775
boarding-platform-type records. See the [accepted timetable audit](commute_gtfs_timetable_audit.md).

The new reader inventories:

- Every inner ZIP member in original order, with actual uncompressed bytes,
  SHA-256, CRC32, compression and directory information. Unknown original
  members remain in the staged ZIP and are listed as uninterpreted.
- The selected station, platform and other descendant records, keeping original
  source strings and feed-scoped IDs.
- All source and active trip/route counts and route-type distributions,
  calendar-selected service IDs, and separate replacement-label counts.
- The revised `train_feed.service.route_inventory` preserves every declared
  route ID and type, including declarations with zero trips. Each row counts
  trips across all dates and separately for the selected date. This field
  was added after the accepted input-only report.
- Every train stop-time row, including inactive and extended-time rows. The
  report records all/active clock bounds, passenger-code distributions, and
  selected-platform event/trip membership counts.
- Relevant optional table headers, row counts and nonempty-field counts,
  including shapes, transfers, pathways, levels, frequency service, booking
  rules and location groups. Original permission blanks remain distinguishable
  from absent columns and explicit values.

Optional-feature presence is an inventory, not semantic certification or an
instruction to discard that feature. The next loader must make its support
decisions explicitly. This stage does not infer path accessibility from GTFS
wheelchair flags or certify that a shape describes a usable walking route.

### Reusing the accepted timetable work

The command requires the exact original timetable report and binds it to the
actual archive bytes, service date and existing snapshot contract. It then
reconciles freshly observed source/active rows, defined trips and minimum and
maximum clocks against that report. It does **not** repeat the ordered
chronology audit or claim new validation of every GTFS rule.

The accepted train-feed global maximum is `27:49:00`, or 100,140 service-day
seconds. For these fixed October dates, preceding-service-day events therefore
have a conservative latest civil bound of 03:49, before the morning anchors.
That maximum includes inactive trips; it is not an observed maximum for active
12 October service. This is a useful boundary for designing the first native
train investigation, not proof of engine compatibility. The complete extended
source clocks are retained without service-date projection.

The historical report's configuration hash uses Windows CRLF bytes. The new
command records and protects the actual current pilot and referenced snapshot
paths and raw hashes, without incorrectly comparing today's raw configuration
bytes with the historical Windows configuration hash.

## Temporary preparation and result meanings

The reusable `prepare_development_inputs` context in
[`development_inputs.py`](../src/homereach/routing/development_inputs.py) yields
the full staged PBF and full staged feed ZIP. Both live in a unique temporary
directory outside the data project and the executing checkout. The context
does not retain a cache or a prepared output bundle after exit.

Before staging, both original hashes and the PBF size must match their pins. While
copying the inner feed, the command computes its original member digest, then
checks the completed temporary file against that digest. It never uses archive
member names as extraction destinations. No source file is rewritten.

The yielded report remains provisional. After the consumer finishes, the
context checks staged input bytes, cleans up its workspace, and rechecks all
protected originals, configurations and execution sources. Only successful
completion of those steps produces `development_inputs_verified=true`.
A consumer exception, changed source, unreadable final check or failed cleanup
cannot leave a successful result. Before/after checks are integrity evidence,
not a filesystem lock.

| Exit code | Status | Meaning |
| ---: | --- | --- |
| `0` | `passed` | Input binding, preparation, inventory, preservation and cleanup succeeded. Native routing remains unverified. |
| `2` | `blocked` | A pinned original dataset is absent. No replacement is downloaded. |
| `1` | `failed` or `environment_error` | Present data/configuration failed the contract, a read/copy/cleanup failed, or a required Python dependency is missing. |

Every preparation report retains `routing_ready=false`,
`production_correction=false`, `journeys_computed=0` and
`native_engine_started=false`. If required dependencies are missing before
preparation can start, the CLI returns a separate `environment_error` payload
with routing readiness false and zero journeys. This command uses installed
Python, NumPy and pandas; it needs no JAR, Java, R5py import, Osmium process or
network request.

## Windows source run after publication

Use Anaconda Prompt / CMD and the existing working routing environment. The
original datasets must still be at their documented paths inside the project.
The `%TEMP%` directory supplies temporary staging space and a new output report.
Do not replace a missing original with a newer download under the old filename.

```bat
cd /d "D:\My project\homereach_melbourne"
git switch feat/commute-location-review
git pull --ff-only origin feat/commute-location-review
set "HOMEREACH_ROUTING_ROOT=D:\homereach-conda"
set "HOMEREACH_DEVELOPMENT_INPUT_REPORT=%TEMP%\routing-development-inputs-%RANDOM%-%RANDOM%.json"
conda run --no-capture-output --prefix "%HOMEREACH_ROUTING_ROOT%\envs\homereach-routing" python -B scripts\check_routing_development_inputs.py --work-root "%TEMP%" --json > "%HOMEREACH_DEVELOPMENT_INPUT_REPORT%"
set "HOMEREACH_DEVELOPMENT_INPUT_EXIT=%ERRORLEVEL%"
echo Exit code: %HOMEREACH_DEVELOPMENT_INPUT_EXIT%
echo Report: %HOMEREACH_DEVELOPMENT_INPUT_REPORT%
```

Progress goes to stderr; stdout contains one JSON report. Retain the full JSON
and immediate exit code for review. Exit 0 establishes this input-preparation
checkpoint only. No synthetic routing rerun is required.

For an equivalent Linux checkout with its original source files:

```sh
python -B scripts/check_routing_development_inputs.py --work-root /tmp --json
```

## Implementation verification and next gate

The [implementation review](evidence/routing_development_inputs_review_2026-12-21.json)
records the source fingerprints, fresh test/build results, independent reviews,
and explicit absence of real source data in the implementation workspace.

The final local suite passes **7,275 tests with zero failures and zero skips**
in **455.03 seconds**, including **56 new input-preparation tests**. Compilation
covers 171 Python files. The wheel builds, installs from its checked local hash,
and imports the new modules; dependency consistency passes. Independent
lifecycle/provenance and feed-interpretation reviews have no unresolved material
findings. The review also retains three initial test-environment failures,
their setup-only correction, the six passing focused rechecks and the final
successful full run. No existing routing source, test, fixture, configuration,
dependency or historical evidence file was changed.

Focused tests use complete fictional nested ZIPs with inactive late service,
calendar additions/removals, a replacement route, an out-of-area stop,
unserved platforms and optional features. They check exact ZIP/PBF byte
preservation, missing/changed originals, ambiguous members, CRC failures,
station hierarchy, Windows text canonicalization, malformed CSV, alternate
snapshot paths, consumer failures, final mutations and cleanup failures.

The next gate is a bounded [native network-loading and stop-link inspection](commute_development_network.md)
for these verified sources. That gate
must assess the real street graph and coordinate/platform links before the
first interpreted development journey. The current synthetic index correction
remains restricted to its fictional graph, and public access, paid barriers,
vertical movement, walking geometry and real journey timing remain unverified.

## Accepted Windows input report

The original JSON is preserved as 92,953 bytes with 2,561 CRLF line endings and
SHA-256 `c94eb90c9ac7a4dad9f19c58868c9c39c399f5fac41208ac53b9a11159333ab1`.
All twelve canonical execution-source fingerprints match implementation commit
`5edb729d85b4c2d0aa39de2d8fe3cbfaff5421c4`. Windows raw configuration/reference
hashes reconcile with the recorded newline forms; the original historical
timetable report retains its exact raw-byte pin.

The fresh Windows inventory contains 40,556 source trips and 688,380 stop-time
rows, with 2,828 active trips and 49,389 active rows for 13 October 2026. The
complete train ZIP is 25,521,728 bytes, with observed SHA-256
`2eca544f948e3cb09180afc4fe98da0c0ecd8a74f8ff2c96bed7820c1bbb8dea`.
That inner-ZIP digest is a new observed identity; it is not a separate prior pin.

The selected Footscray inventory has eight boarding-location records and thirty
other descendants; Flinders has fourteen boarding-location records and
forty-four other descendants. These include generic/replacement locations and
are not counts of physical rail platforms. The source also contains 1,294,973
shape rows, 15,397 transfers, 3,832 pathways and seven levels. Their presence
remains separate from native support or physical station access.

The report records all preservation and cleanup flags as true, no source
transformations, no native engine and no journeys. A terminal exit code was not
included with the attachment; the review does not invent a separately observed
process status. The original large datasets were not available for a local
reproduction of this Windows run. No repeat input-only run is required.
