# docs/plan_index.yaml approved (setup checkpoint D)

## Context
`docs/plan_index.yaml` is the machine-readable form of docs/PLAN.md that the dashboard computes from. Codex drafted it from PLAN.md; Claude checked every milestone, check, research question, experiment, reproduction target, tolerance and decision point against PLAN.md and fixed the protected paths after review round 1. The human delegated the three open judgments to Claude on 2026-12-18 ("Do the judgment yourself").

## Options considered
1. K2 status: `partial` (PLAN.md says "K2 informed": the gdb approach is known) or `todo` (its output, a tracer validated on 100 programs, does not exist).
2. Reproduction targets PLAN.md gives no number for (CodeBERT, GraphCodeBERT, PrimeVul, leaderboard entries, CodeNet execution estimation): fill now from CodeXGLUE, TRACED and the papers, or leave `null` until M1.
3. Protected paths (changes need the `human-approved` label): narrower (only benchmark harnesses and splits) or the current list (harnesses, scorers including CRUXEval's taskset and verifier, `training/*.toml`, task splits, existing pre-registrations, `configs/protected_data.yaml`, `configs/fairness_policy.yaml`).

## Decision
1. K2 is `todo`, with the note that the gdb approach is chosen.
2. Unspecified targets stay `null` with their notes; M1 fills them, each value cited to its source and checked like K5.
3. The current protected-path list stays.

## Reasons
1. A check's status tracks its output, not its idea; `partial` would hide that the execution arms still have no tracer.
2. Numbers copied without checking the paper are how wrong baselines enter results tables (fairness rule 2); K5 already found disagreements inside one paper. The dashboard shows them as "no published value yet", which is true.
3. Every path on the list can change a score or a comparison; the label costs one click on a PR and the dashboard shows exactly which file triggered it. A narrower list would let scorer or protection-config edits through without the human.
