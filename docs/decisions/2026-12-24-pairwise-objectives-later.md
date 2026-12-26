# The fact families E2 leaves out: a second encoder version, after E2

**Decision (project owner, 2026-12-24).** E2's four pretraining runs go ahead as registered. The two `fixpoint` runs
train on six label sequences; the two `mlm` runs set every non-MLM weight to 0.
- Four of the six are PLAN's fact families: `value_range` (as the quantized abstract value), `reachability`,
  `branch` and `runtime_error`.
- The other two, variable kind and value type, come from the C types. They are kept from TRACED's recipe and are not
  among PLAN's families.

So E2 covers 4 of PLAN's 8 fact families. `dependencies`, `pointer_targets`, `local_safety` and `loop_bound` come in
a second version, after E2's results. The data decision of 2026-12-23 had already listed the pairwise objectives
under "Not yet".

The owner also asked (2026-12-24) that MOPSA's relational facts be considered for that version. Today MOPSA serves
only as a second prover for `runtime_error`. Its relational invariants, such as `i < n`, would be a new fact family.

**Why they are not in E2.**
- **`dependencies` and `pointer_targets` need a different head.** They label pairs of tokens. PLAN puts them this
  way: "Pointer targets and dependencies as pairwise token classification (variable occurrence to candidate
  variable)". TRACED's trainer, reused unchanged so that only the signal differs, has only one-label-per-word heads.
  A pairwise head and its collator are new code.
- **`dependencies` need new labels.** Our facts are function-level From/Inout. Token-level pairs need a program
  dependence graph over the corpus, for example Frama-C's PDG plugin, and that graph does not exist yet. Pointer
  targets are available from Eva's `address` facts.
- **`local_safety` has no facts in the corpus.** It asks whether a check holds for every caller of its function, and
  it needs WP + RTE. The CodeNet corpus was extracted with Eva only (`configs/p2_codenet.yaml`: `wp: false`), so the
  second version needs a WP run over the corpus first.
- **`loop_bound` has data but no label design.** It has 21,674 Phase 2 tasks, after the meaningful-question rules
  dropped 33,196 bounds that read off the loop header and 7,148 loops with no bound found
  (`data/p2/tasks/data_card.md`). It is the Loop plugin's estimate, so none of its answers is certain, and a count
  needs a quantized label design for the encoder.
- **MOPSA's relational facts** link pairs of variables, as dependencies do, and need the same pairwise head.

**What this means for the claims.** The paper reports E2 as Fixpoint with 4 of the 8 families. No E2 result is
attributed to `dependencies`, `pointer_targets`, `local_safety`, `loop_bound` or MOPSA's relational facts.

**The PDBERT-style arm is deferred with them.** It needs the same statement-level dependence labels
(`2026-12-19-k1-pdbert-arm.md`), so it is built and run with the second version. E2's claims do not include "beyond
dependencies" until it has run.

**Next** (`agent-tasks/encoder-pairwise.md`).
- Build and measure the missing families on the encoder corpus:
  - statement-level dependencies;
  - pointer-target pairs;
  - labels for `local_safety` and `loop_bound`, or a reason to leave them out;
  - MOPSA's relational facts.
- Add the pairwise head.
- Register the second version and the PDBERT-style arm before their runs, with E2's budget and layout. The second
  version is compared against E2's `fixpoint` arm.

**Update (2026-12-26).** The PDBERT-style arm is registered now, as E2 Amendment 4, before any fine-tuning result of
`fixpoint`, `mlm` or `pdbert`. Its runs keep the schedule above: with the second version, after E2's results. Its
comparisons are reported then, not in E2's report.
