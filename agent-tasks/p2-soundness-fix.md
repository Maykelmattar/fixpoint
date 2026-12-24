---
id: p2-soundness-fix
title: "Phase 2: fixes from the independent review of the soundness check (PR #33)"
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
Fix the findings of the independent review of PR #33 (src/fixpoint/soundness.py, scripts/p2/soundness.py) before the
E1 run: correct Eva facts must never be reported as violations.

# Work
1. Blocking: double tolerance below Eva's 12-significant-digit printing; make the tolerance purely relative.
2. Blocking: runs with undefined behavior that Eva assumes away (uninitialized reads, overflow) produce violations
   of correct facts; separate violations that follow an executed non-valid, non-dead Eva alarm (`possible_ub`).
3. Minor: resume reuses results checked against older facts; aggregation includes leftovers; float precision with
   one observation; NULL+offset and garbled pointer values; rows without output.txt.

# Acceptance
- tests for each fix; the reviewer's counterexamples (real Frama-C facts) give no violations; ruff and pytest pass.
