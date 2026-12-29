---
id: llm-pilot
title: "The LLM pilot on one Colab A100: a one-GPU GRPO trainer and K4-llm Amendment 1"
milestone: M5
plan_sections: ["Before kickoff", "Compute and infrastructure", "Milestones and order of work"]
experiments: [E7]
agent: claude
risk: high
status: in_progress
blocked_reason: ""
created: 2026-12-29
done: ""
---
# Goal
Carry out option 1 of `docs/decisions/2026-12-29-llm-compute.md` ("Encoder + 1.7B pilot", the owner, 2026-12-29). K4-llm
runs on one GPU with a trainer that replaces prime-rl, registered by an amendment before its first run. Then the
owner runs it on Colab, and the result is analysed as K4-llm registers.

# Acceptance
- `scripts/llm/grpo_pilot.py` trains both arms and evaluates on CPU with a tiny model; unit tests cover the reward,
  the sampling and the shuffled answers.
- K4-llm Amendment 1 fixes the trainer, data, prompting and evaluation before any run.
- The Colab notebook checks the training sample's sha256 and uploads no weights.

# Progress
- 2026-12-29: trainer, job, notebook and Amendment 1 (PR llm-pilot).
  - CPU smoke with `trl-internal-testing/tiny-Qwen3ForCausalLM`, TRL 1.21.0: both arms, 2 updates of 8 rollouts. Also
    LoRA rank 8, then `eval` on 3 tasks from the merged checkpoint. Rewards are 0, as expected from a random model.
    The learning rate stays constant, and the resolved settings carry fp32 master weights and gradient checkpointing.
  - The training sample (40 tasks, seed 42, sha256 `2317422c…`) is the private Kaggle dataset `fixpoint-llm-pilot-train`.
  - Not yet run on a GPU: vLLM, bf16 and the A100's memory are first exercised by the Colab run itself.
- 2026-12-29: review round 1 fixes. The amendment now names the 500-line cutoff and the exact decontamination
  coverage. Evaluation runs in fp32, because a bf16 one would round 10 updates at 1e-6 away, and each row records
  its tokens, finish reason and answer tags. The job builds its environment with uv, uses one recorded model
  snapshot, logs step times to `job.log` and peak memory to `memory.json`, and may lower the micro-batch after an
  out-of-memory failure.
- 2026-12-29: the registered analysis, `scripts/llm/k4_analysis.py` (PR k4-analysis), before any run.
  - It applies K4-llm's metric, paired bootstrap, sign-flip tests with Holm's correction, and decision rule (pipeline
    failure, signal, inconclusive, no signal).
  - It counts differences within 1e-12 of zero as zero, since graded scores make equal means float noise. A reply that
    ends in a runtime error is a pipeline failure. The evaluation set is pinned by sha256.
  - Its diagnostics: per-family means, always-majority score, answer tags, failures (no answer parsed), truncation,
    tokens, per-item improvements, ties and regressions, GPU hours (the last attempt's only).
  - Tests use synthetic runs.
  - On `tasks/eval.jsonl` the always-majority score is 0.735, from the set's natural skew (reachability 0.98,
    runtime_error 0.96). It is a diagnostic only, and it bounds what a mean score alone shows.
