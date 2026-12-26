Reviewed: b295865

Independent Claude reviewer (a fresh subagent), two rounds.

Round 1 (d3198c4): changes needed, three blocking findings, all fixed in b295865:
- The full-corpus cost was wrong by about 3.6 times. It is now about 16 million CPU-seconds, 188 CPU-days, or about
  94 days at 2 jobs.
- The join silently kept the last row of a repeated check. It now counts each check once, at its weakest status for
  either tool, and also reports WP's rows, the unit `fixpoint.tasks` uses. Results were recomputed with `--rejoin`
  from the saved reports, and a unit test covers the merge.
- WP `unknown` was presented as "not safe for every caller". It is now "Eva proves it, WP does not", which is either
  context dependence or WP's weakness: 680 of 1,268 goals timed out, and 105 of the 156 such checks are in `main`.
  The recommendation was reworded to match.
- Nits applied: the 47 unmatched Eva checks are all `initialization`; per-program figures are upper bounds; the eval
  check covers 44 of the 92 `local_safety` tasks.

Round 2 (b295865): approve once one table row is fixed. The row "Eva not valid, WP valid or partial: 28" mixed in 14
checks that Eva has as `valid_under_hypotheses` and WP only as partial. It is split as the reviewer gave it:
- `unknown` / valid or partial: 14 (3 valid, 11 partial);
- `valid_under_hypotheses` / partial: 14.

The reviewer re-verified every other number against the saved reports.
