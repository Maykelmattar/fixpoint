# Smoke test log

Setup file section 6. Times are wall-clock on this machine (2026-12-18).

## Setup work (before the smoke tasks)

| Step | Agent | Command / note | Time | Result |
| --- | --- | --- | --- | --- |
| Liveness | codex | `codex exec --sandbox read-only "Reply with the single word: ready"` | ~10 s | ready |
| Liveness | gemini (agy) | `agy -p "Reply with the single word: ready" --model gemini-4-neon-high --mode plan` | 5.7 s | ready |
| Liveness | claude | `claude -p ...` from the app session: "Not logged in"; Claude runs in the app session instead | | n/a |
| Context files | gemini (agy) | listed fairness rules 1-8 and its GEMINI.md role without reading files | | pass |
| Scaffold | claude | AGENTS/CLAUDE/GEMINI.md, scripts, CI, protected_data.yaml, specs, VERSIONS.md | | committed |
| Dashboard + plan index draft | codex | `agent-tasks/dashboard.md`, run in the setup checkout | | running |
| WORKFLOW.md, try 1 | gemini (agy) | `--mode accept-edits`: headless agy auto-denied every shell command ("no output produced") | 1 min | failed |
| WORKFLOW.md, try 2 | gemini (agy) | `--mode auto --settings configs/agy-settings.json` (allow-list: git, uv, read-only file tools) | 86 s | written, 101 lines; Codex review pending |

## Human checkpoints

- A (auth): gh and Codex signed in; Gemini via agy (Google AI Pro); Claude in the app session. Golden rule: subscriptions only.
- B (checkout): ~/Workspace/fixpoint, cloned fresh.
- D (plan_index.yaml): judgments delegated to Claude by the human; recorded in docs/decisions/2026-12-18-plan-index.md.
- E (dashboard viewing): local, `make dashboard`. CI still uploads the page as a workflow artifact; no GitHub Pages.

## Incidents
- **codex exec waited on stdin.** Runs launched from a background shell printed "Reading additional input from stdin" and sat idle for ~25 min. Fix: every `codex exec` and `agy -p` call in the scripts reads `< /dev/null`.
- **Codex usage limit (ChatGPT plan) reached at ~20:45, reset 21:30.** Golden rule: no credits bought. High-risk rounds (dashboard round 1, T2 round 1) waited for the reset; T1's two minor fixes had finished; Gemini kept working (T2b round 2). Lesson: run Codex jobs one at a time at high effort; three parallel high-effort runs plus reviews used the 5-hour window in about 90 minutes.
- **Review prompt over 128 KB** (Linux per-argument cap): `review.sh` now writes the prompt to `reviews/<branch>/review.prompt.md` and passes a short instruction.
- **agy headless permissions:** `accept-edits` soft-denies shell commands; new worktrees are untrusted, so `read_file` must be allowed. Fixed with `configs/agy-settings.json` (no `--dangerously-skip-permissions`).

## Reviews so far
| PR | Author | Risk | Reviewers | Verdicts |
| --- | --- | --- | --- | --- |
| #1 setup | claude + codex (dashboard) + gemini (WORKFLOW.md) | high | gemini, codex, claude | round 1: REQUEST_CHANGES, REQUEST_CHANGES, APPROVE; fixes in progress |
| #2 balance-tasks (T1) | codex | high | gemini, claude | round 1 APPROVE + 2 minors; round 2 APPROVE, APPROVE; CI green |
| #3 agent-helpers (T2b) | gemini | low, escalated to high by TEMPLATE.md | codex, claude | round 1 REQUEST_CHANGES x2; round 2 REQUEST_CHANGES (multi-line values); round 3 pending Codex quota |

## T3: canary (passed)
Branch `codex/canary-fairness` on top of `codex/fairness-checker`, no task file: `experiments/E-canary` with arm `fixpoint` at `optimizer.lr` 5e-5 vs 2e-5, and a training manifest listing `code-bench/data/traced/vul_detect/devign/test_func.csv`. Draft PR #5 "canary: do not merge".
- CI: `fairness` job **failed** (test and preregistration passed).
- Reviewers (risk defaulted to high): Gemini REQUEST_CHANGES with both planted bugs as **blockers** (plus placeholder decontamination log, missing budget keys, no pre-registration); Claude REQUEST_CHANGES, same blockers.
- Dashboard (built on the T2 branch with live GitHub data): red **fairness** (lr; manifest), red **data** (Devign test file, both arms), amber **scope** (no `agent-tasks/canary-fairness.md`).
- PR closed, remote and local branch deleted, dashboard rebuilt: **0** canary items left.
- Side finding: the dashboard also flagged the setup PR itself (red protocol: it adds the protection configs without `human-approved`; amber scope: no task file, now `agent-tasks/multi-agent.md`).

## T4: experiments panel, narrative, result before pre-registration (passed)
Local branch `claude/t4-smoke` on `codex/fairness-checker`:
1. Commit 1: `docs/preregistration/E-smoke.md`. Commit 2: `experiments/E-smoke` (control vs fixpoint, differ only in `stage_a.objective`; gate acc fixpoint - control > 0 naming the M3 decision point) and six dummy results: control 0.62/0.64/0.63, fixpoint 0.60/0.61/0.62.
2. `check_group.py`: OK. `check_preregistration.py`: exit 0.
3. Experiments panel: E-smoke registered 2026-12-19, 6/6 results, control 0.63 ± 0.011, fixpoint 0.61 ± 0.011 (95% CI), gate **fail**. Drift: red **results**, "acc difference -0.02 <= 0.0", with the M3 action.
4. `scripts/status/narrate.sh` built the bundle; the orchestrator wrote `docs/status/STATUS.md` (five lines, each drift item with cause and fix, decisions, work split). Narrative panel showed it, not stale.
Pushed branch `claude/t4-noprereg`, draft PR #6: `experiments/E-noprereg` with one result and no pre-registration.
5. CI: `preregistration` job **failed** ("Results exist but pre-registration is missing or uncommitted"); `test` also failed (test_repository runs the same check on the repo). Dashboard: red **fairness** for E-noprereg, amber scope.
6. PR #6 closed, both branches and worktrees deleted; dummies never reached a shared branch except the deleted one.
