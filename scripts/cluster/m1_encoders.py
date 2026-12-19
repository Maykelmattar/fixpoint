#!/usr/bin/env python3
"""Expand the fixed M1 encoder matrix in stable task/model/seed order."""

import argparse
import os
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]


def matrix() -> list[tuple[str, str, int]]:
    config = yaml.safe_load((ROOT / "configs/m1_encoders.yaml").read_text())
    rows = [
        (task, model, seed)
        for task in config["tasks"]
        for model in config["models"]
        for seed in config["seeds"]
    ]
    prime = config["primevul"]
    rows.extend((prime["task"], prime["model"], seed) for seed in prime["seeds"])
    return rows


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--index", type=int)
    args = parser.parse_args()
    rows = matrix()
    if args.list:
        for i, (task, model, seed) in enumerate(rows):
            print(f"{i}\t{task}\t{model}\t{seed}")
        return
    index = args.index if args.index is not None else int(os.environ["SLURM_ARRAY_TASK_ID"])
    task, model, seed = rows[index]
    run_task = task
    if task == "reveal-full":
        run_task, split = "reveal", "full"
    else:
        split = "carved"
    out = ROOT / "runs/m1" / task / f"{model}-seed{seed}"
    if (out / "score.json").exists():
        print(f"Skipping existing {out / 'score.json'}")
        return
    env = os.environ | {"SEED": str(seed)}
    if task == "primevul":
        command = ["bash", "code-bench/benchmarks/primevul/run.sh", model, str(out)]
    else:
        if task == "reveal-full":
            env["REVEAL_SPLIT"] = split
        command = ["bash", "code-bench/benchmarks/traced/run.sh", run_task, model, str(out)]
    subprocess.run(command, cwd=ROOT, env=env, check=True)
    subprocess.run(["uv", "run", "python", "scripts/power/collect.py", "--record", str(out), model, str(seed)],
                   cwd=ROOT, check=True)


if __name__ == "__main__":
    main()
