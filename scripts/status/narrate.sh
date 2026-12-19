#!/usr/bin/env bash
# Usage: scripts/status/narrate.sh
# Writes docs/status/STATUS.md: where the project stands in five lines, each drift item with its likely
# cause and a fix, and decisions waiting for the human. Run at milestone ends, after a failed gate, or
# on request; not in CI. Claude reads a bundle of dashboard/data.json, recent diffs and docs/PLAN.md.
# Inside the Claude app session (CLAUDECODE set) the orchestrator writes STATUS.md from the bundle,
# because programs started there cannot use the app's sign-in; elsewhere `claude -p` runs read-only.
set -euo pipefail
root="$(git rev-parse --show-toplevel)"
cd "$root"
source configs/agents.env
uv run python scripts/dashboard/build.py >/dev/null
mkdir -p .review docs/status
bundle=".review/narrate-input.md"
{
  echo "# Narrative input ($(date -I))"
  echo "## dashboard/data.json"; echo '```json'; cat dashboard/data.json; echo '```'
  echo "## Recent commits"; echo '```'; git log --oneline -30; echo '```'
  echo "## Diffstat of the last 10 commits"; echo '```'; git diff --stat HEAD~10 2>/dev/null || true; echo '```'
} > "$bundle"
prompt="Read docs/PLAN.md (milestones, fairness rules, decision points) and $bundle. Write docs/status/STATUS.md in markdown:
1. '## Where we stand': exactly five lines.
2. '## Drift': every drift item from data.json (red first), each with its likely cause and a concrete fix.
3. '## Decisions waiting for the human'.
4. '## Work split': tasks per agent; if Claude implemented more than about 15% of the milestone's tasks, say why.
Use only facts from the files. Output only the file content."
if [ -n "${CLAUDECODE:-}" ]; then
  echo "Bundle ready: $bundle. The orchestrator session writes docs/status/STATUS.md with this prompt:" >&2
  echo "$prompt" >&2
  exit 0
fi
claude -p "$prompt" --allowedTools "Read,Grep,Glob" > docs/status/STATUS.md
echo "Wrote docs/status/STATUS.md" >&2
