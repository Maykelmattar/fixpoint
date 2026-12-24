---
id: e2-finetune-path
title: "E2 after pretraining: learning-rate selection and fine-tuning from the pretraining outputs"
milestone: M3
plan_sections: ["Phase 3: Training objectives and recipe"]
experiments: [E2]
agent: claude
risk: medium
status: in_progress
blocked_reason: ""
created: 2026-12-24
done: ""
---
# Goal
Have everything that follows E2's four pretraining runs ready before they start.
- `scripts/p3/select_lr.py`: E2's selection rule. For each arm, the rate with the lower final validation loss of
  its own objective (total for `fixpoint`, MLM for `mlm`), ties to 2e-5. Unfinished runs are refused.
- `configs/e2_finetune.yaml`: E2's fine-tuning matrix. It has the two arms on POJ-104, Devign, ReVeal and D2A at
  seeds 42 to 44, run by `scripts/cluster/m1_encoders.py` with `MATRIX_CONFIG`. It refuses to run until a PR sets each
  arm's selected rate.
- The Kaggle scripts mount the pretraining kernels' outputs as kernel sources (`KERNEL_SOURCES`) and find the one
  checkpoint that matches. This holds for the TRACED tasks and for execution estimation (`name=glob` models).

# Checks
- The checkpoint pretrain.py saves (`FixpointModel`) stores its encoder under `roberta.*`: 198 of its 215 tensors.
  That is the prefix of TRACED's fine-tuning classes (`TracedForCls`, `TracedForEncoder`, `TracedModelForCoverage`,
  `TracedForValue`), so fine-tuning starts from the pretrained encoder. The rest are the pretraining heads, which
  fine-tuning drops. Checked on the Kaggle probe's output (2026-12-23).
- `push.sh` no longer stops when the kaggle CLI is missing. Its `collaborator` fallback was never reached under
  `pipefail`.
