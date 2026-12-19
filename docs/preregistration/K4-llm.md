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
