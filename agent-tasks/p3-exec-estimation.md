---
id: p3-exec-estimation
title: "TRACED's static execution estimation task, regenerated, with its fine-tuning script and E2 Amendment 1"
milestone: M1
plan_sections: ["Phase 1: Reproducing the state of the art", "Phase 3: Training objectives and recipe"]
experiments: [E2, E3, E25]
agent: claude
risk: high
status: done
blocked_reason: ""
created: 2026-12-24
done: 2026-12-24
---
# Goal
PLAN's M1 row "Execution estimation": regenerate TRACED's branch-coverage and runtime-value task (Table 3), which
its release lacks, with the K2 tracer, and run it on every encoder arm (E2 Amendment 1).

# Work
scripts/p3/exec_data.py (data from TRACED's released problem split), scripts/p3/exec_finetune.py (TRACED's
heads and recipe), Kaggle job scripts, tracer additions (call numbers, declaration lines, gcov line counts), the
decision record and the amendment.

# Acceptance
- tests for the layout rewrite, labels, shadowing, braceless bodies, stray closers and refusals; ruff and pytest.
- rewrite equivalence on random pairs; labels cross-checked by an independent tracer; reviewer approval.
