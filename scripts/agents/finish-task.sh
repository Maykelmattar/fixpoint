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
# Never commit data, outputs, weights or secrets (AGENTS.md "Never"): refuse instead of guessing.
bad="$(git diff --cached --name-only | grep -E -i \
  '(^|/)(data|out|outputs|runs|checkpoints?)/|\.(pt|pth|bin|safetensors|ckpt|onnx|gguf|parquet|arrow|npy|npz|h5)$|(^|/)\.env|secret|credential|token' \
  | grep -v -E '^(tests/fixtures|docs)/' || true)"
big="$(git diff --cached --name-only -z | xargs -0 -r -I{} sh -c '[ -f "{}" ] && [ $(wc -c < "{}") -gt 2000000 ] && echo "{}"' || true)"
if [ -n "$bad$big" ]; then
  git reset --quiet
  echo "Refusing to commit (data, weights, secrets or files over 2 MB):" >&2
  printf '%s\n' $bad $big >&2
  exit 1
fi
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
