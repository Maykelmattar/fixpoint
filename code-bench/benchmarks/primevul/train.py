"""Fine-tune a sequence classifier on the authors' PrimeVul JSONL release."""

import argparse
import json
import random
from pathlib import Path

import numpy as np
import torch
from torch.utils.data import DataLoader, Dataset
from transformers import AutoModelForSequenceClassification, AutoTokenizer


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
    args = parser.parse_args()
    random.seed(args.seed)
    np.random.seed(args.seed)
    torch.manual_seed(args.seed)
    tokenizer = AutoTokenizer.from_pretrained(args.model)
    datasets = {s: Rows(args.data / f"primevul_{s}.jsonl", tokenizer) for s in ("train", "valid")}
    datasets["test"] = Rows(args.data / "primevul_test.jsonl", tokenizer)
    datasets["paired"] = Rows(args.data / "primevul_test_paired.jsonl", tokenizer)
    model = AutoModelForSequenceClassification.from_pretrained(args.model, num_labels=2)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model.to(device)
    train = DataLoader(datasets["train"], batch_size=64, shuffle=True)
    valid = DataLoader(datasets["valid"], batch_size=128)
    optimizer = torch.optim.AdamW(model.parameters(), lr=2e-5, eps=1e-8)
    steps = len(train) * 10
    scheduler = torch.optim.lr_scheduler.LinearLR(optimizer, start_factor=0.1, total_iters=min(1000, steps))
    best_f1 = -1.0
    for _ in range(10):
        model.train()
        for inputs, rows in train:
            inputs = {k: v.to(device) for k, v in inputs.items()}
            labels = torch.tensor([int(row["label"]) for row in rows], device=device)
            loss = model(**inputs, labels=labels).loss
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), max_norm=1.0)
            optimizer.step()
            scheduler.step()
            optimizer.zero_grad()
        model.eval()
        preds, gold = [], []
        with torch.no_grad():
            for inputs, rows in valid:
                logits = model(**{k: v.to(device) for k, v in inputs.items()}).logits
                preds.extend(logits.argmax(-1).cpu().tolist())
                gold.extend(int(row["label"]) for row in rows)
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
    model = AutoModelForSequenceClassification.from_pretrained(args.out / "model").to(device).eval()
    for split, filename in (("test", "predictions_test.jsonl"), ("paired", "predictions_paired.jsonl")):
        dataset = datasets[split]
        output = []
        with torch.no_grad():
            for start in range(0, len(dataset), 128):
                batch = [dataset[i] for i in range(start, min(start + 128, len(dataset)))]
                logits = model(**{k: torch.stack([x[0][k] for x in batch]).to(device) for k in batch[0][0]}).logits
                probs = logits.softmax(-1).cpu().tolist()
                for (_, row), probability in zip(batch, probs):
                    output.append({**row, "pred": int(probability[1] >= 0.5), "score": probability[1]})
        (args.out / filename).write_text("".join(json.dumps(row) + "\n" for row in output))


if __name__ == "__main__":
    main()
