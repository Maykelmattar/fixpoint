# K1: add a PDBERT-style arm to the encoder study

**Decision.** The encoder study (E2, E3) gets a fifth pretraining arm: same initialization (unixcoder-base-nine), same programs, same budget as Fixpoint-UniXcoder, trained only on our dependency facts (Frama-C From/Inout) as control- and data-dependence objectives (docs/PLAN.md, "PDBERT-style arm").

**Why.** K1 found PDBERT (ICSE 2024) to be the closest prior work and the novelty threat: static dependency pretraining already transfers to vulnerability tasks (control-dependency F1 >99%, data-dependency F1 94%; docs/LITERATURE.md, confirmed numbers). Fixpoint's claim is that value ranges, reachability, alarms and proof status add something beyond dependencies; only a same-backbone, same-data dependency arm can show that.

**Fairness.** Rules 1, 4 and 6 apply unchanged: the arm differs from Fixpoint only in the training signal (`allowed_differences: [stage_a.objective]`), shares the decontaminated corpus and the matched budget fixed by K5.

**What would change it.** If From/Inout coverage on the corpus is too low to build the objective at TRACED's budget (measured in M2), the matched arm is not run and the paper does not claim that Fixpoint adds value beyond dependencies. PDBERT's released checkpoint may still be evaluated through our harness, but only as a separate reference row, never as the matched arm: it differs in pretraining data and compute.
