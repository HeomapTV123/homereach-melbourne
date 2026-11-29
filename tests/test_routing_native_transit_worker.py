"""Exercise native-worker boundaries with explicit in-memory engine doubles."""
from __future__ import annotations

import json
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest


ROOT = Path(__file__).resolve().parents[1]
old_path = sys.path.copy()
try:
    sys.path.insert(0, str(ROOT / "scripts"))
    import routing_native_transit_worker as m
finally:
    sys.path[:] = old_path


class JavaList(list):
    def get(self, index):
        return self[index]

    def add(self, value):
        self.append(value)

    def size(self):
        return len(self)


class JavaMap(dict):
    def put(self, key, value):
        self[key] = value

    def entrySet(self):
        return [SimpleNamespace(getKey=lambda k=k: k, getValue=lambda v=v: v)
                for k, v in self.items()]


CASE = {"id": "same_day_transfer", "civil_departure": "2026-10-14T01:00:00"}
PARAMETERS = {"case": CASE, "timetable_name": "same_day_transfer.gtfs.zip",
              "timezone": "Australia/Melbourne", "origin": (0.0061, 0.018),
              "destination": (0.0299, 0.018),
              "stop_ids": ("TRANSFER_A", "TRANSFER_B", "TRANSFER_C"),
              "max_minutes": 30, "max_rides": 2}


def transit_example():
    return SimpleNamespace(
        stopIdForIndex=JavaList(["fixture:TRANSFER_A", "fixture:TRANSFER_B", "fixture:TRANSFER_C"]),
        services=[SimpleNamespace(service_id="TRANSFER_FIRST"), SimpleNamespace(service_id="TRANSFER_SECOND")],
        routes=JavaList([SimpleNamespace(route_id="TRANSFER_ROUTE_AB")]),
        tripPatterns=[SimpleNamespace(routeIndex=0, stops=[0, 1], tripSchedules=[
            SimpleNamespace(tripId="fixture:TRANSFER_AB", serviceCode=0,
                            arrivals=[3900, 4200], departures=[3900, 4200], headwaySeconds=None)])],
        streetTransfers=JavaList([JavaList([1, 12000]), JavaList([0, 12000]), JavaList()]),
    )


def make_engine(monkeypatch, fault=None):
    trace = SimpleNamespace(networks=[], requests=[], routers=[])

    def network_factory(streets, timetables, allow_errors):
        if fault == "network":
            raise RuntimeError("network failed")
        transit = transit_example()
        network = SimpleNamespace(timezone="Australia/Melbourne",
            transit_layer=SimpleNamespace(_transit_layer=transit))
        network._transport_network = network
        network.original_transfers = transit.streetTransfers
        trace.networks.append(network)
        return network

    def request_factory(network, **kwargs):
        departure = kwargs["departure"]
        seconds = departure.hour * 3600 + departure.minute * 60 + departure.second
        request = SimpleNamespace(
            date=departure.date().isoformat(), fromTime=seconds, toTime=seconds + 360,
            fromLon=kwargs["origin"][0], fromLat=kwargs["origin"][1], toLon=0, toLat=0,
            monteCarloDraws=60, maxTripDurationMinutes=int(kwargs["max_time"].total_seconds() / 60),
            maxRides=kwargs["max_public_transport_rides"], suboptimalMinutes=5,
            walkSpeed=kwargs["speed_walking"] / 3.6, reverseSearch=False,
            transitModes=["BUS"], accessModes=["WALK"], egressModes=["WALK"])
        trace.requests.append(request)
        return SimpleNamespace(_regional_task=request)

    class Router:
        def __init__(self, network, request, access, egress, supplier, _unused, _flag):
            self.network, self.request = network, request
            self.finalStatesByDepartureTime = {}
            assert all(not row for row in network.transit_layer._transit_layer.streetTransfers)
            assert access == {"WALK": {0: 12}} and egress == {"WALK": {2: 12}}
            assert supplier(request.fromTime) == 5
            if fault == "router":
                raise RuntimeError("router constructor failed")
            trace.routers.append(self)

        def route(self):
            if fault == "route":
                raise RuntimeError("query failed")
            if fault == "mutation_then_error":
                self.request.fromTime += 1
                self.network.transit_layer._transit_layer.tripPatterns[0].tripSchedules[0].arrivals[1] += 1
                raise RuntimeError("query mutated then failed")
            if fault == "malformed_transfer":
                self.network.transit_layer._transit_layer.streetTransfers[0].add(1)
            count = 61 if fault == "sample_limit" else 2
            self.finalStatesByDepartureTime = {self.request.fromTime + 4 + i * 6: [] for i in range(count)}
            if fault == "path_limit":
                self.finalStatesByDepartureTime[self.request.fromTime + 4] = [None] * 11

    monkeypatch.setattr(m, "active_service_bits", lambda router, count: [0, 1])
    engine = SimpleNamespace(
        r5py=SimpleNamespace(TransportNetwork=network_factory,
                            TransportMode=SimpleNamespace(BUS="BUS", WALK="WALK")),
        gpd=SimpleNamespace(GeoDataFrame=lambda *args, **kwargs: (args, kwargs)),
        Point=lambda *coordinates: coordinates, jpype=SimpleNamespace(JInt=int),
        RegionalTask=request_factory, NativeRouter=Router, DominatingList=int,
        HashMap=JavaMap, IntMap=JavaMap, ArrayList=JavaList, IntList=JavaList,
        LegMode=SimpleNamespace(WALK="WALK"), LocalDate=SimpleNamespace(parse=lambda value: value))
    return engine, trace


def fresh_report():
    return {"cases": [], "networks_attempted": 0, "queries_attempted": 0}


@pytest.mark.parametrize("clock", [None, {"native_date": "2026-10-13", "from_time": 90000, "to_time": 90360}])
def test_native_case_has_fresh_network_fixed_costs_and_actual_clock(monkeypatch, tmp_path, clock):
    engine, trace = make_engine(monkeypatch)
    report = fresh_report()
    for _ in range(2):
        m.run_native_case(engine, tmp_path, report, **PARAMETERS, clock_spec=clock)
    assert report["networks_attempted"] == report["queries_attempted"] == 2
    assert trace.networks[0] is not trace.networks[1]
    for observed, network in zip(report["cases"], trace.networks):
        assert "error" not in observed
        expected_date, expected_from = ("2026-10-14", 3600) if clock is None else ("2026-10-13", 90000)
        assert observed["request"]["native_date"] == expected_date
        assert observed["request"]["from_time"] == expected_from
        assert observed["request"] == observed["request_after"]
        assert observed["costs_before"] == observed["costs_after"]
        assert observed["samples"][0] == {"departure_seconds": expected_from + 4,
            "derived_civil_departure": "2026-10-14T01:00:04", "chains": []}
        assert observed["transfer_model"]["restored"] is True
        assert network.transit_layer._transit_layer.streetTransfers is network.original_transfers


@pytest.mark.parametrize("fault", ["router", "route", "mutation_then_error", "malformed_transfer", "sample_limit", "path_limit"])
def test_query_faults_restore_transfers_and_preserve_after_evidence(monkeypatch, tmp_path, fault):
    engine, trace = make_engine(monkeypatch, fault)
    report = fresh_report()
    m.run_native_case(engine, tmp_path, report, **PARAMETERS)
    observed = report["cases"][0]
    assert "error" in observed
    assert report["queries_attempted"] == 1
    assert trace.networks[0].transit_layer._transit_layer.streetTransfers is trace.networks[0].original_transfers
    for key in ("request_after", "costs_after", "stops_after", "services_after", "schedules_after"):
        assert key in observed
    if fault == "mutation_then_error":
        assert observed["request_after"]["from_time"] == observed["request"]["from_time"] + 1
        assert observed["schedules_after"][0]["arrivals"][1] == observed["schedules"][0]["arrivals"][1] + 1
    else:
        assert observed["request_after"] == observed["request"]


def test_network_failure_is_recorded_without_counting_a_query(monkeypatch, tmp_path):
    engine, trace = make_engine(monkeypatch, "network")
    report = fresh_report()
    m.run_native_case(engine, tmp_path, report, **PARAMETERS)
    assert report["networks_attempted"] == 1
    assert report["queries_attempted"] == 0
    assert report["cases"][0]["error"] == "RuntimeError: network failed"
    assert trace.requests == trace.routers == []


def test_snapshot_is_copied_from_actual_backpointer_states(monkeypatch):
    tail = SimpleNamespace(time=90312, boardTime=0, pattern=-1, trip=-1, round=0, stop=-1,
        boardStopPosition=0, alightStopPosition=0, accessMode="WALK", egressMode="WALK", back=None)
    router = SimpleNamespace(finalStatesByDepartureTime={90004: [tail]})
    result = m._native_samples(router, SimpleNamespace(date="2026-10-13"))
    tail.time = 1
    assert result[0]["chains"][0][0]["time"] == 90312
    assert result[0]["derived_civil_departure"] == "2026-10-14T01:00:04"


@pytest.mark.parametrize("completed", [False, True])
def test_worker_main_retains_failure_and_writes_exclusively(monkeypatch, tmp_path, completed):
    work = tmp_path / "homereach-test-native-123"
    work.mkdir()
    monkeypatch.chdir(work)
    def execute(path, report):
        if not completed:
            raise RuntimeError("native initialization failed")
        report["status"] = "completed"
    code = m.worker_main(execute, workspace_prefix="homereach-test-native-", launcher="test.py")
    report = json.loads((work / "worker-result.json").read_text())
    assert code == (0 if completed else 1)
    assert report["status"] == ("completed" if completed else "failed")
    assert report["walking_queries_attempted"] == 0
    assert report["native_transit_router_modified"] is False
    if not completed:
        assert report["error"] == "RuntimeError: native initialization failed"
    with pytest.raises(FileExistsError):
        m.worker_main(execute, workspace_prefix="homereach-test-native-", launcher="test.py")
