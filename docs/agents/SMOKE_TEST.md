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

- **Codex usage limit again at 10:19 on 2026-12-19** (reset 12:50): jobs queued behind a timer; the human reset the limit at ~10:40 and the queue ran at once. Gemini (Google AI Pro) hit its individual quota once (reset in 7 min); its review was re-run after the reset. No credits or API keys used at any point.
- **Orchestrator slips, fixed without rewriting history:** a local rebase of the pushed T2b branch (restored with a merge), and T2 review reports committed to the setup branch (removed by a follow-up commit).

## Reviews
Reviews were capped on 2026-12-19: from the fourth round on, only blocker and major findings hold a PR; minors are fixed when cheap or recorded as accepted limitations.

| PR | Author | Risk | Reviewers | Rounds and outcome |
| --- | --- | --- | --- | --- |
| #1 setup | claude (+ codex: dashboard, gemini: WORKFLOW.md) | high | gemini, codex, claude | Gemini: 3 rounds, final **APPROVE** (4 minors fixed). Codex: 2 rounds, round 2 found 2 blockers + 4 majors, all fixed by Codex. Claude: round 1 APPROVE. |
| #2 balance-tasks (T1) | codex | high | gemini, claude | 2 rounds; **APPROVE, APPROVE** |
| #3 agent-helpers (T2b) | gemini | low, escalated to high by TEMPLATE.md | codex, claude | 5 rounds (YAML edge cases, then a strict field-shape rule); **APPROVE, APPROVE** |
| #4 fairness-checker (T2) | codex | high | gemini, claude | 4 rounds (selection split, lists of tables, nested manifests, bare-directory globs); see final row below |
| #5 canary (T3) | none | high (no spec) | gemini, claude | both REQUEST_CHANGES with both planted bugs as blockers; closed |

Findings that reviewers caught and tests now pin: PR checks against the base branch's policies; strict pre-registration ordering including deleted results; budget keys inside lists of tables (training/rl.toml); held-out `tasks/tasks.jsonl`; bare project directories in manifests; stale approvals after a new commit (reports are SHA-stamped); secrets in docs/ or fixtures.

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

## Work split (M0 setup and smoke test)
| Agent | Implemented | Fix rounds implemented | Reviews written |
| --- | --- | --- | --- |
| Codex | dashboard, T1 balance-tasks, T2 fairness-checker (3 of 6 tasks) | dashboard r1, r2; setup r3 (7 items); T1 r1; T2 r1 to r4 | setup x2, T2b x5 |
| Gemini | T2b agent-helpers, docs/agents/WORKFLOW.md (2 of 6) | T2b r1 to r4 | setup x3, T1 x2, T2 x4, canary |
| Claude | setup scaffold (1 of 6, `agent: claude`: AGENTS.md, interfaces, scripts, CI, protection configs) | setup r1, r2 and final minors (scripts, configs, small matcher fix) | final high-risk reviews: T1, T2, T2b, canary, setup r1 |

Claude implemented 1 of 6 tasks (17%), slightly above the 15% guideline: the setup scaffold defines AGENTS.md and the interfaces, which the setup file assigns to Claude. Claude also wrote all specs, decisions and review-round decisions. On 2026-12-19 the human asked for heavy-token work to go to Codex; from then on Codex implemented every fix round except one three-line matcher change and four one-line minors.

## Acceptance criteria (2026-12-19)
- [x] All three CLIs authenticated on subscriptions only (Codex: ChatGPT; Gemini: agy with Google AI Pro; Claude: this app session); `configs/agents.env` holds verified ids (`gpt-6.3-astra` high, `gemini-4-neon-high`); versions and flag differences in `docs/agents/VERSIONS.md`.
- [x] Setup PR #1 with AGENTS.md, CLAUDE.md, GEMINI.md, scripts, CI, docs, dashboard. `@AGENTS.md` import verified for agy; for Claude it is Claude Code's documented import and cannot be checked headlessly inside the app (no `claude -p` sign-in, by design).
- [x] `docs/plan_index.yaml`: the human delegated the judgment ("Do the judgment yourself"); decisions in `docs/decisions/2026-12-18-plan-index.md`. Dashboard builds locally (`make dashboard`) and in CI (manual run 50474601286, artifact `dashboard`); `tests/test_dashboard.py` passes.
- [x] T1 and T2 (Codex) each have Gemini and Claude reports; T2b (Gemini) has Codex and Claude reports; CI green; PRs ready.
- [x] T3 caught by CI, by both reviewers, and by the dashboard.
- [x] T4 shown in the Experiments panel and explained in `STATUS.md`; result-before-preregistration caught by CI and the dashboard.
- [x] This file (with the work split) and `docs/agents/WORKFLOW.md` written.

**Checkpoint F:** the human delegated merging ("Auto merge dont wait for me"). Claude merges #1, then T1, T2 and T2b, with merge commits. The `human-approved` label on #1 (two protection configs) is left to the human; until then the dashboard shows red protocol drift for #1.
