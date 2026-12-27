#!/usr/bin/env python3
"""Paired bootstrap comparison of two arms on one benchmark (E2 and E25, "Statistical test").

    compare.py --task devign --a runs/fixpoint/devign/*-seed4? --b runs/mlm/devign/*-seed4? [--margin 2.0]
    compare.py holm result1.json result2.json ...      (Holm adjustment over one comparison's tasks)

Each arm is a list of run folders, one per seed. The test items are resampled 10,000 times (seed 42), the same
items for both arms. Each resample recomputes every run's metric, then each arm's seed mean, then
Δ* = mean(a) − mean(b). The tasks and their items:
- devign, d2a: accuracy over functions (pred_detail.jsonl);
- reveal, reveal-full: F1 over functions (pred_detail.jsonl);
- poj104: MAP@R over queries, each query's average precision against the fixed candidate pool
  (predictions.jsonl, with --answers test_answers.jsonl);
- full_path, branch_f1 (coverage runs) and full_exec, var_acc (value runs): execution estimation, over test
  problems, each with all its examples (test_predictions.jsonl), because one problem's examples are correlated;
- primevul_f1: PrimeVul's F1 over the test functions (predictions_test.jsonl);
- primevul_pc: PrimeVul's pairwise correct (P-C) over the paired test's pairs (predictions_paired.jsonl), each pair
  checked and oriented by the authors' scorer (code-bench/benchmarks/primevul/score.py). PrimeVul is E2's secondary
  benchmark with its own unadjusted test, so --family defaults to 1 for these two (4 for the others).

Output (JSON on stdout): the seed means, Δ, the two-sided bootstrap p = min(1, 2·min(P(Δ* ≤ 0), P(Δ* ≥ 0))),
percentile intervals at 95% and at the Bonferroni level 1 − 0.05/m (--family m: 4 for the decision tasks, 2 for
the two execution-estimation metrics of E2's Amendment 1), the 2.5th percentile of Δ* (the one-sided
97.5% bound of E25's non-inferiority test, with the verdict when --margin is given), and, for the function-level
classification tasks and PrimeVul's pairs, exact two-sided McNemar tests per seed on each item's correctness
(reported, not used in decisions).
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
import sys
from math import comb
from pathlib import Path

import numpy as np

TASKS = {"devign": "acc", "d2a": "acc", "reveal": "f1", "reveal-full": "f1", "poj104": "map",
         "full_path": "full", "full_exec": "full", "branch_f1": "f1", "var_acc": "ratio",
         "primevul_f1": "f1", "primevul_pc": "acc"}
EXEC = {"full_path", "full_exec", "branch_f1", "var_acc"}
ROOT = Path(__file__).resolve().parents[2]


def metric(kind: str, sums: np.ndarray) -> np.ndarray:
    """Metric (in points) from summed item statistics; sums has the statistics on its last axis."""
    if kind == "f1":  # statistics: tp, fp, fn
        tp, fp, fn = sums[..., 0], sums[..., 1], sums[..., 2]
        den = 2 * tp + fp + fn
        return np.divide(200 * tp, den, out=np.zeros_like(den, dtype=float), where=den > 0)
    num, den = sums[..., 0], sums[..., 1]  # accuracy, MAP@R, full path/execution, per-variable accuracy
    return np.divide(100 * num, den, out=np.zeros_like(den, dtype=float), where=den > 0)


def function_stats(run: Path, kind: str) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    rows = [json.loads(line) for line in (run / "pred_detail.jsonl").read_text().splitlines()]
    pred = np.array([r["pred"] for r in rows])
    label = np.array([r["label"] for r in rows])
    if kind == "acc":
        stats = np.stack([pred == label, np.ones(len(rows))], axis=1)
    else:
        stats = np.stack([(pred == 1) & (label == 1), (pred == 1) & (label == 0), (pred == 0) & (label == 1)], axis=1)
    return stats.astype(float), label, pred == label


def primevul_stats(run: Path, task: str) -> tuple[np.ndarray, list, np.ndarray]:
    """PrimeVul items: test functions (primevul_f1) or pairs of the paired test (primevul_pc). Returns the statistics,
    the items' keys (to check that runs are paired) and each item's correctness."""
    spec = importlib.util.spec_from_file_location("primevul_score", ROOT / "code-bench/benchmarks/primevul/score.py")
    score = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(score)
    if task == "primevul_f1":
        rows = [json.loads(line) for line in (run / "predictions_test.jsonl").read_text().splitlines()]
        pred = np.array([int(r["pred"]) for r in rows])
        label = np.array([int(r["target"]) for r in rows])
        stats = np.stack([(pred == 1) & (label == 1), (pred == 1) & (label == 0), (pred == 0) & (label == 1)], axis=1)
        return stats.astype(float), [[r["idx"], int(r["target"])] for r in rows], pred == label
    rows = [json.loads(line) for line in (run / "predictions_paired.jsonl").read_text().splitlines()]
    pairs, keys = score.select_pairs(rows, None)  # every pair, validated as the scorer does
    scored = run / "score.json"
    if scored.exists() and json.loads(scored.read_text())["n_paired"] != len(keys):
        raise ValueError(f"{run}: score.json was scored on a subset of the pairs (PAIRS), not the paired test")
    right = np.array([score.pairwise_metrics(pairs[i:i + 2])["P-C"] == 1.0 for i in range(0, len(pairs), 2)])
    return np.stack([right, np.ones(len(right))], axis=1).astype(float), keys, right


def query_stats(run: Path, answers: dict[str, list[str]], keys: list[str]) -> np.ndarray:
    """Per-query average precision, exactly as CodeXGLUE's POJ-104 evaluator computes it."""
    predictions = {}
    for line in (run / "predictions.jsonl").read_text().splitlines():
        row = json.loads(line)
        predictions[row["index"]] = row["answers"]
    stats = []
    for key in keys:
        answer, ranked = set(answers[key]), predictions[key]
        if len(ranked) != len(answers[key]):
            raise ValueError(f"{run}: query {key} has {len(ranked)} predictions, not {len(answers[key])}")
        hits, total = 0, 0.0
        for k, p in enumerate(ranked):
            if p in answer:
                hits += 1
                total += hits / (k + 1)
        stats.append([total / len(answer), 1.0])
    return np.array(stats)


def problem_stats(run: Path, task: str, golds: dict[str, list]) -> dict[str, np.ndarray]:
    """Execution estimation: statistics summed per test problem (the first element of each example's id).

    golds collects each example's gold labels across runs, so runs built from different data are refused."""
    wanted = "coverage" if task in ("full_path", "branch_f1") else "value"
    result = run / "result.json"
    if result.exists() and json.loads(result.read_text()).get("task", wanted) != wanted:
        raise ValueError(f"{run} is not a {wanted} run, which {task} needs")
    out: dict[str, np.ndarray] = {}
    for line in (run / "test_predictions.jsonl").read_text().splitlines():
        row = json.loads(line)
        gold, pred = row["gold"], row["pred"]
        key = json.dumps(row["id"])
        if golds.setdefault(key, gold) != gold:
            raise ValueError(f"{run}: example {key} has other gold labels than in another run; not paired")
        if task in ("full_path", "full_exec"):
            stat = [float(gold == pred), 1.0]
        elif task == "var_acc":
            stat = [float(sum(g == p for g, p in zip(gold, pred))), float(len(gold))]
        else:  # branch_f1: a positive is a taken branch
            stat = [float(sum(g == 1 and p == 1 for g, p in zip(gold, pred))),
                    float(sum(g == 0 and p == 1 for g, p in zip(gold, pred))),
                    float(sum(g == 1 and p == 0 for g, p in zip(gold, pred)))]
        problem = str(row["id"][0])
        out[problem] = out.get(problem, np.zeros(len(stat))) + np.array(stat)
    return out


def seed_of(run: Path, fallback: int) -> int:
    found = re.search(r"seed(\d+)", run.name)
    return int(found.group(1)) if found else fallback


def mcnemar(a_right: np.ndarray, b_right: np.ndarray) -> dict:
    """Exact two-sided McNemar test on paired correctness."""
    b = int(np.sum(a_right & ~b_right))
    c = int(np.sum(~a_right & b_right))
    n = b + c
    p = 1.0 if n == 0 else min(1.0, 2 * sum(comb(n, i) for i in range(min(b, c) + 1)) / 2**n)
    return {"a_only": b, "b_only": c, "p": p}


def bootstrap(stats: list[list[np.ndarray]], kind: str, resamples: int, seed: int, batch: int = 500) -> np.ndarray:
    """Δ* for each resample; stats[arm][run] is an items × statistics array, items aligned across all runs."""
    n = stats[0][0].shape[0]
    rng = np.random.default_rng(seed)
    deltas = []
    for start in range(0, resamples, batch):
        size = min(batch, resamples - start)
        counts = rng.multinomial(n, np.full(n, 1 / n), size=size).astype(float)  # size × n item weights
        means = [np.mean([metric(kind, counts @ run) for run in arm], axis=0) for arm in stats]
        deltas.append(means[0] - means[1])
    return np.concatenate(deltas)


def compare(task: str, a: list[Path], b: list[Path], answers: Path | None = None, margin: float | None = None,
            resamples: int = 10000, seed: int = 42, family: int = 4) -> dict:
    kind = TASKS[task]
    mcnemars = None
    if task in EXEC:
        golds: dict[str, list] = {}
        per_run = [[problem_stats(run, task, golds) for run in arm] for arm in (a, b)]
        problems = sorted({p for arm in per_run for run in arm for p in run})
        width = 3 if kind == "f1" else 2
        stats = [[np.array([run.get(p, np.zeros(width)) for p in problems]) for run in arm] for arm in per_run]
        # A problem none of the runs has examples for is not resampled; examples per run are reported.
        items = {"unit": "problem", "n": len(problems), "examples": [
            [len((r / "test_predictions.jsonl").read_text().splitlines()) for r in arm] for arm in (a, b)]}
    elif task == "poj104":
        if answers is None:
            raise SystemExit("poj104 needs --answers (the test split's test_answers.jsonl)")
        gold = {}
        for line in answers.read_text().splitlines():
            row = json.loads(line)
            gold[row["index"]] = row["answers"]
        keys = sorted(gold)
        stats = [[query_stats(run, gold, keys) for run in arm] for arm in (a, b)]
        items = {"unit": "query", "n": len(keys)}
    else:
        load = (lambda run: primevul_stats(run, task)) if task.startswith("primevul") else (
            lambda run: function_stats(run, kind))
        loaded = [[load(run) for run in arm] for arm in (a, b)]
        labels = loaded[0][0][1]
        for arm, runs in zip(loaded, (a, b)):
            for (_, lab, _), run in zip(arm, runs):
                if len(lab) != len(labels) or not np.array_equal(lab, labels):
                    raise ValueError(f"{run}: test items differ from {a[0]}; the arms are not paired")
        stats = [[s for s, _, _ in arm] for arm in loaded]
        items = {"unit": "pair" if task == "primevul_pc" else "function", "n": len(labels)}
        right = []
        for arm, runs in zip(loaded, (a, b)):
            by_seed = {}
            for i, ((_, _, r), run) in enumerate(zip(arm, runs)):
                if seed_of(run, i) in by_seed:
                    raise ValueError(f"{run}: seed {seed_of(run, i)} appears twice in one arm")
                by_seed[seed_of(run, i)] = r
            right.append(by_seed)
        mcnemars = {str(s): mcnemar(right[0][s], right[1][s]) for s in sorted(set(right[0]) & set(right[1]))}
    point = [[float(metric(kind, run.sum(axis=0))) for run in arm] for arm in stats]
    means = [float(np.mean(arm)) for arm in point]
    deltas = bootstrap(stats, kind, resamples, seed)
    bonferroni = 1 - 0.05 / family
    out = {
        "task": task, "items": items, "resamples": resamples, "seed": seed,
        "a": {"runs": [str(r) for r in a], "scores": point[0], "mean": means[0]},
        "b": {"runs": [str(r) for r in b], "scores": point[1], "mean": means[1]},
        "delta": means[0] - means[1],
        "p": float(min(1.0, 2 * min(np.mean(deltas <= 0), np.mean(deltas >= 0)))),
        "p_resolution": 2 / resamples,  # a p of 0 means p < this
        "ci95": [float(np.percentile(deltas, 2.5)), float(np.percentile(deltas, 97.5))],
        "ci_bonferroni": {"level": bonferroni,
                          "interval": [float(np.percentile(deltas, 100 * (1 - bonferroni) / 2)),
                                       float(np.percentile(deltas, 100 * (1 + bonferroni) / 2))]},
        "lower_2_5": float(np.percentile(deltas, 2.5)),
    }
    if margin is not None:
        out["non_inferiority"] = {"margin": margin, "non_inferior": out["lower_2_5"] > -margin}
    if mcnemars is not None:
        out["mcnemar"] = mcnemars
    return out


def holm(pvalues: list[float], alpha: float = 0.05) -> list[dict]:
    """Holm's step-down adjustment: adjusted p-values and rejections, in the input order."""
    order = sorted(range(len(pvalues)), key=lambda i: pvalues[i])
    m, running = len(pvalues), 0.0
    adjusted = [0.0] * m
    for rank, i in enumerate(order):
        running = max(running, min(1.0, (m - rank) * pvalues[i]))
        adjusted[i] = running
    # E2's decision rule: beaten or lost only with Holm-adjusted p < 0.05 (strictly).
    return [{"p": p, "p_holm": q, "reject": q < alpha} for p, q in zip(pvalues, adjusted)]


def main() -> None:
    if sys.argv[1:2] == ["holm"]:
        parser = argparse.ArgumentParser(prog="compare.py holm")
        parser.add_argument("results", nargs="+", type=Path)
        args = parser.parse_args(sys.argv[2:])
        rows = [json.loads(path.read_text()) for path in args.results]
        adjusted = holm([row["p"] for row in rows])
        print(json.dumps([{"task": row["task"], "delta": row["delta"], **adj} for row, adj in zip(rows, adjusted)],
                         indent=2))
        return
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--task", choices=sorted(TASKS), required=True)
    parser.add_argument("--a", nargs="+", type=Path, required=True, help="arm a's run folders, one per seed")
    parser.add_argument("--b", nargs="+", type=Path, required=True, help="arm b's run folders, one per seed")
    parser.add_argument("--answers", type=Path, help="POJ-104 test_answers.jsonl")
    parser.add_argument("--margin", type=float, help="non-inferiority margin in points (E25)")
    parser.add_argument("--resamples", type=int, default=10000)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--family", type=int, help="Bonferroni family size for the second interval (default: 1 for "
                        "PrimeVul, else 4)")
    args = parser.parse_args()
    family = args.family or (1 if args.task.startswith("primevul") else 4)
    print(json.dumps(compare(args.task, args.a, args.b, args.answers, args.margin, args.resamples, args.seed,
                             family), indent=2))


if __name__ == "__main__":
    main()
