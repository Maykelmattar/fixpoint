"""Fine-tune a sequence classifier on the authors' PrimeVul JSONL release."""
from __future__ import annotations

import argparse
import contextlib
import json
import random
import time
from pathlib import Path

import numpy as np
import torch
from torch.utils.data import DataLoader, Dataset
from transformers import (AutoConfig, AutoModelForSequenceClassification, AutoTokenizer,
                          get_linear_schedule_with_warmup)


class Rows(Dataset):
    def __init__(self, path: Path, tokenizer):
        self.rows = [json.loads(line) for line in path.read_text().splitlines()]
        self.tokenizer = tokenizer

    def __len__(self):
        return len(self.rows)

    def __getitem__(self, index):
        row = self.rows[index]
        text = row.get("func", row.get("code", row.get("function", "")))
        item = self.tokenizer(text, truncation=True, max_length=512, padding="max_length", return_tensors="pt")
        return {key: value.squeeze(0) for key, value in item.items()}, row


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", required=True)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=123456)
    parser.add_argument("--epochs", type=int, default=10)
    parser.add_argument("--random-init", action="store_true")
    parser.add_argument("--precision", choices=("fp32", "tf32", "bf16"), default="fp32",
                        help="fp32: the authors' recipe; tf32: fp32 with TF32 tensor-core matrix multiplies (A100); "
                             "bf16: also runs the model under bf16 autocast, the weights, optimizer and loss stay fp32")
    parser.add_argument("--probe-steps", type=int, default=0,
                        help="measure only: time this many training steps and one validation pass, print the GPU "
                             "memory peak and the projected time of the full run, then stop (no test predictions)")
    args = parser.parse_args()
    # torch 1.12 turned TF32 matrix multiplies off by default (earlier versions had them on).
    torch.backends.cuda.matmul.allow_tf32 = torch.backends.cudnn.allow_tf32 = args.precision != "fp32"
    autocast = ((lambda: torch.autocast(device_type="cuda", dtype=torch.bfloat16)) if args.precision == "bf16"
                else contextlib.nullcontext)
    random.seed(args.seed)
    np.random.seed(args.seed)
    torch.manual_seed(args.seed)
    tokenizer = AutoTokenizer.from_pretrained(args.model)
    datasets = {s: Rows(args.data / f"primevul_{s}.jsonl", tokenizer) for s in ("train", "valid")}
    datasets["test"] = Rows(args.data / "primevul_test.jsonl", tokenizer)
    datasets["paired"] = Rows(args.data / "primevul_test_paired.jsonl", tokenizer)
    if args.random_init:
        config = AutoConfig.from_pretrained(args.model, num_labels=1)
        model = AutoModelForSequenceClassification.from_config(config)
    else:  # one logit with a sigmoid, as the authors' roberta setup (run_ft.py: config.num_labels = 1; model.py)
        model = AutoModelForSequenceClassification.from_pretrained(args.model, num_labels=1)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model.to(device)
    def collate(batch):
        return ({key: torch.stack([item[0][key] for item in batch]) for key in batch[0][0]},
                [item[1] for item in batch])
    train = DataLoader(datasets["train"], batch_size=64, shuffle=True, collate_fn=collate)
    valid = DataLoader(datasets["valid"], batch_size=128, collate_fn=collate)
    no_decay = ("bias", "LayerNorm.weight")
    groups = [
        {"params": [p for n, p in model.named_parameters() if not any(term in n for term in no_decay)], "weight_decay": 0.0},
        {"params": [p for n, p in model.named_parameters() if any(term in n for term in no_decay)], "weight_decay": 0.0},
    ]
    optimizer = torch.optim.AdamW(groups, lr=2e-5, eps=1e-8, weight_decay=0.0)
    steps = len(train) * args.epochs
    scheduler = get_linear_schedule_with_warmup(optimizer, num_warmup_steps=min(1000, steps), num_training_steps=steps)
    best_f1 = -1.0  # the first evaluation always replaces any model/ left in the output directory
    args.out.mkdir(parents=True, exist_ok=True)

    def probability(inputs):  # the authors' Model: sigmoid of the single logit
        with autocast():
            logits = model(**{k: v.to(device) for k, v in inputs.items()}).logits
        return torch.sigmoid(logits[:, 0].float())

    def evaluate():
        nonlocal best_f1
        model.eval()
        preds, gold = [], []
        with torch.no_grad():
            for inputs, rows in valid:
                preds.extend((probability(inputs) > 0.5).long().cpu().tolist())
                gold.extend(int(row["target"]) for row in rows)
        model.train()
        tp = sum(p == y == 1 for p, y in zip(preds, gold))
        fp = sum(p == 1 and y == 0 for p, y in zip(preds, gold))
        fn = sum(p == 0 and y == 1 for p, y in zip(preds, gold))
        precision = tp / (tp + fp) if tp + fp else 0
        recall = tp / (tp + fn) if tp + fn else 0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0
        if f1 > best_f1:
            best_f1 = f1
            model.save_pretrained(args.out / "model")
            tokenizer.save_pretrained(args.out / "model")

    step = 0
    if args.probe_steps:
        probe(args, train, valid, model, optimizer, scheduler, probability, evaluate, device)
        return
    for _ in range(args.epochs):
        model.train()
        for inputs, rows in train:
            labels = torch.tensor([float(row["target"]) for row in rows], device=device)
            prob = probability(inputs)  # the authors' loss: binary cross-entropy on the sigmoid, eps 1e-10
            loss = -(torch.log(prob + 1e-10) * labels + torch.log(1 - prob + 1e-10) * (1 - labels)).mean()
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), max_norm=1.0)
            optimizer.step()
            scheduler.step()
            optimizer.zero_grad()
            step += 1
            if step % 1000 == 0:  # the authors also evaluate every logging_steps=1000 global steps
                evaluate()
        evaluate()
    model = AutoModelForSequenceClassification.from_pretrained(args.out / "model").to(device).eval()
    for split, filename in (("test", "predictions_test.jsonl"), ("paired", "predictions_paired.jsonl")):
        dataset = datasets[split]
        output = []
        with torch.no_grad():
            for start in range(0, len(dataset), 128):
                batch = [dataset[i] for i in range(start, min(start + 128, len(dataset)))]
                with autocast():
                    logits = model(**{k: torch.stack([x[0][k] for x in batch]).to(device) for k in batch[0][0]}).logits
                for (_, row), score in zip(batch, torch.sigmoid(logits[:, 0].float()).cpu().tolist()):
                    output.append({**row, "pred": int(score > 0.5), "score": score})
        (args.out / filename).write_text("".join(json.dumps(row) + "\n" for row in output))


def probe(args, train, valid, model, optimizer, scheduler, probability, evaluate, device):
    """The training step of main(), timed over --probe-steps steps (the first 10 are warm-up), then one validation
    pass. A step's time runs from the end of the previous step, so it includes fetching and tokenizing its batch. The
    full run's projection counts len(train) x epochs steps, an evaluation every 1,000 steps and at each epoch's end,
    and the test and paired predictions as 1.06 validation passes (25,911 + 1,128 rows against 25,430). It leaves out
    the job's setup and data loading, which the job's timestamps give."""
    if device.type == "cuda":
        torch.cuda.reset_peak_memory_stats()
    model.train()
    times = []
    last = time.monotonic()
    for step, (inputs, rows) in enumerate(train):
        if step == args.probe_steps:
            break
        labels = torch.tensor([float(row["target"]) for row in rows], device=device)
        prob = probability(inputs)
        loss = -(torch.log(prob + 1e-10) * labels + torch.log(1 - prob + 1e-10) * (1 - labels)).mean()
        loss.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), max_norm=1.0)
        optimizer.step()
        scheduler.step()
        optimizer.zero_grad()
        if device.type == "cuda":
            torch.cuda.synchronize()
        now = time.monotonic()
        times.append(now - last)
        last = now
    timed = times[10:] or times
    step_s = sum(timed) / len(timed)
    start = time.monotonic()
    evaluate()
    eval_s = time.monotonic() - start
    steps = len(train) * args.epochs
    evals = steps // 1000 + args.epochs
    total_h = (steps * step_s + (evals + 1.06) * eval_s) / 3600
    cuda = device.type == "cuda"
    peak = torch.cuda.max_memory_allocated() / 2**30 if cuda else float("nan")
    reserved = torch.cuda.max_memory_reserved() / 2**30 if cuda else float("nan")
    gpu = torch.cuda.get_device_name() if device.type == "cuda" else "cpu"
    total = torch.cuda.get_device_properties(0).total_memory / 2**30 if device.type == "cuda" else float("nan")
    result = {"precision": args.precision, "gpu": gpu, "gpu_memory_gib": round(total, 1), "peak_memory_gib": round(peak, 1),
              "peak_reserved_gib": round(reserved, 1),
              "probe_steps": len(times), "seconds_per_step": round(step_s, 4), "steps": steps,
              "seconds_per_validation": round(eval_s, 1), "evaluations": evals, "projected_hours": round(total_h, 2)}
    (args.out / f"probe-{args.precision}.json").write_text(json.dumps(result, indent=2) + "\n")
    print("PROBE", json.dumps(result))


if __name__ == "__main__":
    main()
