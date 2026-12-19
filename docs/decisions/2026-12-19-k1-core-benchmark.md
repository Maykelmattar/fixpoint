# K1: add CoRe as a semantic-probe benchmark

**Decision.** CoRe (NeurIPS 2025 Datasets and Benchmarks; 12,553 human-verified static-analysis reasoning instances in C/C++, Java and Python) joins the evaluation as a semantic probe (docs/PLAN.md benchmarks table; docs/LITERATURE.md).

**Why.** It is a public, third-party test of data-dependency, control-dependency and information-flow questions (docs/LITERATURE.md), the dependency part of what Fixpoint trains, so a gain there is harder to attribute to our own task format. It does not test value ranges, reachability or proof status; a CoRe gain is read only as evidence about dependency reasoning (and is exactly where the PDBERT-style arm is the critical comparison). It also addresses the K1 risk that learned structure fades after fine-tuning: CoRe is evaluated after downstream fine-tuning too.

**Fairness and leakage.** CoRe items are benchmark test data: `configs/protected_data.yaml` protects them (CoRe directory and flat-file patterns); its source projects are checked in decontamination (M2). Only CoRe's C/C++ subset is in the core paper; Java and Python are extensions.

**What would change it.** The evaluation split is never changed. If CoRe's C/C++ items or their source projects overlap our training programs, the overlapping projects and near-duplicates are removed from training and logged before any run (fairness rule 5). If an overlap is found after training, the affected runs are invalidated and retrained on the cleaned corpus against the unchanged CoRe split.
