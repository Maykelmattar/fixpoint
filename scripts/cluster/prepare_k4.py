"""Prepare both K4 pilots with the same source mounts used for extraction."""

import json
import os
import random
import subprocess
from collections import defaultdict
from importlib import import_module
from pathlib import Path

from scripts.fairness.check_group import Report, check_manifest, load_config, read_config

DATA = Path("runs/k4")


def shuffled(rows: list[dict], seed: int) -> list[dict]:
    """Permute reward targets only, preserving prompt order and per-family marginals."""
    answers = defaultdict(list)
    for row in rows:
        answers[row["family"]].append(row["answer"])
    rng = random.Random(seed)
    for values in answers.values():
        rng.shuffle(values)
    return [dict(row, answer=answers[row["family"]].pop()) for row in rows]


def training_files(manifest: Path) -> list[Path]:
    report = Report("K4")
    check_manifest(Path.cwd(), str(manifest), read_config(Path("configs/protected_data.yaml")), report)
    if report.problems:
        raise SystemExit("\n".join(report.problems))
    entries = (line.partition("#")[0].strip() for line in manifest.read_text().splitlines())
    files = [Path(entry) for entry in entries if entry]
    if not files or len(files) != len(set(files)):
        raise SystemExit(f"Expected distinct training facts in {manifest}")
    held_out = {json.loads(line)["target"].split("/")[0] for line in Path("tasks/eval.jsonl").read_text().splitlines()}
    for path in files:
        if path.name != "facts.jsonl":
            raise SystemExit(f"Expected a training facts.jsonl, got {path}")
        with path.open() as stream:
            for line in stream:
                if json.loads(line)["target"].split("/")[0] in held_out:
                    raise SystemExit(f"Held-out target in {path}")
    return files


def main() -> None:
    config, _ = load_config(Path("experiments/K4-llm/base.yaml"))
    encoder = read_config(Path("experiments/K4-encoder/base.yaml"))
    pool = encoder["data"]
    data = config["data"]
    log = Path(data["decontamination_log"])
    if not log.is_file() or not log.read_text().strip():
        raise SystemExit("Missing K4 decontamination record")
    files = training_files(Path(data["manifest"]))
    train = Path(pool["tasks_path"])
    control = DATA / "shuffled.jsonl"
    if train.exists() or control.exists():
        raise SystemExit("Archive previous runs/k4 inputs before preparing a new dataset")
    subprocess.run(
        [
            os.environ.get("FIXPOINT", "fixpoint"),
            "tasks",
            "--balance",
            str(data["balance"]),
            *files,
            "--out",
            train,
            "--seed",
            str(data["seed"]),
            "--max-per-family",
            "50",
            "--max-lines",
            "300",
        ],
        check=True,
    )
    rows = [json.loads(line) for line in train.read_text().splitlines()]
    orchestrator = config["orchestrator"]
    groups = orchestrator["batch_size"] // orchestrator["train"]["group_size"]
    if len(rows) < config["max_steps"] * groups:
        raise SystemExit("Too few balanced training prompts for K4 RL")
    # Run the same seeded selection as both encoder arms before freezing the inputs.
    pretrain = import_module("experiments.K4-encoder.pretrain")
    try:
        pretrain.examples(rows, pool["family"], pool["num_examples"], encoder["seed"])
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    with control.open("x") as stream:
        for row in shuffled(rows, data["seed"]):
            print(json.dumps(row), file=stream)


if __name__ == "__main__":
    main()
