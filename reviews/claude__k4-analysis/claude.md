Reviewed: 56581736379174bb02fce09ba6f9b4e2bbf529ac

Reviewer: a fresh Claude reviewer subagent (read-only), two rounds.

- **Round 1 (4d876b7): BLOCK.**
  - B1: a tie between graded scores came out as "inconclusive" instead of "no signal". Equal means from different
    per-item scores give a float-noise delta (about 1e-19) of either sign, and the exact `<= 0` test missed it.
  - Non-blocking:
    - N2: no failures diagnostic, and runtime-error finishes were not flagged.
    - N3: no tie or regression counts.
    - N4: no diagnostics on a pipeline failure.
    - N5: GPU hours cover only the last attempt.
    - N6: the eval set was not pinned.
    - N7: some branches were untested.
- **Round 2 (5658173): APPROVE.**
  - B1 is fixed with a 1e-12 tolerance on the deltas and the lower bound. The new graded-tie test fails on the old
    script and passes now, and the reviewer's probe returns "no signal".
  - N2 to N7 are addressed. The eval set is pinned to sha256 c904c59d…, the copy at registration commit 07c4de0.
  - Tests: 11 for this PR, 438 in the full suite.
