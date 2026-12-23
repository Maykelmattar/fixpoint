#!/usr/bin/env python3
"""Build tasks/eval_v2.jsonl: the held-out static-facts questions of tasks/eval.jsonl that have a reason to be asked,
plus as many new ones as were removed, each covering an aspect no kept question covers.

    OSCS=<oscs-artifact copy> uv run fixpoint extract targets/2048.yaml targets/oscs/semver__semver.yaml \
        --out .review/evalfacts --tools eva,wp --jobs 8 --timeout 3600
    uv run python scripts/p2/eval_v2.py --facts .review/evalfacts/2048/facts.jsonl \
        .review/evalfacts/semver/semver/facts.jsonl

tasks/eval.jsonl (v1) stays as it is: the K4 pre-registration scores it at its registration commit.

1. v1 questions about khash are dropped: its code is the KHASH_MAP_INIT_INT macro of khash.h, which no prompt shows.
2. `fixpoint.meaning.select` drops the others without a reason (ill-posed, readable off one line, repeated).
3. New candidates come from fresh facts of the same projects (`fixpoint.tasks.candidates`, as v1, with the
   reachability fix of build_tasks.clean); those asking a v1 question again are skipped, the rest go through
   `select` after the kept v1 questions, so they repeat neither a question nor the fact of a kept one.
4. An aspect is (project, family, function, check kind, answer class for yes/no and pair families). For each family,
   as many new questions as the family lost are drawn (seeded), one per uncovered aspect, preferring aspects whose
   function the family does not cover yet; a family short of candidates passes its remaining slots to the others.
   New questions must also have a trustworthy answer (`trustworthy`): v2 adds no question whose gold may be an
   artifact of imprecision. Slots no uncovered aspect can fill stay empty ("unfilled" in the report).
New questions are inserted at seeded positions; v1 questions keep their ids and relative order.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from build_tasks import clean  # noqa: E402

from fixpoint import meaning  # noqa: E402
from fixpoint import tasks as taskgen  # noqa: E402

HIDDEN = {"khash/khash": "its code is the KHASH_MAP_INIT_INT macro of khash.h, which no prompt shows"}
V1_OSCS = "/home/maykel/ml4eva/benchmarks/oscs-artifact"  # how v1 names OSCS files


def aspect(row: dict) -> tuple:
    m = meaning.QUESTIONS[row["family"]].search(row["prompt"])
    kind = m.group(2) if row["family"] in ("runtime_error", "local_safety") else ""
    answer = json.dumps(row["answer"]) if row["format"] in ("yes_no", "pair") else ""
    return row["target"], row["family"], row["function"], kind, answer


def trustworthy(row: dict) -> bool:
    """Whether a new question's answer can be trusted as the truth, not only as the analyzer's over-approximation.

    Eva gives up to the full type range when a libc specification says nothing (`strtol` on "1.2.3"), and reports
    an alarm it cannot discharge (`\\initialized(&endptr)` after `strtol`) as "can fail": neither is evidence."""
    if row["family"] == "value_range":  # the full range of an integer type: Eva knows nothing about the value
        return tuple(row["answer"]) not in {(lo, hi) for bits in (8, 16, 32, 64)
                                             for lo, hi in ((-(2**(bits - 1)), 2**(bits - 1) - 1), (0, 2**bits - 1))}
    if row["family"] == "runtime_error":
        return row["certain"]
    return True


def v1_file(path: str) -> str:
    """The file name v1 uses for a source: repository-relative, or under the OSCS path of the machine that built it."""
    p = Path(path).resolve()
    if p.is_relative_to(ROOT):
        return str(p.relative_to(ROOT))
    parts = p.parts
    return f"{V1_OSCS}/{'/'.join(parts[-2:])}"


def candidates(facts_files: list[Path], max_lines: int) -> list[dict]:
    out = []
    for path in facts_files:
        facts = [json.loads(line) for line in path.read_text().splitlines()]
        entry = json.loads((path.parent / "summary.json").read_text()).get("main", "main")
        for item in clean(list(taskgen.candidates(facts, taskgen.Context(facts, max_lines), entry)), facts):
            out.append({**item, "file": v1_file(item["file"])})
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--v1", type=Path, default=ROOT / "tasks/eval.jsonl")
    parser.add_argument("--facts", type=Path, nargs="+", required=True, help="facts.jsonl of the held-out projects")
    parser.add_argument("--out", type=Path, default=ROOT / "tasks/eval_v2.jsonl")
    parser.add_argument("--max-lines", type=int, default=300, help="as scripts/make_tasks.sh made v1")
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()

    v1 = [json.loads(line) for line in args.v1.read_text().splitlines() if line.strip()]
    shown = [r for r in v1 if r["target"] not in HIDDEN]
    kept, dropped = meaning.select(shown)
    dropped = {f: dict(r) for f, r in dropped.items()}
    for r in v1:
        if r["target"] in HIDDEN:
            dropped.setdefault(r["family"], {})["hidden_definitions"] = dropped.get(r["family"], {}).get(
                "hidden_definitions", 0) + 1
    lost = Counter(r["family"] for r in v1) - Counter(r["family"] for r in kept)

    asked = {r["prompt"] for r in v1}
    fresh = [c for c in candidates(args.facts, args.max_lines) if c["prompt"] not in asked]
    pool, _ = meaning.select(kept + fresh)
    new = [r for r in pool if "id" not in r]  # select keeps v1 questions first, so these repeat none of them

    covered = {aspect(r) for r in kept}
    functions = {(r["target"], r["family"], r["function"]) for r in kept}
    by_family: dict[str, list[dict]] = defaultdict(list)
    for r in new:
        if aspect(r) not in covered and trustworthy(r):
            by_family[r["family"]].append(r)
    rng = random.Random(f"{args.seed}:eval_v2")
    chosen: list[dict] = []

    def draw(family: str, n: int) -> int:
        items = by_family.get(family, [])
        rng.shuffle(items)
        items.sort(key=lambda r: (r["target"], r["family"], r["function"]) in functions)  # new functions first
        taken = 0
        for r in items:
            if taken == n:
                break
            if aspect(r) in covered:
                continue
            covered.add(aspect(r))
            functions.add((r["target"], r["family"], r["function"]))
            chosen.append(r)
            taken += 1
        by_family[family] = [r for r in items if aspect(r) not in covered]
        return taken

    short = sum(n - draw(family, n) for family, n in sorted(lost.items()))
    for family in sorted(by_family, key=lambda f: -len(by_family[f])):  # remaining slots, largest pools first
        if short:
            short -= draw(family, short)

    counters: Counter[tuple[str, str]] = Counter()
    for r in chosen:
        r["id"] = f"{r['target']}:{r['family']}:v2-{counters[(r['target'], r['family'])]}"
        counters[(r["target"], r["family"])] += 1
    rows = list(kept)
    for r in chosen:  # seeded positions; v1 questions keep their relative order
        rows.insert(rng.randrange(len(rows) + 1), r)
    args.out.write_text("".join(json.dumps(r) + "\n" for r in rows))

    report = {
        "v1": {"path": str(args.v1.relative_to(ROOT)) if args.v1.is_relative_to(ROOT) else str(args.v1),
               "sha256": hashlib.sha256(args.v1.read_bytes()).hexdigest(), "tasks": len(v1)},
        "v2": {"tasks": len(rows), "sha256": hashlib.sha256(args.out.read_bytes()).hexdigest()},
        "hidden_targets": HIDDEN,
        "kept_from_v1": len(kept),
        "dropped_from_v1": dropped,
        "added": dict(sorted(Counter(r["family"] for r in chosen).items())),
        "unfilled": short,
        "families": {f: {"v1": Counter(r["family"] for r in v1)[f], "v2": n}
                     for f, n in sorted(Counter(r["family"] for r in rows).items())},
        "facts": {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in args.facts},
        "seed": args.seed,
    }
    args.out.with_suffix(".report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
