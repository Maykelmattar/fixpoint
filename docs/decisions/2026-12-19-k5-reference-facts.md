# K5 reference facts: TRACED effective batch and steps; CodeI/O stage-2 steps

## Context

Kickoff check K5 (`docs/PLAN.md`, "Before kickoff" and "Fairness rules for every decision") fixes the published training budgets of our primary baselines before M2/M3 runs start, so the matched head-to-head budget for Fairness Rules 1 and 6 (experiments E2 and E3) is pinned in advance.

Two K5 items remained open after the initial literature pass (`docs/LITERATURE.md`):
1. **TRACED (ICSE 2024, arXiv:2306.07487):** effective batch size and total optimizer steps, which are omitted from the paper.
2. **CodeI/O (ICML 2025, arXiv:2502.07316):** stage-2 instruction-tuning step count, where the paper's stated sample count, batch size, step count, and epoch count disagree.

**Source access note.** All repository files under `code-bench/third_party/TRACED_ICSE_24/` were read directly from this checkout. Neither paper PDF is stored in this repository; passages from TRACED (`arXiv:2306.07487`) and CodeI/O (`arXiv:2502.07316`, Section 3.1 and Appendix E) were verified via web search against `arxiv.org` and cross-checked with `docs/LITERATURE.md`, not inspected page-by-page as local PDFs (so exact PDF page numbers are not claimed).

## Reference facts table

| Quantity | Value | How derived (formula) | Source | Status |
| --- | --- | --- | --- | --- |
| TRACED per-device train batch size | `8` (script default; published CLI value unconfirmed) | Direct default of `--per_device_train_batch_size` (not reported in paper or pretraining CLI command) | `code-bench/third_party/TRACED_ICSE_24/utils/parse_args.py:52-57` (paper omits batch size; `README.md` has no pretraining CLI command, though fine-tuning commands at `README.md:66,94` also use batch `8`) | unresolved |
| TRACED GPU count (`accelerator.num_processes`) | `2` | Direct | `code-bench/third_party/TRACED_ICSE_24/README.md:35`; TRACED paper (`arXiv:2306.07487`, 2 x 24 GB RTX 3090; `docs/LITERATURE.md:31,106`) | confirmed |
| TRACED gradient accumulation steps | `64` in the DeepSpeed config of `accelerate config`; the script argument `--gradient_accumulation_steps` (default `1`) is not published | DeepSpeed accumulates 64 micro-batches per update; the script's own accounting uses its argument (see the correction below) | `code-bench/third_party/TRACED_ICSE_24/README.md:32`; `utils/parse_args.py:78-83` | DeepSpeed value confirmed; script argument unresolved |
| TRACED max sequence length | `1,024` BPE tokens (`64` input values + `960` source) | Direct (`--max_seq_length` default `1024`, `--max_input_value_length` default `64`) | `code-bench/third_party/TRACED_ICSE_24/utils/parse_args.py:18-33`; TRACED paper (`arXiv:2306.07487`; `docs/LITERATURE.md:31,105`) | confirmed |
| TRACED pretraining epochs | `10` (paper; script CLI default is `3`) | Direct | TRACED paper (`arXiv:2306.07487`; `docs/LITERATURE.md:31,105`); overrides default `3` in `utils/parse_args.py:71` | confirmed |
| TRACED pretraining dataset size | `121,319` C execution traces (`1,805` CodeNet challenges, <= 200 traces/challenge; `95` held out) | Direct | TRACED paper (`arXiv:2306.07487`; `docs/LITERATURE.md:29,103-104`) | confirmed |
| **TRACED effective batch size** | **`1,024`** sequences (conditional on default per-device batch `8`) | `per_device_train_batch_size x GPUs x gradient_accumulation_steps = 8 x 2 x 64 = 1,024` | Formula: `code-bench/third_party/TRACED_ICSE_24/run_pretrain_traced.py:214`; inputs: `utils/parse_args.py:55` (`8`), `README.md:35` (`2`), `README.md:32` (`64`) | derived |
| **TRACED optimizer steps (unpacked)** | **`1,190`** steps (`119` steps/epoch; conditional on default per-device batch `8` and `121,319` unpacked traces) | `ceil(121,319 / 1,024) x 10 = ceil(118.4756) x 10 = 119 x 10 = 1,190` (exact dataloader path: `ceil(ceil(ceil(121,319 / 8) / 2) / 64) x 10 = ceil(ceil(15,165 / 2) / 64) x 10 = ceil(7,583 / 64) x 10 = 119 x 10 = 1,190`) | Formula: `code-bench/third_party/TRACED_ICSE_24/run_pretrain_traced.py:175-177,193-195`; inputs above (see caveats for packing in `utils/data_process_utils.py:86-118`) | derived |
| TRACED max token exposure (upper bound) | `<= 1,242,306,560` tokens (`~1.24B`) | `121,319 x 10 x 1,024 = 1,242,306,560` | Derived from dataset size, epochs, and max length above (`docs/LITERATURE.md:31,110`) | derived |
| CodeI/O stage-1 optimizer steps (context) | `3,438` steps (`~3,440` given 2-decimal rounding of `3.52M`) | `ceil(3,520,000 / 1,024) x 1 = ceil(3,437.5) = 3,438` (range `3,433`–`3,443` for `3.515M`–`3.525M`) | CodeI/O paper (`arXiv:2502.07316`, Appendix E: 1 epoch, batch size `1,024`, max length `4,096`; `docs/LITERATURE.md:53,124-125,127`) | derived |
| **CodeI/O stage-2 step count** | **`unresolved`** (`700` stated vs `3,458`–`3,459` implied by `1.18M` unpacked samples x `3` epochs @ batch `1,024`) | Conflicting values: `700 x 1,024 = 716,800` sequences (`716,800 / 3 = 238,933.3` seq/epoch, or `716,800 / 1,180,000 = 0.6075` epochs); conversely `ceil(3 x 1,180,000 / 1,024) = 3,458` steps (or `3 x ceil(1,180,000 / 1,024) = 3,459` steps), a `4.94x` gap | CodeI/O paper (`arXiv:2502.07316`): Section 3.1 ("Settings") quotes *"approximately 1.18M samples"*; Appendix E ("Training Hyper-parameters") quotes *"700 steps with the batch size of 1024 as well, corresponding to about 3 epochs of the entire instruction-tuning dataset"*; `docs/LITERATURE.md:53,126` | unresolved |
| **Matched budget for Fixpoint encoder head-to-head (Fairness Rules 1 & 6, E2/E3)** | **`1,190` steps**, **effective batch `1,024`**, **max length `1,024`**, **`10` epochs**, **`121,319` C-only CodeNet examples** (init `unixcoder-base-nine`) | Fixed from TRACED derived budget: `effective batch = per_device_batch x GPUs x grad_accum = 1,024`; `steps = ceil(121,319 / 1,024) x 10 = 119 x 10 = 1,190`; at most `1,242,306,560` (about 1.24B) tokens | `docs/PLAN.md` (Fairness Rules 1 & 6, K5); TRACED derived rows above | derived |

## Arithmetic verification and caveats

### 1. TRACED effective batch and optimizer steps

`run_pretrain_traced.py:214` computes effective batch size as:
```text
total_batch_size = per_device_train_batch_size * accelerator.num_processes * gradient_accumulation_steps
                 = 8 * 2 * 64
                 = 1,024
```

`run_pretrain_traced.py:175-177,193-195` computes total optimization steps after `accelerator.prepare(...)` shards the dataloader across `num_processes` GPUs:
```text
steps_per_epoch = ceil(121,319 / 1,024) = ceil(118.4755859375) = 119
total_steps     = 119 * 10 = 1,190

# Checking the exact DataLoader sharding path in run_pretrain_traced.py:
unsharded_batches = ceil(121,319 / 8) = 15,165
sharded_batches   = ceil(15,165 / 2)  = 7,583
steps_per_epoch   = ceil(7,583 / 64)  = ceil(118.484375) = 119
total_steps       = 119 * 10          = 1,190
```

Three code-level caveats must be kept visible:
1. **Per-device batch size is only confirmed as a script default.** `utils/parse_args.py:55` defaults `--per_device_train_batch_size` to `8`, and fine-tuning commands in `README.md:66,94` also use `8`, but the TRACED paper does not report batch size and `README.md` provides no `run_pretrain_traced.py` CLI command. If the published run overrode `--per_device_train_batch_size`, effective batch and steps scale proportionally (e.g., per-device `4` -> effective batch `512`, `ceil(121,319 / 512) x 10 = 2,370` steps; per-device `16` -> effective batch `2,048`, `ceil(121,319 / 2,048) x 10 = 600` steps).
2. **Sequence packing and empty-label filtering in TRACED's preprocessing.** `utils/data_process_utils.py:17-29` drops samples whose label sequences contain only `##`, and `utils/data_process_utils.py:86-118` concatenates consecutive samples into `block_size = args.max_seq_length` (`1,024`) blocks. If multiple short traces are packed per 1,024-token block, `len(train_dataset)` is smaller than `121,319` and TRACED's actual step count is proportionally lower than `1,190`. Because TRACED's preprocessed training dataset is not in this checkout, `1,190` steps (and `1.24B` tokens) is the unpacked upper bound.
3. **Accumulation boundary quirk in TRACED's training loop.** `run_pretrain_traced.py:279` triggers an optimizer update when `step % args.gradient_accumulation_steps == 0 or step == len(train_dataloader) - 1` (stepping on `step = 0` as well), while capping total updates at `args.max_train_steps` on line 293. This does not change `max_train_steps = 1,190`, and Fixpoint's own trainer should not replicate the `step == 0` off-by-one bug.

### 2. CodeI/O stage-2 step count (unresolved conflict)

The CodeI/O paper (`arXiv:2502.07316`) contains two mutually inconsistent statements about stage 2:
- **Section 3.1 ("Settings"):** *"Instruction Tuning Data: We utilize an in-house instruction-tuning dataset containing approximately 1.18M samples from different languages, encompassing a wide range of domains such as math, coding, writing, and more."*
- **Appendix E ("Training Hyper-parameters"):** *"In the second stage, we train for 700 steps with the batch size of 1024 as well, corresponding to about 3 epochs of the entire instruction-tuning dataset."*

Checking the arithmetic:
- `700 steps x 1,024 batch size = 716,800` sequences total.
- Dividing `716,800` by `3 epochs` implies `238,933.3` sequences per epoch (`~239K`), which is `4.94x` smaller than `1.18M` (`1,180,000 / 238,933.3 = 4.9386`).
- Dividing `716,800` by `1,180,000` unpacked samples gives `0.6075` epochs (`~0.61` epochs), not `3` epochs.
- Conversely, `3` epochs of `1,180,000` unpacked samples at batch size `1,024` requires `ceil(3 x 1,180,000 / 1,024) = ceil(3,457.03125) = 3,458` steps (or `3 x ceil(1,180,000 / 1,024) = 3 x 1,153 = 3,459` steps).

A plausible explanation is sequence packing up to `max_seq_length = 4,096` (~5 short instruction samples packed per 4,096-token sequence: `1.18M / 5 ~ 236K` packed sequences -> `3 x 236K / 1,024 ~ 691 ~ 700` steps), or a reporting error in either the sample count or step/epoch count. Neither the in-house dataset nor the stage-2 training script is released, so the conflict cannot be resolved from public sources and remains marked **`unresolved`**.

## Options considered

1. **Leave the TRACED encoder budget open until contacting TRACED's authors.** Avoids assuming `--per_device_train_batch_size 8`, but blocks fixing E2/E3 configs and pre-registrations on an external response that may never arrive.
2. **Adopt the derived TRACED budget (`1,024` effective batch, `1,190` steps, `10` epochs, `1,024` max length, `121,319` unpacked examples) as the fixed matched budget for all Fixpoint encoder arms, with caveats documented.** Every Fixpoint-trained arm in E2/E3 (UniXcoder + MLM, PDBERT-style, Fixpoint-UniXcoder, optional re-run TRACED-on-our-corpus, and E14 combined) shares the exact same budget (Fairness Rule 1), and the total examples, epochs, sequence length, and derived effective batch/steps match TRACED as closely as public artifacts permit (Fairness Rule 6).
3. **For CodeI/O stage 2, guess either `700` steps or `3,458` steps as a budget target.** Rejected: guessing would introduce an unverified number into a fairness comparison, and CodeI/O's stage-2 data (`1.18M` in-house samples) is proprietary and unreleased anyway.

## Decision

1. **Fix the encoder head-to-head matched budget (E2/E3, Fairness Rules 1 & 6)** across every encoder pretraining arm initialized from `unixcoder-base-nine`:
   - **Corpus:** C-only Project CodeNet, **`121,319`** training examples (unpacked, no variable-ratio packing across arms; larger corpora are evaluated separately in E12).
   - **Effective batch size:** **`1,024`** sequences (matched on any GPU setup by choosing `per_device_batch x GPUs x gradient_accumulation = 1,024`, e.g., `8 x 2 x 64`, `8 x 1 x 128`, or `4 x 1 x 256`).
   - **Epochs:** **`10`**.
   - **Optimizer steps:** **`1,190`** (`119` steps/epoch).
   - **Maximum sequence length:** **`1,024`** tokens (at most `1,242,306,560` (about 1.24B) tokens total).
   - **Optimization baseline:** AdamW (`run_pretrain_traced.py:171`), linear LR decay (`parse_args.py:93`), `num_warmup_steps = 0` (`parse_args.py:98`), LR grid `{2e-5, 5e-5}` chosen by fixed validation rule (Fairness Rule 8), identical mixed precision across all arms.
2. **Keep CodeI/O stage-2 step count `unresolved`.** Same-base LLM comparisons against CodeI/O evaluate CodeI/O's released checkpoints through our harness while fixing an identical, self-contained training budget across all Fixpoint-trained LLM arms and matched controls (Format control, Execution control, Fixpoint SFT/RL), without claiming to replicate CodeI/O's unreleased stage-2 budget.

## Reasons

- Fairness Rule 1 requires all arms we train in one comparison to be strictly matched; fixing `1,024` effective batch and `1,190` steps over `121,319` unpacked examples guarantees zero budget ambiguity between UniXcoder + MLM, PDBERT-style, Fixpoint-UniXcoder, and the combined arm.
- Fairness Rule 6 requires matching TRACED's pretraining corpus size and recipe as closely as public evidence supports; `8 x 2 x 64 = 1,024` and `1,190` steps come directly from TRACED's own `parse_args.py`, `README.md`, and `run_pretrain_traced.py`, with the two remaining uncertainties (unconfirmed CLI override of default `8`, and packing reduction) explicitly logged rather than hidden.
- Marking CodeI/O stage-2 steps `unresolved` with verbatim quotes avoids propagating an internal paper contradiction into Fixpoint's LLM experiment configs.

## Correction after review (Codex, round 1)

This section supersedes the rows and statements above where they differ.

- **Gradient accumulation 64 is DeepSpeed's, not the script's.** TRACED's `accelerate config` (README.md:20-36) enables DeepSpeed ZeRO-2 with gradient accumulation 64. The script's own `--gradient_accumulation_steps` defaults to 1 (`utils/parse_args.py`), and the published command line is not available. If it was left at 1, DeepSpeed still accumulates 64 micro-batches per optimizer update, but the script's bookkeeping (`run_pretrain_traced.py:193-195, 214`) reports a batch of 16 and counts `ceil(7,583 / 1) x 10 = 75,830` micro-steps. The script argument is therefore **unresolved**.
- **What is derived, under one stated assumption.** If DeepSpeed's accumulation of 64 applied (the configured setup), the effective batch was `8 x 2 x 64 = 1,024` sequences and 10 epochs over 121,319 unpacked traces take about `ceil(7,583 / 64) x 10 = 1,190` optimizer updates. Status: **derived (assumed)**, not confirmed. The 1,190 count assumes partial accumulation is flushed at each epoch boundary (`119` updates per epoch); continuous accumulation over `75,830` micro-batches gives `1,184` complete updates, or `1,185` with a final flush. Fixpoint fixes `1,190` as its own budget regardless.
- **Decision unchanged, now explicitly an assumption.** Fixpoint's matched encoder budget is fixed at effective batch 1,024, 1,190 optimizer steps, 10 epochs, max length 1,024, 121,319 C-only CodeNet examples. It is chosen to match TRACED's data exposure (10 epochs over the same number of examples) under the configured DeepSpeed accumulation. All Fixpoint encoder arms use exactly this budget (fairness rule 1), so the assumption cannot favor any arm; it only affects how closely we match TRACED (rule 6), which the paper states.
- **Token cap.** The upper bound is exactly 1,242,306,560 tokens (121,319 x 10 x 1,024); "about 1.24B" is a rounding, not a cap.
