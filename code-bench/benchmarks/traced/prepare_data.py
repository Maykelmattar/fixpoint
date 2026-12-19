"""Lay out TRACED's released fine-tuning data the way its scripts and CodeXGLUE's evaluators expect.

Reads the extracted release (data/raw/traced/ICSE_2024_release_20231110) and writes data/traced/:

- clone/{train,valid,test}.jsonl and clone/test_answers.jsonl (CodeXGLUE POJ-104 answers:
  for each test program, every other test program solving the same problem).
- vul_detect/{CodeXGLUE,D2A,ReVEAL}/{train,valid,test}_func.csv and test_answers.jsonl
  (CodeXGLUE defect-detection answers: row index and label).
- smoke/: the same layout with a few hundred rows per split, for checking the pipeline.

The release has no ReVEAL validation split, although the paper uses 15,867/2,268/4,535.
We carve a stratified 2,268-row validation set out of the released train split (seed 42).
"""

import argparse
import csv
import json
import random
import shutil
import sys
from collections import defaultdict
from pathlib import Path

csv.field_size_limit(sys.maxsize)

REVEAL_VALID_SIZE = 2268
SMOKE_ROWS = {"train": 256, "valid": 128, "test": 128}
# POJ-104 smoke splits keep whole problems (500 programs each): CodeXGLUE's evaluator
# expects exactly the 499 same-problem programs as answers.
SMOKE_PROBLEMS = {"train": 2, "valid": 2, "test": 2}


def read_tsv(path: Path) -> tuple[list[str], list[list[str]]]:
    with path.open(newline="") as f:
        rows = list(csv.reader(f, delimiter="\t"))
    return rows[0], rows[1:]


def write_tsv(path: Path, header: list[str], rows: list[list[str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as f:
        writer = csv.writer(f, delimiter="\t")
        writer.writerow(header)
        writer.writerows(rows)


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w") as f:
        for row in rows:
            f.write(json.dumps(row) + "\n")


def clone_answers(rows: list[dict]) -> list[dict]:
    by_label = defaultdict(list)
    for row in rows:
        by_label[row["label"]].append(row["index"])
    return [
        {"index": row["index"], "answers": [i for i in by_label[row["label"]] if i != row["index"]]}
        for row in rows
    ]


def vul_answers(header: list[str], rows: list[list[str]]) -> list[dict]:
    label = header.index("label")
    return [{"idx": i, "target": int(row[label])} for i, row in enumerate(rows)]


def split_reveal_valid(header: list[str], rows: list[list[str]]) -> tuple[list[list[str]], list[list[str]]]:
    label = header.index("label")
    rng = random.Random(42)
    by_label = defaultdict(list)
    for i, row in enumerate(rows):
        by_label[row[label]].append(i)
    valid = set()
    for indices in by_label.values():
        share = round(REVEAL_VALID_SIZE * len(indices) / len(rows))
        valid.update(rng.sample(indices, share))
    train = [row for i, row in enumerate(rows) if i not in valid]
    return train, [row for i, row in enumerate(rows) if i in valid]


def prepare(release: Path, out: Path, reveal_full: bool = False) -> None:
    clone_in, clone_out = release / "data" / "clone", out / "clone"
    clone_splits = {}
    for split in ("train", "valid", "test"):
        rows = [json.loads(line) for line in (clone_in / f"{split}.jsonl").read_text().splitlines()]
        clone_splits[split] = rows
        write_jsonl(clone_out / f"{split}.jsonl", rows)
    write_jsonl(clone_out / "test_answers.jsonl", clone_answers(clone_splits["test"]))

    for split, rows in clone_splits.items():
        labels = sorted({row["label"] for row in rows}, key=int)[: SMOKE_PROBLEMS[split]]
        small = [row for row in rows if row["label"] in labels]
        write_jsonl(out / "smoke" / "clone" / f"{split}.jsonl", small)
        if split == "test":
            write_jsonl(out / "smoke" / "clone" / "test_answers.jsonl", clone_answers(small))

    for dataset in ("CodeXGLUE", "D2A", "ReVEAL"):
        src, dst = release / "data" / "vul_detect" / dataset, out / "vul_detect" / dataset
        splits = {}
        header, splits["train"] = read_tsv(src / "train_func.csv")
        _, splits["test"] = read_tsv(src / "test_func.csv")
        dst.mkdir(parents=True)
        if (src / "valid_func.csv").exists():
            _, splits["valid"] = read_tsv(src / "valid_func.csv")
            for split in splits:
                shutil.copyfile(src / f"{split}_func.csv", dst / f"{split}_func.csv")
        elif dataset == "ReVEAL" and reveal_full:
            _, splits["valid"] = split_reveal_valid(header, splits["train"])
            shutil.copyfile(src / "train_func.csv", dst / "train_func.csv")
            shutil.copyfile(src / "test_func.csv", dst / "test_func.csv")
            write_tsv(dst / "valid_func.csv", header, splits["valid"])
        else:
            splits["train"], splits["valid"] = split_reveal_valid(header, splits["train"])
            shutil.copyfile(src / "test_func.csv", dst / "test_func.csv")
            write_tsv(dst / "train_func.csv", header, splits["train"])
            write_tsv(dst / "valid_func.csv", header, splits["valid"])
        for split, rows in splits.items():
            write_tsv(out / "smoke" / "vul_detect" / dataset / f"{split}_func.csv", header, rows[: SMOKE_ROWS[split]])
        write_jsonl(dst / "test_answers.jsonl", vul_answers(header, splits["test"]))
        write_jsonl(
            out / "smoke" / "vul_detect" / dataset / "test_answers.jsonl",
            vul_answers(header, splits["test"][: SMOKE_ROWS["test"]]),
        )
        print(dataset, {split: len(rows) for split, rows in splits.items()})
    print("clone", {split: len(rows) for split, rows in clone_splits.items()})


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--release", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--reveal-full", action="store_true", help="Use the full released ReVeal train split")
    args = parser.parse_args()
    if args.out.exists():
        shutil.rmtree(args.out)
    prepare(args.release, args.out, args.reveal_full)


if __name__ == "__main__":
    main()
