"""Per-family results of a `vf-eval static-facts` run.

    uv run python scripts/eval_summary.py outputs/static-facts--<model>--null--<hash>/traces.jsonl

Prints, for each task family and overall: episodes, mean reward, the reward of always giving
the family's most common gold answer (yes/no and branch families, whose answers are skewed),
the fraction answered in <answer></answer> tags, and mean output tokens. Episodes that failed
(errors, timeouts) count as reward 0 and are reported separately.
"""

import json
import sys
from collections import Counter, defaultdict

from fixpoint.scoring import gold_reply, score

CONSTANT_FORMATS = ("yes_no", "pair")


def rows(path: str):
    with open(path) as f:
        for line in f:
            record = json.loads(line)
            trace = record["traces"][0] if record.get("traces") else {}
            rewards = trace.get("rewards", {})
            yield {
                "task": record["task"]["data"],
                "family": record["task"]["data"]["family"],
                "certain": record["task"]["data"].get("certain", False),
                "reward": sum(r["score"] * r["weight"] for r in rewards.values()),
                "answered": trace.get("metrics", {}).get("answered", 0.0),
                "tokens": record.get("num_output_tokens") or 0,
                "failed": not record.get("ok", False) or record.get("is_timeout", False),
            }


def constant_reward(group: list[dict]) -> float | None:
    """Mean reward of always giving each family's most common gold answer, if every family has one."""
    tasks = [r["task"] for r in group]
    if any(t["format"] not in CONSTANT_FORMATS for t in tasks):
        return None
    answers = defaultdict(Counter)
    for t in tasks:
        answers[t["family"]][json.dumps(t["answer"])] += 1
    common = {family: json.loads(c.most_common(1)[0][0]) for family, c in answers.items()}
    return sum(score(t, gold_reply({**t, "answer": common[t["family"]]})) for t in tasks) / len(tasks)


def line(name: str, group: list[dict]) -> str:
    n = len(group)
    mean = lambda key: sum(r[key] for r in group) / n
    failed = sum(r["failed"] for r in group)
    constant = constant_reward(group)
    constant = "—" if constant is None else f"{constant:.3f}"
    return (f"| {name} | {n} | {mean('reward'):.3f} | {constant} | {mean('answered'):.2f}"
            f" | {mean('tokens'):.0f} | {failed} |")


def main() -> None:
    all_rows = [r for path in sys.argv[1:] for r in rows(path)]
    families = defaultdict(list)
    for r in all_rows:
        families[r["family"]].append(r)
    print("| family | episodes | reward | constant answer | answered (tags) | output tokens | failed |")
    print("|---|---|---|---|---|---|---|")
    for family in sorted(families):
        print(line(family, families[family]))
    certain = [r for r in all_rows if r["certain"]]
    if certain:
        print(line("certain only", certain))
    print(line("all", all_rows))


if __name__ == "__main__":
    main()
