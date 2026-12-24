---
id: e2-pretrain-runs
title: "E2's four pretraining runs on Kaggle T4 x2"
milestone: M3
plan_sections: ["Phase 3: Training objectives and recipe"]
experiments: [E2]
agent: claude
risk: medium
status: blocked
blocked_reason: "Kaggle's weekly GPU quota is used up until its weekly reset (around the weekend)"
created: 2026-12-24
done: ""
---
# Goal
Run E2's four pretraining runs as registered (`docs/preregistration/E2.md`, "Fixed budget"), on Kaggle T4 x2 (free
quota): `fixpoint` and `mlm`, each at 2e-5 and 5e-5. The owner decided on 2026-12-24 that E2's pretraining goes to
Kaggle and Colab units go to other heavy training. Because E2 uses a single layout, every run is on Kaggle.

# Budget
- The Kaggle 2-GPU probe of 2026-12-23 (`fixpoint-p3-probe`) used worst-case 1,024-token programs. Its 4 steps took
  61 s, about 20 s per step: at most about 6.6 h for 1,190 steps, inside the 12 h session limit.
- Real lengths (median 151 tokens, 1.8% cut) make steps shorter. On the A100 they were 0.62 of the worst case.
- Four runs therefore need at most about 27 h of the 30 h weekly quota. Two run at once (Kaggle's limit).

# Steps (run from the main checkout at origin/main)
1. **Probe, 2 GPUs, real lengths.** It checks the schedule fix on 2 GPUs and measures the step time.

       PROBE=1 PROBE_LENGTHS="$(cat ~/Workspace/fixpoint-wt/gemini-p2-codenet-corpus/data/p3/encoder/probe_lengths.txt)" \
         scripts/kaggle/push_pretrain.sh fixpoint 2e-5

   The lengths are UniXcoder token counts of every 50th training program (2,234 programs).
   Pass, read from `kaggle kernels output <user>/fixpoint-p3-probe`:
   - status 0;
   - the `lr after optimizer step` lines read 1.5e-5, 1.0e-5, 5.0e-6, 0 for steps 1 to 4;
   - seconds per step × 1,190 is under 11 h.
2. **First pair:**

       scripts/kaggle/push_pretrain.sh fixpoint 2e-5
       scripts/kaggle/push_pretrain.sh mlm 2e-5

3. **Second pair,** once the first has finished:

       scripts/kaggle/push_pretrain.sh fixpoint 5e-5
       scripts/kaggle/push_pretrain.sh mlm 5e-5

   The kernels are `fixpoint-p3-<arm>-<rate with - as m>`, for example `fixpoint-p3-fixpoint-2em5`.
4. **Check each run.** Fetch its output (`kaggle kernels output <user>/<kernel> -p <dir>`, about 500 MB) and check:
   - status 0;
   - 1190/1190 in `train.log`;
   - `pytorch_model.bin` present.
   A cut run is rerun from the start (no resume).
5. **Select:** `uv run python scripts/p3/select_lr.py <arm> <dir at 2e-5> <dir at 5e-5>` for each arm. A PR then
   sets `lr` in `configs/e2_finetune.yaml`.
6. **Fine-tune** (`agent-tasks/e2-finetune-path.md`). Plan the sessions with
   `MATRIX_CONFIG=configs/e2_finetune.yaml scripts/kaggle/plan.py`, then run
   `MATRIX=configs/e2_finetune.yaml KERNEL_SOURCES="<user>/<chosen kernels>" scripts/kaggle/push.sh e2-s<k> "<indices>"`.
   Execution estimation is run with `push_exec.sh`, giving each model as `name=glob`.
