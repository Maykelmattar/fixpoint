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
- **Kaggle plan from the 2027-01-02 reset** (written 2026-12-27). The owner's order is pretraining, then the M1
  seeds, then execution estimation.
  - **M1 runs E2 needs:** 12 of the 24 `unixcoder` and `traced` runs on the four decision tasks are missing. They
    are M1 indices 1, 2, 4, 5 (POJ-104, seeds 43 and 44), 13, 14, 16, 17 (Devign, seeds 43 and 44), 26, 29 (ReVeal,
    seed 44) and 37, 40 (D2A, seed 43). The other 12 are in `runs/m1`, each with its predictions.
    - They can run at today's main. Since the M1 sessions' commits (1a57be2, f54df5a), no file under
      `code-bench/benchmarks/traced`, `code-bench/third_party`, `code-bench/envs` or `configs/m1_encoders.yaml`
      has changed. The changes to `scripts/gpu/run.sh` and `scripts/kaggle/job.sh` only move logs and failure lists
      to the matrix's root. `m1_encoders.py`'s `MATRIX_CONFIG` support gives M1's models the same command as before
      (no `paths`, so the path is the model name).
    - One other file changed after f54df5a: `code-bench/scripts/setup_envs.sh` (dda141d). It only skips apex when
      there is no GPU, so a T4 session sets up the same environment.
  - **Week of 2027-01-02** (two sessions at once):
    1. `scripts/kaggle/push_pretrain.sh mlm 5e-5` right after the reset. It takes about 9.7 h, as `mlm` at 2e-5
       did (34,968 s); a run cut by the quota cannot resume.
    2. At the same time, `scripts/kaggle/push.sh m1-s3 "13 16 1 4 37 40 14 17"` (about 9.8 h), then
       `scripts/kaggle/push.sh m1-s4 "2 5 26 29"` (about 4.8 h). The indices come from `plan.py --done` with every
       other M1 index.
    3. With the about 6 h left: `select_lr.py mlm` and the PR that sets `mlm`'s rate. `fixpoint` has its rate, so
       its runs need not wait for `mlm`'s. A first `fixpoint` session is planned to fit what is left, with
       `MATRIX_CONFIG=configs/e2_finetune.yaml scripts/kaggle/plan.py --budget 5 --done <mlm's indices>`, so it is
       not cut by the quota. The default plan's `fixpoint` sessions (8.8 h and 8.0 h) would not fit.
  - **The following weeks:** the rest of E2's fine-tuning, then execution estimation.
    - Fine-tuning: plan with `MATRIX_CONFIG=configs/e2_finetune.yaml scripts/kaggle/plan.py --done <finished
      indices>`. All 24 runs come to three sessions, about 25 h; `fixpoint`'s 12 alone to two, about 17 h.
    - Each session is pushed with `MATRIX=configs/e2_finetune.yaml KERNEL_SOURCES="<user>/fixpoint-p3-fixpoint-5em5
      <user>/fixpoint-p3-mlm-<rate>" scripts/kaggle/push.sh e2-s<k> "<indices>"`. `<rate>` is `mlm`'s selected
      one, `2em5` or `5em5`.
    - Execution estimation: 4 arms × 2 tasks × 3 seeds (`scripts/kaggle/push_exec.sh`). Its time per run is not
      measured yet.
