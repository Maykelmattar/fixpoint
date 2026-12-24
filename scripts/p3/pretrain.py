#!/usr/bin/env python3
"""Fixpoint-UniXcoder pretraining: TRACED's own pretraining script with three more objectives.

Run in the `traced` env (Python 3.8, TRACED's pinned packages), with TRACED's arguments plus the ones below:

    python scripts/p3/pretrain.py --model_name_or_path microsoft/unixcoder-base-nine \\
        --train_file data/p3/encoder/train.json --validation_file data/p3/encoder/valid.json \\
        --output_dir runs/p3/fixpoint-unixcoder --num_train_epochs 10 ... \\
        [--reach_weight 1 --branch_weight 1 --rte_weight 1 --line_class_weights inverse_sqrt]

This imports TRACED's `run_pretrain_traced` and runs its `main()` unchanged: the same arguments, optimizer,
schedule, accumulation, packing, evaluation and saving. The only things replaced are the ones that carry the
signal:
- the model: TracedModel plus three token heads for reach_seq, branch_seq and rte_seq;
- the label processing: TRACED's, extended to the three sequences;
- the collator;
- the abstract value categories (scripts/p3/encoder_data.py).

The first five outputs of the model are what TRACED's loop reads: the loss (now including the three heads), then
the MLM, var type, value type and abstract value losses.
"""

import argparse
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TRACED = ROOT / "code-bench/third_party/TRACED_ICSE_24"
sys.path.insert(0, str(TRACED))

import torch  # noqa: E402
from torch import nn  # noqa: E402
from torch.nn import CrossEntropyLoss  # noqa: E402

import run_pretrain_traced as traced  # noqa: E402
from modeling import TracedModel  # noqa: E402
from utils.data_collator import DataCollatorForTraced  # noqa: E402
from utils.utils import VALUE_TYPE, VAR_TYPE  # noqa: E402

ABS_VALUE = {name: i for i, name in enumerate([
    "UNKNOWN", "NULL", "NOT_NULL", "ALPHA", "NOT_ALPHA", "ZERO", "CONSTANT", "POSITIVE", "NEGATIVE", "NON_NEGATIVE",
    "NON_POSITIVE", "BOTH_SIGNS", "UNBOUNDED", "TRUE", "FALSE", "NOT_REACHED"])}
LINE_HEADS = {
    "reach": {"REACHABLE": 0, "UNREACHABLE": 1},
    "branch": {"BOTH": 0, "ONLY_TRUE": 1, "ONLY_FALSE": 2, "NEITHER": 3},
    "rte": {"PROVED": 0, "MAY_FAIL": 1},
}
SETTINGS = {"weights": {name: 1.0 for name in LINE_HEADS}, "class_weights": {}, "pack": False, "accumulation": 1}


def head_loss(logits, labels, weight=None):
    """Cross-entropy over labelled tokens; zero (with a gradient path) when a batch has none, instead of NaN."""
    if labels is None:
        return None
    if not bool((labels != -100).any()):
        return logits.sum() * 0.0
    fct = CrossEntropyLoss(weight=weight.to(logits.device) if weight is not None else None)
    return fct(logits.view(-1, logits.size(-1)), labels.view(-1))


class FixpointModel(TracedModel):
    def __init__(self, config, **kwargs):
        super().__init__(config, **kwargs)
        self.line_cls = nn.ModuleDict({name: nn.Linear(config.hidden_size, len(classes))
                                       for name, classes in LINE_HEADS.items()})
        self.post_init()

    def forward(self, input_ids=None, attention_mask=None, mlm_labels=None, var_type_labels=None,
                value_type_labels=None, abs_value_labels=None, reach_labels=None, branch_labels=None,
                rte_labels=None, **kwargs):
        hidden = self.roberta(input_ids, attention_mask=attention_mask)[0]
        lm_scores = self.lm_head(hidden)
        hidden = self.dropout(hidden)
        logits = {"var_type": self.var_type_cls(hidden), "value_type": self.value_type_cls(hidden),
                  "abs_value": self.abs_value_cls(hidden)}
        logits.update({name: head(hidden) for name, head in self.line_cls.items()})
        if mlm_labels is None:
            return (lm_scores,) + tuple(logits.values())
        mlm = CrossEntropyLoss()(lm_scores.view(-1, self.config.vocab_size), mlm_labels.view(-1))
        losses = {"var_type": head_loss(logits["var_type"], var_type_labels),
                  "value_type": head_loss(logits["value_type"], value_type_labels),
                  "abs_value": head_loss(logits["abs_value"], abs_value_labels)}
        for name, labels in (("reach", reach_labels), ("branch", branch_labels), ("rte", rte_labels)):
            losses[name] = head_loss(logits[name], labels, SETTINGS["class_weights"].get(name))
        loss = (self.w_mlm * mlm + self.w_var_type * losses["var_type"] + self.w_value_type * losses["value_type"]
                + self.w_abs_value * losses["abs_value"]
                + sum(SETTINGS["weights"][name] * losses[name] for name in LINE_HEADS))
        return (loss, mlm, losses["var_type"], losses["value_type"], losses["abs_value"],
                losses["reach"], losses["branch"], losses["rte"], lm_scores) + tuple(logits.values())


KEYS = {"var_type_seq": VAR_TYPE, "value_type_seq": VALUE_TYPE, "abstract_value_seq": ABS_VALUE,
        "reach_seq": LINE_HEADS["reach"], "branch_seq": LINE_HEADS["branch"], "rte_seq": LINE_HEADS["rte"]}
FEATURES = {"var_type_seq": "var_type_labels", "value_type_seq": "value_type_labels",
            "abstract_value_seq": "abstract_value_labels", "reach_seq": "reach_labels",
            "branch_seq": "branch_labels", "rte_seq": "rte_labels"}


def process(args, tokenizer, examples):
    """TRACED's process_quantized_value for six label sequences: the same filter (on TRACED's three sequences),
    word-to-token alignment by `Ġ` and entry variables in front. Then one program per sequence, cut at
    --max_seq_length (K5: unpacked examples), or with --pack, TRACED's packing into blocks of --max_seq_length."""
    keep = [i for i in range(len(examples["src_seq"]))
            if all(len(set(examples[k][i].split())) > 1 for k in ("var_type_seq", "value_type_seq", "abstract_value_seq"))]
    tokenized = tokenizer([examples["src_seq"][i] for i in keep])
    entries = tokenizer([examples["entry_variables"][i] for i in keep], truncation=True,
                        max_length=args.max_input_value_length)
    special = {tokenizer.pad_token_id, tokenizer.sep_token_id, tokenizer.cls_token_id, tokenizer.unk_token_id}
    samples = []
    for n, i in enumerate(keep):
        words = {k: examples[k][i].split() for k in KEYS}
        labels = {k: [] for k in KEYS}
        word = 0
        for token_id in tokenized["input_ids"][n]:
            if token_id in special:
                for k in KEYS:
                    labels[k].append(-100)
                continue
            if tokenizer._convert_id_to_token(token_id).startswith("Ġ"):
                word += 1
            for k, classes in KEYS.items():
                labels[k].append(-100 if words[k][word] == "##" else classes[words[k][word]])
        pad = [-100] * len(entries["input_ids"][n])
        samples.append({"input_ids": entries["input_ids"][n] + tokenized["input_ids"][n],
                        "attention_mask": entries["attention_mask"][n] + tokenized["attention_mask"][n],
                        **{FEATURES[k]: pad + labels[k] for k in KEYS}})
    names = ["input_ids", "attention_mask"] + list(FEATURES.values())
    features = {name: [] for name in names}
    buffer = {name: [] for name in names}
    if not SETTINGS["pack"]:
        return {name: [sample[name][:args.max_seq_length] for sample in samples] for name in names}
    for sample in samples:  # as TRACED: concatenate, and cut a block when the next sample would overflow it
        if buffer["input_ids"] and len(buffer["input_ids"]) + len(sample["input_ids"]) > args.max_seq_length:
            for name in names:
                features[name].append(buffer[name][:args.max_seq_length])
                buffer[name] = []
        for name in names:
            buffer[name] += sample[name]
    if buffer["input_ids"]:
        for name in names:
            features[name].append(buffer[name][:args.max_seq_length])
    return features


class Collator(DataCollatorForTraced):
    """TRACED's collator pads attention_mask and every label sequence with the pad token id (1). Its packed blocks
    are nearly all full, so little is padded there. With one program per sequence (K5), the model would attend to
    padding and the heads would learn class 1 on it. Here input_ids are padded with the pad id, attention_mask with
    0 and labels with -100. MLM masking is TRACED's (DataCollatorForLanguageModeling), which never masks padding."""

    def torch_call(self, examples):
        longest = max(len(e["input_ids"]) for e in examples)

        def pad(name, value):
            return torch.tensor([list(e[name]) + [value] * (longest - len(e[name])) for e in examples])

        batch = {"input_ids": pad("input_ids", self.tokenizer.pad_token_id), "attention_mask": pad("attention_mask", 0),
                 "abs_value_labels": pad("abstract_value_labels", -100)}
        for name in ("var_type_labels", "value_type_labels", "reach_labels", "branch_labels", "rte_labels"):
            batch[name] = pad(name, -100)
        batch["input_ids"], batch["mlm_labels"] = self.torch_mask_tokens(batch["input_ids"])
        return batch


def class_weights(train_file: Path, mode: str) -> dict:
    """Per-class loss weights for the line heads from the training labels: none, or 1/sqrt(frequency), normalized
    to mean 1 over the classes seen. A class absent from training gets weight 1, so an evaluation batch holding only
    that class gives a finite loss instead of 0/0."""
    if mode == "none":
        return {}
    import json
    counts = {name: [0] * len(classes) for name, classes in LINE_HEADS.items()}
    with open(train_file) as f:
        for line in f:
            row = json.loads(line)
            for name, classes in LINE_HEADS.items():
                for label in row[f"{name}_seq"].split():
                    if label != "##":
                        counts[name][classes[label]] += 1
    out = {}
    for name, c in counts.items():
        seen = [1 / math.sqrt(n) for n in c if n]
        mean = sum(seen) / len(seen) if seen else 1.0
        out[name] = torch.tensor([(1 / math.sqrt(n)) / mean if n else 1.0 for n in c])
    return out


class SyncAtStepAccelerator(traced.Accelerator):
    """TRACED's loop calls accelerator.backward on every micro-batch with no `no_sync`, so DDP all-reduces about
    500 MB of gradients on each of the 128 micro-batches of an optimizer step. This skips the reduction except on
    the micro-batches where TRACED's loop then steps the optimizer, `step % accumulation == 0 or step == last`
    (run_pretrain_traced.py:279). Gradients accumulate locally in between and the next synced backward averages the
    sum, so the update is the same as before (averaging is linear) and only the communication changes. It is the
    same for every arm."""

    def __init__(self, *args, **kwargs):
        # accelerate 0.14 otherwise steps a prepared scheduler once per process at each optimizer step
        # (split_batches=False), so with 2 processes TRACED's linear decay over --max_train_steps reached 0 at half
        # the steps. Stepping it once per optimizer step makes the schedule the same for any number of GPUs
        # (E2 Amendment 2). The schedule then also advances on an fp16-overflow skip, the same for every arm.
        kwargs.setdefault("step_scheduler_with_optimizer", False)
        super().__init__(*args, **kwargs)

    def prepare(self, *args):
        out = super().prepare(*args)
        if len(out) == 5 and hasattr(out[4], "get_last_lr"):
            scheduler, count = out[4], {"n": 0}
            step = scheduler.step

            def logged_step(*a, **k):  # the learning rate in train.log: the first 5 steps, then every 50
                step(*a, **k)
                count["n"] += 1
                if count["n"] <= 5 or count["n"] % 50 == 0:
                    print(f"lr after optimizer step {count['n']}: {scheduler.get_last_lr()[0]:.3e}", flush=True)

            scheduler.step = logged_step
        if self.num_processes > 1 and len(out) == 5 and hasattr(out[0], "require_backward_grad_sync"):
            model, train_loader, accumulation = out[0], out[2], SETTINGS["accumulation"]
            last, state = len(train_loader) - 1, {"step": 0}

            def hook(module, inputs):
                if module.training and torch.is_grad_enabled():  # training forwards only, in loop order
                    step = state["step"]
                    module.require_backward_grad_sync = step % accumulation == 0 or step == last
                    state["step"] = 0 if step == last else step + 1
                else:
                    module.require_backward_grad_sync = True

            model.register_forward_pre_hook(hook)
            # A new pass over the loader is TRACED's step 0, also after its mid-epoch break at max_train_steps.
            base = type(train_loader)

            def fresh_iter(loader):
                state["step"] = 0
                return base.__iter__(loader)

            train_loader.__class__ = type(base.__name__, (base,), {"__iter__": fresh_iter})
        return out


def option(rest: list, name: str):
    """The value of --name in TRACED's own arguments, given as `--name value` or `--name=value`."""
    for i, a in enumerate(rest):
        if a == name and i + 1 < len(rest):
            return rest[i + 1]
        if a.startswith(name + "="):
            return a.split("=", 1)[1]
    return None


def main() -> None:
    own = argparse.ArgumentParser(add_help=False)
    for name in LINE_HEADS:
        own.add_argument(f"--{name}_weight", type=float, default=1.0)
    # Decided 2026-12-23 (docs/decisions/2026-12-23-encoder-pretraining-data.md): the line heads are one-sided
    # (99.9% REACHABLE, 99% BOTH), so their classes are weighted by 1/sqrt(frequency); TRACED's heads stay unweighted.
    own.add_argument("--line_class_weights", choices=["none", "inverse_sqrt"], default="inverse_sqrt")
    own.add_argument("--pack", action="store_true", help="TRACED's packing; K5 fixes unpacked examples")
    mine, rest = own.parse_known_args()
    sys.argv = [sys.argv[0]] + rest
    SETTINGS["weights"] = {name: getattr(mine, f"{name}_weight") for name in LINE_HEADS}
    SETTINGS["pack"] = mine.pack
    train_file = option(rest, "--train_file")
    SETTINGS["accumulation"] = int(option(rest, "--gradient_accumulation_steps") or 1)
    if train_file:
        SETTINGS["class_weights"] = class_weights(Path(train_file), mine.line_class_weights)
    traced.TracedModel = FixpointModel
    traced.process_quantized_value = process
    traced.DataCollatorForTraced = Collator
    traced.QUANTIZED_VALUE = ABS_VALUE
    traced.Accelerator = SyncAtStepAccelerator
    traced.main()


if __name__ == "__main__":
    main()
