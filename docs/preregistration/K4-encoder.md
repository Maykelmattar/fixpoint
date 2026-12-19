# K4 encoder pilot

## Experiment id and title

K4-encoder — Reduced-corpus UniXcoder transfer to ReVeal and PrimeVul

## Date committed

Drafted 2026-12-19. Pending human approval in the PR and a first commit.
Record the actual date with the registration commit.
First run of any arm: after this file is committed

## Hypothesis

K4 asks whether any signal appears and whether the training and evaluation pipelines hold at pilot scale.
This probes RQ1, “Does training on static facts improve code understanding over the same model with matched controls?”
The PLAN prediction is “Yes on all-or-some-executions tasks, for both the encoder and the LLM”.
We expect a positive point difference on at least one of the two vulnerability tasks.

## Arms and control

- `fixpoint` adds cross-entropy for Eva statement reachability at the first token of the queried line to masked language modeling (MLM), with weight 1.
- `mlm` runs the same computation with reachability weight 0.
- Fine-tune the untouched initialization separately as a before-training reference. Only the two continued-pretraining arms form the matched comparison.

## Fixed budget

Use the same frozen `microsoft/unixcoder-base-nine` snapshot, one GPU of the same type, FP32, AdamW
at constant 2e-5 with PyTorch 1.12.1 defaults, 64 updates of four examples, up to 512 tokens, MLM probability 0.15.
Take 128 true and 128 false reachability questions without replacement from the frozen decontaminated
K4 training pool (see [runbook](../cluster.md)). Sample true then false, shuffle together, use one pass.
Remove line numbers and questions, center the code window on the queried line and shift at file boundaries.
Identical IDs, order, masking procedure and hardware for both arms. No generative decoding.

For each initialization, start a separate fine-tune per benchmark on that benchmark's own training split.
Use the unchanged TRACED ReVeal recipe (batch 8, 512 tokens, five epochs, 8e-6, FP16, 5% warmup,
validation every 100 steps). For PrimeVul use the authors' UniXcoder fine-tuning recipe on the
full chronological train split, identical for all three initializations. Freeze the release, runner revision,
model snapshot, input hashes and resolved settings before running. The PrimeVul runner is a prerequisite.

## Seeds

42 only for sampling, pretraining and fine-tuning. K4 is a one-seed pilot, separate from E2.

## Primary metric and benchmark split

- ReVeal positive-class F1 on the full released test split, TRACED release `ICSE_2024_release_20231110`,
  harness commit `d55bd229a1e62d490af9bea2de97017fc8931f52`. Use the existing CodeXGLUE scorer.
- PrimeVul (ICSE 2025 authors' release), pairwise accuracy on the first 100 complete vulnerable/patched
  pairs in the official chronological paired test split, ordered by first occurrence in release order.
  Keep both members together and freeze the IDs once for all arms. Use the authors' pairing and scorer.
  This pilot subset cannot establish reproduction of the full benchmark.

## Selection rule

Use the final pretraining checkpoint with hyperparameters fixed above. For ReVeal use the harness's
best F1 on its stratified 2,268-row validation carve-out (seed 42), argmax predictions.
For PrimeVul use the official chronological validation split and authors' validation rule and threshold.
No selection by test performance.

## Statistical test

Report Fixpoint minus MLM and Fixpoint minus the reproduced starting point. For each, use 10,000 paired
bootstrap resamples (seed 42) of functions for F1 and whole pairs for pairwise accuracy, recomputing
the metric, with percentile 95% intervals. Use exact two-sided McNemar tests on paired correctness
(functions or whole pairs), Holm-adjusted across the four tests. These tests describe item uncertainty only.

## Decision rule

Pipeline success requires both 64-step checkpoints, matched task IDs and complete predictions and scores
for all initializations on both splits. On a complete run, a strictly positive Fixpoint minus MLM point
difference on either primary metric is a pilot signal. Report intervals crossing zero as inconclusive.
A single seed cannot support a transfer claim.

## What counts as a negative result

No signal if both differences against MLM are zero or negative. Record ties, losses, failures and missing
runs separately. If neither pilot shows a signal, revisit objective granularity and families before scaling.
Report GPU hours, majority baselines and all seed-42 scores, with published and reproduced numbers where
comparable. Keep unverified reproductions out of results tables.

## Task class

ReVeal and PrimeVul are both `all-or-some-executions` under PLAN RQ1.

## Deviations
