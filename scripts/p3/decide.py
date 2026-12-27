#!/usr/bin/env python3
"""E2's decision rule (docs/preregistration/E2.md, "Decision rule", and Amendment 4) from compare.py's outputs.

    decide.py --mlm <4 compare.json> --unixcoder <4 compare.json> --traced <4 compare.json> [--pdbert <4 compare.json>]

Each option takes the compare.py outputs of `fixpoint` (arm a) against that arm (arm b), one per decision task:
poj104, devign, reveal and d2a. Holm's adjustment runs over the four tasks of each comparison (m = 4), and then:
- beats: Δ > 0 with Holm-adjusted p < 0.05; loses: Δ < 0 with Holm-adjusted p < 0.05; matches: neither;
- E2 is supported if `fixpoint` beats `mlm` on at least 3 of the 4 and beats `unixcoder` on at least 3 of the 4;
  E2 negative: it beats `mlm` on at most 2;
- E3 is supported if `fixpoint` beats or matches `traced` on at least 3 of the 4; E3 negative: it loses on 2 or more;
- PLAN's encoder success criterion needs both; the M3 decision point runs E4 to E6 before any LLM work unless
  `fixpoint` beats `mlm` on at least 3;
- "beyond dependencies" (Amendment 4) is supported if `fixpoint` beats `pdbert` on at least 3 of the 4. Without all
  four `pdbert` comparisons the claim is not made: leave --pdbert out, and the verdict is null.

Every comparison needs the four tasks, each with E2's three fine-tuning seeds (42, 43, 44) on both arms, read from the
run folders' names as compare.py does. One with a task or a run missing is refused. Leave it out instead, and it
decides nothing that needs it (null); for `pdbert` that is Amendment 4's "the claim is not made". Prints JSON, with
each task's runs, so the verdict can be traced to them.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
from pathlib import Path

DECISION_TASKS = ("poj104", "devign", "reveal", "d2a")
SEEDS = {42, 43, 44}  # E2.md, "Seeds"
spec = importlib.util.spec_from_file_location("compare", Path(__file__).resolve().parent / "compare.py")
compare = importlib.util.module_from_spec(spec)
spec.loader.exec_module(compare)


def outcomes(results: list[dict]) -> dict:
    """The four tasks' outcomes for one comparison, after Holm over the four."""
    tasks = [r["task"] for r in results]
    if sorted(tasks) != sorted(DECISION_TASKS):
        raise ValueError(f"need one result for each of {', '.join(DECISION_TASKS)}, got {', '.join(tasks)}")
    for result in results:
        for arm in ("a", "b"):
            runs = result[arm]["runs"]
            seeds = sorted(compare.seed_of(Path(run), i) for i, run in enumerate(runs))
            if seeds != sorted(SEEDS):
                raise ValueError(f"{result['task']}: arm {arm} has seeds {seeds}, not {sorted(SEEDS)}; a run is "
                                 "missing or repeated, so this comparison decides nothing (leave it out)")
    rows = {}
    for result, adjusted in zip(results, compare.holm([r["p"] for r in results])):
        outcome = "matches"
        if adjusted["reject"]:
            outcome = "beats" if result["delta"] > 0 else "loses" if result["delta"] < 0 else "matches"
        rows[result["task"]] = {"delta": result["delta"], **adjusted, "outcome": outcome,
                                "runs": {"a": result["a"]["runs"], "b": result["b"]["runs"]}}
    counts = {k: sum(r["outcome"] == k for r in rows.values()) for k in ("beats", "matches", "loses")}
    return {"tasks": rows, **counts}


def decide(comparisons: dict[str, list[dict] | None]) -> dict:
    out = {arm: outcomes(results) if results else None for arm, results in comparisons.items()}
    mlm, unixcoder, traced, pdbert = (out.get(arm) for arm in ("mlm", "unixcoder", "traced", "pdbert"))
    e2 = None if mlm is None or unixcoder is None else mlm["beats"] >= 3 and unixcoder["beats"] >= 3
    e3 = None if traced is None else traced["beats"] + traced["matches"] >= 3
    out["verdicts"] = {
        "E2_supported": e2,
        "E2_negative": None if mlm is None else mlm["beats"] <= 2,  # the same condition as the M3 decision point
        "E3_supported": e3,
        "E3_negative": None if traced is None else traced["loses"] >= 2,
        "encoder_success": None if e2 is None or e3 is None else e2 and e3,
        "E4_to_E6_before_LLM": None if mlm is None else mlm["beats"] < 3,
        "beyond_dependencies": None if pdbert is None else pdbert["beats"] >= 3,
    }
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for arm in ("mlm", "unixcoder", "traced", "pdbert"):
        parser.add_argument(f"--{arm}", nargs="+", type=Path, help=f"fixpoint against {arm}: four compare.py outputs")
    args = parser.parse_args()
    comparisons = {arm: [json.loads(p.read_text()) for p in paths] if paths else None
                   for arm, paths in vars(args).items()}
    print(json.dumps(decide(comparisons), indent=2))


if __name__ == "__main__":
    main()
