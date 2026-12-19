#!/usr/bin/env python3
"""Collect runs/power/*/result*.json into configs/power_inputs.yaml.

The launcher uses --record to convert each harness score into a reproduction
record. Collection uses only the supplied results, keeping historical runs separate.
With --reproductions PATH, also update a reproductions.yaml file in place (YAML comments are not kept;
put provenance in keys such as `source`).
"""

import argparse
import json
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
# docs/LITERATURE.md, with the local D2A split size from docs/PLAN.md.
TASKS = {"devign": (2732, "Acc"), "reveal": (4535, "F1"), "reveal-full": (4535, "F1"),
         "d2a": (618, "Acc"), "poj104": (12000, "MAP@R"),
         "primevul-f1": (None, "F1"), "primevul-pc": (None, "P-C")}  # n from score.json


def record(run: Path, model: str, seed: int) -> None:
    score = json.loads((run / "score.json").read_text())
    task = score["task"]
    if task == "primevul":  # binary metrics on the test split, pairwise metrics on the paired split
        entries = [(f"{model}-primevul-f1", score["F1"], score["n_test"]),
                   (f"{model}-primevul-pc", score["paired"]["P-C"], score["n_paired"])]
    elif task == "poj104":
        entries = [(f"{model}-{task}", score["MAP@R"], score.get("n_test", TASKS[task][0]))]
    else:
        entries = [(f"{model}-{task}", score[TASKS[task][1]], score.get("n_test"))]
    for target, metric_value, n_test in entries:
        result = {
        "target": target,
        "seeds": {seed: 100 * metric_value},
        "explanation": None,
        "used_in_results": False,
        }
        if n_test is not None:
            result["n_test"] = n_test
        (run / f"result-{target}.json" if task == "primevul" else run / "result.json").write_text(
            json.dumps(result, indent=2) + "\n")


def collect(records: list[dict]) -> list[dict]:
    grouped = {}
    for record in records:
        target = record["target"]
        n, metric = next(TASKS[task] for task in TASKS if target.endswith(f"-{task}"))
        row = grouped.setdefault(target, {"target": target, "n_test": record.get("n_test", n),
                                          "metric": metric, "seeds": {}})
        for seed, score in record["seeds"].items():
            if int(seed) in row["seeds"]:
                raise ValueError(f"Duplicate {target} seed {seed}")
            row["seeds"][int(seed)] = score
    return list(grouped.values())


def update_reproductions(existing: list[dict], collected: list[dict]) -> list[dict]:
    rows = [dict(row) for row in existing]
    by_target = {row["target"]: row for row in rows}
    for row in collected:
        target = row["target"]
        seeds = {seed: round(score, 1) for seed, score in sorted(row["seeds"].items())}
        if target in by_target:
            by_target[target]["seeds"] = seeds
        else:
            entry = {"target": target, "seeds": seeds, "explanation": None, "used_in_results": False}
            rows.append(entry)
            by_target[target] = entry
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--record", nargs=3, metavar=("RUN", "MODEL", "SEED"))
    parser.add_argument("--runs", type=Path, default=ROOT / "runs/power")
    parser.add_argument("--output", type=Path, default=ROOT / "configs/power_inputs.yaml")
    parser.add_argument("--reproductions", type=Path)
    args = parser.parse_args()
    if args.record:
        run, model, seed = args.record
        record(Path(run), model, int(seed))
        return
    results = [json.loads(path.read_text()) for path in sorted(args.runs.rglob("result*.json"))]
    if not results:
        parser.error(f"No result files in {args.runs}")
    collected = collect(results)
    args.output.write_text(yaml.safe_dump(collected, sort_keys=False))
    if args.reproductions is not None:
        existing = yaml.safe_load(args.reproductions.read_text()) if args.reproductions.exists() else []
        updated = update_reproductions(existing or [], collected)
        args.reproductions.write_text(yaml.safe_dump(updated, sort_keys=False))


if __name__ == "__main__":
    main()
