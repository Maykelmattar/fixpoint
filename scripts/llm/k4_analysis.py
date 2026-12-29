"""K4-llm's registered analysis of one pilot run (docs/preregistration/K4-llm.md and its Amendment 1).

    k4_analysis.py --run <dir with eval-v0.jsonl, eval-fixpoint-v10.jsonl, eval-shuffled-v10.jsonl, fixpoint/, shuffled/>
                   [--eval tasks/eval.jsonl] [--out k4.json]

- Primary metric: mean `fixpoint.scoring.score` per task over the full `tasks/eval.jsonl`, paired by task id.
- Comparisons: final `fixpoint` minus final `shuffled`, and final `fixpoint` minus v0.
  - Each gets a paired bootstrap over task ids (10,000 resamples, seed 42) with a percentile 95% interval for the
    mean difference.
  - Each gets a two-sided paired sign-flip test (10,000 draws, seed 42, plus-one correction), with Holm's correction
    across the two.
- Decision rule (differences within 1e-12 of zero count as zero: graded scores make equal means float noise):
  - "pipeline failure": a run did not complete ten updates, a policy missed an evaluation id, or a reply ended in a
    runtime error (a finish reason other than "stop" or "length").
  - "signal": both point differences are strictly above zero and neither interval contains zero.
  - "inconclusive": both point differences are above zero but an interval contains zero.
  - "no signal": either difference is at or below zero.
- Diagnostics: per-family means, the always-majority score, answer-tag rate, failures (no answer parsed), truncation,
  mean reply tokens, per-item improvements, ties and regressions, and GPU hours from `job.log` (the last attempt's
  only: an out-of-memory retry deletes the earlier log).
- The evaluation set must be the registered `tasks/eval.jsonl` (564 tasks, sha256 below).
"""

import argparse
import hashlib
import json
import random
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from fixpoint.scoring import gold_reply, score  # noqa: E402

POLICIES = {"v0": "eval-v0.jsonl", "fixpoint": "eval-fixpoint-v10.jsonl", "shuffled": "eval-shuffled-v10.jsonl"}
COMPARISONS = (("fixpoint", "shuffled"), ("fixpoint", "v0"))
STEPS = 10
EVAL_SHA256 = "c904c59da2a1037a39363081c94e815e430d1f0cef1d81ea35404487184a0d6f"
FINISHED = {"stop", "length"}
TOL = 1e-12
DRAWS = 10_000
SEED = 42


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def load_policy(path: Path, ids: list[str]) -> tuple[dict[str, dict], list[str]]:
    """The rows by id, and the problems: missing, repeated or unknown ids."""
    rows = read_jsonl(path) if path.is_file() else []
    by_id: dict[str, dict] = {}
    problems = [] if rows else [f"{path.name}: missing or empty"]
    for row in rows:
        if row["id"] in by_id:
            problems.append(f"{path.name}: {row['id']} twice")
        by_id[row["id"]] = row
    if unknown := set(by_id) - set(ids):
        problems.append(f"{path.name}: {len(unknown)} ids not in the evaluation set")
    if missing := [i for i in ids if i not in by_id]:
        problems.append(f"{path.name}: {len(missing)} evaluation ids missing")
    if errors := [r["id"] for r in rows if r.get("finish") not in FINISHED]:
        problems.append(f"{path.name}: {len(errors)} replies ended in a runtime error")
    return by_id, problems


def updates(arm_dir: Path) -> int:
    """Completed optimizer updates, from TRL's log history (one entry per logged step)."""
    path = arm_dir / "log_history.json"
    if not path.is_file():
        return 0
    return max((entry.get("step", 0) for entry in json.loads(path.read_text())), default=0)


def mean(values: list[float]) -> float:
    return sum(values) / len(values)


def bootstrap(diffs: list[float], draws: int = DRAWS, seed: int = SEED) -> tuple[float, float]:
    """Percentile 95% interval of the mean paired difference, resampling task ids."""
    rng, n = random.Random(seed), len(diffs)
    means = sorted(mean([diffs[rng.randrange(n)] for _ in range(n)]) for _ in range(draws))
    return means[int(0.025 * draws)], means[int(0.975 * draws) - 1]


def sign_flip(diffs: list[float], draws: int = DRAWS, seed: int = SEED) -> float:
    """Two-sided paired sign-flip p-value for a mean difference of zero, with the plus-one correction."""
    rng, observed = random.Random(seed), abs(mean(diffs))
    hits = sum(abs(mean([d if rng.random() < 0.5 else -d for d in diffs])) >= observed - TOL for _ in range(draws))
    return (1 + hits) / (1 + draws)


def holm(pvalues: list[float]) -> list[float]:
    """Holm's step-down adjusted p-values, in the input order."""
    order = sorted(range(len(pvalues)), key=lambda i: pvalues[i])
    adjusted, running = [0.0] * len(pvalues), 0.0
    for rank, i in enumerate(order):
        running = max(running, min(1.0, (len(pvalues) - rank) * pvalues[i]))
        adjusted[i] = running
    return adjusted


def majority_scores(tasks: list[dict]) -> dict[str, float]:
    """Per family, the mean score of always giving that family's most frequent answer."""
    by_family: dict[str, list[dict]] = defaultdict(list)
    for task in tasks:
        by_family[task["family"]].append(task)
    out = {}
    for family, rows in by_family.items():
        answer = json.loads(Counter(json.dumps(r["answer"]) for r in rows).most_common(1)[0][0])
        reply = gold_reply({"format": rows[0]["format"], "answer": answer})
        out[family] = mean([score(r, reply) for r in rows])
    out["all"] = sum(out[f] * len(by_family[f]) for f in by_family) / len(tasks)
    return out


def gpu_hours(job_log: Path) -> float | None:
    """The job's wall time in hours, from the last `+<seconds>s` stamp (one GPU for the whole job)."""
    if not job_log.is_file():
        return None
    stamps = re.findall(r"^=== \S+ \+(\d+)s ", job_log.read_text(encoding="utf-8", errors="replace"), re.M)
    return int(stamps[-1]) / 3600 if stamps else None


def diagnostics(rows: dict[str, dict], tasks: list[dict]) -> dict:
    families: dict[str, list[float]] = defaultdict(list)
    for task in tasks:
        families[task["family"]].append(rows[task["id"]]["score"])
    values = [rows[t["id"]] for t in tasks]
    return {"mean": mean([r["score"] for r in values]),
            "families": {f: mean(s) for f, s in sorted(families.items())},
            "tagged": mean([float(r["tagged"]) for r in values]),
            "failures": mean([float(not r["answered"]) for r in values]),
            "truncated": mean([float(r["finish"] == "length") for r in values]),
            "tokens": mean([r["tokens"] for r in values])}


def analyse(run: Path, tasks: list[dict]) -> dict:
    ids = [t["id"] for t in tasks]
    if len(set(ids)) != len(ids):
        raise SystemExit("the evaluation set repeats an id")
    policies, problems = {}, []
    for name, file in POLICIES.items():
        policies[name], found = load_policy(run / file, ids)
        problems += found
    steps = {arm: updates(run / arm) for arm in ("fixpoint", "shuffled")}
    problems += [f"{arm}: {n} of {STEPS} updates" for arm, n in steps.items() if n != STEPS]
    result = {"run": str(run), "tasks": len(ids), "updates": steps, "problems": problems,
              "always_majority": majority_scores(tasks), "gpu_hours": gpu_hours(run / "job.log")}
    complete = [name for name, rows in policies.items() if set(rows) == set(ids)]
    result["policies"] = {name: diagnostics(policies[name], tasks) for name in complete}
    if problems:
        result["decision"] = "pipeline failure"
        return result
    comparisons = []
    for a, b in COMPARISONS:
        diffs = [policies[a][i]["score"] - policies[b][i]["score"] for i in ids]
        comparisons.append({"a": a, "b": b, "delta": mean(diffs), "ci95": bootstrap(diffs), "p": sign_flip(diffs),
                            "improved": sum(d > TOL for d in diffs), "tied": sum(abs(d) <= TOL for d in diffs),
                            "regressed": sum(d < -TOL for d in diffs)})
    for comparison, adjusted in zip(comparisons, holm([c["p"] for c in comparisons]), strict=True):
        comparison["p_holm"] = adjusted
    result["comparisons"] = comparisons
    if any(c["delta"] <= TOL for c in comparisons):
        result["decision"] = "no signal"
    elif any(c["ci95"][0] <= TOL for c in comparisons):  # the upper bound is at least the positive point estimate's
        result["decision"] = "inconclusive"
    else:
        result["decision"] = "signal"
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--eval", type=Path, default=ROOT / "tasks/eval.jsonl")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--any-eval", action="store_true", help="skip the registered evaluation set's sha256 check")
    args = parser.parse_args()
    if not args.any_eval and hashlib.sha256(args.eval.read_bytes()).hexdigest() != EVAL_SHA256:
        raise SystemExit(f"{args.eval} is not the registered evaluation set (sha256 {EVAL_SHA256[:12]}...)")
    result = analyse(args.run, read_jsonl(args.eval))
    text = json.dumps(result, indent=2)
    if args.out:
        args.out.write_text(text + "\n")
    print(text)


if __name__ == "__main__":
    main()
