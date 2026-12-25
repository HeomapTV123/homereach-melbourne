# Can a dated photograph identify the H7–H8 Myki lane?

**The operator lane number remains unknown.** The clearest dated view
of the long row places H7 behind people. Two different positions for
that housing explain the same nine visible fronts. The historical
tactile approach still favours H7–H8.

**The readable labels belong elsewhere.** A photograph shows `EG-140`
beside a short railing. A separate photograph shows `EG-142` at both
ends of one group. Using either string for H7–H8 would assign a code
without a match to that opening.

![Two locations for H7 give identical visible geometry. EG-140 sits beside a different divider and two EG-142 labels appear together.](evidence/routing_flinders_labels_2026-12-25.svg)

[Full-size comparison](evidence/routing_flinders_labels_2026-12-25.svg) ·
[Photo records and pixel observations](evidence/routing_flinders_labels_sources_2026-12-25.json) ·
[Calculated results](evidence/routing_flinders_labels_2026-12-25.json) ·
[Historical rows and plans](commute_flinders_fareline.md)

## Which photographs cover the opening?

The service date is **13 October 2026 in Melbourne**. The seven photographs
below come from Marcus Wong’s Rail Gallery. Each original measures
1920 × 1280 pixels. The camera date agrees with the corresponding gallery
day in all seven cases. Calendar-day comparisons use those dates as
recorded. The check makes no time zone conversion or assumption about
camera clock accuracy.

| Date and photograph | Days from service | What the frame can establish |
| --- | ---: | --- |
| [14 Oct 2025 · H110_7078](https://railgallery.wongm.com/flinders-street-station/H110_7078.jpg.html) | −364 | Looking out towards Exit 1. Two ATMs, the round supports, clocks, rail and police booth locate the long row. People obscure the centre. |
| [15 Oct 2025 · H110_7238](https://railgallery.wongm.com/melbourne-station-signs/H110_7238.jpg.html) | −363 | Looking in between the supports. Four complete fronts at the ATM end. The photograph stops short of the candidate. |
| [25 Nov 2025 · H111_7954](https://railgallery.wongm.com/melbourne-station-signs/H111_7954.jpg.html) | −322 | Coffee HQ and the 2/3 lift behind two groups of five. The overhead sign is being installed. The plate at the inside end of the left group reads `EG-140`. |
| [26 Nov 2025 · H111_8202](https://railgallery.wongm.com/melbourne-station-signs/H111_8202.jpg.html) | −321 | Completed Swanston Street sign. A clearer view of the short rail between the same two groups. The small characters are less distinct. |
| [26 Nov 2025 · H111_8219](https://railgallery.wongm.com/melbourne-station-signs/H111_8219.jpg.html) | −321 | Seven housings between the standalone reader and the shop marked Rozzis. The left plate reads `EG-142`. |
| [23 Jan 2026 · H112_8807](https://railgallery.wongm.com/myki/H112_8807.jpg.html) | −263 | Seven housings beside a plain wall. Both ends read `EG-142`. One opening is visible on the right in this frame. |
| [10 Nov 2026 · H117_7048](https://railgallery.wongm.com/flinders-street-station/H117_7048.jpg.html) | +28 | Low sun, Coffee HQ, central railing and chequered booth. The five fronts to the right of the rail fit the middle group. This is the closest date in the sample. |

Only the first two frames cover the long row. The November 2026 view
provides a later check on **another section** of the fare line. It
cannot establish the configuration at H7–H8 in October.

## Where the 2025 view loses H7

Count from the blank front at the ATM end up to the H10–H11 railing.
The numbers in this review are local positions. The previous review
found ten housings in this section in [C20](https://virtual.turbo360.com.au/metrotrains/flindersstreet/indexdata/c20_181/html5/3.jpg)
and [C37](https://virtual.turbo360.com.au/metrotrains/flindersstreet/indexdata/c37_198/html5/1.jpg).
The tour was built in 2021. Its capture date is unknown.

In [the October original](https://railgallery.wongm.com/albums/flinders-street-station/H110_7078.jpg)
inspect approximately y = 680–820, measured from the top. The horizontal
front centres from the left are 653, 731, 810, 887, 965, 1043, 1235,
1311 and 1386 px. The sixth front is partly obscured. The stretch
between 1043 and 1235 px contains the obstruction. A small patterned
patch of flooring is visible beside it. The view does not show the
strip through the opening.

Assume the same ten positions, with both ends visible and one interior
front hidden. In each historical view, omit each of H2 through H9 in
turn and fit the remaining nine positions to the photo. The RMS is the
root mean square horizontal error over those nine positions.

| Tour template | Best omission | RMS | Next best | H7 x with historical gaps | H7 x with gaps interchanged |
| --- | --- | ---: | --- | ---: | ---: |
| C20 | H7 | 3.38 px | H6 at 26.14 px | 1120.8 px | 1153.5 px |
| C37 | H7 | 2.33 px | H3 at 24.23 px | 1117.7 px | 1160.8 px |

**Why H7 can be located only conditionally.** If the historical proportions
hold, H7 sits closer to H6. Now exchange the two spacings by replacing
the H7 coordinate with `H6 + H8 − H7` in the template. H7 moves closer
to H8. The wider gap moves from H7–H8 to H6–H7. Every observed point
stays fixed. Both arrangements fit equally well when H7 is hidden.
Only the [historical tactile observations](commute_flinders_tactile.md)
distinguish the two here. There is no evidence of a move in this test.

For each view, moving each of the nine observations independently by
either +2 or −2 px keeps H7 as the unique best omission in **512/512**
combinations. Repeating at ±5 px gives **512/512** again. These checks
sample the corners of two error ranges. They leave the historical
template, endpoints’ identities and count assumptions in place.
They give no probability of the layout remaining unchanged. Four
opposite-side fronts in H110_7238 fit the reversed H2–H5 order at
1.15 px RMS. This checks only the end of the row.

### How the perspective comparison works

For each ordered set, rescale the template and photo independently so
their first and last points become 0 and 1. For each interior pair
`(u, v)` compute `u (1 − v) / ((1 − u) v)`. Use the median of those
values for `k`. Predict the normalised photo position with
`u / (u + k (1 − u))` and transform back to photo pixels. This is a
one-dimensional perspective model for approximately collinear
fronts. Both fixed endpoints contribute zero to the reported RMS.
The fit uses a median and does not minimise squared error.

Template coordinates come from the [previous floor projections](evidence/routing_flinders_fareline_2026-12-25.json)
for H, M and B and directly from the two cube faces below for the
southern groups. Panel depth, imperfect alignment, stitching and lens
distortion can affect the comparison. No pixel distance is a clear width.

## What the equipment markings tell us

**Two short groups.** Read the [25 November original](https://railgallery.wongm.com/albums/melbourne-station-signs/H111_7954.jpg)
from left to right as B5 through B1, a divider, then M5 through M1.
Compare the [historical street view](https://virtual.turbo360.com.au/metrotrains/flindersstreet/indexdata/c30_191/html5/3.jpg)
and [paid side](https://virtual.turbo360.com.au/metrotrains/flindersstreet/indexdata/c22_183/html5/2.jpg).
The clearest `EG-140` plate is at x = 821–850 and y = 994–1006 on
the B1 candidate. The cropped text at the other end and the small
neighbouring plates remain incomplete in the record.

| Five fronts | RMS using B templates | RMS using M templates | Expected group wins at ±2 px | At ±5 px |
| --- | ---: | ---: | ---: | ---: |
| 25 Nov 2025 left, B | 0.44–0.67 px | 6.50–8.37 px | 32/32 | 26/32 |
| 25 Nov 2025 right, M | 5.07–5.55 px | 0.50–0.57 px | 32/32 | 24/32 |
| 10 Nov 2026 right, M | 6.66–7.22 px | 0.88–1.69 px | 32/32 | 26/32 |

Compare each group separately after reversing the street order. A win
requires every expected template to beat every competing template.
The loss of separation at ±5 px is a reason to keep the landmark checks.

**Two groups of seven.** Both photographs look into the station.
[C24](https://virtual.turbo360.com.au/metrotrains/flindersstreet/indexdata/c24_185/html5/3.jpg)
shows two groups separated by a central panel. The shop and fluted post
support [C27](https://virtual.turbo360.com.au/metrotrains/flindersstreet/indexdata/c27_188/html5/2.jpg)
for the November shop view. The wall on the left and the position near
the 8/9 end support [C28](https://virtual.turbo360.com.au/metrotrains/flindersstreet/indexdata/c28_189/html5/1.jpg)
for January. Both historical shapes fit **both** inward views at
0.89–1.10 px RMS. Reversing the order gives 9.91–18.79 px. The geometry
helps with orientation and offers little separation between locations.

The duplicate reading needs no cross-date match. In the
[January original](https://railgallery.wongm.com/albums/myki/H112_8807.jpg)
inspect x = 260–295, y = 936–952 and x = 1637–1688, y = 1022–1040.
The same string, **EG-142**, appears on distinct end panels with five
other housings between them. The string alone cannot distinguish
those two housings or select a lane. Its administrative meaning remains
unknown. There is no basis here for interpolating a sequence of codes.

## What would establish the operator ID and date?

[Metro’s station guide, pp. 4–6](https://ds12k1658w1f2.cloudfront.net/wp-content/uploads/2021/06/Flinders-St.-Station-DAT-TOC-version-update-Jan-21.docx.pdf#page=6)
distinguishes tactile routes near the clocks corner and nearer Southbank.
[Transport Victoria’s equipment guide](https://transport.vic.gov.au/help-and-support/public-transport-ticketing-help/myki-equipment)
explains gate types and wide passages. The [Victorian Auditor-General’s review](https://www.audit.vic.gov.au/report/modernising-myki?section=35346--1-our-key-findings)
documents installation of new readers on station gates. A reader face
can change. None of these sources links a visible plate or reader
to a numbered H7–H8 lane. Exit 1 is wayfinding. The numbers 32937
and 29420 locate tour hotspots.

1. For identity, seek an operator legend and dated layout tying the
   ATM end, first rail and H6–H8 to the physical lane and its readers.
   An unobstructed photograph of those landmarks and the strip could
   settle the gap position while leaving the operator number open.
2. For the service date, seek a record covering **13 October 2026**
   that ties the same lane to outbound availability during the morning
   study. A single arrow or open flap on a different day cannot do that.
3. For accessible routing, check clear width, thresholds and continuity
   through the opening and across the unpaid hall. The prior 9.73 m
   offset to the archived map fence is unchanged. The evidence leaves
   the connection to `sEN2` and any second gate unresolved.

No map node, entrance, walking edge, trip time or passenger estimate
is assigned. The physical review remains partial.

## Reproduce the review

From the repository root in Anaconda Prompt, run the following.

```bat
conda run --no-capture-output -n homereach python -B scripts\check_routing_flinders_labels.py
conda run --no-capture-output -n homereach python -B -m pytest tests\test_routing_flinders_labels.py
```

[Command](../scripts/check_routing_flinders_labels.py) ·
[Calculations](../scripts/routing_flinders_labels.py) ·
[Tests](../tests/test_routing_flinders_labels.py)

The offline command checks pinned files, replays the historical review
and compares the manual observations. Use `--json` for the saved result
format. With `--photo-dir photos`, supply the seven unmodified JPEGs
named by their gallery IDs, for example `photos\H110_7078.jpg`. The
`original` links in the source JSON identify the exact files. This
optional check uses Pillow to compare dimensions and camera timestamps
after verifying each SHA-256 hash. The command never downloads images.

Exit 0 means the calculation reproduced. Exit 1 signals an inconsistent
input and exit 2 a missing file or dependency. Reading labels, recognising
landmarks and placing the centres are manual observations. No source
photographs are redistributed. See the [previous review](commute_flinders_fareline.md#reproduce-the-check)
for the plan, tour, map and timetable sources and attribution.
