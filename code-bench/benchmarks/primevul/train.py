"""Fine-tune a sequence classifier on the authors' PrimeVul JSONL release."""
from __future__ import annotations

import argparse
import json
import random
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
    args = parser.parse_args()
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
        return torch.sigmoid(model(**{k: v.to(device) for k, v in inputs.items()}).logits[:, 0])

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
                logits = model(**{k: torch.stack([x[0][k] for x in batch]).to(device) for k in batch[0][0]}).logits
                for (_, row), score in zip(batch, torch.sigmoid(logits[:, 0]).cpu().tolist()):
                    output.append({**row, "pred": int(score > 0.5), "score": score})
        (args.out / filename).write_text("".join(json.dumps(row) + "\n" for row in output))


if __name__ == "__main__":
    main()
