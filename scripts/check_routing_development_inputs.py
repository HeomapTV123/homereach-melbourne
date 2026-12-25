"""Verify complete inputs for the provisional Footscray–Flinders development pair."""
from __future__ import annotations

import argparse
from importlib.util import find_spec
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, default=ROOT)
    parser.add_argument("--work-root", type=Path, required=True,
                        help="Existing temporary directory outside the checkout.")
    parser.add_argument("--json", action="store_true", help="Print the complete input inventory.")
    options = parser.parse_args(argv)
    try:
        for name in ("numpy", "pandas"):
            if find_spec(name) is None:
                raise ModuleNotFoundError(f"Missing Python dependency: {name}", name=name)
        from homereach.routing.development_inputs import inspect_development_inputs
    except ModuleNotFoundError as error:
        if not error.name or error.name.split(".")[0] == "homereach":
            raise
        report = dict(status="environment_error", errors=[str(error)],
                      python_executable=sys.executable, development_inputs_verified=False,
                      routing_ready=False, journeys_computed=0,
                      hint="Run this command in the existing homereach or homereach-routing environment.")
    else:
        report = inspect_development_inputs(options.project_root, options.work_root,
                                           progress=lambda message: print(message, file=sys.stderr, flush=True))
    if options.json:
        print(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False))
    else:
        print("DEVELOPMENT INPUT PREPARATION:", report["status"].upper())
        print("Development inputs verified:", report["development_inputs_verified"])
        print("Routing ready:", report["routing_ready"], "| Journeys computed:", report["journeys_computed"])
        for error in report["errors"]:
            print(error)
        for limit in report.get("not_validated", []):
            print("Not validated:", limit)
        if "hint" in report:
            print(report["hint"])
    return {"passed": 0, "blocked": 2}.get(report["status"], 1)


if __name__ == "__main__":
    raise SystemExit(main())
