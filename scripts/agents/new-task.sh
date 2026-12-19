#!/usr/bin/env bash
# Usage: [BASE=origin/<branch>] scripts/agents/new-task.sh <claude|codex|gemini> <task-slug>
# Creates branch <agent>/<slug> in worktree <repo>-wt/<agent>-<slug>, synced with uv, and prints its path.
set -euo pipefail
agent="$1"; slug="$2"
case "$agent" in claude|codex|gemini) ;; *) echo "unknown agent: $agent" >&2; exit 1;; esac
root="$(git rev-parse --show-toplevel)"
source "$root/configs/agents.env"
branch="${agent}/${slug}"
dir="${root}-wt/${agent}-${slug}"
git -C "$root" fetch origin "${BASE#origin/}" --quiet
git -C "$root" worktree add -b "$branch" "$dir" "$BASE" >&2
# Top-level submodules only: prime-rl's nested prime-envs uses an SSH URL.
(cd "$dir" && git submodule update --init --quiet >&2 || true)
# Agents run sandboxed without network, so dependencies are installed here.
(cd "$dir" && uv sync --frozen --quiet >&2)
(cd "$root" && uv run --no-sync python scripts/agents/task_status.py --set "$slug" in_progress >&2) || true
echo "$dir"
