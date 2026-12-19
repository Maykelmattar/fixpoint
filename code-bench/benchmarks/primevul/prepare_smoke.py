"""Write a small PrimeVul subset to <data>/smoke for SMOKE=1 runs (first rows of each split, whole pairs)."""

import argparse
import json
from pathlib import Path

SIZES = {"train": 256, "valid": 64, "test": 64, "test_paired": 32}  # test_paired: 16 consecutive pairs


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, required=True)
    args = parser.parse_args()
    out = args.data / "smoke"
    out.mkdir(parents=True, exist_ok=True)
    for split, n in SIZES.items():
        with (args.data / f"primevul_{split}.jsonl").open() as source:
            rows = [line for _, line in zip(range(n), source)]
        (out / f"primevul_{split}.jsonl").write_text("".join(rows))
        print(split, len(rows), "rows,", sum(json.loads(r)["target"] for r in rows), "vulnerable")


if __name__ == "__main__":
    main()
