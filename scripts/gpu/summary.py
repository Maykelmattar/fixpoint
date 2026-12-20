#!/usr/bin/env python3
"""Print a read-only summary table of local M1 reproduction results vs published targets.

Reads encoder results from runs/m1/**/result*.json, SemCoder results from CRUXEval
scored_results.json (pass_at_1) and LiveCodeBench *_eval.json ([0]["pass@1"]), REval and
CRUXEval-X results from their score.json (CRUXEval-X: the 19-language aligned set), and
failure logs from runs/m1/failed.txt and runs/llm/failed.txt. Never writes any file.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from statistics import mean, stdev

import yaml

# Upstream output locations written by code-bench/benchmarks/llm/{cruxeval,livecodebench}.sh
# and mirrored under runs/llm/ by scripts/gpu/run.sh.
SEMCODER_TARGETS: dict[str, tuple[str, str]] = {
    "semcoder-cruxeval-i": ("cruxeval", "llm/cruxeval/semcoder_1030/monologue_temp0.2_input/scored_results.json"),
    "semcoder-cruxeval-o": ("cruxeval", "llm/cruxeval/semcoder_1030/monologue_temp0.2_output/scored_results.json"),
    "semcoder-livecodebench-code-execution": ("lcb", "llm/livecodebench/semcoder_1030"),
    "semcoder-s-cruxeval-i": ("cruxeval", "llm/cruxeval/semcoder_s_1030/monologue_temp0.2_input/scored_results.json"),
    "semcoder-s-cruxeval-o": ("cruxeval", "llm/cruxeval/semcoder_s_1030/monologue_temp0.2_output/scored_results.json"),
    "semcoder-s-livecodebench-code-execution": ("lcb", "llm/livecodebench/semcoder_s_1030"),
}

# score.json files written by code-bench/benchmarks/llm/{reval,cruxeval_x}.sh: target -> (path, keys).
CODELLAMA = "llm/reval/CodeLlama-7b-Instruct-hf/score.json"
CRUX_X = "llm/cruxeval-x/CodeLlama-7b-Instruct-hf/score.json"
SCORE_JSON_TARGETS: dict[str, tuple[str, tuple[str, ...]]] = {
    **{f"codellama-7b-instruct-reval-{k}": (CODELLAMA, (k,)) for k in ("coverage", "state", "path", "output", "ic")},
    # Primary CRUXEval-X metric: the 19-language aligned problem set.
    "codellama-7b-instruct-cruxeval-x-cpp-input": (CRUX_X, ("aligned_scores", "cpp", "input", "pass@1_pct")),
    "codellama-7b-instruct-cruxeval-x-cpp-output": (CRUX_X, ("aligned_scores", "cpp", "output", "pass@1_pct")),
}
# Run names that scripts/gpu/run.sh writes to runs/llm/failed.txt for these targets.
RUN_OF_TARGET = {t: "codellama-reval" if "-reval-" in t else "codellama-cruxeval-x-cpp" for t in SCORE_JSON_TARGETS}
LLM_TARGETS = [*SEMCODER_TARGETS, *SCORE_JSON_TARGETS]


def load_score_json_results(search_roots: list[Path]) -> dict[str, str]:
    """Formatted value per target: REval shows mean ± std over its repeats; n is appended as '|n'."""
    results: dict[str, str] = {}
    for target, (rel_path, keys) in SCORE_JSON_TARGETS.items():
        for root in search_roots:
            candidate = root / rel_path
            if candidate.is_file() and candidate.stat().st_size > 0:
                data = json.loads(candidate.read_text())
                value = data
                for key in keys:
                    value = value[key]
                std = data.get("std", {}).get(keys[0]) if len(keys) == 1 else None
                repeats = data.get("repeats", 1) if len(keys) == 1 else 1
                text = f"{float(value):.2f}" + (f" ± {float(std):.2f}" if std is not None and repeats > 1 else "")
                results[target] = f"{text}|{repeats}"
                break
    return results


def load_m1_matrix(config_path: Path) -> list[tuple[str, str, int]]:
    if not config_path.is_file():
        return []
    config = yaml.safe_load(config_path.read_text())
    rows = [
        (task, model, int(seed))
        for task in config["tasks"]
        for model in config["models"]
        for seed in config["seeds"]
    ]
    prime = config["primevul"]
    rows.extend((prime["task"], prime["model"], int(seed)) for seed in prime["seeds"])
    return rows


def targets_for_matrix_row(task: str, model: str) -> list[str]:
    if task == "primevul":
        return [f"{model}-primevul-f1", f"{model}-primevul-pc"]
    return [f"{model}-{task}"]


def load_encoder_results(m1_dir: Path) -> dict[str, dict[int, float]]:
    grouped: dict[str, dict[int, float]] = {}
    if not m1_dir.is_dir():
        return grouped
    for path in sorted(m1_dir.rglob("result*.json")):
        if not path.is_file():
            continue
        record = json.loads(path.read_text())
        target = record["target"]
        seeds = grouped.setdefault(target, {})
        for raw_seed, score in record["seeds"].items():
            seed = int(raw_seed)
            if seed in seeds:
                raise ValueError(f"Duplicate {target} seed {seed}")
            seeds[seed] = float(score)
    return grouped


def read_cruxeval_pass1(path: Path) -> float:
    # code-bench/third_party/cruxeval/evaluation/evaluate_generations.py writes
    # {"raw_generations": ..., "raw_scored_generations": ..., "pass_at_1": <0..100>, "pass_at_5": <0..100>}.
    data = json.loads(path.read_text())
    return float(data["pass_at_1"])


def read_lcb_pass1(path: Path) -> float:
    # code-bench/third_party/LiveCodeBench/lcb_runner/runner/main.py dumps the return value of
    # code_execution_metrics(): [{"pass@1": <0..100>}, {idx: [[bool]], ...}].
    data = json.loads(path.read_text())
    if not isinstance(data, list) or not data or not isinstance(data[0], dict) or "pass@1" not in data[0]:
        raise ValueError(f"Unexpected LiveCodeBench eval format in {path}")
    return float(data[0]["pass@1"])


def find_lcb_eval_file(directory: Path) -> Path | None:
    if not directory.is_dir():
        return None
    preferred = sorted(p for p in directory.glob("Scenario.codeexecution_*_eval.json") if p.is_file() and p.stat().st_size > 0)
    if preferred:
        return preferred[-1]
    fallback = sorted(p for p in directory.glob("*_eval.json") if p.is_file() and p.stat().st_size > 0)
    return fallback[-1] if fallback else None


def load_semcoder_results(search_roots: list[Path]) -> dict[str, float]:
    results: dict[str, float] = {}
    for target, (kind, rel_path) in SEMCODER_TARGETS.items():
        for root in search_roots:
            candidate = root / rel_path
            if kind == "cruxeval":
                if candidate.is_file() and candidate.stat().st_size > 0:
                    results[target] = read_cruxeval_pass1(candidate)
                    break
            elif kind == "lcb":
                eval_file = find_lcb_eval_file(candidate)
                if eval_file is not None:
                    results[target] = read_lcb_pass1(eval_file)
                    break
    return results


def read_unique_lines(path: Path) -> list[str]:
    if not path.is_file():
        return []
    seen: set[str] = set()
    lines: list[str] = []
    for raw in path.read_text().splitlines():
        item = raw.strip()
        if item and item not in seen:
            seen.add(item)
            lines.append(item)
    return lines


def format_summary(
    plan_index_path: Path,
    m1_config_path: Path,
    runs_dir: Path,
    code_bench_runs_dir: Path,
) -> str:
    plan = yaml.safe_load(plan_index_path.read_text())
    matrix = load_m1_matrix(m1_config_path)

    expected_seeds: dict[str, list[int]] = {}
    for task, model, seed in matrix:
        for target in targets_for_matrix_row(task, model):
            expected_seeds.setdefault(target, []).append(seed)

    encoder_results = load_encoder_results(runs_dir / "m1")
    semcoder_results = load_semcoder_results([runs_dir, code_bench_runs_dir])
    score_json_results = load_score_json_results([runs_dir, code_bench_runs_dir])

    m1_failed_raw = read_unique_lines(runs_dir / "m1/failed.txt")
    llm_failed = read_unique_lines(runs_dir / "llm/failed.txt")
    llm_failed_set = set(llm_failed)

    failed_seeds_by_target: dict[str, list[int]] = {}
    failed_m1_labels: list[str] = []
    for item in m1_failed_raw:
        token = item.split()[0]
        if token.isdigit() and int(token) < len(matrix):
            idx = int(token)
            task, model, seed = matrix[idx]
            failed_m1_labels.append(f"{idx} ({task}/{model}/seed{seed})")
            for target in targets_for_matrix_row(task, model):
                failed_seeds_by_target.setdefault(target, []).append(seed)
        else:
            failed_m1_labels.append(item)

    table_rows: list[str] = []
    for entry in plan.get("reproduction_targets", []):
        tid = entry["id"]
        published = "—" if entry.get("published") is None else f"{entry['published']}"
        if tid in encoder_results:
            seeds = encoder_results[tid]
            values = [seeds[s] for s in sorted(seeds)]
            ours = f"{mean(values):.2f} ± {stdev(values):.2f}" if len(values) >= 2 else f"{values[0]:.2f}"
            n_runs = str(len(values))
            failed = [s for s in failed_seeds_by_target.get(tid, []) if s not in seeds]
            missing = [s for s in expected_seeds.get(tid, []) if s not in seeds and s not in failed]
            parts = []
            if failed:
                parts.append("failed: " + ", ".join(str(s) for s in failed))
            if missing:
                parts.append("missing: " + ", ".join(str(s) for s in missing))
            status = "; ".join(parts) if parts else "—"
            table_rows.append(f"| {tid} | {published} | {ours} | {n_runs} | {status} |")
        elif tid in semcoder_results:
            ours = f"{semcoder_results[tid]:.2f}"
            status = "failed" if tid in llm_failed_set else "—"
            table_rows.append(f"| {tid} | {published} | {ours} | 1 | {status} |")
        elif tid in score_json_results:
            ours, n_runs = score_json_results[tid].rsplit("|", 1)
            status = "failed" if RUN_OF_TARGET[tid] in llm_failed_set else "—"
            table_rows.append(f"| {tid} | {published} | {ours} | {n_runs} | {status} |")

    lines: list[str] = []
    if table_rows:
        lines.append("| id | published | ours | n | missing/failed |")
        lines.append("|---|---:|---:|---:|---|")
        lines.extend(table_rows)
    else:
        lines.append("No local reproduction results found.")

    if failed_m1_labels:
        lines.append("")
        lines.append("Failed m1 runs (runs/m1/failed.txt): " + ", ".join(failed_m1_labels))
    if llm_failed:
        lines.append("")
        lines.append("Failed llm runs (runs/llm/failed.txt): " + ", ".join(llm_failed))

    missing_targets: list[str] = []
    for target, exp in expected_seeds.items():
        present = encoder_results.get(target, {})
        failed = set(failed_seeds_by_target.get(target, []))
        missing = [s for s in exp if s not in present and s not in failed]
        if missing:
            missing_targets.append(f"{target} (seeds {','.join(str(s) for s in missing)})")
    for target in LLM_TARGETS:
        done = target in semcoder_results or target in score_json_results
        failed = target in llm_failed_set or RUN_OF_TARGET.get(target) in llm_failed_set
        if not done and not failed:
            missing_targets.append(target)
    if missing_targets:
        lines.append("")
        lines.append(f"Missing runs ({len(missing_targets)} targets): " + ", ".join(missing_targets))

    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan-index", type=Path, default=Path("docs/plan_index.yaml"))
    parser.add_argument("--m1-config", type=Path, default=Path("configs/m1_encoders.yaml"))
    parser.add_argument("--runs", type=Path, default=Path("runs"))
    parser.add_argument("--code-bench-runs", type=Path, default=Path("code-bench/runs"))
    args = parser.parse_args()
    print(format_summary(args.plan_index, args.m1_config, args.runs, args.code_bench_runs))


if __name__ == "__main__":
    main()
