# Claude review: codex/balance-tasks (T1, risk high)

VERDICT: APPROVE

Checked against agent-tasks/balance-tasks.md and PLAN.md Phase 2, quality control 1.

- Correctness: `_class_cap` binary-searches the largest per-class cap k with k / sum(min(size, k)) <= MAX_SHARE; the share is monotone in k, so the search is valid and keeps the most tasks. The cap is never relaxed: infeasible families (one class, or MAX_SHARE < 1/n) are dropped, warned and listed under `dropped`.
- Determinism: pooled tasks are sorted by (target, fact) before grouping; per-family RNG `"{seed}:balance:{family}"`; output independent of input file order. Without `--balance`, `generate` makes the same RNG calls as before (golden-file test 6).
- Integrity: gold answers, task text, `certain`, scoring and `tasks/*.jsonl` untouched; non-yes/no families pass through. Balancing is opt-in; `scripts/make_tasks.sh` defaults unchanged (comment only).
- minor (agree with Gemini 1): iterate `sorted(classes.items())` so the RNG draw order depends only on class labels.
- minor (agree with Gemini 2): give the decision entry the Context / Options considered / Decision / Reasons headings.
- note: within a class, sampling is uniform, so the certain-first preference of per-target selection is not kept after balancing. Acceptable (the spec asks for uniform sampling); the sidecar records only class counts, so the M2 data card should also report certain/uncertain counts after balancing.

## Round 2
VERDICT: APPROVE. Both minors fixed (sorted class order; decision headings). Tests 55 passed, 6 skipped.
