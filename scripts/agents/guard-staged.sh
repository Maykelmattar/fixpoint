#!/usr/bin/env bash
# Refuse staged data, outputs, weights, secrets and files over 2 MB (AGENTS.md "Never").
# Run inside the worktree after `git add -A`. On refusal, unstages everything and exits 1.
set -euo pipefail
restricted='\.(pt|pth|bin|safetensors|ckpt|onnx|gguf|parquet|arrow|npy|npz|h5)$|(^|/)\.env|secret|credential|(^|[/_.-])(auth|api|access|bearer|gh|hf|oauth|refresh)[_-]?tokens?([/_.-]|$)|\.token$'
keys='(^|/)(api_key|id_rsa|id_ed25519)|\.(pem|key)$'
directories='(^|/)(data|out|outputs|runs|checkpoints?)/'
bad=()
while IFS= read -r -d '' path; do
  lower="${path,,}"
  if [[ "$lower" =~ $restricted || "$lower" =~ $keys ]] ||
     [[ "$lower" =~ $directories && "$path" != tests/fixtures/* && "$path" != docs/* ]] ||
     [[ -f "$path" && "$(wc -c < "$path")" -gt 2000000 ]]; then
    bad+=("$path")
  fi
done < <(git diff --cached --name-only --no-renames -z)
if (( ${#bad[@]} )); then
  git reset --quiet
  echo "Refusing to commit (data, weights, secrets or files over 2 MB):" >&2
  printf '%s\n' "${bad[@]}" >&2
  exit 1
fi
