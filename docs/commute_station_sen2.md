# Swanston Street sEN2 and the Flinders Street fare boundary

**The sEN2 route reaches the same point below the clocks without any
mapped stairs.** It crosses a mapped Myki turnstile 5.498 m before the
entrance marker. We can trace the candidate on the map. We cannot yet
identify the usable wide lane, resolve the walkway's change of level in
the timetable feed or confirm continuous passage on 13 October 2026.

This review starts at the concourse landing of the shared platforms 8
and 9 lift. Those platforms cover all 38 morning train candidates in
the [Footscray study](commute_station_equipment.md). The finish remains
OSM node `591431019` at the foot of the steps. The study adds no
passenger time or accessible journey estimate.

![Flinders Street exit paths and the positions of the gate, entrance marker, GTFS point and footway](evidence/routing_station_sen2_2026-12-24.svg)

[Data checks and distances](evidence/routing_station_sen2_2026-12-24.json) ·
[Selected street records](evidence/routing_station_sen2_osm_2026-12-24.json) ·
[Prior fare boundary review](commute_station_boundaries.md)

## Where the paid area ends

[Metro's guide to Flinders Street, pp. 4–6 and 14](https://ds12k1658w1f2.cloudfront.net/wp-content/uploads/2021/06/Flinders-St.-Station-DAT-TOC-version-update-Jan-21.docx.pdf)
describes level access from Swanston Street, a wide barrier near the
Flinders Street corner and tactile guidance between that barrier and
the platform lifts. It describes a second wide barrier towards Southbank.
The guide supports this general layout. It does not give lane coordinates
or a record of which gates worked that morning.

| Position on the outbound walk | OSM node | Distance from lift |
| --- | --- | ---: |
| Platforms 8 and 9 lift landing | `5856680745` | 0 m |
| Turn towards Swanston Street | `1964021911` | 55.952 m |
| Myki turnstile on the fence | `6738695240` | 74.756 m |
| Entrance marker nearest sEN2 | `13316343402` | 80.254 m |
| First footway junction | `591431015` | 84.629 m |
| Foot of the clocks steps | `591431019` | **123.406 m** |

The walk follows corridors `1420649139` and `1388145058`, then turns
onto [corridor 1420649145](https://www.openstreetmap.org/way/1420649145).
This corridor shares [turnstile 6738695240](https://www.openstreetmap.org/node/6738695240)
with [fence 717565131](https://www.openstreetmap.org/way/717565131).
Their shared node is the best candidate for a **paid to unpaid**
crossing on this route. The turnstile carries `level=0` and
`entrance=yes`. It has no recorded width, wheelchair clearance,
outbound direction or hours. Both the lift and the exit marker carry
`wheelchair=yes`. Neither label identifies the wide gate.

The two paving-stone footways `1163237368` and `46324976` lead back to the
clocks. All five walking ways lack explicit level tags. The evidence
does not establish a continuous surface, clear width, gradient or kerb
height at their joins. The map links above show live objects. All
measurements use the archived 1 October 2026 extract.

## How the alternatives cross the fences

The check compares actual shared node IDs with line intersections.
A fence can cut across a drawn route without a link in the pedestrian
network. A nearby gate then requires investigation.

| Exit and OSM marker | Level 0 fence | Evidence at the crossing | Stairs on this trace |
| --- | --- | --- | --- |
| sEN2 · `13316343402` | `717565131` | Shared turnstile `6738695240` | None mapped |
| sEN3 · `13306187130` | `1420649154` | No shared node. Nearest turnstile on the fence is 0.460 m away. | None mapped |
| sEN3 · `13306187131` | `1420649155` | No shared node. Nearest turnstile on the fence is 0.176 m away. | None mapped |
| sEN1 · `13293687371` | `717565131` | Shared turnstile `6738750072` | Nine steps on `46325052` |

Keep the two sEN3 crossings unresolved. Do not move either trace onto
a nearby turnstile or assume unrestricted passage. All four traces
also intersect pole fence `1079618329` in plan. Its [layer](https://wiki.openstreetmap.org/wiki/Key:layer)
is −1 and it shares no node with any trace. The report records these
intersections separately. Their physical separation remains unconfirmed.

The exit names are short forms of GTFS identifiers. Both the sEN2 and
sEN1 map markers carry `ref=1`. A [photograph of the Swanston Street
signage from November 2025](https://railgallery.wongm.com/melbourne-station-signs/H111_8270.jpg.html)
provides context. Neither a sign number nor the nearest map point
uniquely identifies a lane.

## What the timetable leaves unresolved

The [GTFS pathways](https://gtfs.org/documentation/schedule/reference/#pathwaystxt)
for platforms 8 (`12205`) and 9 (`12204`) both include a 120 s lift to
`LI5`. The next part depends on the exit.

| From the lift | Scheduled links | Feed levels | Where that ends |
| --- | --- | --- | --- |
| sEN1 via Outer Concourse `CN1` | 72 s walkway and 12 s stairs | 1 → 1 → 0 | At the clocks reference in the existing model |
| sEN2 | 84 s walkway | 1 → 0 | At a different entrance on Swanston Street |

**Equal seconds do not make the endpoints interchangeable.** The sEN2
pathway is stored from sEN2 towards LI5. It allows the reverse walk.
That says nothing about the direction of a particular turnstile.
None of the 157 Flinders Street pathways uses fare or exit gate mode
6 or 7. Whether the 84 s includes time at a gate remains unknown.

The source lists all 12 sEN2 links as bidirectional walkways. Eleven
change level. The only same-level link leads to rail replacement bus
stop `26170`. The feed supplies no slope or geometry explaining the
transition from LI5 to sEN2. The strict search therefore finds no
confirmed lift route from either platform. The alternative remains
available for diagnosis. A change in the feed's [relative levels](https://gtfs.org/documentation/schedule/reference/#levelstxt)
does not prove a physical step. The OSM lift's `-1;0` labels and the
feed's `0 → 1` use different references.

All 11 Flinders Street entrances have
[`wheelchair_boarding=1`](https://gtfs.org/documentation/schedule/reference/#stopstxt).
This is useful evidence about each entrance. It cannot establish that
the particular path chosen through the gates reaches our finish without
stairs. The sEN1 trace illustrates that distinction.

## Avoid counting the last walk twice

Of the 11 feed entrances, sEN2 lies closest to marker `13316343402`,
a direct distance of 3.424 m. The nearest point on the walk lies
**3.327 m along the corridor beyond that marker**, with a lateral gap
of 0.804 m. The projection falls between the marker and the footway.
The LI5 projection lies 6.943 m along the first corridor, 0.526 m to
one side. Both projections put the gate between LI5 and sEN2.

| Starting reference | Mapped distance left to the finish |
| --- | ---: |
| OSM entrance marker | 43.152 m |
| Projected GTFS sEN2 point | 39.825 m |
| First footway junction | 38.777 m |

The first distance includes 4.375 m of corridor. Adding all 43.152 m
after the scheduled walk could double count about 3.3 m. The projection
does not prove where the 84 s stops. Leave the walk and gate time
unassigned until their coverage is known.

The [geometry check](../scripts/routing_station_sen2.py) sums WGS84
geodesic lengths rounded to millimetres per segment. It measures horizontal
distance from the lift landing, excluding vertical travel. Intersections,
lateral gaps and projections use UTM zone 55S (EPSG:32755). The position
along each segment uses the projected fraction of its geodesic length.
The extra digits support reproducibility. They do not imply survey accuracy.

## What would complete the physical review

The [follow-up on LI5 and the wide gate](commute_flinders_levels.md)
compares the two Swanston entrances with eleven concourse points and
checks 17 turnstiles on the fence. The map supports a candidate crossing.
The accessible lane and continuous surface remain unverified.

1. **Concourse and gate.** Match the platforms 8 and 9 lift landing,
   wide outbound lane and street threshold to a dimensioned station
   plan or a continuous documented walk. Resolve the level change and
   record any ramp, clear width and direction. Check the other-layer
   fence against the actual surface.
2. **Return to the clocks.** Follow the public route from the threshold
   through the two paving-stone ways to the lower reference point.
   Record kerb transitions, any steps and gradients. Establish where
   the feed's 84 s ends before assigning an exterior walking time.
3. **Whole trip.** Check the [Footscray approaches and entry](commute_cooper_bridge.md#physical-station-access),
   bridge lifts, accessible EN9 lane, platform 5 boarding and alighting
   at platforms 8 or 9. Record any boarding assistance required. A clear
   exit at Flinders Street alone cannot establish a step-free commute.
4. **Service date.** Verify lift, lane and route availability from dated
   access, works and outage records for the relevant Tuesday morning.
   A present-day walk can clarify the layout only.

## Reproduce the data checks

Run in Anaconda Prompt from the repository root. The archived check
uses the core environment and needs no live service, R5 JAR or raw files.

```bat
conda run --no-capture-output -n homereach python -B scripts\check_routing_station_sen2.py
conda run --no-capture-output -n homereach python -B -m pytest -q tests\test_routing_station_sen2.py
```

Use `--json` for the full report. With the project dependencies and
pyosmium installed, the following command also checks the original files.

```bat
python -B scripts\check_routing_station_sen2.py --osm data\raw\routing\victoria-261001.osm.pbf --gtfs data\raw\transport\gtfs.zip --json
```

The [command](../scripts/check_routing_station_sen2.py) checks the
equipment report and source fingerprints. The raw run scans barrier
ways for geometric intersections, then reads the selected ways and
their referenced nodes. Both runs produced identical JSON. A separate
calculation checked 63 nodes and 14 ways against the PBF, reconstructed
the four routes, matched eight fence intersections and both projected
positions, and checked the original train feed's 157 station pathways.

The [tests](../tests/test_routing_station_sen2.py) cover missing and
altered inputs, disconnected or ambiguous crossings, directions,
levels, access tags and unknown values. Exit 0 means data checks
passed, 1 means validation failed and 2 means input or dependencies
are missing. A successful check keeps `physical_review=partial`,
`continuous_access_verified=false` and `trip_seconds=null`.

Street geometry and derived map data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright)
under [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/),
via [Geofabrik Victoria](https://download.geofabrik.de/australia-oceania/australia/victoria-261001.osm.pbf).
Train data derived from the State of Victoria, Department of Transport
and Planning, Transport Victoria [GTFS Schedule](https://opendata.transport.vic.gov.au/dataset/gtfs-schedule)
under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
