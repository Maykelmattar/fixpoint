# Tool versions and differences from the setup file

Checked 2026-12-18 with each tool's `--help`. Re-check after upgrades.

## Installed

| Tool | Version | Notes |
| --- | --- | --- |
| git | 2.53.0 | |
| gh | 2.108.0 | signed in as Maykelmattar (repo, workflow scopes) |
| uv | 0.14.0 | repo pins Python 3.12 (system python3 is 3.14.4) |
| node / npm | 22.24.0 / 10.9.9 | |
| Claude Code | 2.1.352 | orchestrator, runs only inside the Claude desktop app session |
| Codex CLI | 0.179.0 | ChatGPT sign-in (`forced_login_method = "chatgpt"` in `~/.codex/config.toml`) |
| Antigravity CLI (`agy`) | 1.6.0 | Google AI Pro sign-in (`agy login --status`); replaces Gemini CLI 0.74.1 (see below). Model `gemini-4-neon-high` |
| ruff | 0.17.8 | pinned in the `dev` group |
| GPU | NVIDIA T600 Laptop, 4 GB | PLAN.md and HANDOFF.md assume 8 GB: check fit before local GPU work |

## Golden rule: subscriptions only

No API keys and no usage-billed credits. Codex runs on the ChatGPT subscription, `agy` on Google AI Pro, Claude in the app session. `configs/agents.env` unsets every API-key variable (`OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`, `GOOGLE_API_KEY`, Google Cloud project and ADC variables, `AGY_ADC_AUTH`) before an agent CLI runs. GitHub Actions and Pages are free for this public repository.

## Differences from the setup file

| Setup file | Here | Why |
| --- | --- | --- |
| Gemini CLI (`gemini -p`, `--approval-mode auto_edit`) | Antigravity CLI: `agy -p ... --model <slug> --mode auto` (implementation: `accept-edits` would soft-deny the ruff/pytest shell commands in headless runs); reviews with `--mode plan` (read-only) | Gemini CLI fails for personal accounts (`IneligibleTierError: UNSUPPORTED_CLIENT`); Google moved AI Pro users to `agy`. `agy` reads AGENTS.md and GEMINI.md natively. |
| `claude -p` in `review.sh`, `dispatch.sh`, `narrate.sh` | Inside the Claude app session (`CLAUDECODE` set) the scripts save the prompt and the orchestrator session writes `reviews/<branch>/claude.md` / `docs/status/STATUS.md`; `claude -p` is kept for runs from a normal terminal | `claude -p` started from the app session reports "Not logged in": child programs cannot use the app's sign-in, and API keys are not allowed. |
| `codex exec -c model_reasoning_effort=high` | same flag | 0.179 marks `-c` "Deprecated. Override a legacy configuration key" but there is no dedicated effort flag; `--remote` docs still name `-c model_reasoning_effort`. `~/.codex/config.toml` also sets `model_reasoning_effort = "high"`, so effort stays high if `-c` is removed. |
| Codex review output via stdout | `codex exec --ephemeral -o reviews/<branch>/codex.md` | stdout mixes the transcript with the answer; `-o/--output-last-message` writes only the final message. |
| `new-task.sh` from `origin/main` | `BASE` (default `origin/main`) in `configs/agents.env`; `review.sh` diffs against `BASE` and reads the risk from the spec on the branch | The smoke-test branches stack on `setup/multi-agent` before it is merged. |
| Agent runs `uv run` freely | `new-task.sh` runs `uv sync --frozen`; dispatch exports `UV_NO_SYNC=1 UV_OFFLINE=1` | Codex `workspace-write` has no network. |
| `git submodule update --init --recursive` | top-level submodules only | `third_party/prime-rl/deps/prime-envs` uses an SSH URL (`git@github.com:...`) and fails without an SSH key. |
| `uv run ruff check .` | ruff 0.17.8 added to `dev`, rules pinned to the classic set (`E4,E7,E9,F`), vendored code and upstream-copied evaluators excluded, `code-bench/approach` (own uv project and ruff config) excluded | ruff was not installed; ruff 0.17's wider defaults flag upstream benchmark code that must stay byte-identical. |
| CI `uv sync` | `uv sync --frozen --no-default-groups --group dev` | the tests need only pytest and PyYAML; skips the `verifiers` dev build. |
| Actions versions | `actions/checkout@v7`, `astral-sh/setup-uv@v10.4.2` (it publishes no major tag), `actions/upload-artifact@v7` | latest releases on 2026-12-18 (`gh api repos/<r>/releases/latest`). |
| Frama-C `$HOME/.opam/4.14.1/bin/frama-c`, MOPSA `$HOME/.opam/frama-c-src/bin/mopsa-c` | not present on this machine (no `~/.opam`) | Frama-C/MOPSA tests skip; ask the human before work that needs them. |

## Verified flags

- `codex exec`: `-m`, `-c key=value` (deprecated), `-s/--sandbox read-only|workspace-write|danger-full-access`, `-C/--cd`, `--ephemeral`, `-o/--output-last-message`, `--json`, `--skip-git-repo-check` (needed outside a git repo). Model in use: `gpt-6-luna`, the top listed model in `~/.codex/models_cache.json` since 2026-12-19 (`gpt-6.3-astra` is no longer offered to this account).
- `agy` 1.6.0 (`agy --help`): `-p/--print`, `--model <slug>`, `--effort none|low|medium|high|xhigh|max`, `--mode accept-edits|auto|plan`, `--output-format text|json|stream-json`, `--print-timeout`, `--add-dir`, `--settings`, `--sandbox`. Subcommands `models`, `usage` (quota), `login --status`. Not used: `--remote-agent` (cloud environments), `--dangerously-skip-permissions`. Models are codenamed (Neon, Carbon, Helium, Hydrogen; `-low|-medium|-high|-xhigh` suffix = effort); `agy usage` shows separate weekly and five-hour quotas for Gemini and for Claude/GPT models. Liveness (`agy -p 'Reply with the single word: ready'`) passed in 5.7 s; in the repo it loads AGENTS.md and GEMINI.md (it listed fairness rules 1-8 and its GEMINI.md role without reading files).
- `gh pr create`: `--draft`, `--title`, `--body-file`, `--base`, `--head`.
