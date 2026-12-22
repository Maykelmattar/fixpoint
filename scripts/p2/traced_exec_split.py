#!/usr/bin/env -S uv run python
"""Regenerate TRACED's held-out CodeNet problem lists (execution-estimation test and valid splits).

The TRACED release (ICSE 2024) does not ship its execution-estimation split, but the split is a deterministic
function of Project CodeNet's identical_problem_clusters file: this is a line-for-line port of
code-bench/third_party/TRACED_ICSE_24/tracer/04_coverage_prediction/split.py (numpy.argmin replaced by the
equivalent first-minimum choice). TRACED's own run logged 202 test, 202 valid and 3649 train problems; the
script checks those counts.

    scripts/p2/traced_exec_split.py --clusters $CODENET/derived/duplicates/identical_problem_clusters \
        --out data/p2/traced_exec

writes test_problems.txt and valid_problems.txt, which scripts/p2/decontaminate.py --traced-exec reads.
"""

from __future__ import annotations

import argparse
import random
from pathlib import Path

NUM_PROBLEMS = 4053
EXPECTED = (202, 202, 3649)  # from the output recorded at the top of TRACED's split.py


def split(clusters_text: str) -> tuple[list[int], list[int], list[int]]:
    problem_nums = list(range(0, NUM_PROBLEMS, 1))
    test_problems: list[int] = []
    valid_problems: list[int] = []
    train_problems: list[int] = []
    sets = [test_problems, valid_problems, train_problems]

    identical_problems = [line.split(",") for line in clusters_text.splitlines(keepends=True)]
    for cluster in identical_problems:
        lengths = list(map(len, sets))
        chosen_set = sets[lengths.index(min(lengths))]  # numpy.argmin: first minimum
        cluster_problem_nums = [int(problem_id[1:]) for problem_id in cluster]
        chosen_set.extend(cluster_problem_nums)
        for n in cluster_problem_nums:
            problem_nums.remove(n)

    random.seed(0)
    random.shuffle(problem_nums)
    test_size = int(NUM_PROBLEMS * 0.05)
    valid_size = int(NUM_PROBLEMS * 0.05)
    test_end = test_size - len(test_problems)
    valid_end = test_end + (valid_size - len(valid_problems))
    test_problems.extend(problem_nums[:test_end])
    valid_problems.extend(problem_nums[test_end:valid_end])
    train_problems.extend(problem_nums[valid_end:])
    assert not set(test_problems) & set(valid_problems)
    assert not set(valid_problems) & set(train_problems)
    assert not set(test_problems) & set(train_problems)
    return test_problems, valid_problems, train_problems


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--clusters", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    test, valid, train = split(args.clusters.read_text())
    counts = (len(test), len(valid), len(train))
    if counts != EXPECTED:
        raise SystemExit(f"split sizes {counts} differ from TRACED's logged {EXPECTED}")
    args.out.mkdir(parents=True, exist_ok=True)
    for name, nums in (("test", test), ("valid", valid)):
        (args.out / f"{name}_problems.txt").write_text("\n".join(f"p{n:05}" for n in sorted(nums)) + "\n")
    print(f"test={counts[0]} valid={counts[1]} train={counts[2]} -> {args.out}")


if __name__ == "__main__":
    main()
