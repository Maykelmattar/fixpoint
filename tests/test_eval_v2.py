"""tasks/eval_v2.jsonl: every question has a reason, v1 questions are unchanged, additions are new and trustworthy."""

import json
import sys
from pathlib import Path

from fixpoint import meaning

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/p2"))

import eval_v2  # noqa: E402


def read(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def test_eval_v2_is_consistent_with_v1_and_the_rules():
    v1 = {r["id"]: r for r in read(ROOT / "tasks/eval.jsonl")}
    v2 = read(ROOT / "tasks/eval_v2.jsonl")
    report = json.loads((ROOT / "tasks/eval_v2.report.json").read_text())
    assert len({r["id"] for r in v2}) == len({r["prompt"] for r in v2}) == len(v2) == report["v2"]["tasks"]
    kept, added = [r for r in v2 if r["id"] in v1], [r for r in v2 if r["id"] not in v1]
    assert len(kept) == report["kept_from_v1"] and len(added) == sum(report["added"].values())
    for r in kept:
        assert {k: v for k, v in r.items() if k != "reason"} == v1[r["id"]]
    assert not {r["prompt"] for r in added} & {r["prompt"] for r in v1.values()}
    assert all(":v2-" in r["id"] and eval_v2.trustworthy(r) for r in added)
    assert all(r["target"] not in eval_v2.HIDDEN for r in v2)
    for r in v2:
        why, _ = meaning.reason(r)
        assert why == r["reason"]
    covered = [eval_v2.aspect(r) for r in kept]
    assert all(eval_v2.aspect(r) not in covered for r in added)
    assert len({eval_v2.aspect(r) for r in added}) == len(added)  # one per uncovered aspect
