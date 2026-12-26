#!/usr/bin/env bash
# Push and start one private Kaggle kernel (GPU T4 x2, free quota) that pretrains one encoder arm at one rate.
#   scripts/kaggle/push_pretrain.sh <fixpoint|mlm|pdbert> <2e-5|5e-5> [rev]
#   pdbert reads fixpoint-p3-encoder-deps (upload_data.sh <dir> deps): the same files with the dependence fields.
#   INIT=traced scripts/kaggle/push_pretrain.sh <fixpoint|mlm> <lr>   from TRACED's checkpoint (E25)
#   PROBE=1 scripts/kaggle/push_pretrain.sh fixpoint 2e-5   measure GPU memory and speed only (a few minutes)
# Needs the private dataset of scripts/kaggle/upload_data.sh. Output: kaggle kernels output <user>/fixpoint-p3-<arm>-<lr>
set -euo pipefail
arm=${1:?arm}; lr=${2:?lr}
root=$(git rev-parse --show-toplevel)
rev=$(git -C "$root" rev-parse "${3:-origin/main}")
git -C "$root" branch -r --contains "$rev" | grep -q . || { echo "$rev is not on origin" >&2; exit 1; }
user=$(kaggle config view 2>/dev/null | sed -n 's/^- username: //p')
[[ -n $user ]] || { echo "kaggle CLI not signed in" >&2; exit 1; }
dataset=fixpoint-p3-encoder; [[ $arm == pdbert ]] && dataset=fixpoint-p3-encoder-deps
name=fixpoint-p3-$arm-${lr/-/m}; [[ ${INIT:-unixcoder} == traced ]] && name=fixpoint-p3-traced-$arm-${lr/-/m}; [[ ${PROBE:-0} == 1 ]] && name=fixpoint-p3-probe
dir=$(mktemp -d)
# The kernel runs the job script of the same commit it checks out, not this working tree's copy.
git -C "$root" show "$rev:scripts/kaggle/pretrain_job.sh" > "$dir/pretrain_job.sh"
REV=$rev ARM=$arm LR=$lr INIT=${INIT:-unixcoder} PROBE=${PROBE:-0} PROBE_LENGTHS=${PROBE_LENGTHS:-} DATA=/kaggle/input/$dataset python3 -I - "$dir/pretrain_job.sh" "$dir/kernel.py" <<'PY'
import os, sys
job, out = sys.argv[1:]
env = {k: os.environ[k] for k in ("REV", "ARM", "LR", "INIT", "DATA", "PROBE", "PROBE_LENGTHS")}
open(out, "w").write(
    "import os, subprocess, sys\n"
    f"env = dict(os.environ, **{env!r})\n"
    f"sys.exit(subprocess.run(['bash', '-c', {open(job).read()!r}], env=env).returncode)\n")
PY
sources="\"$user/$dataset\""; [[ ${PROBE:-0} == 1 ]] && sources=""  # the probe needs no data
cat > "$dir/kernel-metadata.json" <<JSON
{"id": "$user/$name", "title": "$name", "code_file": "kernel.py", "language": "python",
 "kernel_type": "script", "is_private": true, "enable_gpu": true, "enable_internet": true,
 "dataset_sources": [$sources], "competition_sources": [], "kernel_sources": []}
JSON
# Free tier only: GPU T4 x2 draws on the free weekly GPU quota. Never pass a paid accelerator or machine shape.
kaggle kernels push -p "$dir" --accelerator NvidiaTeslaT4
echo "$name rev=$rev"
