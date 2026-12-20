"""Aggregate REval upstream outputs into score.json.

Reads the per-task JSONL files written by REval's evaluation.py (whose final line holds
the task metrics dict on the [0, 1] scale) and the consistency stdout log (which prints
``Consistency score: <0..100>``). Reports all scores on the 0-100 scale used in REval
Table III (Chen et al., ICSE 2025, arXiv:2403.16437), with mean and std across repeats.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import statistics

TASKS = ("coverage", "state", "path", "output")
METRIC_KEYS = ("coverage", "coverage_f1", "state", "path", "output", "ic", "avg")
_IC_RE = re.compile(r"Consistency score:\s*([0-9]+(?:\.[0-9]+)?)")


def _latest_jsonl(task_dirs: list[Path]) -> Path:
    candidates: list[Path] = []
    for d in task_dirs:
        candidates.extend(d.glob("*.jsonl"))
    if not candidates:
        joined = ", ".join(str(d) for d in task_dirs)
        raise FileNotFoundError(f"No REval JSONL output found under: {joined}")
    return max(candidates, key=os.path.getctime)


def _read_final_metrics(jsonl_path: Path) -> dict:
    last_line = ""
    for line in jsonl_path.read_text().splitlines():
        stripped = line.strip()
        if stripped:
            last_line = stripped
    if not last_line:
        raise ValueError(f"Empty REval JSONL file: {jsonl_path}")
    data = json.loads(last_line)
    if "acc" not in data:
        raise ValueError(f"Final line of {jsonl_path} does not contain 'acc': {data}")
    return data


def _read_ic_score(run_dir: Path) -> float:
    for candidate in (run_dir / "logs" / "consistency.log", run_dir / "consistency.log"):
        if candidate.is_file():
            matches = _IC_RE.findall(candidate.read_text())
            if matches:
                return float(matches[-1])
            raise ValueError(f"No 'Consistency score:' line found in {candidate}")
    raise FileNotFoundError(f"No consistency.log found in {run_dir}")


def score_single_run(run_dir: Path, info: str | None = None) -> dict:
    """Parse one REval run directory (containing model_generations/ and consistency.log)."""
    gen_root = run_dir / "model_generations"
    if not gen_root.is_dir():
        raise FileNotFoundError(f"Missing model_generations directory in {run_dir}")

    result: dict[str, float | str] = {"run": run_dir.name}
    for task in TASKS:
        if info is not None:
            task_dirs = [gen_root / f"{task}@{info}"]
        else:
            task_dirs = sorted(gen_root.glob(f"{task}@*"))
        if not task_dirs:
            raise FileNotFoundError(f"Missing {task}@* directory under {gen_root}")
        metrics = _read_final_metrics(_latest_jsonl(task_dirs))
        result[task] = 100.0 * float(metrics["acc"])
        if task == "coverage":
            if "f1" not in metrics:
                raise ValueError(f"Coverage metrics missing 'f1': {metrics}")
            result["coverage_f1"] = 100.0 * float(metrics["f1"])

    result["ic"] = _read_ic_score(run_dir)
    result["avg"] = sum(float(result[t]) for t in TASKS) / len(TASKS)
    return result


def discover_run_dirs(root: Path) -> list[Path]:
    """Return sorted repeat directories (run_1, run_2, ...) or [root] for a single-run layout."""
    repeat_dirs: list[tuple[int, Path]] = []
    for child in root.iterdir():
        if child.is_dir():
            m = re.fullmatch(r"run_(\d+)", child.name)
            if m:
                repeat_dirs.append((int(m.group(1)), child))
    if repeat_dirs:
        return [p for _, p in sorted(repeat_dirs)]
    if (root / "model_generations").is_dir():
        return [root]
    raise FileNotFoundError(f"No run_<N> or model_generations directory found under {root}")


def score_run(
    root: Path,
    *,
    model: str | None = None,
    name: str | None = None,
    prompt_type: str = "direct",
    temperature: float = 0.8,
    info: str | None = None,
) -> dict:
    """Aggregate one or more REval repeat directories into the score.json payload."""
    run_dirs = discover_run_dirs(root)
    per_run = [score_single_run(d, info=info) for d in run_dirs]
    means = {k: statistics.mean(float(r[k]) for r in per_run) for k in METRIC_KEYS}
    stds = {
        k: statistics.stdev(float(r[k]) for r in per_run) if len(per_run) > 1 else 0.0
        for k in METRIC_KEYS
    }
    max_tokens = 256 if prompt_type == "direct" else 1024
    return {
        "task": "reval",
        "model": model or name or root.name,
        "name": name or root.name,
        "prompt_type": prompt_type,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "repeats": len(per_run),
        "coverage": means["coverage"],
        "state": means["state"],
        "path": means["path"],
        "output": means["output"],
        "ic": means["ic"],
        "avg": means["avg"],
        "coverage_f1": means["coverage_f1"],
        "std": stds,
        "runs": per_run,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--run", type=Path, required=True, help="REval run directory (runs/llm/reval/<name>)")
    parser.add_argument("--model", help="HF model id or local checkpoint path")
    parser.add_argument("--name", help="Short label / model_id used in REval configs")
    parser.add_argument("--prompt-type", default="direct", choices=("direct", "cot"))
    parser.add_argument("--temp", type=float, default=0.8)
    parser.add_argument("--info", help="Exact REval model.info suffix (<model_id>_<prompt_type>_temp<temp>)")
    parser.add_argument("--output", type=Path, help="Optional path to write score.json")
    args = parser.parse_args()

    payload = score_run(
        args.run,
        model=args.model,
        name=args.name,
        prompt_type=args.prompt_type,
        temperature=args.temp,
        info=args.info,
    )
    rendered = json.dumps(payload, indent=2) + "\n"
    if args.output is not None:
        args.output.write_text(rendered)
    print(rendered, end="")


if __name__ == "__main__":
    main()
