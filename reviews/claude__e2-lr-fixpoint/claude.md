Reviewed: 0bf6220

Reviewer: a fresh Claude subagent (general-purpose), 2026-12-26. Verdict: approved, no blocking finding.

Verified independently:
- **Selection.** Re-running `select_lr.py fixpoint` gives 1.1495 at 2e-5 and 0.9042 at 5e-5, so it picks 5e-5. The
  rule matches E2's "Selection rule": total loss, last evaluation, ties to 2e-5, and unfinished or NaN runs refused.
- **Both train.log files:**
  - one "Total optimization steps = 1190", 12 evaluations and 1190/1190, with no step beyond;
  - no NaN or overflow;
  - 4 per device x 2 x 128 on 2 x Tesla T4, fp16.
- **Learning rate.** It decays as 5e-5·(1 − s/1190), to about 0 at step 1,190.
- **Kernel log.** It ends `done status=0`.
- **Same code.** The diff from 95242d4 to 96401c0 touches only notes. No file under `scripts/` changed before the
  run started.
- **The note's figures.** They match the files: 9:13:06, 27.89 s/it, 33,566 s, 1.731/0.891/0.904, MLM 0.225. The
  sha256 was recomputed and matches.
- **The rate in the config.** `"5e-5"` resolves to `.../p3/fixpoint-lr5e-5` only: not E25's `traced-fixpoint-lr5e-5`,
  and two mounted copies are refused. The updated test is sound and catches an unquoted float.
- **Quota.** 19.3 h + 9.32 h is about 28.6 h.

Nits:
- The best-evaluation index is now written as the epoch (10), as in the table: applied.
- Code drift for `mlm` at 5e-5: noted in the progress line. PRs 72 and 73 leave the arms without pair weights
  unchanged.
- The kernel logs do not print the rev: left; the push records it.
- On Kaggle, the config test would fail if the checkpoint were mounted: left, because tests do not run there.
