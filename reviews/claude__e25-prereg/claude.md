Reviewed: f3e2c30

Independent Claude reviewer (fresh subagent), two rounds. The project owner delegated pre-registration approval on
2026-12-23 ("dont wait for my approval judge it yourself or a different agent and continue"); no `human-approved`
label is added.

Round 1 (0d45002): request changes.
- B1: the non-inferiority margin came from TRACED's published gain only; our regenerated task's gain may be
  smaller, so the margin could pass a model that lost all execution skill. Fixed: a quarter of the smaller of the
  published and reproduced gains, and "not testable" when the reproduced gain is 0 or below.
- B2: example-level bootstrap is too narrow (up to 80 correlated examples per problem), which favours the
  non-inferiority claim. Fixed: resample the 169 test problems; bound is the 2.5th percentile of Δ* over seed means.
  The same change was made to E2's Amendment 1.
- B3: no rule for "beats traced-mlm but not traced". Fixed: "improves TRACED" also needs beating `traced` on 3 of 4,
  with its own negative-result wording.
- Checkpoint loading verified by reading key shapes: encoder, MLM, var-type and value-type heads load;
  abs_value_cls (17 vs 16) and the line heads start fresh; `--ignore_mismatched_sizes` reaches TRACED's parser.
- Non-blocking items applied: control comparisons reported, unrounded margins, published numbers shown, SHA-256
  pinned and checked in the job, rate-confound sentence, reported-only metrics, INIT in the log line.

Round 2 (f3e2c30): approve. Optional wording (testable-metric negative rule, order of runs) applied afterwards.

After approval: the reviewer's third optional note (keep the 169 in step with Amendment 1's counts) applied in
1a20ade. The built test split has examples for 153 of its 169 problems, so the bootstrap resamples those 153.
