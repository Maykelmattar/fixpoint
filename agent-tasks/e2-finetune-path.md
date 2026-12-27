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
- **CPU smoke on Kaggle** (kernel `fixpoint-exec-e2-smoke` v1, 2026-12-24, rev 2ac196c, no GPU quota): status 0.
  - Inputs: `push_exec.sh` with `SMOKE=1`, `KERNEL_SOURCES=<user>/fixpoint-p3-probe` and model
    `fixpoint=/kaggle/input/**/p3/probe`.
  - The glob found the probe's pretrained checkpoint at Kaggle's newer mount path,
    `/kaggle/input/notebooks/<user>/fixpoint-p3-probe/p3/probe`.
  - `TracedModelForCoverage` and `TracedForValue` loaded it. Only the pretraining heads were unused, and only the
    new classifier started fresh.
  - Both tasks trained and wrote result.json: 64 examples per split, one epoch.
- **Decision rule as code** (2026-12-27, before any decision-task result): `scripts/p3/decide.py` takes
  `compare.py`'s outputs of `fixpoint` against `mlm`, `unixcoder`, `traced` and optionally `pdbert`, four per
  comparison. It applies Holm over each comparison's four tasks and reads off E2.md's "Decision rule" and Amendment
  4: beats, matches or loses per task, and E2, E3, the encoder criterion, the M3 decision point and "beyond
  dependencies". A comparison left out decides nothing that needs it; an incomplete one is refused.
  CPU tests: `tests/test_p3_decide.py`.
