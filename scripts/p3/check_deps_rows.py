#!/usr/bin/env python3
"""The PDBERT-style arm's data is E2's with the dependence fields added (E2 Amendment 4): check it row by row.

    scripts/p3/check_deps_rows.py data/p3/encoder data/p3/encoder-deps

For train.json and valid.json, the two files must have the same rows in the same order. Each row of the second, without
the four dependence fields, must equal the first's row exactly, and must have all four fields. Prints the counts and
exits non-zero on any difference.
"""

import argparse
import itertools
import json
import sys
from pathlib import Path

DEPENDENCE = ("line_seq", "dep_lines", "ctrl_pairs", "data_pairs")


def check(e2: Path, deps: Path) -> dict:
    counts = {"rows": 0, "differ": 0, "missing_fields": 0, "with_pairs": 0, "unmatched_rows": 0}
    with e2.open() as a, deps.open() as b:
        for n, (left, right) in enumerate(itertools.zip_longest(a, b), 1):
            if left is None or right is None:  # one file has more rows than the other
                counts["unmatched_rows"] += 1
                continue
            old, new = json.loads(left), json.loads(right)
            counts["rows"] += 1
            if any(key not in new for key in DEPENDENCE):
                counts["missing_fields"] += 1
            if {k: v for k, v in new.items() if k not in DEPENDENCE} != old:
                counts["differ"] += 1
                if counts["differ"] <= 3:
                    print(f"{deps}:{n}: {old.get('problem_id')}/{old.get('submission_id')} differs", file=sys.stderr)
            counts["with_pairs"] += bool(new.get("ctrl_pairs") or new.get("data_pairs"))
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("e2", type=Path, help="E2's encoder data (fixpoint-p3-encoder)")
    parser.add_argument("deps", type=Path, help="the same built with --pdg-root (fixpoint-p3-encoder-deps)")
    args = parser.parse_args()
    result = {split: check(args.e2 / f"{split}.json", args.deps / f"{split}.json") for split in ("train", "valid")}
    print(json.dumps(result, indent=2))
    bad = any(r["differ"] or r["missing_fields"] or r["unmatched_rows"] for r in result.values())
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
