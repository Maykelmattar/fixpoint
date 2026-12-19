# Claude review: setup/multi-agent (Codex-written dashboard, drift rules, pre-registration check)

Scope: `scripts/dashboard/drift.py`, `scripts/fairness/check_preregistration.py`, the drift parts of `scripts/dashboard/build.py`, `tests/test_dashboard.py`, `tests/test_preregistration.py`, `docs/plan_index.yaml`, `docs/reproductions.yaml`. The scaffold written by Claude is reviewed by Codex and Gemini.

VERDICT: APPROVE

Findings, most severe first:

1. minor (fixed in 695c49a), `scripts/dashboard/build.py` PR snapshot: when an open PR's experiments could not be checked (fetch or parse error), the item was `info`, so a PR could hide a fairness problem behind a broken config. Now `amber`.
2. minor (fixed, Claude's own file), `configs/protected_data.yaml`: `tasks/eval.jsonl` matched only that exact relative path; an absolute or prefixed manifest entry slipped through. Now `**/tasks/eval.jsonl`.
3. minor, `.gitignore`: `dashboard/` also ignored `scripts/dashboard/` (Claude's bug, found by Codex). Now `/dashboard/`.
4. note, `check_preregistration.py`: fails closed (a missing ancestor, e.g. a shallow clone, is a violation); CI uses `fetch-depth: 0`. Same-commit registration and result is a violation, as specified. A result only in the working tree after a committed registration passes, as specified.
5. note, `drift.fairness`: `"test" in split` also flags names like `latest`; acceptable, it fails closed.
6. note, `docs/plan_index.yaml`: checked against PLAN.md: M0-M7 gates (only where PLAN.md gives one), K1 done, K2/K5 partial, K3/K4 todo, RQ1-RQ10, E0-E24 with the core set "E0 to E9, E14, E16, E17, E22 to E24", published reproduction numbers, tolerance rule, M3 decision point. Values PLAN.md does not give are `null` with a note, not invented.

Tests: all 14 acceptance tests present and not weakened, plus extra ones (parallel-branch registration, PR snapshot, decision point, protocol cutoff, stale narrative). `uv run pytest -q`: 44 passed, 6 skipped.

## Final (round 4, verified on the diff)
VERDICT: APPROVE
Codex round-4 items 1 to 7 implemented as decided, each with a regression test (118 passed). Training sources in
training/*.toml are now data-checked: rl.toml and local.toml show red "missing decontamination log", which is
accurate until Phase 2 decontamination. Gemini approved round 3 (39d6d3f). Remaining human action: the
`human-approved` label for configs/protected_data.yaml and configs/fairness_policy.yaml.
