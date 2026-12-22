"""Explicit pinned-JAR integration check on a fictional grid. Run outside normal pytest."""
import argparse
import json
from pathlib import Path
import shutil
import sys
import tempfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "src"), str(ROOT / "tests")]
import check_routing_development_network as parent
import development_network_fixture as fixture
import routing_development_network_runtime as support


def run(jar, long_walks, directions=False):
    support.check_engine(jar)
    originals, sources = support.capture_sources(directions=directions)
    refs = fixture.reference_points()
    longitudes = (0.024, 0.006) if long_walks else (0.018, 0.024)
    for point, lon in zip(refs, longitudes, strict=True):
        point.update(latitude=0.018, longitude=lon)
        point.pop("fixture_reason", None)
    with tempfile.TemporaryDirectory(prefix=support.WORKSPACE_PREFIX) as folder:
        work = Path(folder)
        with patch.object(fixture, "reference_points", return_value=refs):
            prepared = fixture.build_fixture(work)
        for subdir in ("config", "cache", "tmp"):
            (work / subdir).mkdir()
        shutil.copyfile(jar, work / support.ENGINE_NAME)
        manifest = dict(schema_version=1, stage="development_network_inspection", station_walks=True,
                        input_preparation=prepared, execution_source_sha256=sources)
        if directions:
            manifest["station_directions"] = True
        (work / support.MANIFEST_NAME).write_text(json.dumps(manifest, allow_nan=False), encoding="utf-8")
        hashes = {p: support.sha256(p) for p in work.iterdir() if p.is_file()}
        child, errors = parent._execute_worker(work, prepared, sources, {p.name: h for p, h in hashes.items()})
        if errors:
            raise RuntimeError((errors, child.get("error"), child.get("worker_log_tail", "")[-1500:]))
        review = parent._review_station_walks(child, prepared, True)
        movement = parent._review_station_directions(child, review, directions)
        if directions:
            if not child["station_directions"]["ways"] or child["station_directions"]["searches"]:
                raise ValueError("Expected ordinary streets without any escalator or lift reroutes.")
            for path, result in zip(review["walks"], movement["walks"], strict=True):
                if path["stop_key"] != result["stop_key"] or path["status"] != result["baseline_status"]:
                    raise ValueError("Direction check lost a source stop or changed its original status.")
                if path["status"] == "path_found":
                    for policy in ("direction", "unpowered"):
                        if result[policy] != {"status": "original_clear", "attempts": 0}:
                            raise ValueError("Unexpected movement restriction on the plain grid.")
                elif "original" in result:
                    raise ValueError("A skipped or unreachable stop acquired a path.")
            review["station_directions"] = movement
        for files in (hashes, originals):
            unchanged, problems = support.check_preservation(files)
            if not unchanged:
                raise ValueError(problems)
    if work.exists():
        raise ValueError("Temporary workspace still exists.")
    rows = [(r["stop_key"], r["kind"], r["status"]) for r in review["walks"]]
    served = "no_path_within_limit" if long_walks else "path_found"
    expected = [
        ("2:" + fixture.WEST_SERVED, "access", served),
        ("2:" + fixture.WEST_UNUSED, "access", "path_found"),
        ("2:" + fixture.WEST_FAR, "access", "unlinked_stop"),
        ("2:" + fixture.EAST_SERVED, "egress", served),
    ]
    if rows != expected:
        raise ValueError(f"Unexpected synthetic walks: {rows}")
    if not long_walks:
        access, unused, _, egress = review["walks"]
        if (access["edge_indices"][-1:] != access["link_edges"] or egress["edge_indices"][:1] != egress["link_edges"]
                or not 1_300_000 < access["distance_mm"] < 1_400_000
                or not 600_000 < unused["distance_mm"] < 700_000
                or not 600_000 < egress["distance_mm"] < 700_000):
            raise ValueError("Walk lengths or directed stop links differ from grid geometry.")
        if not any(r.get("immediate_reversals") and r["shared_vertex"] in r["repeated_vertices"]
                   for r in review["cross_level_probes"]):
            raise ValueError("Expected a cross-level return to a shared vertex on this grid.")
    return review


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jar", type=Path, required=True)
    parser.add_argument("--station-directions", action="store_true")
    args = parser.parse_args()
    print(json.dumps(dict(synthetic_only=True, nearby=run(args.jar, False, args.station_directions),
                          distant=run(args.jar, True, args.station_directions)), indent=2))
