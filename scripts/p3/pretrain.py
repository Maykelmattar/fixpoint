#!/usr/bin/env python3
"""Fixpoint-UniXcoder pretraining: TRACED's own pretraining script with three more objectives.

Run in the `traced` env (Python 3.8, TRACED's pinned packages), with TRACED's arguments plus the ones below:

    python scripts/p3/pretrain.py --model_name_or_path microsoft/unixcoder-base-nine \\
        --train_file data/p3/encoder/train.json --validation_file data/p3/encoder/valid.json \\
        --output_dir runs/p3/fixpoint-unixcoder --num_train_epochs 10 ... \\
        [--reach_weight 1 --branch_weight 1 --rte_weight 1 --line_class_weights inverse_sqrt]
        [--ctrl_dep_weight 0 --data_dep_weight 0]

This imports TRACED's `run_pretrain_traced` and runs its `main()` unchanged: the same arguments, optimizer,
schedule, accumulation, packing, evaluation and saving. The only things replaced are the ones that carry the
signal:
- the model: TracedModel plus three token heads for reach_seq, branch_seq and rte_seq;
- the label processing: TRACED's, extended to the three sequences;
- the collator;
- the abstract value categories (scripts/p3/encoder_data.py).

The first five outputs of the model are what TRACED's loop reads: the loss (now including the three heads), then
the MLM, var type, value type and abstract value losses.

Pairwise dependence objectives, as PDBERT's (ICSE 2024), are off unless --ctrl_dep_weight or --data_dep_weight is
positive; their heads are only built then, so the other arms' model and random draws are unchanged. They predict, for
each ordered pair of statement lines of a program (encoder_data.py's dep_lines), whether the first is control or data
dependent on the second. As in PDBERT, a line is the mean of its tokens' states, a one-layer MLP with ReLU follows,
a bilinear form scores the pair, and the loss is binary cross-entropy without class weights. Unlike PDBERT, which
averages over every entry of a program's matrix, the mean is over the batch's pairs of distinct lines present after
truncation, so a program counts about as its number of lines squared (a line never depends on itself in the labels).
PDBERT predicts data dependence between tokens; here both kinds are between lines, the granularity of the labels
(docs/decisions/2026-12-19-k1-pdbert-arm.md), and several statements on one line make one node.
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
PAIR_KINDS = ("ctrl", "data")
SETTINGS = {"weights": {name: 1.0 for name in LINE_HEADS}, "class_weights": {}, "pack": False, "accumulation": 1,
            "pair_weights": {}}


def head_loss(logits, labels, weight=None):
    """Cross-entropy over labelled tokens; zero (with a gradient path) when a batch has none, instead of NaN."""
    if labels is None:
        return None
    if not bool((labels != -100).any()):
        return logits.sum() * 0.0
    fct = CrossEntropyLoss(weight=weight.to(logits.device) if weight is not None else None)
    return fct(logits.view(-1, logits.size(-1)), labels.view(-1))


class PairHead(nn.Module):
    """PDBERT's pair scorer: P(i depends on j) = sigmoid(h_i^T W h_j + b), with h = ReLU(MLP(mean of the line's
    token states)). Its weights keep PyTorch's default initialization (FixpointModel._init_weights skips them)."""

    def __init__(self, hidden_size):
        super().__init__()
        self.mlp = nn.Linear(hidden_size, hidden_size)
        self.bilinear = nn.Bilinear(hidden_size, hidden_size, 1)

    def forward(self, lines):
        h = torch.relu(self.mlp(lines))
        return torch.einsum("bih,hk,bjk->bij", h, self.bilinear.weight[0], h) + self.bilinear.bias[0]


def pool_lines(hidden, node_ids):
    """The mean state of each statement line: node_ids gives each token's line index, -1 for none. Returns the
    line vectors (batch, lines, hidden) and which lines are present."""
    n = max(int(node_ids.max()) + 1, 1)
    member = (node_ids.unsqueeze(-1) == torch.arange(n, device=node_ids.device)).to(hidden.dtype)
    counts = member.sum(1)
    weights = member / counts.clamp(min=1).unsqueeze(1)  # normalized before the product: no fp16 overflow
    return weights.transpose(1, 2) @ hidden, counts > 0


def pair_loss(logits, labels, present):
    """Binary cross-entropy over the ordered pairs of distinct present lines; zero with a gradient path when there
    are none."""
    eye = torch.eye(logits.size(1), dtype=torch.bool, device=logits.device)
    valid = present.unsqueeze(2) & present.unsqueeze(1) & ~eye
    if not bool(valid.any()):
        return logits[:, :0].sum()  # an empty sum: 0, never NaN, with a gradient path
    return nn.functional.binary_cross_entropy_with_logits(logits[valid], labels[valid].to(logits.dtype))


class FixpointModel(TracedModel):
    def __init__(self, config, **kwargs):
        super().__init__(config, **kwargs)
        self.line_cls = nn.ModuleDict({name: nn.Linear(config.hidden_size, len(classes))
                                       for name, classes in LINE_HEADS.items()})
        if SETTINGS["pair_weights"]:
            # TRACED seeds before building the model, and the same random stream then shuffles the data and draws
            # the masks. The pair heads draw from a forked stream with its own seed, so every arm sees the same
            # batches and masks, and the heads' weights share no draws with them.
            with torch.random.fork_rng(devices=[]):
                # the CPU generator only: torch.manual_seed would also reseed CUDA, which the fork does not restore
                torch.default_generator.manual_seed((torch.initial_seed() + 1) % 2**64)
                self.pair_cls = nn.ModuleDict({kind: PairHead(config.hidden_size)
                                               for kind in SETTINGS["pair_weights"]})
            for module in self.pair_cls.modules():
                module.fixpoint_pair_head = True
        self.post_init()

    def _init_weights(self, module):
        # The pair heads keep PyTorch's initialization from __init__: initializing them again here, after
        # from_pretrained, would draw from the shared stream.
        if not getattr(module, "fixpoint_pair_head", False):
            super()._init_weights(module)

    def forward(self, input_ids=None, attention_mask=None, mlm_labels=None, var_type_labels=None,
                value_type_labels=None, abs_value_labels=None, reach_labels=None, branch_labels=None,
                rte_labels=None, node_ids=None, ctrl_labels=None, data_labels=None, **kwargs):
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
        pair_losses = ()
        if SETTINGS["pair_weights"]:
            lines, present = pool_lines(hidden, node_ids)
            labels = {"ctrl": ctrl_labels, "data": data_labels}
            pair_losses = tuple(pair_loss(head(lines), labels[kind], present) for kind, head in self.pair_cls.items())
            loss = loss + sum(SETTINGS["pair_weights"][kind] * value
                              for kind, value in zip(self.pair_cls, pair_losses))
        return (loss, mlm, losses["var_type"], losses["value_type"], losses["abs_value"],
                losses["reach"], losses["branch"], losses["rte"], lm_scores) + tuple(logits.values()) + pair_losses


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
        if SETTINGS["pair_weights"]:
            samples[-1].update(pair_features(examples, i, tokenizer, tokenized["input_ids"][n], special,
                                             len(entries["input_ids"][n]), args.max_seq_length))
    names = ["input_ids", "attention_mask"] + list(FEATURES.values())
    features = {name: [] for name in names}
    buffer = {name: [] for name in names}
    if not SETTINGS["pack"]:
        if SETTINGS["pair_weights"]:
            names += ["node_ids", "ctrl_pairs", "data_pairs"]
        return {name: [sample[name] if name.endswith("_pairs") else sample[name][:args.max_seq_length]
                       for sample in samples] for name in names}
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


def pair_features(examples, i, tokenizer, input_ids, special, offset, max_length):
    """Example i's dependence features, aligned with its tokens as process() aligns the labels: node_ids gives each
    token's statement line, numbered 0, 1, ... in order among the lines with a token left after truncation at
    max_length, -1 for other tokens (special tokens, entry variables, lines without a statement). ctrl_pairs and
    data_pairs hold their pairs (i depends on j) between those lines, flattened after a count: [n, i0, j0, ...],
    never empty, so that datasets always infers a list of ints."""
    lines = examples["line_seq"][i].split()
    statements = set(examples["dep_lines"][i].split())
    per_token, word = [-1] * offset, 0
    for token_id in input_ids:
        if token_id in special:
            per_token.append(-1)
            continue
        if tokenizer._convert_id_to_token(token_id).startswith("Ġ"):
            word += 1
        per_token.append(int(lines[word]) if lines[word] in statements else -1)
    per_token = per_token[:max_length]
    number = {line: k for k, line in enumerate(sorted(set(per_token) - {-1}))}
    out = {"node_ids": [number.get(line, -1) for line in per_token]}
    for kind in PAIR_KINDS:
        pairs = [tuple(int(x) for x in p.split(":")) for p in examples[f"{kind}_pairs"][i].split()]
        kept = [(number[a], number[b]) for a, b in pairs if a != b and a in number and b in number]
        out[f"{kind}_pairs"] = [len(kept)] + [x for pair in kept for x in pair]
    return out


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
        if "node_ids" in examples[0]:
            batch["node_ids"] = pad("node_ids", -1)
            n = max(int(batch["node_ids"].max()) + 1, 1)  # as pool_lines
            for kind in PAIR_KINDS:
                labels = torch.zeros(len(examples), n, n, dtype=torch.uint8)
                for b, e in enumerate(examples):
                    flat = list(e[f"{kind}_pairs"])
                    for k in range(flat[0]):
                        labels[b, flat[1 + 2 * k], flat[2 + 2 * k]] = 1
                batch[f"{kind}_labels"] = labels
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
    for kind in PAIR_KINDS:  # off by default: the heads are built only for a positive weight
        own.add_argument(f"--{kind}_dep_weight", type=float, default=0.0)
    mine, rest = own.parse_known_args()
    sys.argv = [sys.argv[0]] + rest
    SETTINGS["weights"] = {name: getattr(mine, f"{name}_weight") for name in LINE_HEADS}
    SETTINGS["pack"] = mine.pack
    SETTINGS["pair_weights"] = {kind: getattr(mine, f"{kind}_dep_weight") for kind in PAIR_KINDS
                                if getattr(mine, f"{kind}_dep_weight") > 0}
    if SETTINGS["pair_weights"] and mine.pack:
        sys.exit("the pairwise objectives need one program per sequence: drop --pack")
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
