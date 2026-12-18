#!/usr/bin/env bash
# Usage: [BASE=origin/<branch>] scripts/agents/update-task.sh <agent> <task-slug> "<what changed>"
# After review fixes in the task worktree: test, commit (same artifact guard as finish-task.sh), push (never
# force), re-run the risk-based reviews on the open PR.
set -euo pipefail
agent="$1"; slug="$2"; msg="${3:-address review findings}"
root="$(git rev-parse --show-toplevel)"
source "$root/configs/agents.env"
dir="${root}-wt/${agent}-${slug}"
cd "$dir"
uv run ruff check .
uv run pytest -q
git add -A
bad="$(git diff --cached --name-only | grep -E -i \
  '(^|/)(data|out|outputs|runs|checkpoints?)/|\.(pt|pth|bin|safetensors|ckpt|onnx|gguf|parquet|arrow|npy|npz|h5)$|(^|/)\.env|secret|credential|token' \
  | grep -v -E '^(tests/fixtures|docs)/' || true)"
if [ -n "$bad" ]; then git reset --quiet; echo "Refusing to commit: $bad" >&2; exit 1; fi
git diff --cached --quiet && { echo "Nothing to commit." >&2; exit 1; }
git commit -m "fix(${slug}): ${msg} [${agent}]

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
git push
cd "$root"
scripts/agents/review.sh "${agent}/${slug}"
