"""Compare directed GTFS station pathways with the reviewed Melbourne walking evidence."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys
from zipfile import BadZipFile

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "src")]

from routing_station_pathways import inspect_station


# Use only the accepted baseline and direction observations. They contain no
# Windows direction run and make no claim that an entrance matches an OSM node.
EVIDENCE = {
    "routing_station_walks_windows_2026-12-22.json": "b8889dbf0c834f3251db2bf4b7a07b0026e74e91ff4e4ca891354fa485b37225",
    "routing_station_directions_linux_2026-12-22.json": "8020f7ec30de2d169cf1b99c0234abbfe68ece3173550aee3c580f498e80233f",
}


def baseline():
    reports = []
    for name, expected in EVIDENCE.items():
        data = (ROOT / "docs/evidence" / name).read_bytes()
        if hashlib.sha256(data).hexdigest() != expected:
            raise ValueError(f"Reviewed evidence changed at {name}.")
        reports.append(json.loads(data))
    return reports


def _selected_stops(walks):
    return {row["source_stop_id"]: row["source_fields"]
            for row in walks["worker"]["observation"]["selected_locations"]}


def read_tables(path, walks):
    from homereach.routing.development_gtfs import _scan_csv
    from homereach.transport.gtfs import open_feed, require, sha256_file
    from homereach.transport.snapshot import load_transport_snapshot

    snapshot = load_transport_snapshot(ROOT / "config/gtfs_snapshot.json")
    prep = walks["input_preparation"]
    require(path.stat().st_size == prep["inputs"]["gtfs"]["size_bytes"]
            and sha256_file(path) == snapshot["sha256"] == prep["inputs"]["gtfs"]["sha256"],
            "Expected the original reviewed GTFS archive.")
    train = prep["train_feed"]
    members = {item["name"]: item for item in train["members"]}
    data = {}
    with open_feed(path, "2") as archive:
        for name in ("stops.txt", "levels.txt", "pathways.txt"):
            with archive.open(name) as handle:
                digest = hashlib.file_digest(handle, "sha256").hexdigest()
            require(digest == members[name]["sha256"], f"Train table differs at {name}.")
            data[name] = []
            inventory = _scan_csv(archive, name, data[name].append)
            require(inventory == train["tables"][name], f"Table inventory differs at {name}.")
    require(sha256_file(path) == snapshot["sha256"], "GTFS archive changed during inspection.")
    selected = _selected_stops(walks)
    rows = [s for s in data["stops.txt"] if s["stop_id"] in selected]
    require(len(rows) == len(selected) and {s["stop_id"]: s for s in rows} == selected,
            "Selected stop fields differ from the accepted network inspection.")
    paths = [p for p in data["pathways.txt"] if p["from_stop_id"] in selected or p["to_stop_id"] in selected]
    return dict(levels=data["levels.txt"], pathways=paths)


def analyse(walks, directions, tables):
    """Replay the station subset offline. Production and native routing stay out of scope."""
    prep = walks["input_preparation"]
    selected = _selected_stops(walks)
    levels = {s["level_id"]: float(s["level_index"]) for s in tables["levels"]}
    if len(levels) != len(tables["levels"]):
        raise ValueError("Repeated level ID.")
    grouped = {r["gtfs_station_reference"]["parent_station_id"]: [] for r in prep["reference_points"]}
    seen = set()
    for row in tables["pathways"]:
        a, b = (selected.get(row[k], {}).get("parent_station") for k in ("from_stop_id", "to_stop_id"))
        if a != b or a not in grouped or row["pathway_id"] in seen:
            raise ValueError("Unresolved, cross-station or repeated pathway.")
        seen.add(row["pathway_id"])
        grouped[a].append(row)
    gates = {r["stop_key"]: r["original"]["turnstile_nodes"] for r in directions["station_directions"]["walks"]}
    coords = {n["node_id"]: (n["lat_e7"] / 1e7, n["lon_e7"] / 1e7)
              for way in directions["worker"]["station_directions"]["ways"]
              for n in way["nodes"] if n["barrier"] == "turnstile"}
    stations = []
    for point in prep["reference_points"]:
        station = point["gtfs_station_reference"]["parent_station_id"]
        children = {k: r for k, r in selected.items() if r["parent_station"] == station}
        rows = [r for r in walks["station_walks"]["walks"] if r["reference_id"] == point["id"]]
        probes = [r for r in walks["station_walks"]["cross_level_probes"] if r["reference_id"] == point["id"]]
        stations.append(inspect_station(point, children, levels, grouped[station], rows, gates, coords, probes))
    return stations


def inspect(path):
    walks, directions = baseline()
    prep = walks["input_preparation"]
    tables = read_tables(path, walks)
    return dict(schema_version=1, stage="station_pathways", status="passed", service_date=prep["service_date"],
                timezone=prep["timezone"], evidence=EVIDENCE, gtfs_sha256=prep["inputs"]["gtfs"]["sha256"],
                train_member=prep["staged_inputs"]["gtfs"], selected_stop_count=len(_selected_stops(walks)),
                source=tables, stations=analyse(walks, directions, tables),
                gtfs_attribution=directions["timetable_source"], street_attribution=directions["street_source"],
                entrance_identity_verified=False, physical_access_verified=False, paid_access_verified=False,
                step_free_access_verified=False, eligible_for_estimates=False, journeys_computed=0,
                routing_ready=False, production_correction=False, original_gtfs_unchanged=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gtfs", type=Path, default=ROOT / "data/raw/transport/gtfs.zip",
                        help="Original reviewed outer GTFS ZIP. Never extracted into the project.")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        report, code = inspect(args.gtfs), 0
    except (OSError, ModuleNotFoundError, BadZipFile, ValueError, KeyError) as error:
        code = 2 if isinstance(error, (FileNotFoundError, ModuleNotFoundError)) else 1
        report = dict(status="blocked" if code == 2 else "failed", errors=[str(error)],
                      routing_ready=False, journeys_computed=0, eligible_for_estimates=False)
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False))
    else:
        print("Station pathway inspection", report["status"])
        for station in report.get("stations", []):
            print(station["station_id"], station["pathway_records"], "source pathways,",
                  station["directed_arcs"], "directed arcs,", len(station["entrances"]), "entrances")
        print("Passenger estimates enabled", report["eligible_for_estimates"])
        for message in report.get("errors", []):
            print(message, file=sys.stderr)
    return code


if __name__ == "__main__":
    sys.exit(main())
