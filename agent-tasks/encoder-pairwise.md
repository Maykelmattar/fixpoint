---
id: encoder-pairwise
title: "Pairwise encoder objectives: statement-level dependencies and pointer targets"
milestone: M3
plan_sections: ["Phase 3: Training objectives and recipe"]
experiments: [E2]
agent: claude
risk: medium
status: todo
blocked_reason: ""
created: 2026-12-24
done: ""
---
# Goal
The second encoder version (`docs/decisions/2026-12-24-pairwise-objectives-later.md`) adds PLAN's pairwise token
objectives:
- **Dependencies:** statement-level control and data dependence from a program dependence graph (for example
  Frama-C's PDG plugin) over the encoder corpus.
- **Pointer targets:** from Eva.

The same dependence labels also feed the PDBERT-style arm (`docs/decisions/2026-12-19-k1-pdbert-arm.md`).

# Acceptance
- A decision fixes the dependence tool and its label definition, with coverage measured on a sample.
- The labels are built for the corpus, and coverage and class counts are recorded.
- A pairwise head and collator are added to `scripts/p3/pretrain.py`, with CPU tests.
- The second version is registered before any of its runs.
