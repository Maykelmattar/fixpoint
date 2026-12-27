Reviewed: 2436f23

Reviewer: a fresh Claude subagent (general-purpose), 2026-12-27. Two rounds: blocked at f8ef2aa, approved at 2436f23.

Round 1 (f8ef2aa): blocked on one integrity finding.
- `outcomes` checked that the four tasks were present, but not each comparison's seeds. A comparison with a lost run
  (for example one `pdbert` Devign seed) would still give a verdict. Amendment 4 says a missing decision-task run
  means the claim is not made, and E2 fixes seeds 42, 43 and 44 for every arm.
- Checked correct in that round:
  - every verdict against E2.md's "Decision rule", "What counts as a negative result" and Amendment 4, including
    the boundaries (exactly 3, exactly 2, loses 1 against 2);
  - beats and loses only when Holm-adjusted p < 0.05, strictly, over one comparison's four tasks;
  - the task set is `reveal`, not `reveal-full`;
  - nothing registered is left out: PrimeVul, execution estimation and `pdbert` against `mlm` are not decisions.

Fix (2436f23):
- Every task's arm a and arm b runs must carry exactly the seeds {42, 43, 44}, read with `compare.seed_of` from the
  `<model>-seed<seed>` folders `m1_encoders.py` writes. Anything else is refused. Leaving the comparison out gives
  null, which for `pdbert` is "the claim is not made".
- Nits taken: the output lists each task's runs; a comment notes that E2_negative is the same condition as the M3
  decision point; a test covers Δ = 0.
- Nit not taken: checking the arm names from paths, since the caller's layout is not fixed. The run lists in the
  output make a swap visible.

Round 2 (2436f23): approved; the blocker is resolved. One leftover nit, not taken: the docstring's `pdbert` sentence
is slightly redundant with the new paragraph, but it is not wrong.

421 passed, 25 skipped; ruff clean.
