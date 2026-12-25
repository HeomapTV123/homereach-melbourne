# HomeReach Melbourne

**Explore published rental costs and scheduled public transport across 31 Melbourne LGAs.**

[Open the deployed explorer](https://homereach-melbourne-kbytxx6wtdxw3sxas656gh.streamlit.app/) · [First deployed release](docs/releases/first-deployed-explorer.md) · [Data sources and attribution](deploy/DATA_SOURCES.md)

HomeReach Melbourne is a data-science project that turns official rental statistics,
transport timetables and geographic boundaries into a reproducible, interactive
comparison. It combines source audits, data cleaning, reviewed geographic joins,
service-indicator engineering, automated tests and a hosted Streamlit application.

The `feat/rental-forecast-baselines` branch also records completed retrospective
rental-forecast experiments and a tested reusable implementation. See the
[research summary](docs/rental_modelling_summary.md) and
[model card](docs/model_card.md) for their methods, results and limitations.

> **The deployed application is a descriptive explorer of differently dated snapshots.** Rent is from
> **2025Q3**; scheduled transport is for **13 October 2026**; LGA boundaries are
> **ABS 2025**. It is not a live property search, a recommendation ranking, a
> commute-time calculator or a forecasting service.

![HomeReach comparison page showing all 31 LGAs, historical rent filters and scheduled morning transport statistics](docs/assets/explorer-compare.png)

## Why this project?

Comparing areas requires more than ordering a list of rents. Published rental
statistics and transport schedules describe different things, use different
identifiers and cover different periods. HomeReach makes those differences
explicit while giving users a way to inspect the data together.

The explorer's question is: **How do published rents and scheduled morning service
supply vary across the selected LGAs?** It does not assume that a cheap area, or
an area with many stop visits, is automatically a suitable place to live.

The forecasting research asks: **How accurately can next quarter's published
median weekly rent for two-bedroom flats be predicted from earlier observations
of the same LGA?** It evaluates historical forecasts separately from the deployed
explorer's descriptive comparisons.

## Explore the application

| Page | Implemented functionality |
|---|---|
| **Compare LGAs** | Filter by rental-source region, an optional published-median-rent ceiling and a minimum distinct morning-trip count; sort the table, inspect a scatter plot and download the comparison. |
| **Area details** | Select an LGA; inspect quarterly rental history, morning/full-service-day category breakdowns, stop-record denominators and original Excel source-cell references. |
| **Rental map** | Explore 31 LGA polygons coloured by published median weekly rent. Hover displays the area, reporting period, rental count and source cell. Online background tiles are optional. |
| **Data and methodology** | Read the source periods, event-counting rules, limitations, publisher attribution and frozen-release manifest. |

The default comparison is alphabetical, not a best-to-worst ranking. A rent
ceiling filters an area's published median; it does not establish that an
available property meets that budget.

<details>
<summary>View area details, the rental map, methodology and empty-result handling</summary>

### Area details

![Melbourne area details showing a 730 AUD weekly median, 1633 distinct morning trips and rental history](docs/assets/explorer-area.png)

### Rental map

![LGA rental map with Yarra Ranges hover information and the original workbook cell reference](docs/assets/explorer-map.png)

### Methodology

![Methodology page showing the three source periods, verification boundary and scheduled-event definition](docs/assets/explorer-methodology.png)

### Empty filter result

![A published-rent ceiling of 390 AUD produces a clear no-matching-LGAs message instead of an error](docs/assets/explorer-empty-filter.png)

These are cropped screenshots of the deployed application supplied by the project
maintainer. They illustrate the displayed state; they are not a record of every
possible interaction or proof of anonymous access.

</details>

## Snapshot and analytical scope

| Component | Period and coverage | Source / evidence |
|---|---|---|
| Rental history | **1999Q2–2025Q3**, 106 quarters, 31 selected LGAs, **2 bedroom flats**; 3,286 LGA-quarter rows | [DFFH rental report](https://www.dffh.vic.gov.au/publications/rental-report); [rental pipeline](docs/rental_pipeline.md) |
| Rental comparison | **2025Q3**; one published median and count per selected LGA | [Combined analysis](docs/transport_rent_eda.md) |
| Boundaries | **ABS LGA 2025**, GDA2020; transformed to WGS84 for the web map | [Source attribution](deploy/DATA_SOURCES.md); [geography pipeline](docs/geography_pipeline.md) |
| Transport | **2026-10-13**, Australia/Melbourne service-day time; operational feeds **2, 3 and 4** | [Transport Victoria GTFS Schedule](https://opendata.transport.vic.gov.au/dataset/gtfs-schedule); [transport pipeline](docs/transport_pipeline.md) |
| Morning window | **07:00 inclusive to 09:00 exclusive** | [Service-indicator method](docs/gtfs_service_indicators.md) |

The study area is the rental source's **North and West Metro, Eastern Metro and
Southern Metro** groups. An LGA is a local government area, not an individual
suburb. This scope is not silently replaced by a different definition of Greater
Melbourne.

## From sources to the deployed explorer

```text
DFFH rental workbook       ABS boundaries       Transport Victoria GTFS
        |                        |                         |
   Audit and clean         Review identifiers       Audit feeds/calendars
        |                        |                         |
        +------ LGA crosswalk ---+---- Stop-to-LGA spatial join
                         |                    |
                  Rental statistics   Scheduled-service indicators
                         |                    |
                         +--- Verified comparison ---+
                                                     |
                                    Application-ready local bundle
                                                     |
                                    Allowlisted portable data release
                                                     |
                                     Hosted Streamlit explorer
```

**Rental preparation:** Count and Median columns are kept separate; aggregate rows
are excluded; source filenames, worksheet names and Excel cell references are
retained. The analytical key is `(rental_area_name, quarter, property_type)`.

**Geographic matching:** 28 rental names match exactly. Three reviewed aliases
resolve Bayside, Kingston and the source abbreviation `Mornington Penin'a`.
Stop/platform points are assigned only to one unique strict-interior LGA polygon.
Outside and ambiguous cases are retained, not snapped to the nearest area.

**Transport processing:** Feed-specific identifiers remain distinct. Calendar
exceptions override weekly schedules. Labelled replacement buses stay separate.
A counted departure event requires an active trip, regular pickup, a later stop
in the complete trip and an assigned LGA. Terminal detection happens before
geographic or time filtering. GTFS times at or beyond `24:00:00` are retained for
the complete service day, not wrapped modulo 24.

**Release packaging:** Only eight CSV tables, one GeoJSON, source attribution and
a release manifest are published under `deploy/data`. The serving app reads that
frozen subset, not the raw archives or the developer's upstream reports. Packaged
fingerprints detect changes relative to the manifest; they are not publisher
signatures or independent certification.

## Verification at the first deployed release

The deployed code snapshot is [`35b84e7`](https://github.com/HeomapTV123/homereach-melbourne/commit/35b84e700f373e5d9c8538bbf696c1dbf7d07d65).
Its data-release identifier begins **`fe2035fbc37e64a4`**; the full identifier is in
[the release manifest](deploy/data/release_manifest.json).

| Check | Recorded result |
|---|---|
| Automated test suite | **352 passed** locally and in [GitHub Actions run #16](https://github.com/HeomapTV123/homereach-melbourne/actions/runs/41113511058) |
| Rental-to-boundary join | **31/31 matched**, with no duplicate LGA codes |
| Selected stop/platform records | **25,031**: 21,426 assigned, 3,605 outside the selected polygons retained |
| Stop-time records scanned in the scoped GTFS audit | **11,847,183** |
| Counted morning events inside the study area | **158,932** |
| Distinct morning trips across the study area | **5,768**, not the sum of LGA-specific trip counts |
| Service summary grid | **248 rows**: 31 LGAs × 4 service categories × 2 windows |
| Portable release | **11 files**, loadable without raw datasets or local pipeline reports |

These checks verify the implemented transformations and the selected snapshot;
they do not establish complete GTFS certification, real-world operational accuracy
or the suitability of an area. The release CI passed with pandas deprecation
warnings; dependency compatibility remains a maintenance task. The test count is
a record for this code snapshot, not a permanently fixed target.

## Completed rental-forecast research

The first modelling round is recorded on `feat/rental-forecast-baselines`.
It uses the same 31 rental-source LGAs and two-bedroom-flat series, with nominal
AUD/week as the target unit. Initial history is **1999Q2–2018Q4**, development
validation is **2019Q1–2023Q3** (589 targets per method), and the fixed final
evaluation is **2023Q4–2025Q3** (248 targets per method).

Every forecast targets the next quarter using that LGA's history through the
previous quarter. Both Ridge methods refit a training-only StandardScaler and
Ridge model at every origin, with alpha **1.0**, an intercept and the SVD solver.
The candidate predicts quarterly change and adds a fixed **0.5** of that predicted
change to the last observed rent. Earlier final-period outcomes enter history
only for later origins under the fixed rolling procedure.

### Findings

| Method | Role in final evaluation | Validation MAE | Final MAE |
|---|---|---:|---:|
| Last observation | Primary reference | 10.9728 | 13.6089 |
| Half-adjusted change Ridge | Primary candidate | 10.9133 | 13.1493 |
| Earlier level Ridge | Secondary reference | 13.2135 | 13.7226 |
| Seasonal naive | Secondary reference | 25.2937 | 40.6411 |

MAE is measured in nominal AUD/week, with equal weight for each LGA-quarter.
The primary candidate reduced final MAE by approximately **0.4595 AUD/week
(3.3767%)** relative to last observation. Its MAE was lower in **21 LGAs** and
higher in **10**. Full RMSE, signed-error and paired-comparison results are in
the [final evaluation report](docs/rental_final_evaluation.md) and
[model card](docs/model_card.md).

This is a modest, mixed later-period result. The candidate was developed after
validation diagnostics; final outcomes had appeared in earlier descriptive work.
One workbook vintage was used, without reconstructing historical publication
lags or revisions. The study is a retrospective evaluation, and its descriptive
error differences do not establish statistical significance or future performance.
The completed final period is not a new tuning set. Forecasting remains research
work; the hosted application serves the descriptive release above.

### Research trail

| Notebook | Purpose |
|---|---|
| [09 — Forecast baselines](notebooks/09_rental_forecast_baselines.ipynb) | Last-observation and seasonal-naive validation benchmarks |
| [10 — Level Ridge](notebooks/10_rental_ridge_validation.ipynb) | Fixed per-LGA level regression and baseline comparison |
| [11 — Error diagnostics](notebooks/11_rental_ridge_error_diagnostics.ipynb) | Inspect the saved validation errors |
| [12 — Change correction](notebooks/12_rental_correction_validation.ipynb) | Evaluate the fixed half-adjusted change candidate |
| [13 — Final evaluation](notebooks/13_rental_final_evaluation.ipynb) | Evaluate the four methods under the committed final protocol |

The [modelling summary](docs/rental_modelling_summary.md) connects these stages.
The [refactor guide](docs/forecasting_refactor.md) documents the reusable package
and its regression/equivalence checks.

### Research verification checkpoint — 11 November 2026

The maintainer verified the refactor locally before committing it as
[`cc46371`](https://github.com/HeomapTV123/homereach-melbourne/commit/cc46371fe16310ce24150cb85a07b27dac3df656).

| Check | Recorded local result |
|---|---|
| Complete automated test suite | **490 passed** in **105.05 seconds**, in the Windows `homereach` environment |
| Saved notebook 13 evidence | **13/13 CSV tables matched** |
| Fixed calculation reproduced | **992 forecasts**, **496 trained fits** |
| Read-only equivalence run | **0 project files written**; **0 additional independent final tests** |

The 490 cases comprise the earlier 352 tests plus 138 forecasting/equivalence
cases. The comparison ran while Git HEAD was `dce9b7b`; `cc46371` then recorded
the tested files. The original final-evaluation execution remains `2919a4e`,
with the protocol locked at `d0858bd`.

This is a local verification record. The [CI workflow](.github/workflows/ci.yml)
at `cc46371` triggers on pushes to `main` and pull requests targeting `main`;
the direct research-branch push did not trigger a GitHub Actions run. The
352-test entry above remains the historical first-deployed-release checkpoint.

### Compatibility maintenance checkpoint — 11 November 2026

The later pandas compatibility patch was committed and pushed as
[`2cebd1b`](https://github.com/HeomapTV123/homereach-melbourne/commit/2cebd1b).
Its three added regression cases bring the complete suite to **493 tests**.

| Check | Recorded result |
|---|---|
| Local complete test suite | **493 passed in 54.81 seconds**, in the Windows `homereach` environment |
| GitHub Actions test suite | **493 passed in 25.42 seconds** in [run #19](https://github.com/HeomapTV123/homereach-melbourne/actions/runs/43056263652) |
| Standalone release verification | **11 files verified**; release identifier still begins `fe2035fbc37e64a4` |

Both recorded pytest runs completed without pandas warnings. The packaged data
release remains unchanged. The **352-test** first-release record and **490-test**
refactor record above retain their original scope and dates. The completed
**13/13 saved-table comparison** belongs to the earlier refactor checkpoint;
this compatibility-maintenance record is not another forecast evaluation.

## Run the packaged application locally

**No raw-data download or full pipeline rebuild is required for this path.**
Use Python **3.12** and the committed `deploy/data` directory. The commands below
are for a new checkout; an existing checkout can skip cloning.

### Windows (PowerShell or Command Prompt)

```powershell
git clone https://github.com/HeomapTV123/homereach-melbourne.git
cd homereach-melbourne
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r deploy/requirements.txt
.\.venv\Scripts\python.exe scripts/verify_explorer_release.py
.\.venv\Scripts\python.exe -m streamlit run deploy/streamlit_app.py --server.port 8503
```

The direct virtual-environment Python path avoids needing a PowerShell activation
script. Open the Local URL printed by Streamlit.

### macOS / Linux

```bash
git clone https://github.com/HeomapTV123/homereach-melbourne.git
cd homereach-melbourne
python3.12 -m venv .venv
.venv/bin/python -m pip install -r deploy/requirements.txt
.venv/bin/python scripts/verify_explorer_release.py
.venv/bin/python -m streamlit run deploy/streamlit_app.py --server.port 8503
```

The standalone verifier should report **31 comparison LGAs**, **3,286 rental
history rows** and **11 verified release files**, with no local pipeline reports
or raw datasets read. Keep `deploy/.gitattributes`: its data-file rule preserves
byte-specific fingerprints across operating systems. Investigate integrity
errors; do not edit hashes to suppress them.

### Three separate application entry points

| Entry point | Purpose | Requirements |
|---|---|---|
| `deploy/streamlit_app.py` | Portable frozen release; the hosted application | Serving dependencies and committed `deploy/data` |
| `app/Explore.py` | Local real-data explorer | Completed local explorer bundle and upstream build reports |
| `app/Home.py` | Original synthetic demonstration | Fictional sample inputs; not the real-data release |

## Develop or reproduce the pipelines

Use the full development environment for GIS processing, notebook work and the
complete test suite. Do not recreate an already-working `homereach` environment.

```bash
# From the repository root; create the environment only on a new setup.
conda env create -f environment.yml
conda activate homereach
python -m pytest -o "addopts=" -q
```

The development environment installs the local package in editable mode. A fresh
checkout can run the synthetic tests without the official raw archives. Full
source reconstruction requires the **exact audited snapshots**, not whatever
newer files a publisher currently distributes.

Retain the original filenames and put them at:

```text
data/raw/rent/quarterly-median-rents-local-government-area-september-quarter-2025-excel.xlsx
data/raw/geography/LGA_2025_AUST_GDA2020.zip
data/raw/transport/gtfs.zip
```

Follow the source-audit notes and configuration before running these jobs in order:

```bash
python scripts/build_rent_panel.py --update-registry
python scripts/build_lga_geography.py --update-registry
python scripts/build_transport.py --update-registry
python scripts/build_explorer_data.py
```

The notebooks document how the methods were established; the reusable jobs
perform the builds. Existing notebook exports are compared when available, with
missing references reported rather than invented. Configuration pins source
fingerprints and scope; a different archive requires a new audit. Do not change
an expected fingerprint or delete previous exports merely to pass a check.

Packaging a **reviewed local bundle** is a separate step:

```bash
python scripts/package_explorer.py --check-only
python scripts/package_explorer.py
python scripts/verify_explorer_release.py
```

An identical packaged release is preserved. A changed existing release stops for
review; this is not a general automatic-update command. See the
[deployment guide](docs/explorer_deployment.md) before replacing published data.
The original sources, most intermediate/processed outputs and credentials must
not be force-added to Git. `deploy/data` is the deliberate publication exception.

### Verify the completed forecasting refactor

From the project root on `feat/rental-forecast-baselines`, with the existing
development environment installed:

```bat
conda activate homereach
git branch --show-current
python -m pytest -o "addopts=" -q
python scripts/verify_rental_forecast_refactor.py --check-only
```

The automated tests use fictional inputs and temporary files. The separate
equivalence command requires the original completed local research evidence:
`data/processed/rent_quarterly.csv`, its quality report, the preceding experiment
manifests/outputs and `data/interim/rental_final_evaluation/`. Those files are
Git-ignored, so a fresh clone can run the tests but cannot perform that saved-file
comparison until the original evidence is available.

The command validates the frozen protocol and evidence fingerprints, then compares
all 13 tables using the documented schemas, keys and numeric tolerances. It is
read-only and stops on missing or changed evidence. Reproducing the same scored
period verifies the implementation; it does not create another independent final
test. See the [refactor guide](docs/forecasting_refactor.md) for the full contract.

## Repository guide

| Location | Role |
|---|---|
| `notebooks/01`–`08` | Source audits, rental EDA, maps, GTFS analysis and combined EDA |
| `notebooks/09`–`13` | Rental baselines, level Ridge, validation diagnostics, change correction and fixed final evaluation |
| `src/homereach/io`, `geography`, `transport` | Reusable source preparation and geographic/service validation |
| `src/homereach/explorer` | Comparison logic, bundle validation, charts, local UI and release loading |
| `src/homereach/forecasting` | Fixed forecast construction, evaluation tables and saved-evidence comparison |
| `scripts/` | Reproducible builders, release verification, and frozen-protocol/forecast-refactor checks |
| `config/` | Audited snapshots, explicit name aliases and frozen research protocols |
| `deploy/` | Hosting entry point, serving dependencies, attribution and packaged data |
| `tests/` | Unit/integration checks, forecast regression/equivalence cases and Streamlit AppTest interactions |
| `docs/` | Methods, source registry, model card, research findings, implementation guides and release evidence |

Start with the [real-data explorer guide](docs/real_data_explorer.md),
[deployment guide](docs/explorer_deployment.md),
[combined EDA findings](docs/transport_rent_eda.md) and
[data registry](docs/data_registry.csv). For forecasting, start with the
[modelling summary](docs/rental_modelling_summary.md) and [model card](docs/model_card.md).

## Interpretation boundaries

Rent values are historical nominal area medians, not live listings, fixed-property
histories or household-income affordability estimates. LGA medians must not be
averaged to manufacture a metropolitan median.

Transport indicators measure scheduled stop-record visits and distinct contributing
trip IDs for one date. They are not riders, vehicles, capacity, actual punctuality,
regular headways, waiting times or destination-specific commute times. Trips can
serve several LGAs; adding LGA distinct-trip counts double-counts them.

The selected feeds do not include every transport operation. LGA size, stop
placement and repeated/co-located source records affect counts. A stop outside a
polygon may serve residents inside it; point-in-polygon membership is not a
walking catchment. Unknown accessibility fields are not treated as inaccessible.
ABS statistical boundaries are not legal boundary definitions.

The newer transport snapshot is not backfilled into historical rental-model
validation. The release does not fetch newer rents or timetables automatically,
and contains **no combined suitability score, forecast or recommendation**.

## Further work

The first chronological rental-forecasting round is complete on the research
branch. Any later model redesign needs disclosed development and additional
independent evaluation evidence; the already-scored final period cannot provide
a fresh test of choices made after inspecting its errors.

Potential further work includes destination-based routing, better-justified access
measures and a reviewed snapshot-refresh process. Each needs its own data,
validation and interpretation work before a deployment proposal. Dependency
maintenance and usability improvements remain separate engineering work.

The [scheduled commute pilot](docs/commute_routing_pilot.md) now starts with a
read-only input preflight: `python scripts/check_routing_inputs.py`. It checks the
original local GTFS archive against the audited snapshot and reports missing
routing prerequisites. Street-network data and verified origin/destination
coordinates are not yet configured; no journey times have been produced.

The [complete GTFS timetable audit](docs/commute_gtfs_timetable_audit.md) passed
on the maintainer's Windows archive: **11,847,183 source rows** and **1,311,746
active-service rows**, with no reported issues, unchanged protected inputs and
successful temporary cleanup. The supplied JSON is preserved with its checksum.
It includes **8,430 active rows** at or beyond `24:00:00`; the maximum over all
source rows is `32:47:00`. These are timetable observations, not journey estimates.
The [fictional service-day compatibility experiment](docs/commute_routing_service_day_check.md)
checks midnight crossings, previous-service-day trips and calendar exceptions
while retaining the existing walking and timing checks. Its Linux run completes
all twelve BUS queries but misses four expected previous-service-day trips.
The ordinary daytime, same-day exception and midnight-crossing controls pass;
the overall compatibility gate correctly fails. The complete supplied Windows
report at `3dab578` confirms all twelve outcomes, matching execution-source and
fixture hashes, unchanged inputs and successful cleanup. Returned clocks,
identities and geometry match Linux; the only row difference is negligible BUS
distance rounding. A [review of service-day selection](docs/commute_service_day_selection_review.md)
identifies the mechanism. The [paired native anchor experiment](docs/commute_service_day_anchor_probe.md)
recovers all four missing trips under their previous service date, while that
same change excludes the ordinary current-day control. Its seven Linux pairs
pass with identical civil sample times and unchanged walking costs. The complete
[Windows probe review](docs/commute_service_day_anchor_probe.md#supplied-windows-terminal-checkpoint)
at `c8f8130` confirms seven passing pairs: all 840 samples, 190 native paths and
570 state snapshots match Linux exactly, with matching normalized source/input
fingerprints, unchanged inputs and successful cleanup. Runtime versions and
execution metadata differ. This diagnostic result preserves the failed
compatibility baseline. The [transfer regression contract](docs/commute_service_day_combined_contract.md)
requires a continuous journey transferring between previous-day and current-day
services in a separate three-stop fixture. Its
[native transfer baseline](docs/commute_service_day_transfer_check.md) now completes
eight Linux cases: the same-day two-bus journey and six negative controls pass,
but the required mixed-day journey is missing. All 480 samples are retained,
with 38 same-day native paths and no query errors. This transit-only experiment
uses explicit artificial endpoint costs and an empty interstop-transfer model;
it does not validate physical walking or implement a service-day correction.
The [full Windows transfer review](docs/commute_service_day_transfer_check.md#full-windows-report-review)
confirms the same failure: all eight native cases, 480 samples, 38 paths and
152 state snapshots match Linux exactly. All 18 execution-source and 10 input
fingerprints match; validator replay reproduces the sole missing mixed-day
journey. Runtime identity and execution metadata differ. The original JSON is
retained byte-for-byte; this baseline remains failed.
A separate [bounded service-instance projection](docs/commute_service_instance_projection.md)
now passes all **20 fictional native cases** on Linux and Windows: the mixed-day two-bus
journey, all transfer controls and the twelve original timetable/calendar
expectations. It retains original source bytes and service-date mappings while
searching one temporary timetable with unchanged native R5. All 1,200 samples,
402 paths and 1,282 states are retained in each run. The
[full Windows projection review](docs/commute_service_instance_projection.md#full-windows-report-review)
confirms exact equality of all native cases and nine projection ledgers, with
matching 24 execution-source and 21 staged-input fingerprints. Both validators
reproduce the pass; differences are confined to runtime and execution metadata.
This native experiment uses artificial endpoint costs. A separate
[Python itinerary integration](docs/commute_python_itinerary_projection.md)
now passes **12/12 cases on Linux and Windows** using the existing two-stop walking guards
and actual pinned serializer: eight positive cases return **326 itineraries
(978 legs)**, and four negative controls remain empty. Both request clocks share
the projection anchor while the original civil query is retained. Original trip
and service-date identity is explicitly inferred by a unique match to the
independently validated native timetable; returned rows are unchanged.
The [full Windows itinerary review](docs/commute_python_itinerary_projection.md#full-windows-report-review)
at frozen implementation `0eb3610` reproduces the pass, with matching 24 source
fingerprints, five staged-input fingerprints, 326 identity bindings and 326
duration-accounting records. Returned query fields and geometry agree except
for negligible rounding in 326 BUS distances (maximum difference
`1.7462298274040222e-10` metres); fifteen other differences concern execution and
runtime metadata. The raw evidence is preserved unchanged.
The two-stop implementation checkpoint recorded **1,946 passing tests**. Its
completed Windows review needs no native rerun or environment reinstall.

A separate [three-stop Python transfer experiment](docs/commute_python_transfer_itinerary.md)
now passes **8/8 fictional cases on Linux and Windows**: the mixed-day and same-day positives
return **76 complete WALK/BUS/BUS/WALK itineraries (304 legs)**, and six calendar
removal or impossible-connection controls remain empty. It checks **32 actual
walking controls**, independently guarded three-stop topology, real five-minute
endpoint searches, both civil bus intervals, explicitly inferred original
service-date identities, waits and complete duration accounting. Native transit
routing, serializers, transfer lists and returned rows remain unchanged. The
connection is at the same physical stop B, with zero transfer walking and a
five-minute wait; the short street-walking probe through B does not certify a
platform or station transfer. All frozen two-stop and native-checkpoint sources
remain unchanged, and a fresh two-stop regression reproduces all 326 itineraries.
The [full Windows transfer-itinerary review](docs/commute_python_transfer_itinerary.md#full-windows-report-review)
at frozen implementation `1674d2f` reproduces all acceptance diagnostics, with
matching 30 execution-source and 19 staged-input fingerprints. Returned query
fields and geometry agree except for negligible rounding in 152 BUS distances
(maximum `1.1641532182693481e-10` metres); 14 other differences concern runtime
and execution metadata. The original Windows JSON is preserved byte-for-byte.
This completed checkpoint needs no repeat run or environment reinstall.
The separate [four-stop walking-transfer baseline](docs/commute_python_interstop_transfer.md)
now retains the same **failed Python compatibility result on Linux and Windows** with native acceptance
**8/8** and Python acceptance **6/8**. Both positives retain 38 native paths and
38 five-leg Python options each; all six negative controls remain empty. Native
transfers are generated from the unchanged fictional street graph. The serialized
667-second transfer walk ends at 01:22:07 before a 01:23 bus, but the bus reports
114 seconds of waiting; the actual 53-second gap also violates boarding slack.
Per-leg checks expose this error even though aggregate travel plus returned waits
balances. The [full Windows review](docs/commute_python_interstop_transfer.md#full-windows-report-review)
reproduces every derived diagnostic and all 304 findings at frozen implementation
`926e484`. All 35 execution-source and 19 staged-input fingerprints match;
offline regeneration reproduces all 17 timetable/sidecar inputs. All native
observations, geometry and timing match exactly. Differences are limited to
negligible rounding in 152 BUS distances and 14 runtime/execution metadata fields.
The original Windows report is preserved unchanged. This checkpoint needs no
repeat run or environment reinstall.

The separate [transfer-chronology correction](docs/commute_python_interstop_chronology.md)
passes **8/8 native and 8/8 corrected Python cases on Linux and Windows**.
Both runs reproduce the original 304 problems and retain all 76 options.
The 667-second transfer walk now starts as the first bus arrives and ends at
01:21:07. The second bus still departs at 01:23, so the gap and reported wait
both equal 113 seconds. The final 60-second egress allowance is counted once.

The [Windows review](docs/commute_python_interstop_chronology.md#full-windows-report-review)
reproduced all 21 derived fields and verified 39 source and 19 input fingerprints
at `ec4139f`. All native observations, timing, geometry and service identities
agree across platforms. The only query differences are tiny rounding differences
in 152 BUS distances, each recorded three times. All **2,920 regression tests**
pass. No further Windows run is needed for this checkpoint.

The [boarding boundary experiment](docs/commute_boarding_boundary.md) passed
**6/6 cases on Linux and Windows**. Six fictional timetables test the same
street walk with 59, 60 and 61 seconds available before the second bus.
R5 uses 666 seconds for this transfer. The measured walk takes 667 seconds.

| Time left after walking | Native paths per service-day scenario | Physical decision |
|---:|---:|---|
| 59 seconds | 0 | No path to assess |
| 60 seconds | 38 | Reject all 38 because boarding requires more than 60 seconds |
| 61 seconds | 38 | Accept all 38 with the checked chronology |

The [Windows review](docs/commute_boarding_boundary.md#windows-verification)
confirmed that all 360 departure samples and 152 boarding decisions matched
Linux. Both reports retain all 76 refusals and their reasons. The 113-second
checkpoint remains unchanged. General date handling, DST transitions and
production routing remain open. PR #5 stays draft and both readiness flags
remain `false`.

The [alternative connection experiment](docs/commute_alternatives.md)
passed **12/12 searches on Linux and Windows**. When the original search
returned only the bus at the 60-second limit, a single retry on a fresh
fictional network omitted that bus. It recovered 76 options one minute later
and confirmed that 76 had no feasible alternative. The
[Windows review](docs/commute_alternatives.md#windows-verification)
matched all 720 departure samples and eight final decisions to Linux.
The Linux suite passed all 3,660 tests at this checkpoint. Production
routing remains disabled.

The [shared-network retry](docs/commute_query_isolation.md) passed on
**Linux and Windows**. Two private R5 scenarios recovered 76 options.
Two others confirmed that no feasible connection remained. The second
passenger could still take the earlier bus in all 12 checks on the original
networks. The [Windows review](docs/commute_query_isolation.md#windows-verification)
matched all 1,440 sampled departures across both passengers.

The [mixed transfer experiment](docs/commute_mixed_feasibility.md) and
[competing arrivals check](docs/commute_competing_arrivals.md) both passed
on Linux and Windows. The first retained 184 journeys and recovered 22
missed connections. Another 22 had no feasible fallback. The second found
22 departures where waiting for the next bus saved one second.

The [valid transfer check](docs/commute_valid_alternatives.md#windows-verification)
showed that a later bus can beat a feasible first choice. Both platforms
found the same 152 improvements among 304 fictional journeys. Each pair of
buses shared the same final walk.

The [final walk experiment](docs/commute_final_walk.md#windows-verification)
tested two routes ending at different stops. Both Linux and Windows
reproduced the same loss of alternatives. R5 returned both routes for 81
departure and destination pairs. Python retained only the express. Of
the omitted local buses, 27 finished sooner, 27 tied and 27 finished later.

The [single-search experiment](docs/commute_all_paths.md#windows-verification)
kept all 195 journeys on both Windows and Linux with one transit search
per destination. Both platforms selected the same 114 journeys and agreed
on all 66 starts with no available bus.

The [transfer candidate experiment](docs/commute_transfer_candidates.md#windows-verification)
now passes on Linux and Windows. Both reports retain all 1,040 feasible
two-bus pairs and select the same 304 journeys, including 152 faster choices.
The Windows review reproduces all 16 derived fields, verifies 77 source
fingerprints and matches all 19 staged-input fingerprints. Every timetable,
walking path, clock and selection agrees; the only journey differences are
tiny BUS distance rounding differences. No repeat Windows run is needed.
Production routing remains disabled.

The [transfer and final-walk experiment](docs/commute_transfer_final_walk.md#windows-verification)
now passes on Linux and Windows. It adds a second terminal and measures each
onward bus's own walk to the destination. Both reports retain 780 complete
candidates and 456 native paths, select the same 228 journeys, handle 76
destination ties and avoid 76 one-second losses from ranking only the bus's
arrival at its stop. All 83 execution-source and seven input fingerprints
match; the original 77 execution sources remain unchanged. No repeat Windows
run is needed. The three reviewed historical SonarCloud findings are now
resolved as false positives, and the gate passes on runtime commit `75e7664a`.
Production routing remains disabled.

The [direct-versus-transfer experiment](docs/commute_direct_transfer.md#windows-verification)
passes all six cases on Linux and Windows. Both reports retain the same
654 complete three-leg or five-leg candidates and select the same 264
journeys. Equal destination arrivals prefer fewer rides; 76 tied samples
choose the direct bus. Another 36 samples retain a direct bus after the
feeder can no longer be boarded. All 88 execution-source and seven input
fingerprints match. The complete comparison finds only tiny transfer BUS
distance rounding differences and recorded runtime metadata differences.
No repeat Windows run is needed. Production routing remains disabled.

The [intermediate-stop experiment](docs/commute_intermediate_stops.md#windows-verification)
passes all six cases on Linux and Windows. Both reports retain the same
1,176 complete candidates and 3,528 legs, select the same 324 journeys, and
preserve 36 empty departure samples. They verify intermediate boarding and
alighting, interior dwell, travelled geometry and 108 destination ties.
All 93 execution-source and seven input fingerprints match. The complete
comparison finds only tiny BUS distance rounding differences and recorded
runtime metadata differences; clocks, geometry and selections agree exactly.
The Windows checkpoint is accepted and needs no repeat run. Production
routing remains disabled.

The [intermediate-position transfer experiment](docs/commute_transfer_positions.md)
passes all six cases on Linux and Windows. Both buses retain complete
four-stop patterns; the passenger boards each at position 1, walks between the two buses, and
can leave the onward bus at either D or C. The report contains 780 complete
candidates and 3,900 legs, selects 228 journeys, and preserves 132 empty
samples. It checks the late feeder's 61-second physical boarding margin,
all complete native hops, both rides' positions, and the separate 666-second
native versus 667-second physical transfer clocks. All 98 execution sources
and seven inputs are bound to the capture. The
[Windows checkpoint review](docs/commute_transfer_positions.md#windows-verification)
reproduces all 20 derived fields and compares every raw JSON value with Linux.
Clocks, geometry, native states, candidates and selections agree exactly;
only 1,560 negligible BUS distance differences and 16 runtime metadata fields
differ. All 98 runtime sources and 126 prior evidence files are preserved.
The Windows checkpoint is accepted and needs no repeat run. Production
routing remains disabled.

The [GTFS stop-permission experiment](docs/commute_stop_permissions.md) passes
all sixteen bounded Python eligibility cases on Linux and Windows. Each capture
retains 1,216 native paths, including 760 with forbidden boarding or alighting
actions. The Python guard excludes 1,300 ineligible timetable choices and
materializes 780 permitted candidates with 3,900 legs, selecting 304 journeys
and preserving 656 explicit empty decisions. It permits passengers to ride
through restricted stops and checks each rule at the actual boarding or
alighting position. The guard passes with `stop_permissions_verified=true`;
the measured native compatibility flag remains
`native_stop_permissions_respected=false`.
The [accepted Windows review](docs/commute_stop_permissions.md#windows-verification)
rebuilds all 18 derived fields and compares all 299,444 JSON value-node pairs.
The only differences are 1,560 negligible BUS distances and 16 execution
metadata fields; native paths, permissions, exclusions, clocks, geometry and
selections agree exactly. All 103 execution-source and 35 input fingerprints
match. This Windows documentation/evidence update preserves all 103 runtime
sources, every existing test and all 131 prior evidence files. No repeat run
is needed. PR #5 remains draft and unmerged, and production routing remains
disabled.

The [repeated-stop loop experiment](docs/commute_loop_visits.md) checks ten
synthetic cases on Linux and Windows. It keeps each visit's position, clock and passenger
rules distinct, preserves the full travelled loop geometry, and retains all
1,900 raw native paths, including 760 duplicate raw paths. The bounded Python
adapter materializes 1,560 permitted candidates with 7,800 legs, selects 304
journeys and preserves 296 empty decisions. Of the selections, 152 use legal
timetable choices absent from the native output. The report records
`loop_visits_verified=true`, `native_duplicate_paths_observed=true`, and
`native_stop_permissions_respected=false`; the latter two describe measured
native limitations. All 108 execution sources and 23 inputs are bound to the
capture. The [accepted Windows verification](docs/commute_loop_visits.md#windows-verification)
replays all 22 derived fields and both parent binding flags, with 158 fresh
oracle tests passing. The full comparison checks 478,141 value-node pairs;
only 2,860 negligible BUS lengths and 16 execution metadata fields differ.
Native paths, visit permissions, geometry coordinates, clocks, candidates
and decisions agree exactly. All 108 runtime sources, 122 existing test
files, seven lock/configuration files and 136 prior evidence files remain
unchanged. No repeat run is needed. Earlier Windows checkpoints remain
accepted. PR #5 stays draft and unmerged; production routing remains disabled.

The [three-ride, two-transfer experiment](docs/commute_two_transfers.md) passes
twelve bounded cases on Linux and Windows. It joins three scheduled buses with two distinct
physical walking paths, retaining 720 departure samples and 228 native paths.
The passenger adapter accepts 76 complete journeys with 532 legs and records
152 native paths rejected because a measured transfer leaves exactly sixty
seconds to board. Calendar removals and a two-ride request cap produce explicit
empty results. Both physical transfers, all three waits and one final allowance
are checked independently. The report binds 114 execution sources and 23 inputs;
the accepted earlier code and evidence remain unchanged. The complete
[Windows review](docs/commute_two_transfers.md#windows-verification), accepted
on 21 December 2026, reproduces every derived result and confirms all routing
decisions, clocks and geometry. The only platform differences are 228 BUS
distance rounding values and 16 runtime metadata fields. No repeat Windows
run is needed. PR #5 remains draft and production routing remains disabled.

The [development input preparation](docs/commute_development_inputs.md) is now verified
for the provisional Footscray-to-Flinders pair. Its new command binds the existing
location manifest to the pinned full Victoria PBF, the complete metropolitan-train
source feed and exact station/platform records. It preserves inactive trips,
replacement services and optional features, stages complete source bytes in an
external temporary directory, and checks preservation and cleanup before a pass.
The Windows source run passed in 15.313 seconds, with all twelve execution-source
fingerprints matching the published implementation. Its complete source and
active-service inventory reconciles with the accepted timetable audit, and
preservation and temporary cleanup passed. The original uploaded report remains
byte-for-byte intact. Input preparation computes no journey and does not enable
production routing.

The Windows [native network inspection](docs/commute_development_network.md#accepted-windows-inspection)
passed on the repeat run. R5 retained the exact IDs and types of all 26 routes
with trips in the feed. Of the 36 definitions, 19 had trips on 13 October 2026,
seven ran only on other dates and ten had no trips. This explains the first
run's failed route-count check.

All 2,859 location identities matched. Each of the 98 selected Footscray and
Flinders Street records had pedestrian links in both directions. The engine
uses `OSM_ONLY` transfers and does not interpret station pathways or levels.
The [additional Flinders extract](docs/commute_station_access_review.md#flinders-footway-and-turnstile-check)
confirms that the footway R5 selected joins the nine steps at their lower end.
R5's isolated tag checks allow walking on both corridors and do not block
either Myki turnstile.

Windows and Linux agree on the [22 station walks](docs/commute_station_walks.md).
The [direction check](docs/commute_station_directions.md) identified a
wrong-way escalator and checked alternatives. The [paid boundary review](docs/commute_station_boundaries.md)
locates the likely crossings into platform 5 and out towards the clocks.

The [direct train study](docs/commute_research_pilot.md) uses the timetable
for 13 October 2026. The [Footscray sidewalk comparison](docs/commute_footscray_residential.md)
extends it to three public starting points. The [William Cooper Bridge
comparison](docs/commute_cooper_bridge.md) tests the two shorter approaches
using published stair times. The [station access review](docs/commute_cooper_bridge.md#physical-station-access)
supports the layout. Gate and stair operation that morning remains unverified.
The [lift and escalator comparison](docs/commute_station_equipment.md)
tests alternative paths at both stations. The exit under the clocks
still requires stairs. The [Swanston Street sEN2 review](docs/commute_station_sen2.md)
traces a possible alternative through a mapped Myki gate to the same
finish. The [Flinders Street level and gate review](docs/commute_flinders_levels.md)
compares four shared lifts and checks the mapped turnstiles. The
[sEN2 threshold and surface review](docs/commute_flinders_surface.md)
traces the last 48.650 m. The [8.37% gradient investigation](docs/commute_flinders_gradient.md)
compares the city record with 2018 surface heights and 3D points.
The [Swanston turnstile comparison](docs/commute_flinders_turnstiles.md)
traces the indoor corridors from LI5 and explains why the exact wide
lane remains unknown. The [plan and photo review](docs/commute_flinders_landmarks.md)
distinguishes the two lifts serving platforms 8 and 9 and compares
landmarks at both Swanston entrances. The [tactile guidance review](docs/commute_flinders_tactile.md)
locates the upper 8/9 lift doors in Metro’s tour and a candidate wide
barrier in the long row opposite the arches. The [unpaid concourse
review](docs/commute_flinders_concourse.md) traces the strip in overlapping
views to a two-bollard arch. All five photo overlays cross the archived
fare fence away from the photographed opening. The [architectural
alignment](docs/commute_flinders_architecture.md) compares the two round
columns with a scan of the upper façade. Four council bollards distinguish
two candidate openings along Swanston Street. The [fare boundary
review](docs/commute_flinders_fareline.md) checks a third column against
two historical plans and pairs eight tour markers with four candidate
wide openings. The tactile strip approaches H7–H8 in the local count.
All five plan fits still cross the archived fare fence. The [dated
equipment review](docs/commute_flinders_labels.md) tests seven photographs.
The best view of the long row hides H7. `EG-142` appears twice in one
image of a different group. The official lane number and street
entrance remain unassigned.
Continuous step-free access remains unverified.
Passenger estimates and production routing remain disabled.

## Sources, attribution and project ownership

Source publishers are **Homes Victoria / DFFH**, **Transport Victoria / Department
of Transport and Planning**, and the **Australian Bureau of Statistics**. Dataset
attribution, source links, licence evidence and transformations are documented in
[deploy/DATA_SOURCES.md](deploy/DATA_SOURCES.md) and the public
[source-attribution record](deploy/data/source_attribution.json).

The source-data licence statements are not a licence for HomeReach's application
code. This documentation update does not add or change a source-code licence.
This is an independent student project; no publisher endorsement is implied.

Maintained by [HeomapTV123](https://github.com/HeomapTV123). Project issues and
reproducible bug reports can be recorded in the repository's Issues tab. Do not
post credentials, personal records or raw private data in an issue.
