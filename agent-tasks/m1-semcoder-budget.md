---
id: m1-semcoder-budget
title: "Confirm SemCoder's base model and training budget from its repository"
milestone: M1
plan_sections: ["Phase 1: Reproducing the state of the art", "Fairness rules for every decision"]
experiments: []
agent: gemini
risk: high
status: done
blocked_reason: ""
created: 2026-12-19
done: 2026-12-19
---
# Goal
docs/PLAN.md ("Still open") asks to confirm SemCoder's exact base model and training budget from its repository before
the same-base arm is fixed. docs/decisions/2026-12-19-k5-reference-facts.md records the paper's values: DeepSeek-Coder-6.7B-base,
93.4k samples (SemCoder-S 214.1k), 2 epochs, batch 512, context 2048.

# Work
Read the public SemCoder repository (github.com/ARiSE-Lab/SemCoder): training scripts, configs and README. Read pages only;
do not clone or download files. Record in a new entry docs/decisions/2026-12-19-m1-semcoder-budget.md:
- base model, dataset sizes, epochs, global batch (per-device x devices x accumulation), learning rate and schedule,
  max length, and the resulting optimizer steps;
- for every value: the exact file and line (or URL and line) it comes from, quoted verbatim, and whether it is
  confirmed, derived (show the arithmetic) or unresolved;
- any disagreement with the paper, quoting both.
Use the four sections Context, Options considered, Decision, Reasons. Change no other file except this spec's status.

# Acceptance
- Every number has a verbatim source quote; derived numbers show their arithmetic.
- `uv run pytest -q` still passes.
