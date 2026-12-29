Reviewed: e0a6dcac9f21390d9b128c295e64e2854759ce2a

Reviewer: a fresh Claude reviewer subagent (read-only), two rounds. It approves K4-llm Amendment 1 under the owner's
delegation of 2026-12-23; no `human-approved` label is added.

- Round 1 (cf1a8a6): BLOCK, two registration-accuracy findings.
  - B1: the rebuilt set's 500-line cutoff differed from K4-llm's 300 and was not named. It changes none of the 40
    prompts (the longest shows 142 lines).
  - B2: the decontamination wording overstated coverage. semver's and khash's sources were indexed only through their
    eval prompts.
  - Verified against TRL 1.21.0 with instrumented CPU smoke runs:
    - one update uses exactly 16 rollouts of 4 prompts, prompts are used once each in file order, and
      `num_iterations` is 1;
    - the reward receives the dataset columns, the JSON answers round-trip exactly, and `enable_thinking` reaches
      both training and evaluation;
    - fp32 master weights and a constant LR, and vLLM sleep mode works with colocate;
    - the LoRA merge path works;
    - the sample's sha256 reproduces, `shuffled_answers` equals the old `prepare_k4.shuffled`, and every number in
      the rebuild record matches, with bffb114 explaining the 4 `proved_by` changes;
    - the PLAN edits are accurate.
  - Non-blocking items N1 to N8: truncation not recorded, GPU hours, 40 GB memory, Colab environment, model snapshot,
    loss defaults, expected sensitivity at 1e-6 in bf16, and this record.
- Fix (e0a6dca):
  - B1 and B2 are fixed.
  - Evaluation runs in fp32, with the reason registered, since a bf16 evaluation would round 10 updates at 1e-6
    away.
  - Eval rows record tokens, finish reason and answer tags, and stamps go to `job.log`.
  - The job builds its environment with uv, uses one recorded model snapshot, and records the driver and
    `memory.json`.
  - The micro-batch may be lowered only after an out-of-memory failure.
  - The optimizer and loss defaults are named, and the expected-sensitivity paragraph is added.
- Round 2 (e0a6dca): APPROVE.
  - vLLM 0.35.0 runs float32 on A100 with highest matmul precision, so no TF32.
  - The CPU smoke of the new eval rows passes.
  - Open, not blocking: whether Colab's driver (torch 2.14 needs 580+) and Python headers (Triton) run the pinned
    stack. Either would fail at the v0 evaluation, costing only units.
  - The HF eval path labels an EOS exactly at the limit as "length"; the registered run uses vLLM.
