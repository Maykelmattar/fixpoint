#!/usr/bin/env bash
# Push and start one private Kaggle kernel (GPU T4 x2, free quota) that pretrains one encoder arm at one rate.
#   scripts/kaggle/push_pretrain.sh <fixpoint|mlm> <2e-5|5e-5> [rev]
# Needs the private dataset of scripts/kaggle/upload_data.sh. Output: kaggle kernels output <user>/fixpoint-p3-<arm>-<lr>
set -euo pipefail
arm=${1:?arm}; lr=${2:?lr}
root=$(git rev-parse --show-toplevel)
rev=$(git -C "$root" rev-parse "${3:-origin/main}")
git -C "$root" branch -r --contains "$rev" | grep -q . || { echo "$rev is not on origin" >&2; exit 1; }
user=$(kaggle config view 2>/dev/null | sed -n 's/^- username: //p')
[[ -n $user ]] || { echo "kaggle CLI not signed in" >&2; exit 1; }
name=fixpoint-p3-$arm-${lr/-/m}
dir=$(mktemp -d)
REV=$rev ARM=$arm LR=$lr DATA=/kaggle/input/fixpoint-p3-encoder python3 -I - "$root/scripts/kaggle/pretrain_job.sh" "$dir/kernel.py" <<'PY'
import os, sys
job, out = sys.argv[1:]
env = {k: os.environ[k] for k in ("REV", "ARM", "LR", "DATA")}
open(out, "w").write(
    "import os, subprocess, sys\n"
    f"env = dict(os.environ, **{env!r})\n"
    f"sys.exit(subprocess.run(['bash', '-c', {open(job).read()!r}], env=env).returncode)\n")
PY
cat > "$dir/kernel-metadata.json" <<JSON
{"id": "$user/$name", "title": "$name", "code_file": "kernel.py", "language": "python",
 "kernel_type": "script", "is_private": true, "enable_gpu": true, "enable_internet": true,
 "dataset_sources": ["$user/fixpoint-p3-encoder"], "competition_sources": [], "kernel_sources": []}
JSON
# Free tier only: GPU T4 x2 draws on the free weekly GPU quota. Never pass a paid accelerator or machine shape.
kaggle kernels push -p "$dir" --accelerator NvidiaTeslaT4
echo "$name rev=$rev"
