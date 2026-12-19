#!/usr/bin/env bash
# Refuse staged data, outputs, weights, secrets and files over 2 MB (AGENTS.md "Never").
# Run inside the worktree after `git add -A`. On refusal, unstages everything and exits 1.
set -euo pipefail
bad="$(git diff --cached --name-only --no-renames | grep -E -i \
  '(^|/)(data|out|outputs|runs|checkpoints?)/|\.(pt|pth|bin|safetensors|ckpt|onnx|gguf|parquet|arrow|npy|npz|h5)$|(^|/)\.env|secret|credential|token' \
  | grep -v -E '^(tests/fixtures|docs)/' || true)"
big="$(git diff --cached --name-only --no-renames -z \
  | xargs -0 -r -n1 sh -c '[ -f "$1" ] && [ "$(wc -c < "$1")" -gt 2000000 ] && printf "%s\n" "$1"' _ || true)"
if [ -n "$bad$big" ]; then
  git reset --quiet
  echo "Refusing to commit (data, weights, secrets or files over 2 MB):" >&2
  printf '%s\n' "$bad" "$big" | sed '/^$/d' >&2
  exit 1
fi
