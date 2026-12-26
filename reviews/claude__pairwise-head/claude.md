Reviewed: c3eda82

Reviewer: a fresh Claude subagent (general-purpose), 2026-12-26. Verdict: no blocking finding.

Verified independently:
- With the dependence weights at 0, the branch matches origin/main's `pretrain.py` exactly. Checked on 10 real C
  programs, some with entry variables, at max_seq_length 64 and 512:
  - `process()` output, packed and unpacked;
  - parameter names and values under one seed;
  - the collator batch, MLM masking included;
  - forward outputs and gradients;
  - the RNG state afterwards;
  - `main()`'s argv and SETTINGS for the `mlm` arm's job arguments.
- `pair_features` was rebuilt a second way, from the fast tokenizer's offset_mapping, and matches at lengths 40, 64
  and 1024: entry prefix, special tokens, truncation, renumbering, dropped pairs and self pairs.
- HF datasets 2.6.1: the same batched map as TRACED (num_proc None and 2) keeps both pair columns as
  Sequence(int64), also for batches with no pairs or no lines. The DataLoader, collator and forward/backward work.
- Collator and loss: label size consistent with `pool_lines`; diagonal and absent lines masked; zero-loss path with
  gradients; every built head used on each forward, so DDP is fine. Under bf16 autocast on CPU, the losses are close
  to fp32.
- `PairHead` equals `nn.Bilinear` numerically, and `dependence_fields` matches `pdg_probe.py`'s counting.

Nits, applied after c3eda82:
- 1: the docstring now gives the loss average over the batch's pairs of distinct lines as a deviation from PDBERT,
  and says one line can merge several statements (nit 6).
- 2: `pool_lines` normalizes before the product, so fp16 cannot overflow.
- 3: the zero-loss path is an empty sum, so never NaN.
- 5: the card's counts are noted as taken before truncation.
- Nit 4 (both label matrices built when one head is on) left as is.

After these changes, the 7 traced-env tests pass, and the no-pairs equivalence with origin/main still holds: same
keys, parameters, random state and outputs.
