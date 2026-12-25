# Flinders Street columns, Swanston Street arches and the fare fence

**The tactile strip most likely reaches the straight Swanston Street arch on
the clocks side of the police booth.** The two round columns appear about
4.80 m apart inside the hall. Four cast-iron bollards provide an exterior
reference for both estimates. Their positions distinguish that arch from
the adjacent angled opening beneath the end of the clocks.

**The physical access review stays open.** The straight pair's midpoint
is 13.81 m from the timetable point for `sEN2`. The historical wide opening
falls 9.11 m from the mapped fare fence. All eight fits place that fence
across the visible strip on the unpaid side. We cannot identify a second
gate, attach the opening to a turnstile or extend the route from LI5 to
`sEN2`. No change to the graph, feed levels, trip times or passenger estimates.

![Plan of the columns, post pairs and unpaid trace. The strip crosses the mapped fare fence before turning to the straight frontage.](evidence/routing_flinders_architecture_2026-12-25.svg)

[Full-size plan](evidence/routing_flinders_architecture_2026-12-25.svg) ·
[Results for all eight fits](evidence/routing_flinders_architecture_2026-12-25.json) ·
[Photo samples and council observations](evidence/routing_flinders_architecture_sources_2026-12-25.json) ·
[Previous indoor comparison](commute_flinders_concourse.md)

The [fare boundary follow-up](commute_flinders_fareline.md) uses a third
support as a check on two historical plans. It distinguishes local
housing labels from the tour markers and the station exit numbers.

## Identify the columns and the two openings

Use the [Metro tour](https://www.metrotrains.com.au/station-accessibility-features/virtual-station-tours/)
as a historical record. The [index](https://virtual.turbo360.com.au/metrotrains/flindersstreet/indexdata/index.xml)
has a 2021 build stamp. The capture date is unknown. The labels A and B
belong to this study. The [Victorian Heritage Database report, page 6](https://vhdstaging.heritagecouncil.vic.gov.au/places/752/download-report#page=6)
records changes to the booking hall and Swanston Street concourse during
1983–99. The listing gives heritage context but cannot establish the age,
material or surveyed position of either base.

| Look at the original views | Observation |
| --- | --- |
| [C35 towards the gates](https://virtual.turbo360.com.au/metrotrains/flindersstreet/indexdata/c35_196/html5/0.jpg) · [C37 beside the long row](https://virtual.turbo360.com.au/metrotrains/flindersstreet/indexdata/c37_198/html5/1.jpg) · [C36 from the turn](https://virtual.turbo360.com.au/metrotrains/flindersstreet/indexdata/c36_197/html5/2.jpg) | Two round columns frame the view of the long row. A is on the left in C35, nearer Swanston Street. B is on the right, towards the ANZ end. A is the nearer column in C37. |
| [C35 strip](https://virtual.turbo360.com.au/metrotrains/flindersstreet/indexdata/c35_196/html5/3.jpg) · [C36 side arch](https://virtual.turbo360.com.au/metrotrains/flindersstreet/indexdata/c36_197/html5/0.jpg) · [C31 looking back](https://virtual.turbo360.com.au/metrotrains/flindersstreet/indexdata/c31_192/html5/3.jpg) · [C37 police booth](https://virtual.turbo360.com.au/metrotrains/flindersstreet/indexdata/c37_198/html5/3.jpg) | The strip turns to a pair of posts by the straight frontage. The booth is a separate landmark. |
| [C36 angled opening](https://virtual.turbo360.com.au/metrotrains/flindersstreet/indexdata/c36_197/html5/3.jpg) | A different pair sits below the end clocks for Alamein, Glen Waverley and Lilydale. Keep the round support beside this opening separate from A and B. |
| [C35 main clocks](https://virtual.turbo360.com.au/metrotrains/flindersstreet/indexdata/c35_196/html5/2.jpg) · [C34 inside](https://virtual.turbo360.com.au/metrotrains/flindersstreet/indexdata/c34_195/html5/2.jpg) · [C32 outside](https://virtual.turbo360.com.au/metrotrains/flindersstreet/indexdata/c32_193/html5/0.jpg) | Use the middle post at the broad steps to check how well the fit carries across the hall. |

## Match the two pairs to the façade

The [City street-furniture register](https://discover.data.vic.gov.au/dataset/street-furniture-including-bollards-bicycle-rails-bins-drinking-fountains-horse-troughs-planter)
returned 76 assets within the recorded search box. Of 53 bollards, 49 are
classified as security bollards. All four cast-iron candidates share model
`200401-016` and colour Dark Brunswick Green. The register describes the
first pair about 9 and 11 m north of Victoria Police and the second near
Flawless Flowers. Installation dates are 30 August 2011 and 5 June 2012
respectively. The evaluation date of 28 February 2026 leaves use on
13 October 2026 unverified.

Project the four manually selected C36 post feet onto the
[common floor grid](commute_flinders_concourse.md). Fit all 24 assignments
to the four council points with a reflection for axis handedness, rotation,
translation and one uniform scale. The best fit has a root mean square
error of **0.202 m** across the posts. The runner-up has **0.707 m**.
The best scale is 4.411 m per grid interval. Neither the police booth nor
an indoor landmark sets that scale. The identities remain candidates.

| Opening | Candidate assets in sample order | Centre spacing | Angle to building edge | Angle to footpath edge |
| --- | --- | ---: | ---: | ---: |
| Straight, south to north | 1486723, 1486722 | 1.663 m | 0.13° | 1.86° |
| Angled, towards the clocks | 1508624, 1508623 | 2.315 m | 4.68° | 3.58° |

Both posts in each pair project within both corresponding edge segments.
Distances from the building edges are 0.62–0.63 m and 1.02–1.21 m
respectively. The [2023 footprints](https://discover.data.vic.gov.au/dataset/2023-building-footprints)
describe stacked building tiers. For structure 804817, use the 11 May 2023
tier 1146 at 10.4–15.2 m, vertices 72–73 and 74–75. Tiers 1148 and 1139
repeat the respective edges. The [footpath](https://discover.data.vic.gov.au/dataset/footpaths)
comparison uses asset 1388660 from the [surface review](commute_flinders_surface.md),
exterior vertices 9–10 and 13–14. Indices start at zero. These edges
check orientation. They cannot measure thresholds or clear passage.

## Locate the round bases

On each of the three camera faces sample seven pixels along each visible
base rim. Map the 42 samples to the common floor. Fit a circle per column
to the 14 points from C35 and C37 by least squares on
`2ax + 2by + c = x² + y²`. The centre is `(a, b)`. Reserve C36 for a
separate circle fit. All three views share the same tour and floor model.

| Column | Approximate latitude, longitude | Local x, y in metres | C35 vs C37 | C36 vs combined |
| --- | --- | --- | ---: | ---: |
| A, Swanston side | −37.81796, 144.96720 | −8.28, 9.85 | 0.06 m | 0.60 m |
| B, ATM side | −37.81798, 144.96715 | −13.08, 9.87 | 0.23 m | 1.52 m |

**Use these as search locations only.** The 4.80 m centre separation
depends on the scale. The middle post at the main clocks lands **3.43 m**
from entrance marker `13293687371`. The two may represent different points.
A close local fit to four exterior controls cannot establish comparable
accuracy at an indoor gate.

The [2018 city scan](https://discover.data.vic.gov.au/dataset/city-of-melbourne-3d-point-cloud-2018)
provides a separate check in plan. In an exploratory upper band
`−20 ≤ x < −5`, `6 ≤ y < 13` and `18 ≤ z < 24`, take the median y of
the returns in each of 15 one-metre x bins. Regress these medians on the
bin centres. The line from 363 points passes 0.42 m from A and 0.55 m
from B. Repeating in three 2 m height bands gives 0.43–0.44 m and
0.55–0.58 m. These returns cannot identify either indoor base or prove
a structural connection.

The local origin is G1 (`6738695240`). Positive x points at `13316343402`,
positive y to the left towards the clocks. Transform geographic points
to WGS 84 / UTM 55S (EPSG 32755). Treating the street register's separate
grid fields directly as coordinates in this frame would shift all four
points by 1.552 m. Use the geographic geometry throughout. For the scan,
retain the [earlier MGA 55 convention and height caveat](commute_flinders_gradient.md)
(EPSG 28355 with the same numeric origin longitude and latitude).
The LAS and catalogue height references disagree. Only plan alignment
is compared here.

## Reconcile the fare boundary

Along the local y axis the straight pair is 8.38 m towards the clocks
from the booth. The feed point is 4.99 m in the opposite direction.
The straight pair's midpoint is 14.18 m from the OSM entrance marker.
Leave the arch unassigned.

Use the midpoint of the paid and unpaid approaches between housings 7
and 8 from ANZ as the historical opening. Trace only the unpaid part from
the C37 mouth through the C36 bend to the last observed point. Measure
the opening's shortest distance to archived OSM way `717565131`.
The earlier indoor fit gave 7.41 m.

| Control points | Opening to mapped fence | Unpaid trace crosses fence |
| --- | ---: | --- |
| Four bollards | 9.11 m | Yes |
| Omit one in table order | 9.07, 9.23, 9.40, 8.49 m | All four |
| Straight pair only | 9.87 m | Yes |
| Angled pair only | 13.28 m | Yes |
| Four plus hypothetical clocks post to marker match | 6.59 m | Yes |

The four-post opening lies 9.34 m from the nearest of the 27 retained
turnstiles. The crossing at local (−3.23, 12.97) is 8.75 m from its
nearest turnstile. Moving each post pixel independently by ±2 in x and y
gives 256 corner combinations. Every trace crosses, with opening distances
of 8.92–9.29 m. These variations test sensitivity to picking the pixels.
They leave the floor model, source dates and mapped fence unchanged and
provide no statistical confidence interval.

**Next evidence needed.** Tie both round bases and the exterior pairs
to numbered Myki housings and the actual fare boundary on a dimensioned,
dated plan or in one field survey. Inspect the strip through the lane,
measure clear widths and thresholds, and check outbound operation for the
service date. Until then the discrepancy cannot justify a second barrier,
a map edit or an accessible journey claim.

## Reproduce the comparison

From the repository root in Anaconda Prompt, using the existing core environment.

```bat
conda run --no-capture-output -n homereach python -B scripts\check_routing_flinders_architecture.py
conda run --no-capture-output -n homereach python -B -m pytest tests\test_routing_flinders_architecture.py
```

[Command](../scripts/check_routing_flinders_architecture.py) ·
[Registration and sensitivity calculations](../scripts/routing_flinders_architecture.py) ·
[Council and scan checks](../scripts/routing_flinders_facade.py) ·
[Regression tests](../tests/test_routing_flinders_architecture.py)

The offline command checks pinned records and reruns the previous study.
`--json` emits the result. Exit 0 means reproduction succeeded, 1 means a
check failed and 2 indicates a missing input or dependency. The image
interpretation is manual. Optional source checks can run separately.

- `--city-dir city` expects [furniture.json](https://data.melbourne.vic.gov.au/api/explore/v2.1/catalog/datasets/street-furniture-including-bollards-bicycle-rails-bins-drinking-fountains-horse-/records?where=intersects%28geo_point_2d%2Cgeom%27POLYGON%28%28144.96691+-37.81808%2C144.96752+-37.81808%2C144.96752+-37.81753%2C144.96691+-37.81753%2C144.96691+-37.81808%29%29%27%29&limit=100) and
  [buildings.json](https://data.melbourne.vic.gov.au/api/explore/v2.1/catalog/datasets/2023-building-footprints/records?where=intersects%28geo_shape%2Cgeom%27POLYGON%28%28144.96691+-37.81808%2C144.96752+-37.81808%2C144.96752+-37.81753%2C144.96691+-37.81753%2C144.96691+-37.81808%29%29%27%29&limit=100). Save the two query responses under those
  names. The live register can change. The checked-in selection preserves
  the observations used here.
- `--las Tile_+016_+010.las` reads the original tile from the
  [2018 LAS archive](https://opendatasoft-s3.s3.ap-southeast-2.amazonaws.com/attachments/CoM_Point_Cloud_2018_LAS.zip).
- `--tour-dir tour` uses the [existing tour mirror layout](commute_flinders_concourse.md#reproduce-the-checks).
  `--osm data\raw\routing\victoria-261001.osm.pbf` needs pyosmium.
  `--gtfs data\raw\transport\gtfs.zip` checks the original schedule archive.

City of Melbourne street furniture, building footprints, footpaths and
point-cloud data selected and transformed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
Photographs remain with Metro Trains Melbourne and Turbo360.
Map data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright),
ODbL 1.0 via [Geofabrik Victoria](https://download.geofabrik.de/australia-oceania/australia/victoria-261001.osm.pbf),
1 October 2026. Schedule data derived from the State of Victoria,
Department of Transport and Planning, [GTFS Schedule](https://opendata.transport.vic.gov.au/dataset/gtfs-schedule),
CC BY 4.0.
