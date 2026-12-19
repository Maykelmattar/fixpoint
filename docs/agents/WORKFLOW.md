# Three-Agent Workflow Guide

How Fixpoint splits work across Claude Code, Codex, Gemini (`agy`), and the human. Shared policy rules live in `AGENTS.md`; verified tool versions, models, and CLI flags live in `docs/agents/VERSIONS.md`.

## Golden rule: subscriptions only

Never use API keys or usage-billed credits. Every agent runs strictly on the human's subscription:

- **Codex** (`gpt-6-luna`, high reasoning effort): ChatGPT sign-in (`forced_login_method = "chatgpt"`).
- **Gemini** (`agy`, `gemini-4-neon-high`): Google AI Pro sign-in.
- **Claude Code**: the Claude desktop app session only.

`configs/agents.env` unsets all key- and cloud-billing variables (`OPENAI_API_KEY`, `CODEX_API_KEY`, `ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN`, `GEMINI_API_KEY`, `GOOGLE_API_KEY`, `GOOGLE_APPLICATION_CREDENTIALS`, `GOOGLE_CLOUD_PROJECT`, `GOOGLE_CLOUD_PROJECT_ID`, `AGY_ADC_AUTH`, `GOOGLE_GENAI_USE_VERTEXAI`) before any CLI runs. When a quota runs out, work waits.

## Roles and work split

- **Claude Code** (orchestrator): turns `docs/PLAN.md` into small test-first specs, owns architecture, interfaces, and `AGENTS.md`, writes pre-registrations and decision logs, gives the final review on high-risk changes, and implements only tasks marked `agent: claude`.
- **Codex**: no longer available (human, 2026-12-19). `CODEX_AVAILABLE=0` in `configs/agents.env` makes `dispatch.sh` and `review.sh` refuse it; set it to 1 if it returns.
- **Gemini (`agy`)**: default implementer; first-pass reviewer of every change it did not write; whole-repo auditor at milestone ends.
- **The human**: makes design decisions, merges PRs, runs cluster jobs, and owns credentials.

| Work area | Implementer | Reviewers |
| --- | --- | --- |
| Fact extraction, task generation, scoring, decontamination, fairness checker, experiment configs, benchmark wrappers | Gemini | Claude |
| Training/evaluation pipelines, data loaders, tracers, analysis scripts | Gemini | Claude |
| Agent scripts, dashboard UI, docs, test scaffolding, refactors | Gemini | Claude |
| Architecture, interfaces, `AGENTS.md`, task specs & acceptance tests, pre-registrations, decision log entries | Claude | The human |
| Anything that failed CI twice with another agent | Claude | Gemini |

Each task spec sets `risk: high` (anything that can change a fact, label, score, fairness check, benchmark harness, pre-registration, or results table) or `risk: low` (everything else). Unknown risk counts as `high`.

## The task loop

`task spec -> worktree -> PR -> risk-based reviews -> CI -> human merge`

1. **Task spec**: Claude writes `agent-tasks/<slug>.md` with front matter (`risk:`, `agent:`), file paths, and acceptance tests. Implementers must make those tests pass without weakening them; changing an acceptance test requires Claude's approval.
2. **Worktree**: One task = one spec = one branch `<agent>/<slug>` = one worktree `<repo>-wt/<agent>-<slug>` created from `BASE` (`origin/main` by default in `configs/agents.env`), pre-synced with `uv sync --frozen` so sandboxed agents can run offline.
3. **Implementation & PR**: The implementer edits only inside its worktree and leaves changes uncommitted for inspection. `finish-task.sh` checks `uv run ruff check .` and `uv run pytest -q`, commits, pushes `<agent>/<slug>`, and opens a draft PR.
4. **Risk-based reviews**: `review.sh` runs read-only reviewers against the branch diff and writes reports to `reviews/<agent>__<slug>/`. Low-risk PRs get the other non-Claude agent (Claude for Gemini's work while Codex is unavailable); high-risk PRs also get Claude (or Codex if Claude wrote the branch and Codex is available). Reviewers check first for benchmark leakage, unequal arms, altered facts, and scoring or harness changes. Disagreements are settled by tests; design questions go to the human.
5. **CI**: `.github/workflows/ci.yml` runs on every PR and push to `main`:
   - `test`: `uv run ruff check .` and `uv run pytest -q`.
   - `fairness`: `scripts/fairness/check_group.py --all experiments/`.
   - `preregistration`: `scripts/fairness/check_preregistration.py experiments/` (full git history).
   - `dashboard`: builds and uploads `dashboard/` on `main` pushes, nightly cron, or manual dispatch.
6. **Human merge**: Only the human merges. Agents never commit to `main`, merge, force-push, or rewrite shared history.

## Scripts

Every script sources `configs/agents.env` (model IDs, effort, `BASE`, and API-key unsets). Set `BASE=origin/<branch>` to stack a task on an unmerged branch. Gemini runs pass `configs/agy-settings.json`, which allowlists safe read/test commands (`git`, `uv`, `rg`, `python3`, etc.).

- **`scripts/agents/new-task.sh`**: Creates `<agent>/<slug>` and `<repo>-wt/<agent>-<slug>` from `BASE`, initializes top-level submodules, and runs `uv sync --frozen`.

  ```bash
  scripts/agents/new-task.sh claude plan-update
  ```

- **`scripts/agents/dispatch.sh`**: Calls `new-task.sh`, exports `UV_NO_SYNC=1 UV_OFFLINE=1`, and runs Codex (`--sandbox workspace-write`) or Gemini (`agy --mode auto`) against `agent-tasks/<slug>.md`, logging to `.review/dispatch-<agent>-<slug>.log`. Leaves edits uncommitted.

  ```bash
  scripts/agents/dispatch.sh gemini fairness-checker
  ```

- **`scripts/agents/finish-task.sh`**: Runs `ruff` and `pytest` in the worktree, commits, pushes, opens a draft PR, invokes `review.sh`, and refreshes the dashboard.

  ```bash
  scripts/agents/finish-task.sh gemini fairness-checker
  ```

- **`scripts/agents/review.sh`**: Reads `risk:` from the branch's spec, diffs against `BASE` (excluding `uv.lock` and `reviews/`; refuses diffs > 200 KB), runs read-only reviewers (`codex --sandbox read-only --ephemeral`, `agy --mode plan`) in a temporary detached worktree, discards any accidental edits, and prints `VERDICT` lines. Pass optional reviewer names to override defaults.

  ```bash
  scripts/agents/review.sh gemini/fairness-checker
  ```

- **`scripts/status/narrate.sh`**: Rebuilds `dashboard/data.json`, bundles it with recent commits and diffstats into `.review/narrate-input.md`, and produces `docs/status/STATUS.md` (5-line status, drift causes/fixes, open human decisions, work split). Run at milestone ends, after a failed gate, or on request—not in CI.

  ```bash
  scripts/status/narrate.sh
  ```

## Claude desktop app session

Child `claude -p` processes spawned inside the Claude desktop app cannot use the app's sign-in and fail with "Not logged in" (and API keys are forbidden). When `CLAUDECODE` is set, all Claude steps run in the orchestrator session instead (outside the app, scripts retain `claude -p` fallback):

- **`agent: claude` tasks**: `dispatch.sh claude <slug>` exits and directs you to create the worktree with `new-task.sh claude <slug>` and implement directly in the session.
- **Claude reviews**: `review.sh` saves the diff prompt to `reviews/<agent>__<slug>/review.prompt.md`; the orchestrator session writes `reviews/<agent>__<slug>/claude.md`.
- **Status narration**: `narrate.sh` builds `.review/narrate-input.md` and prints the prompt; the orchestrator session writes `docs/status/STATUS.md`.

## Pre-registrations and decision logs

- **Pre-registering an experiment**: Copy `docs/preregistration/TEMPLATE.md` to `docs/preregistration/<E-id>.md` and commit it **before** the first result file is committed under `experiments/<E-id>/results/*.json`. CI's `preregistration` job checks git ancestry with `fetch-depth: 0` and fails if any result commit does not strictly follow the registration commit. Label anything decided after seeing results as exploratory; never edit a committed pre-registration without the human.
- **Logging a decision**: Record every methodological choice in `docs/decisions/YYYY-MM-DD-<slug>.md` with four sections: **Context**, **Options considered**, **Decision**, and **Reasons**.

## Quota hygiene

- **Protect Claude's budget**: Claude is the scarcest quota. Reserve it for specs, acceptance tests, pre-registrations, decision logs, high-risk reviews, reviewer disagreements, and tasks that failed CI twice. Claude reads diffs, test results, and review summaries rather than whole files.
- **Default routing** (Codex no longer available): Gemini implements; Claude reviews Gemini's work and gives the final review on high-risk changes. Claude's own work gets Gemini's review.
- **When Gemini is out of quota**: work waits; Claude takes only small fixes, not whole tasks.
- **15% threshold**: If Claude implemented more than about 15% of a milestone's tasks, `docs/status/STATUS.md` must say why.
- **Diff-only reviews & small tasks**: Reviewers see only the diff, and `review.sh` refuses diffs above 200 KB; keep tasks small. Gemini runs a whole-repo audit only at milestone ends.
- **Check quotas**: Run `agy usage` for Gemini.
