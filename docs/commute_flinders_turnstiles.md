# Which Myki gate connects LI5 to Swanston Street?

**The map connects the Platforms 8/9 lift to turnstile point G1.
The physical wide lane remains unidentified.** The timetable entrance
is slightly nearer G2. All three points have the same gate tags.
Keep the map connection for investigation and leave the accessible
lane, clear width, outbound operation and passenger time unknown.

This review follows the [lift and level checks](commute_flinders_levels.md)
and stops at the corner-side Swanston Street entrance marker. The
[walk outside](commute_flinders_surface.md) and the [reported 8.37% grade](commute_flinders_gradient.md)
remain separate questions. The service date is 13 October 2026 in Melbourne.

![The LI5 corridor and a plan of the three gate points. The mapped corridor uses G1 and the nearest point to the GTFS coordinate is G2.](evidence/routing_flinders_turnstiles_2026-12-24.svg)

[Calculated results](evidence/routing_flinders_turnstiles_2026-12-24.json) ·
[Corridor and tactile evidence](evidence/routing_flinders_turnstiles_osm_2026-12-24.json) ·
[Platform and barrier evidence](evidence/routing_flinders_levels_osm_2026-12-24.json)

## Three nearby turnstile points

Rank all 17 turnstiles on [fence 717565131](https://www.openstreetmap.org/way/717565131)
twice. The first reference is [OSM entrance 13316343402](https://www.openstreetmap.org/node/13316343402).
The second is stop `vic:rail:FSS_sEN2` in the Victorian GTFS train feed.
These references are 3.424 m apart. G1, G2 and G3 are local labels
in fence order. They have no operator lane numbers attached.

| Point | OSM node | To OSM entrance | To GTFS sEN2 | Gap to corridor in plan | Shared highway |
| --- | --- | ---: | ---: | ---: | --- |
| G1 | [6738695240](https://www.openstreetmap.org/node/6738695240) | **5.498 m** | 8.862 m | 0.000 m | [1420649145](https://www.openstreetmap.org/way/1420649145) |
| G2 | [6738792185](https://www.openstreetmap.org/node/6738792185) | 5.589 m | **8.775 m** | 1.304 m | None |
| G3 | [6738792186](https://www.openstreetmap.org/node/6738792186) | 6.129 m | 9.021 m | 2.729 m | None |

The nearest point changes by reference. G1 leads by 91 mm from
the marker. G2 leads by 87 mm from the feed point. The fourth on-fence
point is 23.203 m and 25.252 m away respectively. The flagged point
`6738750071` is 11.250 m from the marker, 0.635 m off the fence and
absent from highway ways. Leave it disconnected.

A sensitivity check holds both turnstiles fixed. The shortest planar
shift to the perpendicular bisector of G1 and G2 is 0.385 m for the
marker and 0.586 m for sEN2. At the bisector both distances tie.
These are hypothetical shifts, with no estimate of survey error.

Facing out towards Swanston Street, G2 and G3 lie to the left of G1.
The bearings into and out of G1 are 71.056° and 71.157° clockwise from
true north. The G1–G3 chord bears 341.373°, just 0.317° from a right
angle to the approach. This makes G1 consistent with the drawn crossing.

**Point spacing cannot measure the opening.** G1–G2 spans 1.305 m and
G2–G3 spans 1.426 m. The straight G1–G3 distance is 2.729 m. Each
point has only `barrier=turnstile`, `entrance=yes`, `level=0` and
`name=Myki Turnstile`. No casing edges, clear openings or travel
directions are established. A point may represent a bank of gates.
The larger interval gives no basis for choosing an accessible lane.

## What connects to the lift

Begin at the **assumed upper landing** of lift node `5856680745`.
The upper and lower ways share this lift node. Exclude the lift ride,
platform links, escalators, steps and street footways. Take only the
connected component of `highway=corridor` ways that share node IDs,
starting at the lift. Treat edges as undirected for this connectivity
test. Actual access and direction require separate evidence.

| Section of shortest trace | OSM way | Section | From lift |
| --- | ---: | ---: | ---: |
| Lift to join `13055350562` | 1420649139 | 8.940 m | 8.940 m |
| Concourse to junction `1964021911` | 1388145058 | 47.012 m | 55.952 m |
| Junction to G1 | 1420649145 | 18.804 m | 74.756 m |
| G1 to exit marker | 1420649145 | 5.498 m | 80.254 m |

The full component has 39 ways, 77 nodes and 84 edges. There are 144
sequences from lift to marker that never repeat a node. All contain
the five section endpoints in the table and intersect the fare fence
only at G1. Removing G1 leaves zero sequences. Removing G2 or G3
individually leaves all 144, since neither is part of the corridor
graph. The next shortest sequence measures 112.805 m. The count
describes combinations of mapped segments. It cannot establish how
many physical routes exist or rule out other lanes.

Of 15 ways used by these sequences, none specifies a level and only
`185737823` has `wheelchair=yes`. That way is outside the shortest
trace. The lift and marker each carry `wheelchair=yes`. The three
intervening ways lack that assessment. Keep level continuity, interior
grade, thresholds and minimum clear width unresolved.

## Why the timetable cannot locate the crossing

The source row runs from sEN2 to LI5 and permits reverse traversal.
It specifies a walkway of 84 seconds. In the outbound direction
the labels change from level 1 to 0. The six supplied fields contain
no lane, grade or clear width. Neither the source levels nor the
[earlier overlap estimate](commute_station_sen2.md#avoid-counting-the-last-walk-twice)
change.

As a control, draw the line between the feed coordinates. It cuts
the fence edge from `6738792188` to G1, 13.798 m from the nearest
on-fence turnstile in plan. That line is an interpolation. It cannot
supply a walking path, a new gate or a timing adjustment. The table
above uses direct distances to the two references. The earlier
[surface study](commute_flinders_surface.md) used a projection along
the walk for its 8.825 m figure.

## What identifies the accessible lane

[Metro's station guide, pages 5–6 and 14](https://ds12k1658w1f2.cloudfront.net/wp-content/uploads/2021/06/Flinders-St.-Station-DAT-TOC-version-update-Jan-21.docx.pdf)
describes the wide barrier nearest the Flinders Street corner on
Swanston Street. Directional tactile indicators link the entrance to
that barrier and the barrier to the platform lifts. The guide also
describes a concourse lift serving platforms 8 and 9. It distinguishes
the second Swanston entrance towards Southbank. The guide supports a
connection in the station layout, without matching a physical lane
to G1, G2 or G3 on the service date.
[Transport Victoria](https://transport.vic.gov.au/help-and-support/public-transport-ticketing-help/myki-equipment)
explains the role of wide gates. It gives no lane assignment here.

The independent map screen checks nodes and way lines within 1 m of
the shortest trace or any of the three points for `tactile_paving`,
`tactile_guiding_line`, `tactile_writing` and `tactile_map`. The
window retrieves evidence only. It creates no links. We found no
tagged nodes. All six way hits are platform outlines with
`tactile_paving=yes` at level −1. The outlines named platforms 4–8
cross the route in plan. The outline named platform 9 comes within
0.352 m. None shares a node with the route or the three turnstiles.
These records cannot trace the guidance through a gate. The screen
does not cover relations, other tags or the physical surface itself.

### What would settle the open questions

The [plan and photo review](commute_flinders_landmarks.md) distinguishes
the Degraves lift from LI5 and tests the order of the three map points
against a historical photograph of the gate bank near the police booth.

1. Establish the upper lift doors and the corner-side entrance on one
   dated plan or continuous observation. Trace the tactile strip through
   the fare line. Record the lane relative to both fence ends and fixed
   landmarks. Use a separate physical identifier if a map point represents
   several lanes. Keep the existing field sheet's A as the **map reference**
   until that match is known.
2. Record the narrowest clear opening, door or sill, gradient changes,
   surface breaks, outward direction and any need for staff assistance.
   Trace continuously from lift to unpaid side. If the wide lane differs
   from the drawn line, measure the actual approaches on both sides.
3. Separate the date of observation from records of lift and gate
   operation, works and access on 13 October 2026. A later visit alone
   cannot resolve that history. Footscray access, boarding and the final
   approach to the clocks still need independent checks.

## Reproduce the comparison

Run the offline [command](../scripts/check_routing_flinders_turnstiles.py)
and [tests](../tests/test_routing_flinders_turnstiles.py) in the repository root.

```bat
conda run --no-capture-output -n homereach python -B scripts\check_routing_flinders_turnstiles.py
conda run --no-capture-output -n homereach python -B -m pytest -q tests\test_routing_flinders_turnstiles.py
```

Use `--json` for the full result. The [analysis](../scripts/routing_flinders_turnstiles.py)
requires the pinned level review to reproduce. It compares overlapping
map records, computes WGS84 geodesic lengths rounded per segment to
millimetres and uses WGS84 / UTM zone 55S for plan distances and
intersections. The reported precision supports replication. It does
not express survey accuracy.

With pyosmium and the original archives, the optional check rebuilds
the evidence, including the statewide corridor search.

```bat
python -B scripts\check_routing_flinders_turnstiles.py --osm data\raw\routing\victoria-261001.osm.pbf --gtfs data\raw\transport\gtfs.zip --json
```

The original archives and offline inputs produced identical JSON.
A separate graph calculation on a local extract reproduced the path
count, node removals and shortest distances. Direct inspection of the
feed row, local ellipsoid distances and a line intersection calculation
reproduced the rankings and straight-line control. Operator documents
are reviewed separately. Exit 0 confirms the data checks, exit 1 a
validation failure and exit 2 a missing input or dependency. Physical
review stays partial. No passenger estimate or production change follows.

Street geometry and derived map data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright),
[ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/), via
[Geofabrik Victoria, 1 October 2026](https://download.geofabrik.de/australia-oceania/australia/victoria-261001.osm.pbf).
Train data derived from the State of Victoria, Department of Transport
and Planning, [GTFS Schedule](https://opendata.transport.vic.gov.au/dataset/gtfs-schedule),
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
