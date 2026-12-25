Reviewed: 42f65ef

Independent Claude reviewer (a fresh subagent), two rounds.

Round 1 (at 9759700): CHANGES REQUESTED.
- Blocking: the Outcome said the instalments were sized for `bf16`, but four seed-123456 runs (about 192 units)
  exceed the balance (189 before the probe). Fixed: three of the four fit; the fourth waits for the 2027-01-04 grant.
- Nits: state the 40 GB probe as a departure and who accepted it; `tf32` would likely have fit on 80 GB; the 3.4 h
  cost argument was outside the rule; say what happens on an 80 GB card (about 65 units); the setup time is an
  estimate; a short line. All applied.
- Checked correct: every probe number against probe-bf16.json, probe-failed.txt, provenance.txt and train.log
  (a real CUDA out-of-memory error for `tf32`), the rule's application and the arithmetic.

Round 2 (at 42f65ef): APPROVE, no blocking findings. The reviewer accepts the disclosed departure.
- Optional nit applied after review: "the instalments were sized to fit at `bf16`'s price, while `tf32`'s is
  unmeasured" instead of "only fit at `bf16`'s price".
