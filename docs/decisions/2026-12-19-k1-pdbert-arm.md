# K1: add a PDBERT-style arm to the encoder study

**Decision.** The encoder study (E2, E3) gets a fifth pretraining arm: same initialization (unixcoder-base-nine), same programs, same budget as Fixpoint-UniXcoder. Its objectives are:
- the same masked language modeling objective Fixpoint trains jointly (docs/PLAN.md, encoder objectives), so the arms differ only in the semantic objectives;
- statement-level control- and data-dependence prediction, as in PDBERT, with labels from a program dependence graph over the same programs (for example Frama-C's PDG plugin; the tool is fixed in M2 with a decision entry).

Our current From/Inout facts are function-level input/output dependencies (`frama_c/fixpoint_facts.ml`, fact `dependencies`) and cannot supply statement-level labels; they stay a Fixpoint fact family. This refines docs/PLAN.md's "PDBERT-style arm" line ("trained only on our dependency facts (From/Inout)"); the plan text is updated only with the human's approval.

**Why.** K1 found PDBERT (ICSE 2024) to be the closest prior work and the novelty threat: static dependency pretraining already transfers to vulnerability tasks (control-dependency F1 >99%, data-dependency F1 94%; docs/LITERATURE.md, confirmed numbers). Fixpoint's claim is that value ranges, reachability, alarms and proof status add something beyond dependencies; only a same-backbone, same-data dependency arm can show that.

**Fairness.** Rules 1, 4 and 6 apply unchanged: the arm differs from Fixpoint only in its semantic objectives (`allowed_differences: [stage_a.objective]`, MLM identical), shares the decontaminated corpus and the matched budget fixed by K5.

**What would change it.** If statement-level dependence coverage on the corpus is too low to build the objective at TRACED's budget (measured in M2), the matched arm is not run and the paper does not claim that Fixpoint adds value beyond dependencies. PDBERT's released checkpoint may still be evaluated through our harness, but only as a separate reference row, never as the matched arm: it differs in pretraining data and compute.
