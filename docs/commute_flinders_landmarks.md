# Flinders Street photographic evidence for LI5 and the wide Myki gate

**The station guide supports a connection from the platform lifts through
a wide barrier near the corner of Swanston and Flinders Streets.** The
photographs help locate the gate bank and separate two lifts serving
platforms 8 and 9. Within these sources, no image identifies the upper
LI5 doors and follows the tactile strip through a particular gate.
The physical review remains partial for 13 October 2026.

**Follow-up** — The [panorama review](commute_flinders_tactile.md)
identifies the signed upper doors and a different gate row to inspect
first. The earlier comparison below preserves the limits of the
original eleven sources. The route to G1 remains a map comparison.

![The LI5 corridor, Degraves subway connection, neighbouring lift, two Swanston entrances and gate order near the police booth](evidence/routing_flinders_landmarks_2026-12-25.svg)

[Source records and observations](evidence/routing_flinders_landmarks_sources_2026-12-25.json) ·
[Additional map records](evidence/routing_flinders_landmarks_osm_2026-12-25.json) ·
[Computed results](evidence/routing_flinders_landmarks_2026-12-25.json)

## What the plans establish

The [DTP precinct diagram](https://www.ptv.vic.gov.au/assets/DTP1124-FlindersStreetStation-Precinct-Map_Degraves-Subway_web_Stage-1_v3.pdf#page=1) shows
the concourse, platform lifts, a mobility-aid exit towards Flinders
and Swanston Streets, police and customer service. It is an isometric
wayfinding diagram from a construction stage when Campbell Arcade was
marked closed. Use it to identify groups of features. It provides no
surveyed door positions, strip alignment or individual lane widths.

[Metro’s companion guide](https://ds12k1658w1f2.cloudfront.net/wp-content/uploads/2021/06/Flinders-St.-Station-DAT-TOC-version-update-Jan-21.docx.pdf)
describes the stairs under the clocks and level Swanston entrances
on page 4. Page 5 locates the customer service window ahead and to
the right **when entering** near the corner. Page 6 describes a
wide barrier with directional guidance between the entrance and
the barrier, then between the barrier and the platform lifts.
It also describes a separate wide barrier towards Southbank.
A photo of tactile paving at a Swanston gate needs a second landmark
to establish which end it shows.

The [Metro virtual tour index](https://www.metrotrains.com.au/station-accessibility-features/virtual-station-tours/)
links to both the guide and a panorama. The viewer reported a graphics
compatibility error during this review. No panorama observation enters
the results. The guide and this index count as one source of layout
evidence.

## Two lifts serving the same platforms

The schedule contains four bidirectional elevator rows for these
platforms. Stop `12205` serves platform 8 and `12204` serves platform 9.
Each has a 120-second elevator link to **both** destinations below.
Filter for elevator mode 5. Two separate stair rows also end at dDP8.

| Evidence | LI5, Swanston concourse | dDP8, Degraves subway |
| --- | --- | --- |
| GTFS levels from platform | 0 → 1 | 0 → −1 |
| OSM levels from platform | −1 → 0 | −1 → −2 |
| Mapped lift | [5856680745](https://www.openstreetmap.org/node/5856680745) | [638049332](https://www.openstreetmap.org/node/638049332) |
| Concourse or subway join | 13055350562 | 638049333 |
| Feed point to lift node | 6.963 m | 10.290 m |
| Feed point to join | 2.065 m | 0.766 m |

The lift nodes are 62.847 m apart. The two GTFS points are 80.008 m
apart and each lies closer to the connecting junction than to the
lift node. These records represent different positions. Do not treat
their separation as an added walk, or move the shaft to the feed point.

Both links touch the same two named platform outlines. On the
concourse side, the platform connection uses ways `1166108780`
and `1166108781`. The assumed upper spur `1420649139` joins the
corridor. At the other lift, way `1159871378` joins both platform
outlines directly at the lift. Way `1416655784` connects to two
footways named Degraves Street Subway at map level −2.
The [platform 8 identifier conflict](commute_flinders_levels.md)
remains recorded. The check uses the outline names and shared nodes.

Page 14 of Metro’s guide describes the **platform side** of the
concourse lift. Looking out towards the Elizabeth Street end, platform
9 is on the left and 8 on the right. The mapped lower spur points
249.720° from true north and puts the named outlines on those sides.
The upper spur points 71.694°. These are bearings along mapped lines.
The upper door position, opening direction and landing clearance remain
unmeasured.

## Photographs to compare

Dates below are capture dates supplied by the photographer. The
construction update gives a publication month. It gives no capture
date for the lift image. Follow the links for the original photographs.

| Source | What is visible | How to use it |
| --- | --- | --- |
| [Victoria’s Big Build, February 2025, p. 5](https://bigbuild.vic.gov.au/__data/assets/pdf_file/0011/915950/MT-TH-Construction-Update-Feb-2025.pdf#page=5) | Tiled arch marked 8 and 9, lift doors and a ribbed strip | The caption and project identify the subway connection. Exclude it as a view of the upper LI5 doors. |
| [Marcus Wong, 14 October 2025](https://railgallery.wongm.com/flinders-street-station/H110_7087.jpg.html) and [24 March 2026](https://railgallery.wongm.com/flinders-street-station/H113_8643.jpg.html) | Lift sign and columns 6 and 7. A ribbed branch is visible in the first photo. | These are LI4 views. LI4 is 16.975 m from LI5. The LI5 trace passes the LI4 junction without visiting the LI4 lift. |
| [Marcus Wong, 24 March 2026](https://railgallery.wongm.com/flinders-street-station/H113_8860.jpg.html) | Steps and handrails below the clocks | Distinguishes the sEN1 approach from the candidate level exit. |
| [Marcus Wong, 14 October 2025](https://railgallery.wongm.com/flinders-street-station/H110_7078.jpg.html) | Exit 1 sign, gate array and police booth on the right | Establishes a useful landmark for the main bank. |
| [Marcus Wong, 22 February 2013](https://railgallery.wongm.com/myki/E120_7797.jpg.html) | Police booth, a fence panel, gate groups and a textured strip towards the end of the right-hand bank | The strongest reviewed view of their relative positions. The photograph predates the service by over 13 years. |
| [Marcus Wong, 26 November 2025, outward view](https://railgallery.wongm.com/melbourne-station-signs/H111_8270.jpg.html) | Exit 2, Swanston Street, wheelchair symbol and a checked facade on the left | The floor and individual lane are outside the useful part of the frame. |
| [Marcus Wong, 26 November 2025, inward view](https://railgallery.wongm.com/melbourne-station-signs/H111_8219.jpg.html) | Rozzis sign beside another view of gates | Check the location independently. These two photographs share a date. Their viewpoints need separate matches. |
| [WheelEasy, undated](https://wheeleasy.org/explore/flinders-street-railway-station) | A floor strip turns towards a gate array. The caption points towards the Arts Centre. | A useful comparison for the southern end. A page update cannot date the photograph or place the strip at sEN2. |

## Separate the entrance references

The table uses straight distances from OSM markers to mapped landmark
points. Retail locations can move. The booth and shop symbols have
no surveyed edges in this comparison. No distance establishes a camera
position by itself.

| Feed candidate | OSM marker | OSM ref | To police booth | To Rozzis |
| --- | ---: | ---: | ---: | ---: |
| sEN1, clocks | 13293687371 | 1 | 26.122 m | 71.254 m |
| sEN2, corner side | 13316343402 | 1 | **6.996 m** | 39.779 m |
| sEN3, southern pair | 13306187131 | 2 | 48.677 m | **5.385 m** |
| sEN3, southern pair | 13306187130 | 2 | 56.911 m | 12.147 m |

The two Swanston stops share the feed name `Swanston St`.
The three numbering systems cannot be joined by digit. For example,
the marker matched to sEN2 has map reference 1. A photograph showing
an Exit 2 sign therefore cannot, on that evidence alone, be assigned
to sEN2. The [sEN2 review](commute_station_sen2.md) still finds a
shared turnstile only on the northern Swanston corridor. Both southern
crossings lack a shared gate node.

## What the gate photo can resolve

Facing out along the mapped corridor, the police booth is to the left
and the Bakehouse point is to the right. Starting at the booth, the
three markers in the [turnstile study](commute_flinders_turnstiles.md)
occur in the following order.

| Marker | To police booth | To Bakehouse |
| --- | ---: | ---: |
| G3 | 3.455 m | 8.170 m |
| G2 | 4.751 m | 6.749 m |
| G1 | 6.016 m | 5.472 m |

In the 2013 view, five reader fronts define four visible spaces in
the right-hand group. The textured strip approaches the end away
from the booth. Perspective, housing edges and partial visibility
prevent a clear-width measurement or a reliable trace through a lane.
Use that end as the first place to inspect on site.

A conditional check illustrates the ambiguity. Number the four historical
spaces 1–4 from the booth. Suppose every mapped point stands for a
different space in this group and their order persisted. G3, G2 and G1
could match **(1, 2, 3), (1, 2, 4), (1, 3, 4) or (2, 3, 4)** in that order.
The first possibility leaves the far end unmatched. These assignments
have no probabilities. A bank represented by a single point or a
changed layout would invalidate the assumptions. The detached marker
`6738750071` remains disconnected. There is no fourth inferred map link.

## Evidence needed to finish this section

1. Show the platform 8/9 identifier together with the upper doors and
   the concourse. Include the first tactile junction in an overlapping
   view. A 6/7 sign or the tiled Degraves arch indicates a different lift.
2. Follow the strip continuously past the neighbouring lift junctions
   to the corner bank. Keep the booth, fence end and direction of travel
   identifiable. Record any interruption, lip, gradient change or narrow
   point. Use a physical lane ID independent of G1–G3.
3. Document the clear opening, outbound use, assistance requirement
   and the threshold on the unpaid side. Record the date, method and
   limits of each observation. Avoid identifiable passenger images.
4. Use dated operating records to assess 13 October 2026 separately.
   A later walk cannot establish earlier availability. The
   [outside surface](commute_flinders_surface.md), [gradient](commute_flinders_gradient.md),
   Footscray access and boarding remain separate checks.

## Reproduce the checks

Run from the project root in Anaconda Prompt.

```bat
conda run --no-capture-output -n homereach python -B scripts\check_routing_flinders_landmarks.py
conda run --no-capture-output -n homereach python -B -m pytest -q tests\test_routing_flinders_landmarks.py
```

The [command](../scripts/check_routing_flinders_landmarks.py) reproduces
the earlier turnstile report. The [checks](../scripts/routing_flinders_landmarks.py)
compare the source inventory, dates, lift connections, geometry and
conditional assignments. They use pinned manual annotations. They do
not inspect image pixels or verify availability of external pages.
See the [regression tests](../tests/test_routing_flinders_landmarks.py).
Use `--json` for detail or rebuild the map and feed evidence with
pyosmium and the original files.

```bat
python -B scripts\check_routing_flinders_landmarks.py --osm data\raw\routing\victoria-261001.osm.pbf --gtfs data\raw\transport\gtfs.zip --json
```

Both runs returned identical JSON. A second calculation used the raw
train rows, a local close-range ellipsoid approximation and relative
bearings to check the distance comparisons and platform sides.
Reported precision serves reproducibility. Distances use WGS84
geodesics, with UTM zone 55S for left and right. Exit 0 confirms the
checks. Invalid evidence returns 1 and missing inputs or dependencies
return 2. Physical access remains unverified. No passenger time, gate
assignment or production routing change follows.

The linked images remain with their publishers. The diagrams are
HomeReach calculations. Map data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright)
under [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/), via
[Geofabrik Victoria, 1 October 2026](https://download.geofabrik.de/australia-oceania/australia/victoria-261001.osm.pbf).
Schedule data derived from the State of Victoria, Department of
Transport and Planning, [GTFS Schedule](https://opendata.transport.vic.gov.au/dataset/gtfs-schedule)
under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
