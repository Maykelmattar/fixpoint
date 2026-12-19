#!/usr/bin/env bash
# Usage: [BASE=origin/<branch>] scripts/agents/dispatch.sh <codex|gemini|claude> <task-slug>
set -euo pipefail
agent="$1"; slug="$2"
root="$(git rev-parse --show-toplevel)"
source "$root/configs/agents.env"
if [ "$agent" = codex ] && [ "${CODEX_AVAILABLE:-1}" != 1 ]; then
  echo "Codex is not available (CODEX_AVAILABLE=0 in configs/agents.env); dispatch to gemini" >&2; exit 1
fi
if [ "$agent" = claude ] && [ -n "${CLAUDECODE:-}" ]; then
  echo "Claude implements tasks inside the orchestrator session; create the worktree with new-task.sh claude $slug." >&2
  exit 2
fi
# Reuse the task worktree if new-task.sh already made it; the spec is read from the task branch.
dir="$(dirname "$root")/$(basename "$root")-wt/${agent}-${slug}"
[ -d "$dir" ] || dir="$("$root/scripts/agents/new-task.sh" "$agent" "$slug")"
spec="$dir/agent-tasks/${slug}.md"
[ -f "$spec" ] || { echo "missing $spec (is the spec on ${BASE:-origin/main}?)" >&2; exit 1; }
task="Implement the task below. Follow AGENTS.md. Work only inside this repository checkout. Make the acceptance tests pass without weakening them. Run 'uv run ruff check .' and 'uv run pytest -q'. Do not commit; leave changes in the working tree.

$(cat "$spec")"
mkdir -p "$root/.review"
log="$root/.review/dispatch-${agent}-${slug}.log"
cd "$dir"
# The sandbox has no network: uv must use the synced .venv as is.
export UV_NO_SYNC=1 UV_OFFLINE=1
case "$agent" in
  codex)  codex exec -m "$CODEX_MODEL" -c model_reasoning_effort="$CODEX_EFFORT" --sandbox workspace-write \
            -o "$log.last" "$task" < /dev/null > "$log" 2>&1 ;;
  gemini) "$GEMINI_BIN" -p "$task" --model "$GEMINI_MODEL" --mode auto --settings "$root/configs/agy-settings.json" < /dev/null > "$log" 2>&1 ;;
  claude) claude -p "$task" --permission-mode acceptEdits > "$log" 2>&1 ;;
  *) echo "unknown agent: $agent" >&2; exit 1 ;;
esac
echo "Done (log: $log). Inspect $dir, then run scripts/agents/finish-task.sh $agent $slug"
