# Pointer targets and dependencies: a second encoder version, after E2

**Decision (project owner, 2026-12-24).** E2's four pretraining runs go ahead as registered, with six label families:
TRACED's three (variable kind, value type, abstract value), plus reachability, branch outcomes and runtime-check
status.

PLAN's pairwise objectives come in a second version, after E2's results. The encoder objectives list "Pointer
targets and dependencies as pairwise token classification (variable occurrence to candidate variable)". The data
decision of 2026-12-23 had already listed them under "Not yet".

**Why they are not in E2.**
- **A different head.** They label pairs of tokens. TRACED's trainer, reused unchanged so that only the signal
  differs, has only one-label-per-word heads. A pairwise head and its collator are new code.
- **Dependencies need new labels.** Our `dependencies` facts are function-level From/Inout. Token-level pairs need a
  program dependence graph, for example Frama-C's PDG plugin, over the corpus. That graph does not exist yet.
  Pointer targets are available from Eva.
- **Expected effect.** Pointers are 7.4% of the labeled variables in this corpus, so pointer targets are a sparse
  signal. Dependencies are the family with published transfer (PDBERT).
- **The same labels serve another arm.** Statement-level dependence labels are also what the PDBERT-style arm needs
  (`2026-12-19-k1-pdbert-arm.md`), so the graph is built once, for both.

**What this means for the claims.** E2 tests 6 of PLAN's 8 Fixpoint fact families. The paper reports E2 as that
version, and no E2 result is attributed to pointer targets or dependencies.

**Next.**
- Build statement-level dependence labels and pointer-target pairs over the encoder corpus (`agent-tasks/encoder-pairwise.md`).
- Add the pairwise head.
- Register the second version before its runs. It uses the same budget and layout and is compared against E2's
  `fixpoint` arm.
