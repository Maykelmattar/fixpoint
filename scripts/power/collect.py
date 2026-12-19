#!/usr/bin/env python3
"""Collect runs/power/*/result.json into configs/power_inputs.yaml.

The launcher uses --record to convert each harness score into a reproduction
record. Collection uses only the supplied results, keeping historical runs separate.
"""

import argparse
import json
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
# docs/LITERATURE.md, with the local D2A split size from docs/PLAN.md.
TASKS = {"devign": (2732, "Acc"), "reveal": (4535, "F1"), "d2a": (618, "Acc")}


def record(run: Path, model: str, seed: int) -> None:
    score = json.loads((run / "score.json").read_text())
    task = score["task"]
    _, metric = TASKS[task]
    result = {
        "target": f"{model}-{task}",
        "seeds": {seed: 100 * score[metric]},
        "explanation": None,
        "used_in_results": False,
    }
    (run / "result.json").write_text(json.dumps(result, indent=2) + "\n")


def collect(records: list[dict]) -> list[dict]:
    grouped = {}
    for record in records:
        target = record["target"]
        n, metric = TASKS[target.split("-")[-1]]
        row = grouped.setdefault(target, {"target": target, "n_test": n, "metric": metric, "seeds": {}})
        for seed, score in record["seeds"].items():
            if int(seed) in row["seeds"]:
                raise ValueError(f"Duplicate {target} seed {seed}")
            row["seeds"][int(seed)] = score
    return list(grouped.values())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--record", nargs=3, metavar=("RUN", "MODEL", "SEED"))
    parser.add_argument("--runs", type=Path, default=ROOT / "runs/power")
    parser.add_argument("--output", type=Path, default=ROOT / "configs/power_inputs.yaml")
    args = parser.parse_args()
    if args.record:
        run, model, seed = args.record
        record(Path(run), model, int(seed))
        return
    results = [json.loads(path.read_text()) for path in sorted(args.runs.glob("*/result.json"))]
    if not results:
        parser.error(f"No result files in {args.runs}")
    args.output.write_text(yaml.safe_dump(collect(results), sort_keys=False))


if __name__ == "__main__":
    main()
