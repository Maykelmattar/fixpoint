#!/usr/bin/env bash
# Retrieve M1 run outputs (without model weights or optimizer state) from an SSH GPU host
# or local directory, aggregate encoder reproductions, and print the summary table.
#
#   scripts/gpu/fetch.sh <src>
#     <src>  rsync source root containing runs/, e.g. user@host:fixpoint or /path/to/dir
set -euo pipefail

src=${1:?Usage: scripts/gpu/fetch.sh <src>}
if [[ $src != "/" ]]; then
  src=${src%/}
fi

mkdir -p runs

rsync_opts=(-a)
if [[ $src == *:* ]]; then
  rsync_opts+=(-z)
fi

no_weights=(
  --exclude='*.bin'
  --exclude='*.safetensors'
  --exclude='*.pt'
  --exclude='*.pth'
  --exclude='*.ckpt'
  --exclude='checkpoint-*/'
  --exclude='global_step*/'
)
rsync "${rsync_opts[@]}" "${no_weights[@]}" "$src/runs/" runs/
# The LLM wrappers write generations and per-problem results under code-bench/runs/.
mkdir -p code-bench/runs
rsync "${rsync_opts[@]}" "${no_weights[@]}" --ignore-missing-args "$src/code-bench/runs/" code-bench/runs/

if [[ -d runs/m1 ]] && [[ -n $(find runs/m1 -name 'result*.json' -print -quit) ]]; then
  uv run python scripts/power/collect.py \
    --runs runs/m1 \
    --output configs/power_inputs.yaml \
    --reproductions docs/reproductions.yaml
else
  echo "Note: no runs/m1/**/result*.json files found; skipping collect.py." >&2
fi

uv run python scripts/gpu/summary.py
