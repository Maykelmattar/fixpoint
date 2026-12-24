#!/usr/bin/env bash
# Push and start one private Kaggle kernel that runs scripts/kaggle/exec_job.sh (execution estimation).
#   scripts/kaggle/push_exec.sh <name> "<models>" ["<tasks>"] ["<seeds>"] [rev]
#   SMOKE=1 scripts/kaggle/push_exec.sh smoke unixcoder    a CPU session (no GPU quota), 64 examples per split
#   KERNEL_SOURCES="<user>/fixpoint-p3-fixpoint-2em5" scripts/kaggle/push_exec.sh e2 "fixpoint=/kaggle/input/**/p3/fixpoint-lr2e-5"
#     a model given as name=glob is the one pretraining output the glob matches, among the kernels' outputs
# GPU sessions use GPU T4 x2 (free weekly quota). Output: kaggle kernels output <user>/fixpoint-exec-<name>
set -euo pipefail
name=${1:?name}; models=${2:?models}; tasks=${3:-coverage value}; seeds=${4:-42 43 44}
root=$(git rev-parse --show-toplevel)
rev=$(git -C "$root" rev-parse "${5:-origin/main}")
git -C "$root" branch -r --contains "$rev" | grep -q . || { echo "$rev is not on origin" >&2; exit 1; }
user=$(kaggle config view 2>/dev/null | sed -n 's/^- username: //p')
[[ -n $user ]] || { echo "kaggle CLI not signed in" >&2; exit 1; }
dir=$(mktemp -d)
# KERNEL_SOURCES="<user>/<kernel> ..." mounts those kernels' outputs (pretraining runs) under /kaggle/input.
kernels=$(python3 -I -c 'import json, sys; print(json.dumps(sys.argv[1:]))' ${KERNEL_SOURCES:-})
# The kernel runs the job script of the same commit it checks out, not this working tree's copy.
git -C "$root" show "$rev:scripts/kaggle/exec_job.sh" > "$dir/exec_job.sh"
REV=$rev MODELS=$models TASKS=$tasks SEEDS=$seeds SMOKE=${SMOKE:-0} EPOCHS=${EPOCHS:-2} TRAIN=${TRAIN:-} \
  DATA=/kaggle/input/fixpoint-p3-exec python3 -I - "$dir/exec_job.sh" "$dir/kernel.py" <<'PY'
import os, sys
job, out = sys.argv[1:]
env = {k: os.environ[k] for k in ("REV", "MODELS", "TASKS", "SEEDS", "SMOKE", "EPOCHS", "TRAIN", "DATA")}
open(out, "w").write(
    "import os, subprocess, sys\n"
    f"env = dict(os.environ, **{env!r})\n"
    f"sys.exit(subprocess.run(['bash', '-c', {open(job).read()!r}], env=env).returncode)\n")
PY
gpu=true; [[ ${SMOKE:-0} == 1 ]] && gpu=false
cat > "$dir/kernel-metadata.json" <<JSON
{"id": "$user/fixpoint-exec-$name", "title": "fixpoint-exec-$name", "code_file": "kernel.py", "language": "python",
 "kernel_type": "script", "is_private": true, "enable_gpu": $gpu, "enable_internet": true,
 "dataset_sources": ["$user/fixpoint-p3-exec"], "competition_sources": [], "kernel_sources": $kernels}
JSON
# Free tier only: a CPU session, or GPU T4 x2 on the free weekly GPU quota. Never a paid accelerator or machine shape.
if [[ $gpu == true ]]; then kaggle kernels push -p "$dir" --accelerator NvidiaTeslaT4; else kaggle kernels push -p "$dir"; fi
echo "fixpoint-exec-$name rev=$rev"
