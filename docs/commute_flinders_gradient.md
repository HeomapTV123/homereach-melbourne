# Can we place the 8.37% section on the Swanston exit walk?

**Inspect the final approach to the clocks first.** Two ways of sampling
a 2018 surface model reproduce the rounded percentage near the station
outline, at different positions. Neither reproduces both reported
heights. Nearby 3D points span several metres vertically and have no
ground classification. The grade of the walking surface remains unknown.

![Surface heights, endpoint tests and the spread of points near the building](evidence/routing_flinders_gradient_2026-12-24.svg)

## What the record represents

The [surface review](commute_flinders_surface.md) measured a 48.650 m
candidate walk from the Swanston Street gate to the foot of the clocks
steps. City footpath 1388660 overlaps the final 43.595 m, starting
5.055 m from the gate. Keep the same walk and finish throughout.

A [query for the entire asset](https://data.melbourne.vic.gov.au/api/explore/v2.1/catalog/datasets/footpath-steepness/records?where=mcc_id%3D1388660&limit=100)
returned 24 records. Of those, 21 have the same polygon fragments
as the earlier bounding-box query for this ID. The other three have
representative points and no polygons. They provide no line endpoints.
All 24 carry the same measurement. The nearby asset 1388662 stays
outside the walk.

The city's [footpath steepness dataset](https://discover.data.vic.gov.au/dataset/footpath-steepness)
describes gradients by section distance and percentage. The values
for this ID are internally consistent.

| Record field | Value |
| --- | ---: |
| Low and high levels | 7.75 m and 9.43 m |
| Height difference | 1.68 m |
| Recorded section length | 20.08 m |
| 100 × 1.68 / 20.08 | 8.3665%, rounded to 8.37% |

The catalogue gives no surveyed alignment for this section. It might
follow another line through the asset. The rail timetable's 84 seconds
provide no height information.

## Test the possible positions

We test one hypothesis. A contiguous 20.08 m section follows the mapped
walk entirely inside the footpath polygon. Measure along each bend.
The earliest possible start is 5.055 m from the gate and the last
is 28.570 m. Starting there ends exactly at the clocks. That last
start lies 0.724 m past the projected building outline at 27.846 m.
The straight chord between its endpoints measures just 18.699 m.

The May 2018 [digital surface model](https://discover.data.vic.gov.au/dataset/digital-surface-model)
includes structures as well as terrain. We compared the absolute
difference between its two endpoint heights, divided by the section
length, with the published percentage. We allow both directions because
the record does not identify the higher end. A separate numerical
check compares both height values, sorted and rounded to two decimals.

We evaluated every integer millimetre of possible starting distance,
including both limits. The 23,516 positions reduce to **606 distinct
pairs of 10 cm cells**. Repeated positions within a pair add no new
height measurements. Change the size of the square around each cell
and use the median within each square. The single pixel is the
unsmoothed control.

| Pixel window | Pairs rounding to 8.37% | Start from gate | End from gate | Pairs matching both levels |
| --- | ---: | --- | --- | ---: |
| 1 × 1 | 0 | — | — | 0 |
| 3 × 3 | 0 | — | — | 0 |
| 5 × 5 | 0 | — | — | 0 |
| 7 × 7 | 1 | 28.455–28.460 m | 48.535–48.540 m | 0 |
| 9 × 9 | 1 | 28.505–28.551 m | 48.585–48.631 m | 0 |
| 11 × 11 | 0 | — | — | 0 |

The two matches use surface heights of approximately 9.687 and 8.006 m,
then 9.705 and 8.025 m. Both end short of the finish. These narrow
intervals are changes in raster cell selection. They give no
millimetre-level location accuracy. Trying many positions and window
sizes can produce coincidental matches. No window size is calibrated
to the council's method, and the grade records do not establish a
common height reference with these tiles.

## Why the surface model cannot validate the pavement

Hold the finish fixed and take the median of 7 × 7 pixels at each end.
The model gives 9.632 m at the trial start and 8.016 m at the clocks,
or an apparent 8.05% drop using unrounded heights. Translate both
sampling locations together by −0.5, 0 or +0.5 m in each grid axis.
The nine outcomes span **6.48% to 34.49%**. This is a sensitivity test
of the imagery, with no claim about map error or possible pavement slopes.

The city's [May 2018 3D point cloud](https://discover.data.vic.gov.au/dataset/city-of-melbourne-3d-point-cloud-2018)
helps explain the instability. The following ranges use every point
within one metre in plan at each location. Points may appear in more
than one neighbourhood. Both products have the same capture month.
They cannot establish independent ground truth.

| From gate | Location | Points | Vertical range within the cloud |
| ---: | --- | ---: | ---: |
| 27.846 m | Projected building edge | 45 | 6.15 m |
| 28.010 m | Footway join | 45 | 6.16 m |
| 28.570 m | Trial start if the section ends at the clocks | 42 | 5.90 m |
| 30.000 m | Beyond the edge | 11 | 0.06 m |
| 35.050 m | Turn towards the clocks | 10 | 0.88 m |
| 48.650 m | Foot of the steps | 11 | 0.26 m |

The candidate start is close to a sharp change in what the model sees.
The selected points carry LAS class 0. We cannot identify which, if
any, lie on the pavement or infer a physical step from the spread.

There is also a height reference conflict. The city catalogue specifies
Australian Height Datum (AHD). The original LAS tile's projection
metadata names **EGM96 geoid height**. Preserve both labels. Use only
within-cloud ranges for the comparison and keep absolute LAS heights
separate from the raster. No vertical conversion was attempted.

We used the GeoTIFF's WGS84 UTM zone 55S grid, treating the embedded
tie point as the first pixel centre. The LAS tile uses GDA94 / MGA
zone 55. For proximity only we projected the map's numeric longitude
and latitude on the GDA94 grid. The map epoch is unknown. This nominal
alignment cannot identify a door sill or a precise lane. A different
datum or alignment could change the points selected.

## Physical review checklist

Use the mapped distances to find landmarks. Establish actual distances
and levels independently. Record the observation date, measurement
method and uncertainty. Separate historical evidence for 13 October
2026 from anything observed later.

| Location | Evidence to collect |
| --- | --- |
| Upper LI5 doors to Swanston Street | Follow the corner-side tactile guidance. Identify the outbound wide Myki lane relative to fixed landmarks. Record clear width, direction and any assistance requirement. |
| Gate through entrance and corridor, 0–9.873 m | Record any door, sill, lip, narrow point and change in level. Identify where the published station walkway actually ends. |
| Building edge and paving join, about 27.8–30 m | Locate the transition on the ground. Establish a common height reference and measure before and after the edge. |
| Turn at 35.050 m and approach to 48.650 m | Measure the horizontal run, rise or fall and crossfall on each uninterrupted section, splitting at bends and grade breaks. Stop at the lower stair landing. |
| Asset 1388660 | Seek the source survey line and both endpoint levels, horizontal and vertical datums, survey date and distance convention from the asset owner. |

[Metro's station guide, pages 4–6](https://ds12k1658w1f2.cloudfront.net/wp-content/uploads/2021/06/Flinders-St.-Station-DAT-TOC-version-update-Jan-21.docx.pdf)
supports a corner-side Swanston wide barrier and tactile guidance.
It does not name an OSM turnstile or measure the approach to the
clocks. Keep the [LI5 level and fare-lane questions](commute_flinders_levels.md)
open. The [turnstile comparison](commute_flinders_turnstiles.md)
locates the mapped crossing and examines nearby tactile tags. A dated
route survey and operating records serve different purposes.

## Reproduce the review

Run the offline [check](../scripts/check_routing_flinders_gradient.py)
and [tests](../tests/test_routing_flinders_gradient.py) from the project root.

```bat
conda run --no-capture-output -n homereach python -B scripts\check_routing_flinders_gradient.py
conda run --no-capture-output -n homereach python -B -m pytest -q tests\test_routing_flinders_gradient.py
```

Use `--json` for the [recorded result](evidence/routing_flinders_gradient_2026-12-24.json).
The [calculation](../scripts/routing_flinders_gradient.py) reuses
the pinned prior walk and [city fragments](evidence/routing_flinders_surface_city_2026-12-24.json).
The [new evidence](evidence/routing_flinders_gradient_city_2026-12-24.json)
adds the three missing-shape rows, 6,581 selected surface cells and
209 point records. The code stores consecutive cells by zero-based
row and first column. Divide each integer height by one million for
metres. LAS point integers use the recorded scale and origin. Storage
precision is independent of survey accuracy.

Optional arguments can be combined to compare original sources.
The default run requires no downloads.

| Argument | Source |
| --- | --- |
| `--asset` | Saved JSON from the full asset query above |
| `--dsm` | `COM_E7.tif` in the [city DSM archive](https://s3-ap-southeast-2.amazonaws.com/gis-opendata-com/2018-DSM/CoM_DSM_2018.zip). Requires GDAL's `gdal_translate` on PATH. |
| `--las` | `LAS/Tile_+016_+010.las` in the [city point cloud archive](https://opendatasoft-s3.s3.ap-southeast-2.amazonaws.com/attachments/CoM_Point_Cloud_2018_LAS.zip) |
| `--osm`, `--gtfs`, `--city-dir` | Original sources described in the [surface review](commute_flinders_surface.md#reproduce-the-checks) |

The two large ZIP archives are approximately 13 GB and 4.3 GB.
Their [surface index](https://data.melbourne.vic.gov.au/api/explore/v2.1/catalog/datasets/digital-surface-model/attachments/dsm_tile_index_kml)
and [cloud index](https://data.melbourne.vic.gov.au/api/explore/v2.1/catalog/datasets/city-of-melbourne-3d-point-cloud-2018/attachments/tile_index_kml)
identify the tiles. The checks use the original unzipped file hashes.
The original inputs reproduced the offline JSON. A separate calculation
using the TIFF pixel centres, unrounded cell values and a direct walk
through the LAS records reproduced the matches, shift tests and ranges.

Exit 0 means the evidence reproduced. Invalid inputs give exit 1 and
missing files or dependencies give exit 2. The section endpoints,
walking grade, crossfall, threshold and passenger time remain null.
No timetable, routing or explorer values change.

## Data credits

City of Melbourne, Footpath steepness, Digital Surface Model and
City of Melbourne 3D Point Cloud 2018, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
Selected rows, cells and points, coordinate projection, rounding,
profiles and comparisons by HomeReach. Original datasets are linked above.

Street data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright),
[ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/), via Geofabrik
Victoria, 1 October 2026. Schedule context derived from the State of
Victoria, Department of Transport and Planning,
[GTFS Schedule](https://opendata.transport.vic.gov.au/dataset/gtfs-schedule),
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
