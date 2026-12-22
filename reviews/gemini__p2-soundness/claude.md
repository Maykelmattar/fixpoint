Reviewed: ca817688d984cd2645c2d9ea07bf47cc9edd9758

Verdict: approve (implementer self-review: Claude wrote this task because Gemini's quota is exhausted).
Independent Gemini review: PENDING, to be dispatched after the quota resets; findings go to a follow-up PR.

Checked:
- Soundness argument: line-entry snapshot vs union of before facts when every real statement on the line has
  one; complete-line rule for multi-line statements; for-header test shows the single-fact rule would be wrong.
- Non-comparable observations are counted by reason and never added to passed.
- Fact fields checked against real Frama-C 32.1 Eva output (local build), not only hand-written fixtures.
- Full suite 329 passed, ruff clean.
