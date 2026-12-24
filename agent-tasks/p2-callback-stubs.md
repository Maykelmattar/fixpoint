---
id: p2-callback-stubs
title: "Phase 2: analysable qsort/bsearch models for Eva, and extraction hardening before the final run"
milestone: M2
plan_sections: ["Phase 2: Static-fact data at scale"]
experiments: [E1]
agent: claude
risk: high
status: done
blocked_reason: ""
created: 2026-12-22
done: 2026-12-22
---
# Goal
The E1 pilot (1,115 executed CodeNet programs) found real soundness violations, all from qsort comparators:
Frama-C's libc specifies qsort/bsearch in ACSL only, so Eva reports comparators as never called and their lines
dead. Fix the analysis configuration (docs/PLAN.md: libc stubs) before the final extraction, and apply the minor
findings of the PR #36 review.

# Work
1. frama_c/libc/fixpoint_qsort.c, fixpoint_bsearch.c (analysable qsort, bsearch); a `library:` key in target specs (analysed, not
   mined); configs/p2_codenet.yaml `callback_stubs`, added per program that calls them and does not define them.
2. extract_codenet.py: refuse specs from another config, record the plugin hash, survive a dead worker;
   cli.py writes summary.json atomically; codenet_corpus.py does not cache compile timeouts.

# Acceptance
- tests: stub selection (calls, own definitions, comments, literals); spec library loading; with real Frama-C and
  gdb, a qsort program's comparator is analysed and passes the soundness check, and fails without the stubs.
- ruff and pytest pass.
