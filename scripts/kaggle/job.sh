#!/usr/bin/env bash
# Runs on a Kaggle GPU session (GPU T4 x2): clone the repository at a pushed commit, set up
# the TRACED environment and data, then run scripts/gpu/run.sh m1 on the selected indices.
# runs/ lives in /kaggle/working, so finished runs are kept even if the session is cut.
#   REV=<commit> INDICES="36 39" [MATRIX_CONFIG=configs/e2_finetune.yaml] bash job.sh
set -euo pipefail
: "${REV:?}" "${INDICES:?}"
start=$(date +%s)
stamp() { echo "=== $(date -Iseconds) +$(( $(date +%s) - start ))s $* ==="; }

stamp start; nvidia-smi
repo=/tmp/fixpoint
git clone -q https://github.com/Maykelmattar/fixpoint "$repo"
git -C "$repo" checkout -q "$REV"
# runs/ is tracked (runs/.gitkeep): replace it by the link, or the link would land inside it as runs/runs.
mkdir -p /kaggle/working/runs && rm -rf "$repo/runs" && ln -s /kaggle/working/runs "$repo/runs"
cd "$repo"

# conda: the Kaggle image may not ship it; micromamba behind a `conda` shim is enough for setup_envs.sh.
if ! command -v conda >/dev/null; then
  mkdir -p /tmp/mm/bin
  curl -fsSL https://micro.mamba.pm/api/micromamba/linux-64/latest | tar -xj -C /tmp/mm bin/micromamba
  export MAMBA_ROOT_PREFIX=/tmp/mm/root
  cat > /tmp/mm/bin/conda <<'SHIM'
#!/usr/bin/env bash
if [[ $1 == create ]]; then shift; exec /tmp/mm/bin/micromamba create -c conda-forge "$@"; fi
exec /tmp/mm/bin/micromamba "$@"
SHIM
  chmod +x /tmp/mm/bin/conda
  export PATH=/tmp/mm/bin:$PATH
fi
command -v uv >/dev/null || pip install -q uv
stamp env
bash code-bench/scripts/setup_envs.sh traced
# fetch_data.sh downloads with `conda run -n codebench gdown`; M1 needs nothing else from that env.
conda env list | awk '{print $1}' | grep -qx codebench || conda create -n codebench python=3.11 -y -q
conda run -n codebench pip install -q gdown
uv sync --frozen -q
stamp data
bash code-bench/scripts/fetch_data.sh traced traced-full  # PrimeVul (60-62) does not fit a Kaggle session
stamp m1
status=0
NUM_GPUS=2 INDICES="$INDICES" bash scripts/gpu/run.sh m1 || status=$?
stamp "done status=$status"
# A second copy of every score in the log, which Kaggle always keeps.
found=0
while IFS= read -r f; do found=$((found + 1)); echo "RESULT $f $(tr -d '\n' < "$f")"; done \
  < <(find /kaggle/working/runs -name 'score.json' -o -name 'result*.json' -o -name 'model_path.txt' | sort)
for failed in /kaggle/working/runs/*/failed.txt; do
  [[ -f $failed ]] && { echo "FAILED indices ($failed):"; cat "$failed"; }
done
(( found > 0 )) || { echo "no result files under /kaggle/working/runs" >&2; status=1; }
exit "$status"
