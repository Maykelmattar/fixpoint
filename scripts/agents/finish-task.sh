#!/usr/bin/env bash
# Usage: [BASE=origin/<branch>] scripts/agents/finish-task.sh <agent> <task-slug>
# Tests, commits and pushes the task worktree, opens a draft PR, then runs the risk-based reviews.
set -euo pipefail
agent="$1"; slug="$2"
root="$(git rev-parse --show-toplevel)"
source "$root/configs/agents.env"
dir="${root}-wt/${agent}-${slug}"
branch="${agent}/${slug}"
cd "$dir"
uv run ruff check .
uv run pytest -q
git add -A
"$root/scripts/agents/guard-staged.sh"
git diff --cached --stat
git commit -m "feat(${slug}): ${slug} [${agent}]

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
git push -u origin "$branch"
gh pr create --draft --title "${slug} (${agent})" --body-file "$root/.github/pull_request_template.md" \
  --base "${BASE#origin/}" --head "$branch"
cd "$root"
uv run --no-sync python scripts/agents/task_status.py --set "$slug" in_review || true
scripts/agents/review.sh "$branch"
uv run --no-sync python scripts/dashboard/build.py >/dev/null 2>&1 || true
