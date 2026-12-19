#!/usr/bin/env -S uv run python
"""Sample one accepted C submission per CodeNet problem and trace its first sample pair."""

import argparse
import csv
import json
import random
from pathlib import Path

from fixpoint.tracer import trace


def accepted(root: Path, problem: str) -> list[Path]:
    metadata = root / "metadata" / f"{problem}.csv"
    folder = root / "data" / problem / "C"
    if not metadata.is_file() or not folder.is_dir():
        return []
    with metadata.open(newline="") as file:
        candidates = [
            folder / (row["submission_id"] + ".c")
            for row in csv.DictReader(file)
            if row["language"] == "C" and row["status"] == "Accepted"
        ]
    return sorted(path for path in candidates if path.is_file())


def validate(root: Path, inputs: Path, n: int, seed: int, timeout: float) -> dict:
    samples = json.loads(inputs.read_text())
    problems = sorted(p for p, pair in samples.items() if pair["sample_input"] and pair["sample_output"])
    rng = random.Random(seed)
    rng.shuffle(problems)
    counts = dict(traced_ok=0, compile_fail=0, truncated=0, timeout=0, runtime_error=0, output_mismatch=0)
    runs = []
    for problem in problems:
        if len(runs) == n:
            break
        candidates = accepted(root, problem)
        if not candidates:
            continue
        source = rng.choice(candidates)
        pair = samples[problem]
        result = trace(source, pair["sample_input"][0], timeout, expected=pair["sample_output"][0])
        counts[result.status] += 1
        runs.append(
            dict(
                problem_id=problem,
                submission_id=source.stem,
                status=result.status,
                backend=result.backend,
                exit_code=result.exit_code,
                steps=len(result.lines),
                error=result.error,
            )
        )
    return dict(seed=seed, requested=n, sampled=len(runs), timeout=timeout, counts=counts, runs=runs)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--codenet", type=Path, required=True)
    parser.add_argument("--inputs", type=Path, required=True)
    parser.add_argument("-n", type=int, default=100)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--timeout", type=float, default=60)
    args = parser.parse_args()
    summary = validate(args.codenet, args.inputs, args.n, args.seed, args.timeout)
    if not summary["sampled"]:
        parser.error("no accepted C submissions with paired samples found")
    output = Path("runs/k2/summary.json")
    output.parent.mkdir(exist_ok=True, parents=True)
    report = json.dumps(summary, indent=2)
    output.write_text(report + "\n")
    print(report)


if __name__ == "__main__":
    main()
