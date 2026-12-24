# Flinders Street lift levels and the accessible fare gate

**Keep LI5 at level 1 and sEN2 at level 0 in the source feed.**
The apparent descent on the 84-second walkway is part of a station-wide
pattern. Both Swanston Street entrances have the same discrepancy
against eleven points on the concourse. The published station layout
supports a level way out. Neither source locates a physical drop on
this walk or identifies the exact wide gate used on 13 October 2026.

This follows the [sEN2 fare boundary review](commute_station_sen2.md).
We keep the same platforms 8 and 9 lift, entrance candidate and finish
at the foot of the clocks steps. No passenger time has been added.

![GTFS and OSM references for the lift and entrance, with a close view of the mapped Myki gate](evidence/routing_flinders_levels_2026-12-24.svg)

[Results and sensitivity checks](evidence/routing_flinders_levels_2026-12-24.json) ·
[Platform, lift and barrier records](evidence/routing_flinders_levels_osm_2026-12-24.json) ·
[Original entrance geometry](evidence/routing_station_sen2_osm_2026-12-24.json)

## Where the levels stop agreeing

The [GTFS level index](https://gtfs.org/documentation/schedule/reference/#levelstxt)
expresses relative position. Each source needs its own reference.
Platforms 8 and 9 are below the concourse in both descriptions.

| Reference | Train feed | OpenStreetMap, 1 October 2026 |
| --- | --- | --- |
| Platforms 8 and 9 | 0 | −1 on both platform outlines and lift approaches |
| Shared lift | 0 → 1, 120 s from either platform | Node and shaft span −1 and 0. The upper connection at 0 is inferred. |
| Walk from LI5 to sEN2 | 1 → 0, 84 s | Three corridors without explicit levels |
| Fare boundary | No explicit fare or exit gate pathway | Turnstile and fence both at 0 |
| Street entrance | sEN2 at 0 | Marker `13316343402` has no level tag |

Subtracting one from the feed indices would line up the platform
and lift references. It would also place sEN2 at −1, leaving the
one-level difference intact. The label mismatch across sources and
the level change within the feed are separate problems.

[Metro's station guide, pp. 4–6 and 14](https://ds12k1658w1f2.cloudfront.net/wp-content/uploads/2021/06/Flinders-St.-Station-DAT-TOC-version-update-Jan-21.docx.pdf)
describes level entry from Swanston Street, an accessible barrier at the
Flinders Street end, tactile guidance to platform lifts and the shared
lift to platforms 8 and 9. The Department of Transport and Planning's
[precinct diagram](https://www.ptv.vic.gov.au/assets/DTP1124-FlindersStreetStation-Precinct-Map_Degraves-Subway_web_Stage-1_v3.pdf)
shows lift access to the concourse and a mobility-aid exit towards
Flinders and Swanston Streets. The diagram depicts an earlier construction
stage. It supports the broad layout only. Neither document supplies a
surveyed gradient, GTFS ID or operating record for the mapped lane.

The [threshold and surface review](commute_flinders_surface.md) follows
the walk from the gate to the clocks and tests how much of it the
city's gradient data can describe.

## Test the explanation against the whole station

The train feed contains 58 child locations at Flinders Street. All
eleven entrances are labelled level 0. Of 157 pathway records, 91
are walkways and 37 of those change level. We count each record once,
including when travel is permitted in both directions.

Two groups account for 22 of the 37. Each of sEN2 and sEN3 connects
to the same seven decision points (DP1–DP7) and four lift landings
(LI2–LI5) on level 1. Those eleven points also connect to the outer
concourse (CN1) on level 1 by same-level walks. From CN1 the feed
explicitly records stairs to sEN1, the clocks exit.

**Two hypothetical changes illustrate why editing one stop is unsafe.**
The diagnostic compares the levels at both ends of every affected
pathway without changing the graph.

| Hypothesis | Discrepancies removed | Consequences |
| --- | --- | --- |
| Move LI5 from 1 to 0 | Both Swanston walks would stay at level 0. | The two lift links from platforms 8 and 9 would connect equal levels. The LI5 to CN1 walk would now change level. |
| Move sEN2 from 0 to 1 | Eleven walks to the concourse would stay at level 1. | The sEN2 link to rail replacement bus stop `26170` would now change level. |

The bus stop is a check on the feed's structure. We never use it to
bypass a fare boundary. A walkway can have a gradient. The archived
`pathways.txt` provides only ID, endpoints, mode, bidirectionality
and traversal time. It omits the optional
[gradient and width columns](https://gtfs.org/documentation/schedule/reference/#pathwaystxt).
The feed alone cannot establish the physical profile. The strict
lift search continues to exclude this walkway. The rule is a
conservative research choice. The transition could be step-free.

## Why the times match

The values below are seconds from each landing to **different exits**.
For sEN2, the stored edge starts at the entrance and permits reverse
travel towards the street. This does not set the direction of a
physical fare gate.

| Lift | Platforms | To CN1 + stairs to sEN1 | To sEN2 | To sEN3 |
| --- | --- | ---: | ---: | ---: |
| LI2 | 2 and 3 | 30 + 12 | 42 | 36 |
| LI3 | 4 and 5 | 36 + 12 | 48 | 54 |
| LI4 | 6 and 7 | 54 + 12 | 66 | 72 |
| LI5 | 8 and 9 | 72 + 12 | 84 | 90 |

All four lifts and just one of the seven decision points (DP2) give
equal seconds to sEN1 and sEN2. The equality does not explain how
the publisher assigned the times. Avoid subtracting the 12 seconds
of stairs or adding a gate cost. The [possible overlap in the final
walk](commute_station_sen2.md#avoid-counting-the-last-walk-twice)
remains unresolved.

## Platform identity and physical connections

For each of four lifts, the check locates the elevator node inside its
mapped shaft. The lower spur shares a junction with the level −1 walk
between the two named platform outlines. A separate upper spur joins
the concourse corridors. All four upper spurs lack a level tag.
The checks never join the upper and lower paths by walking through
the lift node.

Each of the eight feed coordinates lies inside exactly one of the
eight reviewed polygons in UTM zone 55S. The containing outline agrees
with the platform name in every case. Two embedded map references
conflict with that evidence.

| Named outline | GTFS stop inside it | Embedded map references |
| --- | --- | --- |
| [Platform 3](https://www.openstreetmap.org/way/1476663840) | `11214`, platform 3 | `11213`, local reference 2 |
| [Platform 8](https://www.openstreetmap.org/way/113689449) | `12205`, platform 8 | `12204`, local reference 9 |

The [platform 9 outline](https://www.openstreetmap.org/way/1476663841)
also carries `12204`. Preserve both arrival stops. Both connect to
LI5 using distinct elevator records. Of the eight outlines, three have
matching references, two have conflicts and three omit both references.
These observations refer to the archived extract. Live map links can
change. No public map edit or platform reassignment follows from this review.

## Which turnstile is the wide one?

**The operator documents a wide gate at this entrance. Its map node
remains unresolved.** [Transport Victoria's gate guide](https://transport.vic.gov.au/help-and-support/public-transport-ticketing-help/myki-equipment)
explains the extra space and time provided by wide gates. The historical
map does not distinguish those features.

- The [level 0 fence](https://www.openstreetmap.org/way/717565131)
  contains 17 turnstile nodes. This counts mapped points across the
  fence, including the clocks side. The number of physical lanes is unknown.
- Two share IDs with highway ways. Node `6738695240` lies on the sEN2
  corridor. Node `6738750072` lies on the separate clocks corridor.
  All 17 have the same four tags covering type, entrance, level and
  name. None identifies clear width, wheelchair passage or direction.
- A search within one metre of the full fence also finds
  [node 6738750071](https://www.openstreetmap.org/node/6738750071),
  approximately 0.635 m from the line. Its position is flagged for
  review in the map. It shares no highway way. The one-metre window
  retrieves nearby records only. The point remains disconnected.

The [three-turnstile comparison](commute_flinders_turnstiles.md)
checks the corridor connections, both entrance coordinates and nearby
tactile features. The mapped crossing and the nearest point to the
feed entrance differ.

### What would settle this section

1. Match the upper LI5 doors and the corner-side Swanston entrance
   to the same surveyed concourse plan. Trace the surface through the
   gate and threshold, recording changes of grade, lips and narrow points.
2. Follow the tactile route to the wide lane. Locate that lane relative
   to the fixed fence ends and entrance, record its clear width and
   confirm outbound use. Preserve a separate lane identity if the
   mapped turnstile represents the whole bank.
3. For the October service, check dated records of access, works and
   lift and gate operation. A later site observation can establish
   geometry only. The exterior walk to the clocks, Footscray access
   and train boarding still require their own evidence.

## Reproduce the review

From the project root in Anaconda Prompt, run the offline check and
[tests](../tests/test_routing_flinders_levels.py).

```bat
conda run --no-capture-output -n homereach python -B scripts\check_routing_flinders_levels.py
conda run --no-capture-output -n homereach python -B -m pytest -q tests\test_routing_flinders_levels.py
```

Use `--json` to see all eleven comparisons, affected links, platform
references and unresolved fields. The [command](../scripts/check_routing_flinders_levels.py)
replays the pinned sEN2 report before running the
[level and gate checks](../scripts/routing_flinders_levels.py).
To repeat the original file comparison, use an environment with the
project dependencies and pyosmium.

```bat
python -B scripts\check_routing_flinders_levels.py --osm data\raw\routing\victoria-261001.osm.pbf --gtfs data\raw\transport\gtfs.zip --json
```

The original files and the offline run produced identical JSON. A
separate SQL query checked the source pathways and both hypothetical
changes. A second calculation using the local map extract checked
the platform polygons, shaft containment, upper and lower joins and
distances from the fence. The operator documents were reviewed separately.

Exit 0 means the records reproduce. Exit 1 indicates a validation
failure and exit 2 indicates a missing file or dependency. The result
retains `physical_review=partial`, `feed_levels_changed=false` and
`continuous_access_verified=false`. Unmeasured values remain null.

Street geometry and derived map data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright)
under [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/),
via [Geofabrik Victoria](https://download.geofabrik.de/australia-oceania/australia/victoria-261001.osm.pbf).
Train data derived from the State of Victoria, Department of Transport
and Planning, Transport Victoria [GTFS Schedule](https://opendata.transport.vic.gov.au/dataset/gtfs-schedule)
under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
