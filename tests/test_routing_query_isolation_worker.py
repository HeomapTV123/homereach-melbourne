"""Exercise the private scenario and base controls without Java or a network."""
from copy import deepcopy
import importlib
from pathlib import Path
import sys
from types import SimpleNamespace as Box

import pytest

import test_routing_alternatives_worker as earlier


@pytest.fixture
def worker(monkeypatch):
    monkeypatch.setattr(sys, "dont_write_bytecode", True)
    monkeypatch.setattr(sys, "path", sys.path.copy())
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    module = importlib.import_module("_routing_query_isolation_worker")
    monkeypatch.setattr(module.native, "initialize_engine", lambda *_: pytest.fail("No engine expected"))
    return module


@pytest.mark.parametrize("target", [None, "source", "projected", "sidecar"])
def test_only_original_verified_feeds_reach_engine(worker, tmp_path, monkeypatch, target):
    monkeypatch.setattr(worker.native, "verify_engine_inputs", lambda *_: None)
    files = worker.runner.write_fixtures(tmp_path)
    assert len(files) == 17 and all("_retry" not in f for f in files)
    if target is None:
        ledgers = worker.verify_inputs(tmp_path)
        assert list(ledgers) == list(worker.runner.CASE_IDS)
        return
    index = {"source": -3, "projected": -2, "sidecar": -1}[target]
    path = tmp_path / files[index]
    path.write_bytes(path.read_bytes() + b"!")
    with pytest.raises(ValueError):
        worker.execute(tmp_path, {})


def refusal(worker, name="mixed_tight"):
    query = earlier.refusal(worker.prior, name)
    for row in query["native_catalog_before"]["schedules"]:
        row.update(scoped_trip_id=f'projected-{name}.gtfs:' + row["trip_id"],
                   stop_ids=["INTERSTOP_B_OUT", "INTERSTOP_C"], frequency_based=False)
    return query


@pytest.mark.parametrize("name", earlier.FIRST_RUNS)
def test_exclude_the_refused_trip_in_its_own_feed(worker, name):
    query = refusal(worker, name)
    before = deepcopy(query)
    assert worker._excluded(query) == f"projected-{name}.gtfs:" + earlier.EXCLUDED
    assert before == query


@pytest.mark.parametrize("change", ["prefix", "stops", "frequency", "last", "other", "partial", "mixed", "duplicate"])
def test_scope_is_decided_before_creating_a_scenario(worker, change):
    query = refusal(worker)
    schedules = query["native_catalog_before"]["schedules"]
    if change == "prefix":
        schedules[0]["scoped_trip_id"] = "another-feed:" + earlier.EXCLUDED
    elif change == "stops":
        schedules[0]["stop_ids"].reverse()
    elif change == "frequency":
        schedules[0]["frequency_based"] = True
    elif change == "last":
        del schedules[1:]
    elif change == "other":
        query["boarding_assessment"]["rejections"][0]["reason"] = "not a boarding refusal"
    elif change == "partial":
        query["boarding_assessment"]["corrected_rows"].append({})
    elif change == "mixed":
        query["native_control"]["samples"][1]["chains"][0][3]["trip"] = 1
    else:
        schedules[-1]["trip_id"] = earlier.EXCLUDED
    with pytest.raises(ValueError):
        worker._retry(None, None, {}, {"id": "mixed_tight"}, query)


class JavaList(list):
    get = list.__getitem__
    add = list.append


def wrapper(java):
    return Box(_transport_network=java, transit_layer=Box(_transit_layer=java.transitLayer),
               street_layer=Box(_street_layer=java.streetLayer))


@pytest.fixture
def networks(worker, monkeypatch):
    monkeypatch.setattr(worker, "_same", lambda _, x, y: x is y)
    first = object()
    refused, survivor = Box(tripId="excluded"), Box(tripId="later")
    street = Box(edgeStore=object(), vertexStore=object())

    def build(rides):
        patterns = JavaList([first, Box(tripSchedules=rides)])
        return wrapper(Box(transitLayer=Box(tripPatterns=patterns, feedChecksums={"feed": 17}), streetLayer=street))

    return build([refused, survivor]), build([survivor])


@pytest.mark.parametrize("fault", [None, "shared_layer", "edge", "vertex", "first", "second", "survivor",
                                  "missing", "stale", "whole_pattern"])
def test_java_reference_sharing_is_selective(worker, networks, fault):
    base, view = networks
    a, b = base._transport_network, view._transport_network
    if fault == "shared_layer":
        view = wrapper(Box(transitLayer=a.transitLayer, streetLayer=a.streetLayer))
    elif fault in ("edge", "vertex"):
        b.streetLayer = Box(edgeStore=a.streetLayer.edgeStore, vertexStore=a.streetLayer.vertexStore)
        setattr(b.streetLayer, fault + "Store", object())
        view = wrapper(b)
    elif fault == "first":
        b.transitLayer.tripPatterns[0] = object()
    elif fault == "second":
        b.transitLayer.tripPatterns[1] = a.transitLayer.tripPatterns[1]
    elif fault == "survivor":
        b.transitLayer.tripPatterns[1].tripSchedules[0] = Box(tripId="later")
    elif fault == "missing":
        b.transitLayer.tripPatterns[1].tripSchedules.clear()
    elif fault == "stale":
        view.transit_layer = base.transit_layer
    elif fault == "whole_pattern":
        b.transitLayer.tripPatterns.pop()
    if fault in ("stale", "whole_pattern"):
        with pytest.raises(ValueError):
            worker._sharing(None, base, view, "excluded")
    else:
        checks = worker._sharing(None, base, view, "excluded")
        assert all(checks.values()) is (fault is None)


@pytest.mark.parametrize("fault", [None, "null", "shared_network", "error", "warning", "wrapper_alias"])
def test_r5_remove_trips_receives_only_one_scoped_trip(worker, networks, monkeypatch, fault):
    base, view = networks
    original = base._transport_network
    removal = Box(errors=fault == "error", warnings=fault == "warning")
    scenario = Box(modifications=JavaList())
    excluded = "projected-mixed_tight.gtfs:" + earlier.EXCLUDED

    def apply(source):
        assert source is original and scenario.modifications == [removal]
        assert removal.trips == {excluded} and scenario.feedChecksums == {"feed": 17}
        if fault == "null":
            return None
        return source if fault == "shared_network" else view._transport_network

    scenario.applyToTransportNetwork = apply
    classes = {"Scenario": lambda: scenario, "RemoveTrips": lambda: removal, "String": str,
               "Collections": Box(singleton=lambda item: {item})}
    engine = Box(jpype=Box(JClass=lambda name: classes[name.split(".")[-1]]))
    if fault == "wrapper_alias":
        monkeypatch.setattr(worker, "copy", lambda obj: obj)
    if fault:
        with pytest.raises(ValueError):
            worker._scenario(engine, base, excluded)
    else:
        private = worker._scenario(engine, base, excluded)
        assert private is not base and private._transport_network is view._transport_network
        assert not {"street_layer", "transit_layer"} & vars(private).keys()
    assert base._transport_network is original and base.transit_layer._transit_layer is original.transitLayer


@pytest.mark.parametrize("fault", [None, "copy", "reroute", "catalog", "transfers", "alias", "changed_base"])
def test_base_passenger_observed_around_private_retry(worker, networks, monkeypatch, fault):
    base, view = networks
    original = base._transport_network
    sequence = []
    first = refusal(worker)
    first.update(native_catalog_after=first["native_catalog_before"], street_transfers_before=[],
                 street_transfers_after=[])
    query = dict(first, native_catalog_before={}, native_catalog_after={})

    def passenger(_engine, network, _report):
        assert network is base
        sequence.append("base")
        return {"measured": True}

    def scenario(_engine, network, _excluded):
        assert network is base
        sequence.append("copy")
        if fault == "copy":
            raise ValueError("could not make a copy")
        if fault == "changed_base":
            network._transport_network = view._transport_network
        return view

    def retry(_engine, network, *_args):
        assert network is view
        sequence.append("retry")
        if fault == "reroute":
            raise ValueError("failed reroute")
        return query

    def catalog(layer):
        if layer is original.transitLayer:
            return None if fault == "catalog" else first["native_catalog_before"]
        return {}

    monkeypatch.setattr(worker, "_passenger", passenger)
    monkeypatch.setattr(worker, "_scenario", scenario)
    monkeypatch.setattr(worker, "_sharing", lambda *_: {"distinct_network": fault != "alias"})
    monkeypatch.setattr(worker, "_observe", retry)
    monkeypatch.setattr(worker.base, "native_catalog", catalog)
    monkeypatch.setattr(worker.native, "transfer_inventory", lambda _: [0] if fault == "transfers" else [])
    report = {"scenario_copies_attempted": 0}
    args = (None, base, report, {"id": first["id"]}, first)
    if fault:
        with pytest.raises(ValueError):
            worker._retry(*args)
    else:
        result = worker._retry(*args)
        assert result["query"] is query and len(result["controls"]) == 3
        assert result["isolation"]["control_phases"] == ["before_copy", "private_ready", "after_retry"]
        assert sequence == ["base", "copy", "base", "retry", "base"]
    assert report["scenario_copies_attempted"] == 1
    if fault != "changed_base":
        assert base._transport_network is original
