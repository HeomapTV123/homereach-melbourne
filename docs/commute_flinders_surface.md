# Flinders Street from the Swanston gate to the clocks

**The map supports a candidate walk of 48.650 m from the Myki gate.**
It reaches the same point beneath the clocks without using the nine
steps. The first 9.873 m have no recorded surface. City of Melbourne
records flag a gradient worth investigating, but give too little
information to assign it to this route. Continuous step-free access
remains unverified.

![Plan of the gate, corridor, footways, lower rail fence and clocks steps](evidence/routing_flinders_surface_2026-12-24.svg)

## Walk the same route

Start at Myki turnstile 6738695240 and stop at node 591431019 at
the lower end of the clocks steps. The [sEN2 review](commute_station_sen2.md)
traced this route from the lift serving platforms 8 and 9. The
[level and gate review](commute_flinders_levels.md) left the exact
outbound wide lane and the published level change unresolved.

| Section | OSM way | Length | End distance from gate | Surface and lighting tags |
| --- | --- | ---: | ---: | --- |
| Gate to entrance marker 13316343402 | 1420649145 | 5.498 m | 5.498 m | Both absent |
| Marker to footway at 591431015 | 1420649145 | 4.375 m | 9.873 m | Both absent |
| First footway to 13038330043 | 1163237368 | 18.137 m | 28.010 m | Paving stones, lit |
| Second footway to the clocks | 46324976 | 20.640 m | 48.650 m | Paving stones, unlit |

The marker has `wheelchair=yes`. The same way continues past it as
an indoor corridor through the building. The two footways have
`foot=yes` and [paving stones](https://wiki.openstreetmap.org/wiki/Tag:surface%3Dpaving_stones)
over 38.777 m. These tags leave joints, surface condition, crossfall
and usable width unmeasured. The lighting tags differ at the join.
They describe map data, with no observation of lighting that morning.

A separate scan of threshold, barrier, width and related point tags
within one metre of the walk finds only the starting turnstile. The
search includes disconnected points. It cannot rule out an unrecorded
lip, door, step or obstruction. Way 46325052 runs up the nine stairs
from the finish. The [flush kerb](https://wiki.openstreetmap.org/wiki/Key:kerb)
with tactile paving at 10901587555 is 12.079 m farther along sidewalk
1173260390. Neither feature belongs to this walk.

## Check the gradient against the actual walk

The City of Melbourne [footpath outline](https://discover.data.vic.gov.au/dataset/footpaths)
for asset 1388660 starts covering the walk 5.055 m from the gate.
That is 0.443 m before the OSM marker. The agreement helps locate
the entrance area. An asset boundary provides no threshold height.
Do not move the marker to match it.

The city's [steepness dataset](https://discover.data.vic.gov.au/dataset/footpath-steepness)
records **8.37% over 20.08 m** for this asset. The listed height range
is 7.75 to 9.43 m. The difference of 1.68 m divided by 20.08 m gives
8.37% after rounding. The gradient is consistent with its own record.

- Of 22 steepness records in the search window, 21 repeat that
  measurement for asset 1388660. Two of its fragments intersect the
  line. One intersection is under a millimetre long. Union the polygons
  by asset before clipping the walk.
- The union and the independent footpath outline both cover the final
  **43.595 m**. The 20.08 m section has no identifiable endpoints or
  direction along this longer, turning route. Applying the grade to
  the whole walk, or dividing the height range by 43.595 m, would
  invent a slope. Asset 1388662 does not intersect the walk.
- The only [tactile indicator](https://discover.data.vic.gov.au/dataset/tactile-ground-surface-indicator)
  in the search window, asset 1506993, is 7.307 m away in plan at the
  closest point, the finish. It cannot establish continuous guidance
  from the gate or identify the mapped kerb.

The municipal metadata records processing on 14 December 2022 for the
footpath datasets and 13 November 2022 for the tactile data. Those
dates do not establish surface conditions on 13 October 2026.

The [follow-up on the 8.37% grade](commute_flinders_gradient.md)
checks the entire asset and tests possible positions using 2018
surface heights and 3D points. It identifies an area to survey near
the building edge and the approach to the clocks.

## Trace the fence to its endpoints

The station building footprint (1418831738, layer 1) ends in plan
at 27.846 m. The paved pedestrian area (712606593) starts there.
Its node 13293687372 shares coordinates with building node 8816580546.
The IDs differ. The next footway join is another 0.164 m ahead.
Keep these positions separate. A projected building outline cannot
identify a door or a change in walking level.

Five mapped railway lines at level and layer −1 intersect the walk
in plan. The last of these is 31.541 m from the gate. The pole fence
1079618329 crosses the plan at 32.144 m within the paved area.
It has [layer](https://wiki.openstreetmap.org/wiki/Key:layer) −1 and
no explicit level. Both ends have direct rail connections.

| Fence endpoint | Shared platform edge | Shared platform outline | Mapped level of both |
| --- | --- | --- | --- |
| 9896212005 | 1079190323 | 292444942, platform 14 | −1 |
| 9896212006 | 1079190324 | 1492421527, platform 1 | −1 |

The geometry strongly supports a lower railway fence. Neither the
fence nor the rail lines share a pedestrian node with this route.
Do not create a pedestrian gate or block the footway from the plan
intersection alone. The map gives no measured vertical clearance.

## Keep the timing boundary open

The [GTFS walkway](https://gtfs.org/documentation/schedule/reference/#pathwaystxt)
from LI5 takes 84 seconds in the timetable. The point for sEN2 lies
0.804 m to the side of the walk. Projecting it onto the corridor
gives a different starting position for the remaining walk.

| Reference | Distance from gate | Remaining to the clocks |
| --- | ---: | ---: |
| OSM entrance marker | 5.498 m | 43.152 m |
| Projected GTFS sEN2 | 8.825 m | 39.825 m |
| First footway | 9.873 m | 38.777 m |

The possible overlap of 3.327 m depends on where those 84 seconds
actually end. Starting the extra walk at the first footway could also
omit 1.048 m beyond the projection. No overlap correction, gate delay
or passenger trip time follows from these distances.

## What would settle physical access

[Metro's guide, pages 4–6 and 14](https://ds12k1658w1f2.cloudfront.net/wp-content/uploads/2021/06/Flinders-St.-Station-DAT-TOC-version-update-Jan-21.docx.pdf)
describes level Swanston Street entry and an accessible barrier near
Flinders Street. A route-specific review still needs the following.

1. Identify the upper LI5 doors and the exact outbound wide gate in
   a dated plan or inspection. Record the lane direction and clear width.
2. Trace the passage across the threshold to the first footway.
   Record the door or lip height, clear width and any change of level.
3. Locate the endpoints of the city's graded section or measure both
   footways along the actual line of travel. Record longitudinal grade,
   crossfall, paving joints and the approach to the bottom of the steps.
4. Check the lift, lane and passage operating history separately for
   the service window. A present-day inspection cannot establish past
   availability. Resolve the timetable endpoint before adding seconds.

This leaves the Footscray approach, boarding and alighting evidence
as separate parts of the end-to-end review.

## Reproduce the checks

The default run is offline. It first reproduces the [LI5 result](evidence/routing_flinders_levels_2026-12-24.json),
checks the pinned [street records](evidence/routing_flinders_surface_osm_2026-12-24.json)
against the earlier route and reads the [municipal extract](evidence/routing_flinders_surface_city_2026-12-24.json).

```bat
conda run --no-capture-output -n homereach python -B scripts\check_routing_flinders_surface.py
conda run --no-capture-output -n homereach python -B -m pytest -q tests\test_routing_flinders_levels.py tests\test_routing_flinders_surface.py
```

Use `--json` for the [recorded result](evidence/routing_flinders_surface_2026-12-24.json).
Optional `--osm` and `--gtfs` take the original Victoria PBF (requires
pyosmium) and GTFS ZIP paths. Use `--city-dir` to compare saved API
responses. This example downloads the three public responses into
a new directory using the URLs, filter expressions and limit in the
municipal extract. A future update may change the returned records.

```python
import json
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

folder = Path("city-check")
folder.mkdir()
evidence = Path("docs/evidence/routing_flinders_surface_city_2026-12-24.json")
for name, query in json.loads(evidence.read_bytes())["sources"].items():
    params = urlencode({"where": query["where"], "limit": query["limit"]})
    with urlopen(query["url"] + "?" + params, timeout=60) as response:
        (folder / f"surface-{name}.json").write_bytes(response.read())
```

```bat
conda run --no-capture-output -n homereach python -B scripts\check_routing_flinders_surface.py --city-dir city-check
```

Coordinates are projected into UTM zone 55S for intersections and
lateral distances. Along the walk, each projected fraction uses its
WGS84 segment length rounded to millimetres. These digits support
repeatability. They do not imply survey precision. A separate segment
intersection and point-in-polygon check reproduced the city coverage,
tactile offset, rail and fence crossings and lengths. Original inputs
and offline inputs produced identical JSON.

Exit 0 means the evidence reproduced. Missing files or dependencies
give exit 2 and failed validations give exit 1. Physical access remains
partial and passenger estimates stay disabled.

## Data credits

- © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright),
  [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/), via
  [Geofabrik Victoria, 1 October 2026](https://download.geofabrik.de/australia-oceania/australia/victoria-261001.osm.pbf).
  Selected street objects, map and derived geometry.
- City of Melbourne, Footpaths, Footpath steepness and Tactile Ground
  Surface Indicator, linked above under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
  Filtered records, selected fields, projected outlines and derived overlaps.
- State of Victoria, Department of Transport and Planning, Transport
  Victoria [GTFS Schedule](https://opendata.transport.vic.gov.au/dataset/gtfs-schedule),
  [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Derived
  walkway time and projected entrance location.
