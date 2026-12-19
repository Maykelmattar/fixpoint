# AGENTS.md: shared instructions for every coding agent

## Project
Fixpoint trains code models on facts from sound static analyzers (Frama-C Eva, WP, RTE, From/Inout, Loop, Nonterm; MOPSA) and tests whether this improves code understanding, against execution-aware training (TRACED, SemCoder, CodeI/O, CWM). Plan: docs/PLAN.md (authoritative). Literature: docs/LITERATURE.md. Benchmarks: code-bench/ (run every benchmark the way its authors do).

## Fairness rules (summary; docs/PLAN.md is authoritative)
1. Arms in one comparison differ only in the training signal: same base, steps or tokens, data size, compute, decoding. scripts/fairness/check_group.py enforces this.
2. A baseline enters a results table only after our harness reproduces its published number within tolerance.
3. Report published, reproduced, after-Fixpoint and after-control numbers; measure gains against the reproduction and the control.
4. Benchmark test data never enters any training data. A benchmark's train split is used only for its own fine-tuning step, identically for every arm. Every training dataset has a decontamination log.
5. Every experiment is pre-registered in docs/preregistration/<E-id>.md (committed before its first result). Anything decided after seeing results is labeled exploratory.
6. Checkpoints and hyperparameters are chosen by a validation rule fixed in advance. Never select on test sets.
7. All arms and seeds are reported, including null and negative results.
8. Every methodological decision is written to docs/decisions/ with alternatives and reasons.

## Soundness rules for facts
- Facts come only from analyzer output; never edit, infer or "fix" a fact by hand.
- Analyzer versions and settings are recorded with every facts.jsonl.
- Keep the certain flag and the proved_by field exactly as the analyzers give them.

## Roles (designed to keep Claude usage low)
- Claude Code: orchestrator. Writes task specs with acceptance tests, owns architecture, interfaces and AGENTS.md, gives the final review on high-risk changes, implements only tasks marked agent: claude.
- Codex: no longer available (2026-12-19); `CODEX_AVAILABLE=0` in configs/agents.env makes the scripts refuse it.
- Gemini (run through the Antigravity CLI, `agy`): default implementer; first-pass reviewer of every change it did not write; whole-repo audit at milestone ends.
- The human: decides, merges, runs anything on the cluster, owns credentials.

## Risk levels (set in each task's front matter)
- risk: high = anything that can change a fact, a label, a score or a comparison: src/fixpoint/ (facts, tasks, scoring, values, extraction), frama_c/, environments/static_facts/, scripts/make_tasks.sh, decontamination code, code-bench/benchmarks/ and code-bench/approach/ scorers, training/*.toml, experiments/*/ configs and group.yaml, scripts/fairness/, docs/preregistration/, results tables in READMEs and reports. Reviewed by the other non-Claude agent, then by Claude (Gemini's work: by Claude; Claude's work: by Gemini, while Codex is unavailable).
- risk: low = everything else (agent scripts, dashboard UI, docs other than preregistrations and decisions, refactors without behavior change). Reviewed by the other non-Claude agent only (Claude reviews Gemini's work while Codex is unavailable), and by Claude if reviewers disagree or CI fails twice.
- Unknown risk counts as high.

## Workflow
- One task = one spec in agent-tasks/<slug>.md = one branch <agent>/<slug> = one git worktree.
- Specs are test-first: Claude writes the acceptance tests (or exact assertions) in the spec; the implementer must make them pass without weakening them. Changing an acceptance test needs Claude's approval.
- Before opening a pull request: uv run ruff check . and uv run pytest -q must pass.
- Every pull request is reviewed by risk level (scripts/agents/review.sh). Reports go to reviews/.
- Disagreements are settled by tests, not debate. Design questions go to the human.
- Speed with correctness: at most two review rounds per PR. Blockers and majors (correctness, fairness, leakage, scoring) must be fixed; minors never block and are fixed only when cheap. Every merged change has tests that pin its behavior.

## Never
- Use API keys or usage-billed credits. Agents run only on the human's subscriptions (ChatGPT for Codex, Google AI Pro for agy, the Claude app session for Claude); when a quota runs out, work waits.
- Commit to main, merge, force-push, or rewrite shared history.
- Modify the OSCS checkout, run jobs on the cluster, or kill other processes on the GPU.
- Change a benchmark harness, benchmark version, split, primary metric or a committed pre-registration without the human.
- Put benchmark test items, or code from evaluation projects, into any training data.
- Commit secrets, data, outputs or model weights.

## Code conventions
Python 3.12 via uv, type hints, ruff (line length 120), pytest. Tests that need Frama-C or MOPSA skip when FRAMAC / MOPSA are unset, like tests/test_extract.py. Small functions; no notebooks as sources of results.
This is a research artifact and proof of concept, not a production tool: write the simplest code that is correct and reproducible. Do not add robustness for inputs the pipeline never produces.

## Current milestone
Before kickoff (K1 to K5) and M0.
