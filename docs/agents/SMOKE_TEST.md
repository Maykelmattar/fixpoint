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
