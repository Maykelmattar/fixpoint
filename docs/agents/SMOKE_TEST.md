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
