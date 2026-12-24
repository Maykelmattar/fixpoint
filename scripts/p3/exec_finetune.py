#!/usr/bin/env python3
"""Fine-tune and test one encoder on TRACED's static execution estimation (data: scripts/p3/exec_data.py).

Run in the `traced` env (Python 3.8, TRACED's pinned packages):

    python scripts/p3/exec_finetune.py --task coverage|value --model_name_or_path <checkpoint> \\
        --data data/p3/exec --output_dir runs/exec/<arm>-coverage-seed42 --seed 42 [--max_train_samples N] \\
        [--num_train_epochs E] [--fp16]

The heads are TRACED's own, from its release: TracedModelForCoverage (two classes at each `<mask>` before a branch)
and TracedForValue (one of the release's 17 QUANTIZED_VALUE classes at each variable token). The input is the
paper's (Section 5.3): the program input with at most 64 tokens (tokenized as in the release), then the code
with at most 960. As in TRACED's pretraining data, every sub-token of a variable carries its label; the metrics
read the first sub-token. The value task drops the `<mask>` words, which belong to the coverage task. Training follows TRACED's fine-tuning scripts
(Hugging Face Trainer, learning rate 8e-6, AdamW, linear decay with 5% warmup, batch 8 per device); the checkpoint
kept is the one with the best validation score at the end of an epoch (full path for coverage, full execution for
values), then tested once. test_predictions.jsonl keeps each test example's gold and predicted labels
(for the paired bootstrap), and result.json also scores the training split's majority class.

Metrics, as defined in TRACED (Section 5.2.2), over the labels inside those tokens:
- coverage: full path (all branches of an example right), and branch accuracy, precision, recall and F1, where a
  positive is a taken branch;
- value: full execution (all variable values of an example right) and per-variable accuracy.
An example with no label inside the window is left out.
"""

from __future__ import annotations

import argparse
import json
import random
import shutil
from collections import Counter
import sys
from pathlib import Path

import numpy as np
import torch
from transformers import AutoConfig, AutoTokenizer, Trainer, TrainingArguments, set_seed

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "code-bench/third_party/TRACED_ICSE_24"))

from modeling import TracedForValue, TracedModelForCoverage  # noqa: E402
from utils.utils import QUANTIZED_VALUE  # noqa: E402

MASK = "<mask>"
MAX_INPUT, MAX_CODE = 64, 960  # TRACED Section 5.3: 1,024 tokens in all


class Words:
    """Word to sub-token ids, cached; a word after the first gets RoBERTa's leading space, as in TRACED's labels."""

    def __init__(self, tokenizer):
        self.tokenizer, self.cache = tokenizer, {}

    def __call__(self, word: str, first: bool) -> list[int]:
        if word == MASK:
            return [self.tokenizer.mask_token_id]
        key = (word, first)
        if key not in self.cache:
            self.cache[key] = self.tokenizer.encode(word if first else " " + word, add_special_tokens=False)
        return self.cache[key]


def features(row: dict, task: str, words: Words, tokenizer) -> dict | None:
    """input_ids, labels, and the positions the metrics read (first sub-token of each label)."""
    entry = tokenizer(row["entry_variables"], truncation=True, max_length=MAX_INPUT)["input_ids"]
    ids = [tokenizer.cls_token_id]
    labels = [-100]
    scored = []
    seq = row["branch_seq"] if task == "coverage" else row["value_seq"]
    first = True
    for word, label in zip(row["src_seq"].split(), seq.split()):
        if task == "value" and word == MASK:
            continue
        pieces = words(word, first)
        first = False
        if label == "##":
            target = -100
        else:
            target = int(label) if task == "coverage" else QUANTIZED_VALUE[label]
        if target != -100 and len(ids) < MAX_CODE:
            scored.append(len(entry) + len(ids))
        ids.extend(pieces)
        labels.extend([target] * len(pieces))
    ids.append(tokenizer.sep_token_id)
    labels.append(-100)
    ids, labels = entry + ids[:MAX_CODE], [-100] * len(entry) + labels[:MAX_CODE]
    if not scored:
        return None
    return {"input_ids": ids, "attention_mask": [1] * len(ids), "labels": labels, "scored": scored,
            "id": [row["problem_id"], row["submission_id"], row["input"]]}


def load(path: Path, task: str, words: Words, tokenizer, limit: int | None) -> list[dict]:
    """The split's examples with a label in the window; `limit` keeps a random subset (seed 0), in file order."""
    items = [x for x in (features(json.loads(r), task, words, tokenizer) for r in path.read_text().splitlines()
                         if r.strip()) if x is not None]
    if limit and limit < len(items):
        keep = set(random.Random(0).sample(range(len(items)), limit))
        items = [x for i, x in enumerate(items) if i in keep]
    return items


class Data(torch.utils.data.Dataset):
    def __init__(self, items: list[dict], label_key: str):
        self.items, self.label_key = items, label_key

    def __len__(self) -> int:
        return len(self.items)

    def __getitem__(self, i: int) -> dict:
        item = self.items[i]
        return {"input_ids": item["input_ids"], "attention_mask": item["attention_mask"],
                self.label_key: item["labels"]}


def collate(pad_id: int, label_key: str):
    def run(batch: list[dict]) -> dict:
        width = -(-max(len(b["input_ids"]) for b in batch) // 8) * 8
        out = {"input_ids": [], "attention_mask": [], label_key: []}
        for b in batch:
            extra = width - len(b["input_ids"])
            out["input_ids"].append(b["input_ids"] + [pad_id] * extra)
            out["attention_mask"].append(b["attention_mask"] + [0] * extra)
            out[label_key].append(b[label_key] + [-100] * extra)
        return {k: torch.tensor(v) for k, v in out.items()}

    return run


def score(task: str, items: list[dict], preds: np.ndarray) -> dict:
    """TRACED's metrics; preds[i, j] is the predicted class at token j of example i."""
    right = total = full = 0
    tp = fp = fn = 0
    for i, item in enumerate(items):
        gold = [item["labels"][j] for j in item["scored"]]
        guess = [int(preds[i, j]) for j in item["scored"]]
        hits = [g == p for g, p in zip(gold, guess)]
        right, total, full = right + sum(hits), total + len(hits), full + all(hits)
        if task == "coverage":
            tp += sum(g == 1 and p == 1 for g, p in zip(gold, guess))
            fp += sum(g == 0 and p == 1 for g, p in zip(gold, guess))
            fn += sum(g == 1 and p == 0 for g, p in zip(gold, guess))
    n = len(items)
    if task == "value":
        return {"full_exec": 100 * full / n, "var_acc": 100 * right / total, "examples": n, "variables": total}
    prec = tp / (tp + fp) if tp + fp else 0.0
    rec = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
    return {"full_path": 100 * full / n, "branch_acc": 100 * right / total, "branch_prec": 100 * prec,
            "branch_rec": 100 * rec, "branch_f1": 100 * f1, "examples": n, "branches": total}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--task", choices=["coverage", "value"], required=True)
    parser.add_argument("--model_name_or_path", required=True)
    parser.add_argument("--data", type=Path, required=True, help="folder with train.jsonl, valid.jsonl, test.jsonl")
    parser.add_argument("--output_dir", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--learning_rate", type=float, default=8e-6)
    parser.add_argument("--num_train_epochs", type=float, default=2)
    parser.add_argument("--per_device_batch_size", type=int, default=8)
    parser.add_argument("--max_train_samples", type=int)
    parser.add_argument("--fp16", action="store_true")
    parser.add_argument("--smoke", action="store_true", help="64 examples per split, to check the pipeline")
    args = parser.parse_args()

    set_seed(args.seed)
    tokenizer = AutoTokenizer.from_pretrained(args.model_name_or_path)
    config = AutoConfig.from_pretrained(args.model_name_or_path)
    if args.task == "coverage":
        model, label_key = TracedModelForCoverage.from_pretrained(args.model_name_or_path, config=config), "labels"
    else:
        model = TracedForValue.from_pretrained(args.model_name_or_path, config=config, num_value=len(QUANTIZED_VALUE))
        label_key = "value_labels"
    words = Words(tokenizer)
    cap = 64 if args.smoke else None
    split = {name: load(args.data / f"{name}.jsonl", args.task, words, tokenizer,
                        cap or (args.max_train_samples if name == "train" else None))
             for name in ("train", "valid", "test")}
    args.output_dir.mkdir(parents=True, exist_ok=True)

    current = {"items": split["valid"]}
    key = "full_path" if args.task == "coverage" else "full_exec"

    def compute_metrics(p) -> dict:
        return score(args.task, current["items"], p.predictions)

    training = TrainingArguments(
        output_dir=str(args.output_dir), seed=args.seed, learning_rate=args.learning_rate,
        num_train_epochs=args.num_train_epochs, per_device_train_batch_size=args.per_device_batch_size,
        per_device_eval_batch_size=args.per_device_batch_size, warmup_ratio=0.05, fp16=args.fp16,
        evaluation_strategy="epoch", save_strategy="epoch", save_total_limit=1, load_best_model_at_end=True,
        metric_for_best_model=key, greater_is_better=True, logging_steps=100, group_by_length=True,
        label_names=[label_key], report_to=[], dataloader_num_workers=2,
    )
    trainer = Trainer(
        model=model, args=training, train_dataset=Data(split["train"], label_key),
        eval_dataset=Data(split["valid"], label_key), data_collator=collate(tokenizer.pad_token_id, label_key),
        compute_metrics=compute_metrics, preprocess_logits_for_metrics=lambda logits, labels: logits.argmax(-1),
    )
    result = trainer.train()
    current["items"] = split["test"]
    test = trainer.predict(Data(split["test"], label_key))
    # Per-example gold and predicted labels, for the paired bootstrap (E2, Statistical test).
    with (args.output_dir / "test_predictions.jsonl").open("w") as f:
        for i, item in enumerate(split["test"]):
            f.write(json.dumps({"id": item["id"], "gold": [item["labels"][j] for j in item["scored"]],
                                "pred": [int(test.predictions[i, j]) for j in item["scored"]]}) + "\n")
    majority = Counter(x["labels"][j] for x in split["train"] for j in x["scored"]).most_common(1)[0][0]
    constant = np.full((len(split["test"]), max(len(x["input_ids"]) for x in split["test"])), majority)
    out = {"task": args.task, "model": args.model_name_or_path, "seed": args.seed,
           "train_examples": len(split["train"]), "valid_examples": len(split["valid"]),
           "best_valid": trainer.state.best_metric, "best_checkpoint": trainer.state.best_model_checkpoint,
           "train_runtime": result.metrics.get("train_runtime"),
           "test": score(args.task, split["test"], test.predictions),
           "majority_class": majority, "majority_test": score(args.task, split["test"], constant)}
    (args.output_dir / "result.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1))
    for path in args.output_dir.glob("checkpoint-*"):  # about 500 MB each; only the scores are kept
        shutil.rmtree(path)


if __name__ == "__main__":
    main()
