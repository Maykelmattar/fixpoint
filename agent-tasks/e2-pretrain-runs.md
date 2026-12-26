---
id: e2-pretrain-runs
title: "E2's four pretraining runs on Kaggle T4 x2"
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
Run E2's four pretraining runs as registered (`docs/preregistration/E2.md`, "Fixed budget"), on Kaggle T4 x2 (free
quota): `fixpoint` and `mlm`, each at 2e-5 and 5e-5. The owner decided on 2026-12-24 that E2's pretraining goes to
Kaggle and Colab units go to other heavy training. Because E2 uses a single layout, every run is on Kaggle.

# Budget
- **Worst case:** the Kaggle 2-GPU probe of 2026-12-23 (`fixpoint-p3-probe`) used 1,024-token programs. Its 4
  steps took 61 s; TRACED steps at micro-batch 0, so that is 3 accumulation windows, about 20.3 s per step. A run
  is then at most about 6.7 h of training for 1,190 steps, inside the 12 h session limit.
- **Real lengths:** median 151 tokens, 1.8% cut. These make steps shorter. On the Colab A100, the probe at real
  lengths (2026-12-24, notebook output `fixpoint-p3-run-probe`) stepped at 0:01, 0:18, 0:36 and 0:54, about
  17.7 s per step. The worst-case A100 probe took 28.5 s per step (`agent-tasks/colab-real-probe.md`), so real
  lengths ran at about 0.62 of the worst case there.
- **Quota:** four runs at the worst case come to about 27 h of training. With per-session setup, each run's 12
  evaluations and the probe session, that is about 29 h of the 30 h weekly quota. Real lengths should leave more
  margin; the probe gives the figure (it did not: see Progress). Two run at once (Kaggle's limit).
- **Fine-tuning does not fit in the same week.** `MATRIX_CONFIG=configs/e2_finetune.yaml scripts/kaggle/plan.py`
  plans 3 sessions, about 25 h, so it takes the following week's quota. With the fourth pretraining run also in that
  week (see Progress), about 34 h against 30 h, so part of fine-tuning slips to a later week.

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

# Progress
- 2026-12-26: the quota had reset by 00:45 UTC (Saturday).
  - **Probe** (`fixpoint-p3-probe` version 4, rev 95242d4, real lengths, 2 × T4): status 0. The lr after optimizer
    steps 1 to 4 read 1.5e-5, 1.0e-5, 5.0e-6, 0. Peak GPU memory was 14,415 of 15,360 MiB.
  - **Step time.** The steps ended at 0:01, 0:28, 0:57 and 1:23: about 27.3 s per optimizer step over the 3
    accumulation windows. 1,190 steps is about 9.0 h, under 11 h, so the probe passes.
  - **Slower than the worst case.** Real lengths came out slower than the 2026-12-23 worst-case probe's 20.3 s per
    step, not faster as expected. The cause is not established; the runs use the measured figure.
  - **Quota.** About 9.2 h per run with setup and evaluations, so 4 runs come to about 37 h, more than the 30 h
    weekly quota. Three runs fit this week: the first pair, then one run of the second pair. The fourth waits for
    the next weekly reset (2027-01-02).
  - **Second pair:** only `fixpoint` at 5e-5 is pushed this week, once the first pair finishes. `mlm` at 5e-5 is not
    pushed before the 2027-01-02 reset: a run cut by the quota has no resume.
  - **First pair pushed:** `fixpoint-p3-fixpoint-2em5` and `fixpoint-p3-mlm-2em5`, rev 95242d4.
- 2026-12-26: **first pair done, both pass** (step 4's checks: status 0, 1190/1190 in `train.log`,
  `pytorch_model.bin` present). Outputs are in
  `~/Workspace/fixpoint-wt/gemini-p2-codenet-corpus/data/p3/e2-pretrain/<kernel>`, not committed.

  | Run | Training (tqdm average, evaluations included) | Session | eval_loss: first, best, last of 12 |
  |---|---|---|---|
  | `fixpoint-p3-fixpoint-2em5` | 9:23:52 (28.4 s/step) | 34,245 s (9.5 h) | 2.663, 1.142 (10), 1.150 |
  | `fixpoint-p3-mlm-2em5` | 9:35:59 (29.0 s/step) | 34,968 s (9.7 h) | 0.893, 0.232 (10), 0.234 |

  - The two eval_loss columns are not comparable. `fixpoint`'s loss sums MLM and the fact heads, and its MLM part
    ends at 0.365.
  - **Quota.** With the probe, this week has used about 19.3 h of 30 h.
  - **Third run.** `fixpoint-p3-fixpoint-5em5` was pushed when `fixpoint` finished, while `mlm` was still running
    (Kaggle allows two sessions at once). That changes the timing, not the quota.
    - It was pushed from rev 96401c0. The only changes since 95242d4 are these task notes and a review record, so the code is the same.
    - It needs about 9.6 h, leaving about 1 h of margin.
- 2026-12-26: **third run done, passes** (`fixpoint-p3-fixpoint-5em5`, rev 96401c0): status 0, 1190/1190, `pytorch_model.bin`
  present, 12 evaluations. Training 9:13:06 (27.9 s/step); session 33,566 s (9.3 h). eval_loss first, best, last:
  1.731, 0.891 (10), 0.904; its MLM part ends at 0.225.
  - **`fixpoint`'s rate: 5e-5** (`select_lr.py fixpoint`: final total eval_loss 0.904 at 5e-5 against 1.150 at 2e-5).
    Checkpoint sha256 `f5b273030632d0dc31cbf1387d01be756d433feeee2c4285a0e8e6a7d11ae226`. Set in
    `configs/e2_finetune.yaml`; `mlm`'s rate waits for `mlm` at 5e-5 after the 2027-01-02 reset.
  - **Quota.** This week has used about 28.6 h of 30 h.
  - **Code for `mlm` at 5e-5.** `scripts/p3/pretrain.py` changed on main after 96401c0 (PRs 72 and 73, the pairwise
    heads). Both reviews checked that without pair weights the model, its parameters, random state, batches and
    outputs equal the earlier code's, so a later rev runs the same `mlm` training. The kernel logs do not print the
    checked-out rev; the push records it.
