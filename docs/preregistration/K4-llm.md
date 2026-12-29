# K4 LLM pilot

## Experiment id and title

K4-llm — First balanced static-facts RL updates on Qwen3-1.7B

## Date committed

Drafted 2026-12-19. Pending human approval in the PR and a first commit.
Record the actual date with the registration commit.
First run of any arm: after this file is committed

## Hypothesis

K4 asks whether any signal appears and whether the RL pipeline holds at pilot scale.
This probes RQ1, “Does training on static facts improve code understanding over the same model with matched controls?”
The PLAN prediction is “Yes on all-or-some-executions tasks, for both the encoder and the LLM”.
We expect held-out reward to improve over both initialization and shuffled supervision.

## Arms and control

- `fixpoint` receives the static-facts reward against the analyzer answer.
- `shuffled` uses a seeded within-family permutation of the training answers as reward targets.
  Preserve task IDs, prompt order, family counts and answer frequencies. Leave analyzer outputs and evaluation untouched.
- Record the initial policy v0 of each run as its before-training reference.

## Fixed budget

Both runs use the same frozen `Qwen/Qwen3-1.7B` snapshot, prime-rl `a566e5d8e`, one trainer GPU
and one vLLM GPU of the same type, the pinned image precision defaults and optimizer at 1e-6.
Use all tasks retained from one frozen decontaminated training manifest by `fixpoint tasks` with
50 per target and family, 300-line context cutoff, `--balance 0.6` pooled over targets.
Record the manifest, count, removed items, balance report and hashes before training.
Run 10 updates, batch 16 rollouts, groups of four (40 prompt groups), sequence length 8,192,
1,024 completion tokens, training temperature 1 and top-p 1. Evaluation is greedy with temperature 0,
top-p 1 and the same length limits. Only the training reward target changes.

## Seeds

42 for task generation, permutation and train source shuffle. Four samples per training prompt,
n=1 per evaluation prompt per policy. The launcher exposes no global RL seed. Keep its defaults
identical and record resolved settings. GPU sampling may vary.

## Primary metric and benchmark split

Mean `fixpoint.scoring.score` per item (0 to 1) on the full, naturally distributed static-facts
`tasks/eval.jsonl` at the registration commit (564 tasks from 2048, semver and khash).
Evaluate at v0 and v10 against original answers. Pair by task ID. Record per-family means,
always-majority scores, answer-tag rate, truncation, failures and GPU hours as diagnostics.

## Selection rule

Use the final step 10 policy only. The static-facts eval split is for the fixed before/after
diagnostic. No hyperparameter search, threshold tuning or benchmark test selection.

## Statistical test

For final Fixpoint minus final shuffled and final Fixpoint minus its own v0, bootstrap paired task IDs
10,000 times (seed 42), reporting percentile 95% intervals for mean differences.
Use two-sided paired sign-flip tests (10,000 draws, seed 42, plus-one correction) with Holm correction
across the two comparisons. Reward is graded, so McNemar does not apply. Interpret as item-level
diagnostics given shared projects and a single training run.

## Decision rule

Require ten completed updates and evaluation of every ID without dispatch or runtime errors at v0
and v10 for both arms. A pilot signal requires both primary point differences strictly above zero.
Intervals containing zero remain inconclusive. The pilot makes no cross-model claim.

## What counts as a negative result

Either difference at or below zero means no signal. Report ties, regressions and both starting scores.
Report incomplete runs as pipeline failures separately. If neither K4 pilot shows a signal,
revisit objective granularity and task families before full runs.

## Task class

All eight static-facts families are `all-or-some-executions` under PLAN RQ1.

## Deviations

## Amendment 1: one-GPU trainer, CodeNet prompts, non-thinking mode (2026-12-29)

No K4-llm run has started (`docs/plan_index.yaml`, K4). The owner chose the LLM pilot on one Colab A100 on
2026-12-29 (`docs/decisions/2026-12-29-llm-compute.md`, option 1), and prime-rl needs two GPUs. This amendment is
registered before the first run. The owner delegated approvals on 2026-12-23 ("dont wait for my approval judge it
yourself or a different agent and continue"), so an independent Claude reviewer approves it, and no `human-approved`
label is added (`reviews/claude__llm-pilot/claude.md`). Everything not named here stands as registered.

- **Trainer:** `scripts/llm/grpo_pilot.py` at the commit that merges this amendment, run by
  `scripts/colab/llm_pilot_job.sh` from `notebooks/colab_llm_pilot.ipynb`.
  - TRL 1.21.0 `GRPOTrainer`, with vLLM 0.35.0 in the same process (`vllm_mode="colocate"`, released while the
    trainer steps).
  - One Colab A100 (40 or 80 GB) for both arms. Full fine-tuning: fp32 master weights, bf16 autocast, gradient
    checkpointing, micro-batches of 4 rollouts.
  - **Out of memory:** after an out-of-memory failure, and only then, the run is repeated from the start with
    micro-batches of 2, then 1 (`MICRO_BATCH` in the notebook). An update still uses all 16 rollouts, and `dapo`
    normalizes over the whole accumulated batch, so the update is the same.
  - **Model:** one `Qwen/Qwen3-1.7B` snapshot for every step, its revision recorded in `provenance.txt`.
  - **Environment:** TRL and vLLM are pinned as above; everything else as resolved, in `versions.txt`.
  - This replaces prime-rl `a566e5d8e`, "one trainer GPU and one vLLM GPU", and the prime-rl overlays in
    `experiments/K4-llm/`, which no run uses.
- **Optimizer and loss:** AdamW (TRL's default, `adamw_torch_fused`) at 1e-6, constant, no warmup, gradient norm
  clipped at 1.0. The loss is TRL's default, the same for both arms, and differs from prime-rl's:
  - `loss_type` `dapo`, `beta` 0 (no KL term), clipping `epsilon` 0.2;
  - rewards scaled within each group, one pass over each batch;
  - TRL's truncated importance-sampling correction for the vLLM rollouts (`vllm_importance_sampling_correction`).
  - The resolved settings are written to each arm's `settings.json`.
- **Budget:** unchanged.
  - 10 updates of 16 rollouts, in 4 groups of 4. That is 40 prompt groups, each prompt used once, in one fixed
    order (no reshuffling).
  - 1,024 completion tokens, training temperature 1 and top-p 1.
  - TRL has no separate sequence limit. The longest training prompt has 8,890 characters, well under 8,192 tokens.
- **Training prompts:** these replace `fixpoint tasks` over `configs/k4/facts.txt`, for which no decontamination
  record exists. They are a seeded uniform sample, seed 42 (`grpo_pilot.py sample`), of 40 tasks from the rebuilt
  CodeNet question set (`data/p2/tasks-v2`, `docs/decisions/2026-12-25-loop-bound-type-bounds.md`).
  - That set is built by `scripts/p2/build_tasks.py` over the decontaminated manifest `data/p2/decontam/kept.jsonl`
    (sha256 `5a864a59…`). Its decontamination log, `data/p2/decontam/decontamination.log`, checked it against:
    - the encoder benchmarks, PrimeVul and CRUXEval-X C++;
    - the static-facts evaluation: `tasks/eval.jsonl` and 2048's source. semver's and khash's sources were not
      found, so those two were indexed only through their evaluation prompts.
    - It also excluded TRACED's execution-estimation problems by problem id.
  - It already has the balance at 0.6 and the 50-per-family cap.
  - **Context cutoff:** that set was built with a 500-line cutoff (`--max-lines 500`), not K4-llm's 300. This changes
    none of the 40 prompts: the longest shows 142 lines, so no prompt comes from a file of 300 to 500 lines.
  - The sample is 20 `value_range`, 19 `runtime_error` and 1 `dependencies` task.
  - sha256 `2317422c2f068c504fdcddf710f40d0750e6b264ebea4bf02253680795f0b335`, in the private Kaggle dataset
    `fixpoint-llm-pilot-train`. The job checks the hash before training.
- **Shuffled arm:** `fixpoint.tasks.shuffled_answers`, seed 42, over the 40 tasks. It is the permutation
  `scripts/cluster/prepare_k4.py` registered, moved into the package.
- **Prompting:** Qwen3's non-thinking mode (`enable_thinking=False`), in training and evaluation alike. At 1,024
  completion tokens, thinking replies would mostly be cut: on the static-facts baseline, 30 of 100 thinking episodes
  reached even 4,096 tokens (PLAN, "Current state").
- **Evaluation:** greedy, through vLLM in fp32, at 1,024 tokens, on `tasks/eval.jsonl`, scored with
  `fixpoint.scoring.score`.
  - **Why fp32:** 10 updates at 1e-6 move a weight by at most about 1e-5. That is below bf16's resolution for all but
    the smallest weights, so a bf16 evaluation would round most of the training away.
  - **Rows:** each row records the reply, its token count and finish reason (truncation), whether it has answer tags
    (`tagged_answer`, the answer-tag rate) and its score. `job.log` records each step's time (GPU hours).
  - v0 is evaluated once and serves as both arms' initial policy, since both start from the same weights.
  - Each arm's v10 is evaluated once after its tenth update.
  - The primary metric, statistical test, decision rule and negative result are unchanged.
- **Not registered:** `grpo_pilot.py`'s LoRA and Unsloth options (`--lora`, `--unsloth`). K4-llm uses neither.
- **Expected sensitivity:** both properties below make a null or inconclusive result likely, and the report names
  them.
  - Training sees the weights through bf16 (autocast and the bf16 vLLM rollouts), so 10 updates at 1e-6 change the
    policy little.
  - In the `shuffled` arm, 16 of the 40 targets keep their true answer. Permuting yes/no answers within a family
    leaves many in place, and the one `dependencies` task is its own family.
  - The run also measures what option 1's pilot needs priced: generation throughput, step time and peak memory on
    the A100 (`job.log`, `log_history.json`, each arm's `memory.json`) (`docs/decisions/2026-12-29-llm-compute.md` asks for this before a larger LLM run is registered).
