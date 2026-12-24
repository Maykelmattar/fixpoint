Reviewed: dda141d

Independent Claude reviewer (fresh subagent), three rounds; owner delegation of 2026-12-23, no `human-approved` label.

Round 1 (a67f8bb, b10c599, 5b2106f): request changes.
- B1: accelerate 0.14 stepped TRACED's prepared scheduler once per process at each optimizer step
  (split_batches=False), so on Kaggle T4 x2, the registered layout, the linear decay over 1,190 steps reached 0 at
  step 595 and half the budget trained at rate 0; on one GPU it decayed over all 1,190. The amendment's claim that
  the rest of the budget was unchanged was false. Fixed: `step_scheduler_with_optimizer=False` in
  SyncAtStepAccelerator (one scheduler step per optimizer step on any layout), the rate logged in train.log, and
  the amendment rewritten. No run had been made.
- B2: on Colab the dataset fallback `find /kaggle/input` failed under pipefail and the probe exited silently.
  Fixed: the fallback runs only on Kaggle, with `|| true`.
- Checked: 4 x 1 x 256 gives the same per-step mean loss as 4 x 2 x 128; single-process launch with native AMP;
  torch 1.12.1+cu113 supports the A100; output paths and saved files; dataset slugs; the push scripts now embed the
  job of the pushed commit (b10c599); the Kaggle API token path (5b2106f).
- Non-blocking applied: E25 tied to E2's layout; the notebook uploads only a finished run (status 0, model file)
  and versions an existing dataset; compute-unit estimate from the probe; the micro-batch and epoch-start
  differences described accurately.

Round 2 (7f6b86d, dda141d): approve.
- accelerate 0.14's `Accelerator.__init__` takes `step_scheduler_with_optimizer`, and with False the scheduler
  steps exactly once per call.
- dda141d (apex only where a GPU is present) is acceptable: GPU sessions are unchanged, and no CPU path needs apex.

After approval: the probe may run on any GPU but an H100 (it only checks the pipeline); real runs still assert an
A100. Prompted by Colab assigning an L4 when no A100 was free.
