# Flinders Street fare boundary and Myki gate identifiers

**H7–H8 remains the best historical match for the tactile approach from
the platforms 8/9 lift.** Count metal housings from the blue ANZ machines,
including the blank end. H7 and H8 are local labels for two neighbouring
housings. They bracket one opening. The public evidence reviewed here
leaves the operator's lane number unknown.

**The fare line still conflicts with the map.** The opening falls 9.73 m
from the archived fence in the six-corner fit. The unpaid strip intersects
that fence in all five plan fits. A crossing on this overlay cannot establish
another physical gate. The connection to `sEN2` remains unresolved for
13 October 2026. No entrance, walking edge, feed correction or time is
assigned.

![Plan overlay with three supports and a separate schematic of the long, middle and Bakehouse gate rows. Three rails interrupt the count.](evidence/routing_flinders_fareline_2026-12-25.svg)

[Full-size diagram](evidence/routing_flinders_fareline_2026-12-25.svg) ·
[Input observations and source hashes](evidence/routing_flinders_fareline_sources_2026-12-25.json) ·
[Complete results](evidence/routing_flinders_fareline_2026-12-25.json) ·
[Previous four-bollard fit](commute_flinders_architecture.md)

The [dated equipment review](commute_flinders_labels.md) compares the
three rows with later photographs, checks repeated base labels and tests
two possible positions for H7 behind an obstruction.

## What the drawings establish

The [Our Station Flinders Street project](https://flindersstreetstation.com.au/about.php)
by Jenny Davies presents two useful historical drawings. Use the native
JPEGs for pixel locations. The website scales the pictures for display.

| Source | What to inspect | Limits |
| --- | --- | --- |
| [First level](https://flindersstreetstation.com.au/under-the-clocks.php) · [first.jpg](https://flindersstreetstation.com.au/images/flinders-street-station-1-first-floor.jpg) | Booking hall under the dome, ticket checking hall, supports and dimensioned offices on the right | Annotations give a rough scale. No verified as-built date for this image. |
| [Concourse](https://flindersstreetstation.com.au/concourse.php) · [floor.jpg](https://flindersstreetstation.com.au/images/flinders-street-station-concourse.jpg) | The same corner, turned roughly a quarter turn, with the concourse extending to the right | Some symbols sit under the website highlight. The two images may share source material. |
| [Heritage Victoria permit P33487, pp. 2–4](https://www.heritage.vic.gov.au/__data/assets/pdf_file/0038/566867/9-Permit-P33487_Redacted.pdf#page=2) · [heritage impact statement, p. 5](https://wongm.com/wp-content/uploads/2022/04/Metro-Tunnel-VHR-H1083-Flinders-Street-Station-Heritage-Impact-Statement.pdf#page=5) | Entries 22–56 list 35 architectural sheets issued for review on 29 November 2021. The ground-floor entries include A0551, A1010, A2002 and A2003. | The index describes Degraves works. We checked sheet titles and scope. We did not obtain an endorsed Swanston Street gate layout from this index. |

The historical drawings separate booking and ticket checking. Projecting a
modern gate row onto the old architecture tests alignment. It cannot date
the installation of a gate or establish that an earlier checking position
remained in use.

### Use the third support as a check

A and B flank the central arch in [C35](https://virtual.turbo360.com.au/metrotrains/flindersstreet/indexdata/c35_196/html5/0.jpg) and appear from the
opposite side in [C37](https://virtual.turbo360.com.au/metrotrains/flindersstreet/indexdata/c37_198/html5/1.jpg). C is the separate round support
beside the end clocks, visible in [C36](https://virtual.turbo360.com.au/metrotrains/flindersstreet/indexdata/c36_197/html5/3.jpg) and [C35](https://virtual.turbo360.com.au/metrotrains/flindersstreet/indexdata/c35_196/html5/3.jpg).
Use the [floor grid](commute_flinders_concourse.md#how-far-the-views-overlap)
and previous circle fits for A and B. Fit C separately using ten visible
rim samples in C36 and eight in C35. The source coordinates start at the
top left of each original face.

Rotate, translate and uniformly scale the floor grid so that A and B
coincide with two symbols on a drawing. Keep C out of this fit. The floor
and drawing have the same handedness. For a point `z` in the floor grid
the corresponding drawing point is `u + (z − A)(v − u)/(B − A)` in complex
coordinates, with `u` and `v` the two drawing marks.

| Drawing | A and B in pixels | C read from drawing | Predicted C from C36 | Miss from C36 | Miss from C35 |
| --- | --- | --- | --- | ---: | ---: |
| First level, 3000 × 500 | (193, 90), (238, 90) | (121, 169) | (120.60, 168.89) | 0.41 px | 1.79 px |
| Concourse, 1750 × 600 | (370, 279), (370, 324) | (289, 203) | (291.11, 206.60) | 4.17 px | 2.70 px |

Swapping A and B misses C by 246.58 and 250.94 pixels respectively in
C36. This supports the order of the columns. The symbols are several
pixels across. A subpixel numerical residual cannot establish survey
precision or the age of the fabric.

### Use printed dimensions as a scale check

Five manual readings from the first-level sheet give 0.0941–0.0960 m
per pixel. The median is 0.095603 m per pixel.

| Room label | Axis | Dimension read | Span in pixels |
| --- | --- | ---: | ---: |
| 2 | Horizontal | 20 ft 2 in | 65 |
| 2 | Vertical | 15 ft 9 in | 51 |
| 8 | Horizontal | 71 ft 2 in | 226 |
| 8 | Vertical | 22 ft 7 in | 72 |
| 15 | Horizontal | 20 ft 5 in | 65 |

The 45-pixel A–B separation gives **about 4.30 m** by the room scale,
**4.62 m** by the six exterior corners below and **4.80 m** by the
previous bollards. Small lettering, wall endpoints, image reproduction,
floor projection and differences between building tiers all matter.
Keep those estimates separate. None can establish lane clearance.

## Reconstruct the photographed boundary

Use the original [Metro tour](https://www.metrotrains.com.au/station-accessibility-features/virtual-station-tours/)
and [station accessibility guide, pp. 4–6](https://ds12k1658w1f2.cloudfront.net/wp-content/uploads/2021/06/Flinders-St.-Station-DAT-TOC-version-update-Jan-21.docx.pdf#page=4).
The guide distinguishes the unpaid side near the street from the paid
side towards the lifts. It describes directional tactiles at the wide
barrier nearest the corner. The tour was built in 2021. Its capture date
is unknown.

Count the **24 visible housings** along three groups. H1–H14 follow the
long row from ANZ towards the divider by the police booth. M1–M5 follow
the middle group from that divider. B1–B5 continue to the Bakehouse.
The diagram shows this order schematically. Only the long row has its
unpaid base positions drawn on the geographical overlay.

Three railings interrupt the 23 consecutive intervals.

| Rail | Evidence from opposite sides |
| --- | --- |
| H10 to H11 | [C20 paid](https://virtual.turbo360.com.au/metrotrains/flindersstreet/indexdata/c20_181/html5/3.jpg) · [C37 unpaid](https://virtual.turbo360.com.au/metrotrains/flindersstreet/indexdata/c37_198/html5/1.jpg) |
| H14 to M1 | [C20 paid](https://virtual.turbo360.com.au/metrotrains/flindersstreet/indexdata/c20_181/html5/0.jpg) · [C37 unpaid](https://virtual.turbo360.com.au/metrotrains/flindersstreet/indexdata/c37_198/html5/0.jpg) |
| M5 to B1 | [C22 paid](https://virtual.turbo360.com.au/metrotrains/flindersstreet/indexdata/c22_183/html5/2.jpg) · [C30 unpaid](https://virtual.turbo360.com.au/metrotrains/flindersstreet/indexdata/c30_191/html5/3.jpg) |

This leaves **20 other intervals**. Actual passenger capacity, direction,
clear width and the number open on the service date are unknown.

### Four wider gaps and eight tour markers

Within each uninterrupted group, project housing bases to a local floor
plane and measure consecutive separations along the first-to-last line.
Rank the separations in each camera independently. The same interval
ranks first in every corresponding view. The ratio compares that spacing
with the median for that camera and group. Base-centre distances include
the housings themselves.

| Local gap | Paid view and marker | Unpaid view and marker | Largest spacing / median |
| --- | --- | --- | ---: |
| **H7–H8** | [C20](https://virtual.turbo360.com.au/metrotrains/flindersstreet/indexdata/c20_181/html5/3.jpg) · 32937 | [C37](https://virtual.turbo360.com.au/metrotrains/flindersstreet/indexdata/c37_198/html5/1.jpg) · 29420 | 1.365–1.550 |
| H13–H14 | [C20](https://virtual.turbo360.com.au/metrotrains/flindersstreet/indexdata/c20_181/html5/0.jpg) · 15774 | [C37](https://virtual.turbo360.com.au/metrotrains/flindersstreet/indexdata/c37_198/html5/0.jpg) · 29424 | 1.493–1.520 |
| M1–M2 | [C20 left](https://virtual.turbo360.com.au/metrotrains/flindersstreet/indexdata/c20_181/html5/0.jpg) · [right](https://virtual.turbo360.com.au/metrotrains/flindersstreet/indexdata/c20_181/html5/1.jpg) · 15775 | [C38 left](https://virtual.turbo360.com.au/metrotrains/flindersstreet/indexdata/c38_199/html5/1.jpg) · [right](https://virtual.turbo360.com.au/metrotrains/flindersstreet/indexdata/c38_199/html5/2.jpg) · 32938 | 1.312–1.355 |
| B4–B5 | [C22](https://virtual.turbo360.com.au/metrotrains/flindersstreet/indexdata/c22_183/html5/3.jpg) · 15781 | [C30](https://virtual.turbo360.com.au/metrotrains/flindersstreet/indexdata/c30_191/html5/3.jpg) · 32945 | 1.558–1.566 |

C30 also shows the middle group. Its largest interval is M1–M2. The
numbers above are hotspot keys in the [tour index](https://virtual.turbo360.com.au/metrotrains/flindersstreet/indexdata/index.xml)
and [English labels](https://virtual.turbo360.com.au/metrotrains/flindersstreet/indexdata/index_messages_en.xml).
Project each marker's horizontal bearing between the corresponding
base bearings, accounting for cube seams. All eight fall inside their
respective angular spans. Holding each marker fixed and shifting each
flanking base horizontally by ±2 pixels preserves all eight matches in
all four sign combinations. At ±5 pixels seven remain stable. **29420
in C37** can fall outside. Marker placement is approximate.

H7–H8 also has [separate tactile evidence](commute_flinders_tactile.md)
and the [paid-side approach](https://virtual.turbo360.com.au/metrotrains/flindersstreet/indexdata/c21_182/html5/2.jpg). The other three openings have
no demonstrated continuation of that same strip. The numbers cannot
be substituted for a gate ID, a GTFS entrance suffix or an OSM node.

### What later signs can establish

A [12 July 2024 photograph by Marcus Wong](https://railgallery.wongm.com/flinders-street-station/H102_2151.jpg.html)
shows the old validated-area sign with the gates farther inside.
[C38 looking towards the arches](https://virtual.turbo360.com.au/metrotrains/flindersstreet/indexdata/c38_199/html5/2.jpg) shows more than one overhead
sign and rectangular as well as round supports. The photograph alone
cannot date a relocation or identify H7–H8. A [26 November 2025
photograph](https://railgallery.wongm.com/melbourne-station-signs/H111_8270.jpg.html)
shows **Exit 2** for Swanston Street. This is a public wayfinding number.
Neither photograph establishes an individual lane identifier.

## Compare with the archived fare fence

Use the first-level drawing's three candidate frontage segments and the
City of Melbourne [2023 building footprints](https://discover.data.vic.gov.au/dataset/2023-building-footprints).
Pair their ends in order with zero-based exterior vertices 72–73,
74–75 and 76–1 on tier 1146 of structure 804817. The last pair spans
the wrap around the polygon at the main clocks. The footprint describes
an upper building tier. The chosen corners are hypotheses. The source
file adds vertex 1 to the [previous city selection](evidence/routing_flinders_architecture_sources_2026-12-25.json).

Reflect from image to map coordinates. Fit one rotation, translation and
scale to the six corners. Leave the fence, booth and bollard feet out of
the fit. Measure the midpoint of the two H7–H8 tactile approaches against
OSM way `717565131`. Check only the observed unpaid trace, from the
C37 approach through the C36 turn to the last sample. The straight
segments approximate the photographed strip.

| Controls | Corner RMS error | Opening to fence | Crossing to nearest retained turnstile |
| --- | ---: | ---: | ---: |
| All six | 0.580 m | 9.73 m | 8.48 m |
| Omit straight frontage | 0.337 m | 9.33 m | 8.94 m |
| Omit angled frontage | 0.529 m | 9.96 m | 8.22 m |
| Omit main clocks | 0.564 m | 9.18 m | 8.64 m |
| All six at the room scale | 0.898 m | 8.97 m | 8.40 m |

All five traces cross. Each RMS error describes the controls used in
that row. The four held-out bollards miss their registered positions by
1.48–1.67 m in the six-corner fit. The fits share photographs and
assumptions. They do not give five independent confirmations of a
physical barrier. The geometry cannot distinguish changes over time
from projection or mapping errors.

**Evidence needed to finish.** A dated Swanston Street gateline drawing
or field survey must tie the three supports and at least one identifiable
row end to the individual Myki lanes. The most useful match would show
the two sides of H7–H8 and the rail at H10–H11 in the same record.
Check for a continuous strip through the opening, an unobstructed unpaid
connection, clear width and thresholds. Verify outbound operation on
13 October 2026 separately. No public numbering schedule for this row
was established in this review.

## Reproduce the check

Run from the repository root in Anaconda Prompt.

```bat
conda run --no-capture-output -n homereach python -B scripts\check_routing_flinders_fareline.py
conda run --no-capture-output -n homereach python -B -m pytest tests\test_routing_flinders_fareline.py
```

[Command](../scripts/check_routing_flinders_fareline.py) ·
[Calculations](../scripts/routing_flinders_fareline.py) ·
[Tests](../tests/test_routing_flinders_fareline.py)

The offline calculation checks the archived inputs and reruns the prior
review. `--json` emits the result. Exit 0 means reproduction succeeded,
1 means a check failed and 2 indicates a missing file or dependency.
The script checks the recorded observations. Reading room labels,
recognising railings and matching supports remain manual work.

For an optional source replay use the [earlier options](commute_flinders_architecture.md#reproduce-the-comparison).
Add [C22 face 2](https://virtual.turbo360.com.au/metrotrains/flindersstreet/indexdata/c22_183/html5/2.jpg) to the 66-image mirror as
`tour\c22_183\html5\2.jpg`. `--drawing-dir plans` expects the five
unmodified originals named in `originals` in the source JSON. The
identifiers and hashes let reviewers check local copies. No images
or permit pages are redistributed.

Historical plans via Our Station Flinders Street, Jenny Davies. Permit
index from Heritage Victoria. Photos from Metro Trains Melbourne /
Turbo360 and Marcus Wong. City of Melbourne footprint and street furniture
data selected and transformed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
Map © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright),
ODbL 1.0 via [Geofabrik Victoria](https://download.geofabrik.de/australia-oceania/australia/victoria-261001.osm.pbf),
1 October 2026. Schedule derived from the State of Victoria, Department
of Transport and Planning, [GTFS Schedule](https://opendata.transport.vic.gov.au/dataset/gtfs-schedule),
CC BY 4.0.
