Reviewed: 2fb8f07

Independent Claude reviewer (fresh subagent), three rounds; owner delegation of 2026-12-23 ("dont wait for my
approval judge it yourself or a different agent and continue"), so no `human-approved` label is added.

Round 1: request changes.
- B1: no per-example test predictions, so the paired bootstrap could not run. Fixed: test_predictions.jsonl.
- B2: programs with optimize pragmas give values that differ from the source's semantics (6 rows, 4 submissions).
  Fixed: relayout refuses them (counted as unsupported); the 5 affected test problems were rebuilt.
- Checked: about 1,100 value labels and 160 branch masks against an independent gdb tracer; word/sub-token
  alignment; Trainer 4.24 behaviour.
- Non-blocking applied: mkdir before tee, the 960-token code cut, a seeded train subset, counts written before rows,
  documentation of differences.

Round 2 (207cdcc): approve.

Round 3 (2fb8f07): approve.
- Stray-closer fix (2cf7281) changes only the case that looped forever; Amendment 1's problem-level bootstrap
  matches scripts/p3/compare.py.
- Every count and baseline recomputed from the data files.
- Merged files equal their per-problem files; each problem's rows come from one run, in the seeded order, within
  3 × cap tries; no overlap between train, test and valid; no optimize-pragma sources among about 1,200 sampled rows.
- The temp-quota interruption caused no false skips: three resumed and five pre-crash problems rebuilt from
  scratch are byte-identical.
- Non-blocking: two test problems share sample input and output with train problems (p00030/p00097;
  p02315/p02319/p02321), inherited from TRACED's split; reported with the results.
