Reviewed: 34d5f2b

Reviewer: a fresh Claude subagent (general-purpose), 2026-12-26. It was the approver of E2 Amendment 4 under the
owner's delegation of 2026-12-23. Three rounds; approved at 34d5f2b. No `human-approved` label, because no human
reviewed it.

Round 1 (aec4392 + 7ca8f91): changes requested, with three blocking findings, all wording in Amendment 4.
- **B1.** "Results at this commit" left out results that existed: M1's `unixcoder` and `traced` rows, which E2 reuses,
  and the finished pretraining runs with their losses. All are now listed.
- **B2.** "Can only favour it" was unsupported. PDBERT tuned 5 and 20 on its own pretraining validation set, with
  identifier-level data pairs and another loss normalization. The text now calls them PDBERT's published coefficients,
  fixed in advance and not tuned here, with a different effective scale. `pdbert`'s final MLM loss is reported next
  to the other arms'.
- **B3.** The schedule had to be reconciled with the owner's decision of 2026-12-24, which defers the arm.
- **Verified in round 1:**
  - PDBERT's Eq. 10 coefficients (a1 = 5, a2 = 20, a3 = 1).
  - The fairness matching: files and order, masks after PR 73, budget, layout, seed and selection.
  - The launcher: weights, argument names, data set, probe fields, and `select_lr`'s total loss, which is TRACED's
    `outputs[0]`.
  - `pair_coverage.py`'s use of training's filter and truncation, which gives 0.852 on the probe.
  - The compute figures, and the notebook JSON.
- **Nits applied:**
  - the coverage tool's prefix is 64;
  - the coverage wording is "programs the filter keeps", with "at least 512";
  - `INIT=traced` is refused for `pdbert`;
  - the notebook comment is updated;
  - the hours are 9.3 to 9.7;
  - a sentence says what a win means;
  - a missing decision-task run means no claim.
- **Nits answered:**
  - validation F1 is computed from the checkpoint afterwards;
  - the row check is a script in the data-build PR;
  - one nit (a duplicated line) was withdrawn as the reviewer's error.

Round 2 (1af08b5): changes requested, two text findings.
- The new schedule, after E2's results, contradicted the rule that runs missing "when E2 is reported" block the
  claim. The arm is now reported on its own, when its runs finish with the second version, and the missing-run rule
  is tied to that report.
- "Before any E2 result" was false. It is now "before any fine-tuning result of `fixpoint`, `mlm` or `pdbert`" in E2.md,
  the decision update and the progress line.

Round 3 (34d5f2b): approved. Still required before the first `pdbert` run, as the amendment states: the corpus
coverage on the rebuilt `fixpoint-p3-encoder-deps` files, and the row-by-row check against `fixpoint-p3-encoder`.
