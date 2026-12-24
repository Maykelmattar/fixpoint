#!/usr/bin/env python3
"""Expand a fixed encoder fine-tuning matrix in stable task/model/seed order.

The matrix is configs/m1_encoders.yaml, or the file MATRIX_CONFIG names (configs/e2_finetune.yaml for E2's
pretrained arms). A config may map a model to a checkpoint folder (`paths`, a glob with `{lr}` taken from `lr`) and
set the output root (`out`, default runs/m1).
"""

import argparse
import glob
import hashlib
import os
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]


def load() -> dict:
    path = Path(os.environ.get("MATRIX_CONFIG") or "configs/m1_encoders.yaml")
    return yaml.safe_load((path if path.is_absolute() else ROOT / path).read_text())


def model_path(config: dict, model: str) -> str:
    """The checkpoint folder of `model`: its name when the config gives no path, otherwise the one folder holding
    pytorch_model.bin that matches the path's glob, with the model's selected learning rate."""
    pattern = config.get("paths", {}).get(model)
    if pattern is None:
        return model
    lr = config.get("lr", {}).get(model)
    if "{lr}" in pattern:
        if lr is None:
            raise SystemExit(f"{model}: no learning rate selected yet (`lr` in the matrix config)")
        pattern = pattern.replace("{lr}", str(lr))
    hits = sorted(p for p in glob.glob(pattern, recursive=True) if (Path(p) / "pytorch_model.bin").is_file())
    if len(hits) != 1:
        raise SystemExit(f"{model}: {len(hits)} checkpoints match {pattern}: {hits}")
    return hits[0]


def checksum(path: str) -> str:
    """sha256 of a checkpoint folder's pytorch_model.bin, or nothing for a model name."""
    weights = Path(path) / "pytorch_model.bin"
    if not weights.is_file():
        return ""
    digest = hashlib.sha256()
    with weights.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return f"sha256 {digest.hexdigest()}\n"


def matrix(config: dict | None = None) -> list[tuple[str, str, int]]:
    config = config or load()
    rows = [
        (task, model, seed)
        for task in config["tasks"]
        for model in config["models"]
        for seed in config["seeds"]
    ]
    prime = config.get("primevul")
    if prime:
        rows.extend((prime["task"], prime["model"], seed) for seed in prime["seeds"])
    return rows


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--index", type=int)
    parser.add_argument("--root", action="store_true", help="print the matrix's output root (logs, failed.txt)")
    args = parser.parse_args()
    config = load()
    if args.root:
        print(config.get("out", "runs/m1"))
        return
    rows = matrix(config)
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
    out = ROOT / config.get("out", "runs/m1") / task / f"{model}-seed{seed}"
    score = out / "score.json"
    expected = [out / f"result-{model}-primevul-f1.json", out / f"result-{model}-primevul-pc.json"]
    if task != "primevul":
        expected = [out / "result.json"]
    if score.is_file() and score.stat().st_size > 0:
        print(f"Skipping existing {score}")
        if not all(path.is_file() for path in expected):
            subprocess.run(["uv", "run", "python", "scripts/power/collect.py", "--record", str(out), model, str(seed)],
                           cwd=ROOT, check=True)
        return
    env = os.environ.copy()
    for key in ("SMOKE", "DEVICE", "PAIRS", "CLONE_BATCH"):
        env.pop(key, None)
    env.update({"SEED": str(seed), "REVEAL_SPLIT": split})
    path = model_path(config, model)
    out.mkdir(parents=True, exist_ok=True)
    (out / "model_path.txt").write_text(path + "\n" + checksum(path))  # which checkpoint this run fine-tuned
    print(f"{model}: {path}")
    if task == "primevul":
        command = ["bash", "code-bench/benchmarks/primevul/run.sh", path, str(out)]
    else:
        command = ["bash", "code-bench/benchmarks/traced/run.sh", run_task, path, str(out)]
    subprocess.run(command, cwd=ROOT, env=env, check=True)
    subprocess.run(["uv", "run", "python", "scripts/power/collect.py", "--record", str(out), model, str(seed)],
                   cwd=ROOT, check=True)  # always after a fresh run, so no stale result survives


if __name__ == "__main__":
    main()
