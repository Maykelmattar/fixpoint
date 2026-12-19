# K1: add CoRe as a semantic-probe benchmark

**Decision.** CoRe (NeurIPS 2025 Datasets and Benchmarks; 12,553 human-verified static-analysis reasoning instances in C/C++, Java and Python) joins the evaluation as a semantic probe (docs/PLAN.md benchmarks table; docs/LITERATURE.md).

**Why.** It is a public, third-party test of exactly the reasoning Fixpoint trains for (dependencies, reachability, value reasoning), so a gain there is harder to attribute to our own task format. It also addresses the K1 risk that learned structure fades after fine-tuning: CoRe is evaluated after downstream fine-tuning too.

**Fairness and leakage.** CoRe items are benchmark test data: `configs/protected_data.yaml` protects them (CoRe directory and flat-file patterns); its source projects are checked in decontamination (M2). Only CoRe's C/C++ subset is in the core paper; Java and Python are extensions.

**What would change it.** If its C/C++ subset overlaps our training programs after decontamination, report on the non-overlapping part only and state the overlap.
