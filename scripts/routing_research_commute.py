"""Conditional, direct-train timetable arithmetic for the Footscray pilot only."""
from __future__ import annotations

from dataclasses import dataclass
from statistics import median


LIMIT_S = 3600


@dataclass(frozen=True)
class Scenario:
    allowed_ascents = ("escalator", "stairs")
    name: str
    speed_mm_s: int = 1000
    margin_s: int = 60
    ascent: str = "escalator"
    entry_delay_s: int = 0
    exit_delay_s: int = 0

    def __post_init__(self):
        values = self.speed_mm_s, self.margin_s, self.entry_delay_s, self.exit_delay_s
        if any(type(n) is not int or n < 0 for n in values) or not self.speed_mm_s:
            raise ValueError("Expected positive walking speed and nonnegative whole seconds.")
        if self.ascent not in self.allowed_ascents:
            raise ValueError("Unknown ascent type.")


# Single-factor comparisons. Extra delays are hypothetical, not additional GTFS charges.
SCENARIOS = (
    Scenario("baseline"),
    Scenario("slower_walk", speed_mm_s=800),
    Scenario("quicker_walk", speed_mm_s=1400),
    Scenario("shorter_margin", margin_s=30),
    Scenario("entry_delay", entry_delay_s=60),
    Scenario("exit_delay", exit_delay_s=60),
    Scenario("stairs", ascent="stairs"),
)


def clock(seconds):
    """Format GTFS service seconds without silently wrapping after midnight."""
    hour, rest = divmod(seconds, 3600)
    minute, second = divmod(rest, 60)
    return f"{hour:02}:{minute:02}:{second:02}"


def choose(start, trains, station, case):
    """Find earliest completion at the lower stair reference for one street start."""
    street = (station["street_mm"] + case.speed_mm_s - 1) // case.speed_mm_s
    ready = start + street + station["access_s"] + case.entry_delay_s
    result = dict(scenario=case.name, start=clock(start), street_s=street, access_s=station["access_s"],
                  entry_delay_s=case.entry_delay_s, platform_ready=clock(ready), margin_s=case.margin_s,
                  ascent=case.ascent, exit_delay_s=case.exit_delay_s)
    best = None
    for train in trains:
        dep, arr = train["departure"], train["arrival"]
        if dep >= arr:
            raise ValueError("A direct ride must arrive after departure.")
        if dep - ready <= case.margin_s:
            continue
        exit_path = station["exits"][train["to_stop"]]
        egress = exit_path[case.ascent]
        finish = arr + egress + case.exit_delay_s
        rank = (finish, dep, train["trip_id"])
        if finish - start <= LIMIT_S and (best is None or rank < best[0]):
            best = rank, train, exit_path["platform"], egress
    if best is None:
        return dict(result, status="no_feasible_train")
    (finish, dep, key), train, platform, egress = best
    arr = train["arrival"]
    # The boarding threshold is a feasibility test. Waiting already includes it.
    return dict(result, status="modelled", trip_id=key, route=train["route"], arrival_platform=platform,
                platform_wait_s=dep - ready, train_departure=clock(dep), ride_s=arr - dep,
                train_arrival=clock(arr), egress_s=egress, finish=clock(finish), total_s=finish - start)


def summarise(rows):
    """Weight each street start once. Use the ordinary median and nearest-rank p90."""
    served = [r for r in rows if r["status"] == "modelled"]
    times = sorted(r["total_s"] for r in served)
    return dict(starts=len(rows), served=len(times), unserved=len(rows) - len(times),
                distinct_trains=len({r["trip_id"] for r in served}),
                min_s=times[0] if times else None, median_s=median(times) if times else None,
                p90_s=times[(9 * len(times) - 1) // 10] if times else None, max_s=times[-1] if times else None)
