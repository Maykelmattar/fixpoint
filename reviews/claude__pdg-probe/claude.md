Reviewed: 2fdf2dc5857f2f629d3006b0a787331fdf107263

Independent Claude reviewer (fresh subagent), two rounds.

- Round 1 (8d08e9d): request changes.
  - The plugin listed CIL loop-body Block statements as dependency targets: 542 of 4,478 control pairs were spurious. The record had misdiagnosed this as a loop-test location problem.
  - The *_inputs counts did not mean what the header said.
  - The coverage sentence overclaimed.
- Round 2 (2fdf2dc): approve.
  - Blocks and nodes without a statement are dropped, and the inputs fields are removed.
  - The probe rerun matches an independent rerun: ctrl 3,936, 54.4%, median 6.
  - The record is corrected.
- Trivial (fixed after): the progress note said 0.25 s; it now gives the median, 0.26 s.
