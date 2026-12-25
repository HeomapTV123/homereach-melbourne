"""Replay the conversion itself with captured walks and a minimal in-memory trip table."""
from datetime import datetime, timedelta
from enum import Enum
import importlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from shapely.geometry import shape


ROOT = Path(__file__).resolve().parents[1]
MODES = Enum("Modes", "WALK BUS")


class Leg(SimpleNamespace):
    feed = None

    def __add__(self, trip):
        trip.legs.insert(0, self)
        return trip


class Trip:
    COLUMNS = ["segment", "transport_mode", "departure_time", "distance", "travel_time",
               "wait_time", "feed", "agency_id", "route_id", "start_stop_id", "end_stop_id", "geometry"]

    def __init__(self, legs):
        self.legs = legs

    def as_table(self):
        return [[i, *(getattr(leg, key, None) for key in self.COLUMNS[1:])]
                for i, leg in enumerate(self.legs)]


@pytest.fixture
def adapter(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    return importlib.import_module("routing_all_paths_adapter")


@pytest.fixture
def network():
    path = ROOT / "docs/evidence/routing_all_paths_linux_2026-12-13.json"
    return json.loads(path.read_bytes())["networks"][0]


def _walks(paths):
    return {MODES.WALK: {p["stop_index"]: Leg(
        transport_mode=MODES.WALK, distance=p["distance_m"], geometry=shape(p["geometry"]),
        travel_time=timedelta(seconds=p["travel_time_seconds"])) for p in paths}}


@pytest.mark.parametrize("index", range(3))
def test_reversed_search_rebuilds_every_option_without_mutating_walks(adapter, network, index, monkeypatch):
    query = network["queries"][index]
    paths = query["walks_before"]["paths"]
    planner = SimpleNamespace(request=SimpleNamespace(departure=datetime(2026, 10, 13, 8)),
                              _transit_access_paths=_walks(paths["access"]),
                              _transit_egress_paths=_walks(paths["egress"]))
    # Stand in for Java's immutable geometry and route metadata only.
    buses = {r["route_id"]: r for r in query["rows"] if r["mode"] == "BUS"}
    loaded = []

    def route_details(source, bus, schedule):
        assert source is planner
        row = buses[schedule["route_id"]]
        loaded.append(row["route_id"])
        return dict(distance=row["distance_m"], geometry=shape(row["geometry"]),
                    agency_id=row["agency_id"], route_id=row["route_id"],
                    start_stop_id=row["start_stop_id"], end_stop_id=row["end_stop_id"])

    monkeypatch.setattr(adapter, "_bus_details", route_details)
    samples = query["native_control"]["samples"]
    for sample in samples:
        sample["chains"].reverse()
    actual = adapter.materialize(planner, {"Trip": Trip, "TransitLeg": Leg}, MODES, samples,
                                 network["native_catalog_before"]["schedules"])
    assert sorted(loaded) == ["EXPRESS", "LOCAL"]
    assert actual == {k: query[k] for k in ("candidates", "rows", "decisions", "order_invariant")}
    for cache in (planner._transit_access_paths, planner._transit_egress_paths):
        for leg in cache[MODES.WALK].values():
            assert set(vars(leg)) == {"travel_time", "transport_mode", "distance", "geometry"}


@pytest.mark.parametrize("fault", ["duplicate", "wrong-stop", "wrong-time", "boundary", "missing-walk"])
def test_refuse_invalid_boardings_before_serialization(adapter, network, fault):
    schedules = network["native_catalog_before"]["schedules"]
    catalog = {(s["pattern_index"], s["trip_index"]): s for s in schedules}
    chains = network["queries"][0]["native_control"]["samples"][0]["chains"]
    access, bus, end = chains[0]
    if fault == "duplicate":
        chains.append(chains[0])
    elif fault == "wrong-stop":
        access["stop"] = bus["stop"]
    elif fault == "wrong-time":
        bus["time"] += 1
    elif fault == "boundary":
        access["time"] = bus["board_time"] - 60
    else:
        end["time"] = bus["time"]
    with pytest.raises(ValueError):
        adapter._ordered(chains, catalog)


@pytest.mark.parametrize("fault", ["extra-row", "reordered", "second-pad"])
def test_reject_damaged_option_before_selection(adapter, network, fault):
    query = network["queries"][2]
    rows = query["rows"]
    catalog = {(s["pattern_index"], s["trip_index"]): s for s in network["native_catalog_before"]["schedules"]}
    metadata = [(s["departure_seconds"], adapter._ordered(s["chains"], catalog))
                for s in query["native_control"]["samples"]]
    if fault == "extra-row":
        rows.append(rows[0])
    elif fault == "reordered":
        rows[:3] = reversed(rows[:3])
    else:
        rows[2]["travel_time_seconds"] += 60
    with pytest.raises(ValueError):
        adapter._rank(rows, metadata, datetime(2026, 10, 13))


def test_wrong_walking_time_cannot_be_hidden_by_the_pad(adapter):
    now = datetime(2026, 10, 13, 8)
    leg = Leg(travel_time=timedelta(seconds=12))
    with pytest.raises(ValueError, match="Cached walk"):
        adapter._walk(leg, now, now + timedelta(seconds=13))
    assert vars(leg) == {"travel_time": timedelta(seconds=12)}
