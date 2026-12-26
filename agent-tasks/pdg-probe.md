---
id: pdg-probe
title: "Dependence labels: Frama-C PDG plugin and a 200-program coverage probe"
milestone: M3
plan_sections: ["Phase 3: Training objectives and recipe"]
experiments: [E2]
agent: claude
risk: low
status: done
blocked_reason: ""
created: 2026-12-24
done: 2026-12-24
---
# Goal
This is the first step of `encoder-pairwise`: a sound dependence tool and the measured coverage of its labels on
the corpus (`docs/decisions/2026-12-24-pdg-probe.md`).

# Acceptance
- `frama_c/pdg/fixpoint_pdg.ml` builds (`cd frama_c && dune build ./pdg/fixpoint_pdg.cmxs`) and dumps
  dependencies.
- `scripts/p3/pdg_probe.py` measures coverage and cost on a sample.
- The open problems of the label definition are recorded.
