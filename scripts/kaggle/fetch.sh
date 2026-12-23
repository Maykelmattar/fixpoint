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
rsync -a --exclude='*.bin' --exclude='*.safetensors' --exclude='*.pt' --exclude='*.pth' \
  --exclude='checkpoint-*/' "$dir/runs/" "$root/runs/"
cp "$dir"/*.log "$root/runs/kaggle-$name.log" 2>/dev/null || true
cd "$root" && uv run python scripts/gpu/summary.py
