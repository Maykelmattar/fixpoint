#!/usr/bin/env python3
"""Coverage of the pairwise dependence labels as the PDBERT-style arm trains on them: after the truncation at
pretraining's max length (E2 Amendment 4, coverage condition).

    HF_HUB_OFFLINE=1 <traced env python> scripts/p3/pair_coverage.py data/p3/encoder-deps [--max-length 1024]

Reads train.json and valid.json of `encoder_data.py --pdg-root` and runs each row through scripts/p3/pretrain.py's own
feature code (TRACED's tokenizer and truncation), so the counts are of the labels the collator builds. Needs TRACED's
environment and the cached unixcoder-base-nine tokenizer (see tests/test_p3_pretrain_pairs.py). Prints, per split:
programs, programs with at least one control pair, one data pair, and both; the statement lines kept; the pairs kept;
and the positive rate among the ordered pairs of distinct kept lines.
"""

import argparse
import importlib.util
import json
import sys
import types
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def load_pretrain():
    spec = importlib.util.spec_from_file_location("pretrain", ROOT / "scripts/p3/pretrain.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def coverage(path: Path, pretrain, tokenizer, max_length: int, batch: int = 256) -> dict:
    args = types.SimpleNamespace(max_input_value_length=64, max_seq_length=max_length)  # TRACED's default prefix
    counts = Counter()
    rows = []

    def flush():
        if not rows:
            return
        columns = {key: [row[key] for row in rows] for key in rows[0]}
        out = pretrain.process(args, tokenizer, columns)
        for node_ids, ctrl, data in zip(out["node_ids"], out["ctrl_pairs"], out["data_pairs"]):
            lines = max(node_ids) + 1 if node_ids else 0
            counts["programs"] += 1
            counts["ctrl_programs"] += ctrl[0] > 0
            counts["data_programs"] += data[0] > 0
            counts["both_programs"] += ctrl[0] > 0 and data[0] > 0
            counts["lines"] += lines
            counts["candidate_pairs"] += lines * (lines - 1)
            counts["ctrl_pairs"] += ctrl[0]
            counts["data_pairs"] += data[0]
        rows.clear()

    with path.open() as f:
        for line in f:
            row = json.loads(line)
            row.pop("problem_id", None)
            row.pop("submission_id", None)
            rows.append(row)
            if len(rows) == batch:
                flush()
    flush()
    n, pairs = counts["programs"], max(counts["candidate_pairs"], 1)
    return {**counts, "share_ctrl": counts["ctrl_programs"] / n, "share_data": counts["data_programs"] / n,
            "share_both": counts["both_programs"] / n, "positive_rate_ctrl": counts["ctrl_pairs"] / pairs,
            "positive_rate_data": counts["data_pairs"] / pairs}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("data", type=Path, help="the output folder of encoder_data.py --pdg-root")
    parser.add_argument("--max-length", type=int, default=1024)
    parser.add_argument("--splits", nargs="+", default=["train", "valid"])
    args = parser.parse_args()
    pretrain = load_pretrain()
    import transformers

    tokenizer = transformers.AutoTokenizer.from_pretrained("microsoft/unixcoder-base-nine")
    pretrain.SETTINGS["pair_weights"] = {"ctrl": 1.0, "data": 1.0}  # builds the pair features
    result = {split: coverage(args.data / f"{split}.json", pretrain, tokenizer, args.max_length)
              for split in args.splits}
    json.dump(result, sys.stdout, indent=2)
    print()


if __name__ == "__main__":
    main()
