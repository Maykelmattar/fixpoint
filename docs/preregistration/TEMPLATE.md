# Experiment Pre-Registration Template

## Experiment id and title
State the experiment ID (e.g., `E2`) and concise title matching `docs/PLAN.md`.

## Date committed
Record the `YYYY-MM-DD` date this pre-registration is committed, strictly before the experiment's first run (`docs/PLAN.md` fairness rule 7); CI (`scripts/fairness/check_preregistration.py`) checks git history as the mechanical backstop requiring this commit to precede any result file under `experiments/<E-id>/results/`.
First run of any arm: after this file is committed

## Hypothesis
State the hypothesis together with the research question (`RQ#`) and its pre-registered prediction copied from `docs/PLAN.md`.

## Arms and control
List every arm and the matched control, stating explicitly what differs (only the training signal) and what stays identical.

## Fixed budget
Specify the shared base checkpoint, training steps or token budget, training data size, compute setup, and decoding settings held constant across all arms.

## Seeds
List the exact random seeds (and sample count `n` for LLM sampling benchmarks) run for every arm.

## Primary metric and benchmark split
Name the primary evaluation metric, benchmark version, and exact official test split for each benchmark in this experiment.

## Selection rule
Specify the validation split and rule fixed in advance for choosing checkpoints, hyperparameters, and decision thresholds (never the test set).

## Statistical test
Specify the statistical comparison method: paired bootstrap confidence intervals over benchmark items, Holm correction across comparisons in a table, and McNemar's test for paired classification where `docs/PLAN.md` specifies it.

## Decision rule
State the quantitative criterion that determines whether the hypothesis is supported or triggers a planned branch/action (such as a milestone gate).

## What counts as a negative result
Define the exact outcome (e.g., confidence interval includes zero or Fixpoint fails to beat the matched control) that will be reported as a null or negative result.

## Task class
Classify each evaluated benchmark as `all-or-some-executions` or `input-specific`, matching `docs/preregistration/task-classes.md`.

## Deviations
Leave empty at registration time; a committed pre-registration is amended only through a PR the human approves (label `human-approved`), with a `docs/decisions/` entry; post-hoc analyses are labeled **exploratory**.
