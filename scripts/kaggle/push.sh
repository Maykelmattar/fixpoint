#!/usr/bin/env bash
# Push and start one private Kaggle kernel (GPU T4 x2) that runs M1 indices at a pushed commit.
#   scripts/kaggle/push.sh <name> "<indices>" [rev]   e.g. scripts/kaggle/push.sh m1-d2a "36 39"
#   NO_PUSH=1 ...   only write the kernel folder and print its path (for a collaborator to upload in the web UI:
#                   new notebook, File > Import, GPU T4 x2, Internet on, Save & Run All)
# Needs the kaggle CLI signed in (~/.kaggle). Results: scripts/kaggle/fetch.sh <name>.
set -euo pipefail
name=${1:?name}; indices=${2:?indices}
root=$(git rev-parse --show-toplevel)
rev=$(git -C "$root" rev-parse "${3:-origin/main}")
git -C "$root" branch -r --contains "$rev" | grep -q . || { echo "$rev is not on origin" >&2; exit 1; }
[[ $indices =~ ^[0-9]+( [0-9]+)*$ ]] || { echo "indices: space-separated numbers" >&2; exit 2; }
user=$(kaggle config view 2>/dev/null | sed -n 's/^- username: //p'); user=${user:-collaborator}
dir=$(mktemp -d)
# The kernel runs the job script of the same commit it checks out, not this working tree's copy.
git -C "$root" show "$rev:scripts/kaggle/job.sh" > "$dir/job.sh"
# A script kernel uploads only its code file, so job.sh goes inside it.
REV=$rev INDICES=$indices python3 -I - "$dir/job.sh" "$dir/kernel.py" <<'PY'
import os, sys
job, out = sys.argv[1:]
body = open(job).read()
open(out, "w").write(
    "import os, subprocess, sys\n"
    f"env = dict(os.environ, REV={os.environ['REV']!r}, INDICES={os.environ['INDICES']!r})\n"
    f"sys.exit(subprocess.run(['bash', '-c', {body!r}], env=env).returncode)\n")
PY
cat > "$dir/kernel-metadata.json" <<JSON
{"id": "$user/fixpoint-$name", "title": "fixpoint-$name", "code_file": "kernel.py", "language": "python",
 "kernel_type": "script", "is_private": true, "enable_gpu": true, "enable_internet": true,
 "dataset_sources": [], "competition_sources": [], "kernel_sources": []}
JSON
if [[ ${NO_PUSH:-0} == 1 ]]; then echo "$dir"; exit 0; fi
# Free tier only: GPU T4 x2 draws on the free weekly GPU quota. Never pass a paid accelerator or machine shape.
kaggle kernels push -p "$dir" --accelerator NvidiaTeslaT4
echo "$name rev=$rev indices=$indices"
