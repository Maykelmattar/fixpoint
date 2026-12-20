---
id: m1-launcher-fixes
title: "M1 launcher: review round 2 fixes that missed PR 23"
milestone: M1
plan_sections: ["Phase 1: Reproducing the state of the art"]
experiments: [E2, E3]
agent: claude
risk: high
status: done
blocked_reason: ""
created: 2026-12-19
done: 2026-12-19
---
PR 23 merged before its round-2 fixes were committed (a failed copy step stopped the commit). This applies Gemini's
round-2 findings from reviews/codex__m1-encoder-matrix/gemini.md:
1. docs/cluster.md section 6 fetches `traced traced-full primevul`, so the reveal-full array elements have their data.
2. docs/cluster.md section 5 runs the K4 PrimeVul loop inside the `"${gpu[@]}"` srun allocation.
3. The four reveal-full diagnostic targets have `published: null`, keeping the paper's number in `note`, so the
   dashboard can never show a reproduction pass for a run that does not follow TRACED's protocol.
4. scripts/cluster/m1_encoders.py always records after a fresh run, so no stale result survives.
5. sampling_floor's return type is `float | None`.
It also commits the missing review files for PRs 22 and 23.
