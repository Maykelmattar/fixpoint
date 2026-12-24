#!/usr/bin/env bash
# Runs on a Kaggle session: fine-tune and test encoders on execution estimation with scripts/p3/exec_finetune.py.
#   REV=<commit> MODELS="unixcoder traced ..." TASKS="coverage value" SEEDS="42 43 44" DATA=/kaggle/input/<dataset> \
#     [EPOCHS=2] [TRAIN=<max train examples>] [SMOKE=1] bash exec_job.sh
# A model is unixcoder, traced (the release's traced_2e-5), a folder with a checkpoint, or name=glob: the one folder
# with pytorch_model.bin that the glob matches (a pretraining output mounted from a kernel source), run as `name`.
# SMOKE=1 uses 64 examples per split, one epoch, on whatever device the session has (a CPU session uses no GPU quota).
# Results: /kaggle/working/runs/exec/<model>-<task>-seed<seed>/result.json, also printed as RESULT lines.
set -euo pipefail
: "${REV:?}" "${MODELS:?}" "${DATA:?}"
# Kaggle mounts a dataset at /kaggle/input/<name> or, on newer images, under /kaggle/input/datasets/<owner>/<name>.
if [[ ! -d $DATA && -d /kaggle/input ]]; then
  DATA=$(find /kaggle/input -maxdepth 4 -type d -name "$(basename "$DATA")" 2>/dev/null | head -1 || true)
fi
TASKS=${TASKS:-coverage value}; SEEDS=${SEEDS:-42 43 44}; EPOCHS=${EPOCHS:-2}
[[ -s $DATA/train.jsonl && -s $DATA/valid.jsonl && -s $DATA/test.jsonl ]] || { echo "no exec data in $DATA" >&2; ls -R /kaggle/input | head -20 >&2; exit 1; }
start=$(date +%s)
stamp() { echo "=== $(date -Iseconds) +$(( $(date +%s) - start ))s $* ==="; }

stamp start; nvidia-smi || true
repo=/tmp/fixpoint
git clone -q https://github.com/Maykelmattar/fixpoint "$repo"
git -C "$repo" checkout -q "$REV"
cd "$repo"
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
stamp env
bash code-bench/scripts/setup_envs.sh traced
py=$(conda run -n traced which python)
if [[ " $MODELS " == *" traced "* ]]; then
  conda env list | awk '{print $1}' | grep -qx codebench || conda create -n codebench python=3.11 -y -q
  conda run -n codebench pip install -q gdown
  bash code-bench/scripts/fetch_data.sh traced
fi
extra=(); [[ ${SMOKE:-0} == 1 ]] && { extra=(--smoke); EPOCHS=1; }
[[ -n ${TRAIN:-} ]] && extra+=(--max_train_samples "$TRAIN")
nvidia-smi >/dev/null 2>&1 && extra+=(--fp16)
status=0
resolve() {  # the one checkpoint folder matching a glob
  local -a hits=(); local p
  shopt -s globstar nullglob
  for p in $1; do [[ -f $p/pytorch_model.bin ]] && hits+=("$p"); done
  shopt -u globstar nullglob
  (( ${#hits[@]} == 1 )) || { echo "$1: ${#hits[@]} checkpoints: ${hits[*]}" >&2; return 1; }
  echo "${hits[0]}"
}
read -r -a models <<< "$MODELS"  # no glob expansion here: resolve() does it
for model in "${models[@]}"; do
  case $model in
    unixcoder) path=microsoft/unixcoder-base-nine ;;
    traced) path=$repo/code-bench/data/raw/traced/ICSE_2024_release_20231110/checkpoints/traced_2e-5 ;;
    *=*) path=$(resolve "${model#*=}") || { status=1; continue; }; model=${model%%=*}; echo "$model: $path" ;;
    *) path=$model ;;
  esac
  for task in $TASKS; do
    for seed in $SEEDS; do
      out=/kaggle/working/runs/exec/$(basename "$model")-$task-seed$seed; mkdir -p "$(dirname "$out")"
      stamp "$model $task seed=$seed"
      "$py" scripts/p3/exec_finetune.py --task "$task" --model_name_or_path "$path" --data "$DATA" \
        --output_dir "$out" --seed "$seed" --num_train_epochs "$EPOCHS" "${extra[@]}" 2>&1 \
        | tr '\r' '\n' | grep -v "it/s\]\|s/it\]" | tee "$out.log" || status=1
      [[ -f $out/result.json ]] && echo "RESULT $out $(tr -d '\n' < "$out/result.json")" || status=1
    done
  done
done
stamp "done status=$status"
exit "$status"
