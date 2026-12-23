Reviewed: 750afbe

Independent Claude reviewer, two rounds. Verdict: approve.

Round 1 (e13ab41) found five blocking problems, all fixed in 0bddd37:
1. **Contradicted K5.** Restored K5's 1,190 unpacked steps and its {2e-5, 5e-5} learning-rate grid, picked by a
   validation-loss rule per arm.
2. **Execution estimation not runnable as written.** It is now deferred to an approved amendment before its first
   run, and never dropped.
3. **New runs not listed.** Listed now: `traced` on PrimeVul and every arm on execution estimation.
4. **Statistics ambiguous.** Defined the bootstrap p-value, the Holm family (m = 4), PrimeVul as secondary, and
   the resampling unit (queries for MAP@R).
5. **Seed count left open.** The condition on `docs/power.md`, which does not exist, is removed.

Round 2: all five fixed. Its non-blocking note on the negative-result wording is applied in 750afbe.

Its other note was about padding. TRACED pads every batch to its longest sequence, never to 1,024. It led to a
collator fix on the p3 branch: attention padded with 0, labels with -100.

After the review, 6d79ec8 changed the batch layout to 4 x 2 x 128. A batch of 8 at 1,024 tokens does not fit a T4.
The p3 reviewer checked this change, and the effective batch stays at 1,024.

The owner delegated the approval on 2026-12-23: "dont wait for my approval judge it yourself or a different agent
and continue". So this PR merges on this review, without the `human-approved` label.
