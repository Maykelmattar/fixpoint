---
id: colab-pretrain
title: "Pretraining on one Colab A100 (E2 Amendment 2), and Kaggle's new dataset mount path"
milestone: M3
plan_sections: ["Phase 3: Training objectives and recipe", "Compute and infrastructure"]
experiments: [E2, E25]
agent: claude
risk: medium
status: done
blocked_reason: ""
created: 2026-12-24
done: 2026-12-24
---
# Goal
Let the four E2 pretraining runs use the A100 in the owner's Colab plan with the same effective batch, registered
before any run; and fix the Kaggle jobs, which no longer find datasets after Kaggle moved their mount path.

# Acceptance
- E2 Amendment 2 reviewed; `GPUS=1` keeps 4 x 1 x 256; the notebook runs the job unchanged otherwise.
- the CPU smoke run of execution estimation finds its data.

# Result
- Merged as PR 51. The reviewer's two blocking findings were fixed before merge: the learning-rate schedule (0 at
  step 595 of 1,190 on two GPUs) and the Colab probe's silent exit at the dataset fallback.
- The Kaggle CPU smoke run of execution estimation at dda141d (kernel `fixpoint-exec-smoke`, version 4) found its
  data and finished with status 0: both tasks trained on 64 examples, scored test and majority baselines, and wrote
  64 test predictions each, which `scripts/p3/compare.py` reads back with the same scores.
