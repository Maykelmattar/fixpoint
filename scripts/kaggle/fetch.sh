#!/usr/bin/env bash
# Download one Kaggle kernel's runs/ into this checkout's runs/ (no model weights) and print the M1 summary.
#   scripts/kaggle/fetch.sh <name>             (the name given to push.sh, on our account)
#   scripts/kaggle/fetch.sh <owner>/<kernel>   (a kernel a collaborator shared with our account)
set -euo pipefail
name=${1:?name}
root=$(git rev-parse --show-toplevel)
if [[ $name == */* ]]; then
  ref=$name; name=${name//\//-}
else
  ref=$(kaggle config view | sed -n 's/^- username: //p')/fixpoint-$name
fi
kaggle kernels status "$ref"
dir=$(mktemp -d)
kaggle kernels output "$ref" -p "$dir" -o -q
[[ -d $dir/runs ]] || { echo "no runs/ in the kernel output (see $dir)" >&2; exit 1; }
mkdir -p "$root/runs"
# failed.txt and revision.txt are per session: keep every session's, instead of the last one fetched.
rsync -a --exclude='*.bin' --exclude='*.safetensors' --exclude='*.pt' --exclude='*.pth' \
  --exclude='checkpoint-*/' --exclude='/revision.txt' --exclude='/*/failed.txt' "$dir/runs/" "$root/runs/"
[[ -f $dir/runs/revision.txt ]] && cp "$dir/runs/revision.txt" "$root/runs/kaggle-$name-revision.txt"
for failed in "$dir"/runs/*/failed.txt; do  # runs/m1 (M1) and runs/e2 (E2) keep their own
  [[ -f $failed ]] || continue
  matrix=$(basename "$(dirname "$failed")")
  mkdir -p "$root/runs/$matrix"
  { cat "$failed"; cat "$root/runs/$matrix/failed.txt" 2>/dev/null || true; } | sort -u > "$dir/failed"
  mv "$dir/failed" "$root/runs/$matrix/failed.txt"
done
cp "$dir"/*.log "$root/runs/kaggle-$name.log" 2>/dev/null || true
cd "$root"
# As scripts/gpu/fetch.sh: record every M1 result in configs/power_inputs.yaml and docs/reproductions.yaml.
if [[ -n $(find runs/m1 -name 'result*.json' -print -quit 2>/dev/null) ]]; then
  uv run python scripts/power/collect.py --runs runs/m1 --output configs/power_inputs.yaml \
    --reproductions docs/reproductions.yaml
fi
uv run python scripts/gpu/summary.py
