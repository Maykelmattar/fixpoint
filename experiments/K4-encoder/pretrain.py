"""Single-GPU K4 pretraining in code-bench's traced environment."""

from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

import yaml


def examples(rows: list[dict], family: str, size: int, seed: int) -> list[dict]:
    selected = []
    rng = random.Random(seed)
    for answer in (True, False):
        pool = [row for row in rows if row["family"] == family and row["answer"] is answer]
        if len(pool) < size // 2:
            raise ValueError(f"Need {size // 2} {family} tasks with answer {answer}, got {len(pool)}")
        selected.extend(rng.sample(pool, size // 2))
    rng.shuffle(selected)
    for row in selected:
        split_code(row)  # Check every anchor before loading the model.
    return selected


def split_code(row: dict) -> tuple[str, str]:
    """Split the rendered code at the queried line, which a truncated snippet can omit."""
    code = row["prompt"].split("```c\n", 1)[1].rsplit("\n```", 1)[0]
    lines = [text.split(" | ", 1) for text in code.splitlines()]
    index = next((i for i, (number, _) in enumerate(lines) if int(number) == row["line"]), None)
    if index is None:
        raise ValueError(f"Missing line {row['line']} in rendered code for task {row['id']}")
    before = "".join(text + "\n" for _, text in lines[:index])
    after = "\n".join(text for _, text in lines[index:])
    return before, after


def encode(row: dict, tokenizer, length: int) -> tuple[dict, int]:
    """Anchor a code window at the first token of the queried source line."""
    before, after = split_code(row)
    left = tokenizer.encode(before, add_special_tokens=False)
    right = tokenizer.encode(after, add_special_tokens=False)
    width = length - 2  # RoBERTa BOS and EOS
    start = max(0, min(len(left) - width // 2, len(left) + len(right) - width))
    ids = tokenizer.build_inputs_with_special_tokens((left + right)[start : start + width])
    return {"input_ids": ids}, 1 + len(left) - start


def main() -> None:
    import torch
    from transformers import AutoModelForMaskedLM, AutoTokenizer, DataCollatorForLanguageModeling, set_seed

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arm", choices=["fixpoint", "mlm"])
    arm = parser.parse_args().arm
    root = Path(__file__).parent
    override = yaml.safe_load((root / f"{arm}.yaml").read_text())
    cfg = {**yaml.safe_load((root / override.pop("include")).read_text()), **override}
    data = cfg["data"]
    if not Path(data["decontamination_log"]).read_text().strip():
        raise SystemExit("Missing K4 decontamination record")
    train = Path(data["tasks_path"])
    rows = [json.loads(line) for line in train.read_text().splitlines()]
    selected = examples(rows, data["family"], data["num_examples"], cfg["seed"])
    out = Path("runs/K4-encoder") / arm
    out.mkdir(parents=True)
    (out / "task_ids.txt").write_text("".join(row["id"] + "\n" for row in selected))

    set_seed(cfg["seed"])
    tokenizer = AutoTokenizer.from_pretrained(cfg["model"])
    model = AutoModelForMaskedLM.from_pretrained(cfg["model"]).cuda().train()
    head = torch.nn.Linear(model.config.hidden_size, 2).cuda()
    optimizer = torch.optim.AdamW([*model.parameters(), *head.parameters()], lr=cfg["lr"])
    mask = DataCollatorForLanguageModeling(tokenizer, mlm_probability=cfg["mlm_probability"])
    size = cfg["batch_size"]
    for step in range(cfg["max_steps"]):
        batch = selected[step * size : (step + 1) * size]
        inputs, positions = zip(*(encode(row, tokenizer, cfg["max_length"]) for row in batch))
        masked = mask(list(inputs))
        output = model(**{key: value.cuda() for key, value in masked.items()}, output_hidden_states=True)
        hidden = output.hidden_states[-1][torch.arange(size), list(positions)]
        labels = torch.tensor([int(row["answer"]) for row in batch], device="cuda")
        reach = torch.nn.functional.cross_entropy(head(hidden), labels)
        # Keep identical forward/backward work in the MLM control.
        loss = output.loss + cfg["reachability_weight"] * reach
        if not torch.isfinite(loss):
            raise ValueError(f"Nonfinite loss at step {step + 1}")
        optimizer.zero_grad()
        loss.backward()
        optimizer.step()
        print(f"Step {step + 1} loss {loss.item():.4f}", flush=True)
    model.save_pretrained(out)
    tokenizer.save_pretrained(out)


if __name__ == "__main__":
    main()
