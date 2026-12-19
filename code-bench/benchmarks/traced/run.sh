#!/usr/bin/env bash
# Fine-tune and test one encoder on one TRACED task with TRACED's own scripts and
# the hyperparameters from its README and paper, then score with CodeXGLUE's evaluators.
#
#   benchmarks/traced/run.sh <task> <model> [output_dir]
#     task:  poj104 | devign | reveal | d2a
#     model: traced | unixcoder | codebert | graphcodebert | <HF id or local path>
#   SMOKE=1     run on data/traced/smoke (a few hundred rows, one epoch) to check the pipeline
#   SEED=42     random seed (the paper reports seed 42)
#   DEVICE=cpu  run without a GPU (drops --fp16, which needs CUDA); only sensible with SMOKE=1
#   KEEP_MODEL=1  keep the fine-tuned weights (deleted by default to save disk)
#   CLONE_BATCH POJ-104 batch size (default 8, the paper's; each example adds a positive and a
#               negative, so 8 needs >8 GB). Smaller batches change the in-batch negatives, so
#               lower it only for smoke runs on small GPUs.
#   PYTHON      interpreter of the `traced` env (default: conda env `traced`)
set -euo pipefail

task=${1:?task: poj104 | devign | reveal | d2a}
model=${2:?model: traced | unixcoder | codebert | graphcodebert | <HF id or path>}
root=$(cd "$(dirname "$0")/../.." && pwd)
seed=${SEED:-42}
python=${PYTHON:-$(conda run -n traced which python)}
data=$root/data/traced
if [[ $task == reveal && ${REVEAL_SPLIT:-carved} == full ]]; then
  data=$root/data/traced-full
fi
[[ ${SMOKE:-0} == 1 && ${REVEAL_SPLIT:-carved} != full ]] && data=$root/data/traced/smoke
fp16=--fp16
if [[ ${DEVICE:-cuda} == cpu ]]; then
  export CUDA_VISIBLE_DEVICES=""
  fp16=
fi

case $model in
  traced) model_path=$root/data/raw/traced/ICSE_2024_release_20231110/checkpoints/traced_2e-5 ;;
  unixcoder) model_path=microsoft/unixcoder-base-nine ;;
  codebert) model_path=microsoft/codebert-base ;;
  graphcodebert) model_path=microsoft/graphcodebert-base ;;
  *) model_path=$model ;;
esac
name=$(basename "$model")
suffix=$([[ ${SMOKE:-0} == 1 ]] && echo -smoke || true)
run_task=$task
[[ $task == reveal && ${REVEAL_SPLIT:-carved} == full ]] && run_task=reveal-full
out=${3:-$root/runs/traced/$run_task/$name-seed$seed$suffix}
mkdir -p "$out"
cd "$root/third_party/TRACED_ICSE_24"  # the scripts import modeling.py and utils/ from here

if [[ $task == poj104 ]]; then
  epochs=$([[ ${SMOKE:-0} == 1 ]] && echo 1 || echo 2)
  # The script evaluates on valid and keeps the best model every save_steps steps.
  save_steps=$([[ ${SMOKE:-0} == 1 ]] && echo 100 || echo 1000)
  "$python" run_finetune_clone.py \
    --task poj104 \
    --model_name_or_path "$model_path" \
    --train_batch_size "${CLONE_BATCH:-8}" \
    --eval_batch_size "${CLONE_BATCH:-8}" \
    --gradient_accumulation_steps 1 \
    --do_train \
    --do_eval \
    --do_test \
    --block_size 512 \
    --learning_rate 2e-5 \
    --num_train_epochs "$epochs" \
    --output_dir "$out" \
    --save_steps="$save_steps" \
    --seed "$seed" \
    $fp16 \
    --warmup_ratio 0.1 \
    --train_data_file "$data/clone/train.jsonl" \
    --eval_data_file "$data/clone/valid.jsonl" \
    --test_data_file "$data/clone/test.jsonl" \
    --overwrite_output_dir 2>&1 | tee "$out/log_finetune"
else
  case $task in
    devign) task_name=cxg_vd; dir=CodeXGLUE; metric=acc ;;
    reveal) task_name=rv_vd; dir=ReVEAL; metric=f1 ;;  # the paper reports F1 on ReVeal
    d2a) task_name=d2a_vd; dir=D2A; metric=acc ;;
    *) echo "unknown task: $task" >&2; exit 2 ;;
  esac
  epochs=$([[ ${SMOKE:-0} == 1 ]] && echo 1 || echo 5)
  steps=$([[ ${SMOKE:-0} == 1 ]] && echo 10 || echo 100)
  eval_args=(--do_eval --load_best_model_at_end --metric_for_best_model "$metric" --evaluation_strategy steps --eval_steps "$steps")
  validation_args=(--validation_file "$data/vul_detect/$dir/valid_func.csv")
  if [[ $task == reveal && ${REVEAL_SPLIT:-carved} == full ]]; then
    eval_args=()
    # TRACED's script always loads a validation file (load_dataset fails on None). Without --do_eval it is never
    # evaluated, so the carved file only satisfies the loader and plays no part in selection.
    validation_args=(--validation_file "$root/data/traced/vul_detect/$dir/valid_func.csv")
  fi
  "$python" run_finetune_vul_detect.py \
    --task_name "$task_name" \
    --model_name_or_path "$model_path" \
    --per_device_eval_batch_size 8 \
    --per_device_train_batch_size 8 \
    --gradient_accumulation_steps 1 \
    --do_train \
    --do_predict \
    "${eval_args[@]}" \
    --max_seq_length 512 \
    --learning_rate 8e-6 \
    --num_train_epochs "$epochs" \
    --output_dir "$out" \
    --save_steps="$steps" \
    --logging_steps="$steps" \
    --save_total_limit=1 \
    --seed "$seed" \
    $fp16 \
    --warmup_ratio 0.05 \
    --train_file "$data/vul_detect/$dir/train_func.csv" \
    "${validation_args[@]}" \
    --test_file "$data/vul_detect/$dir/test_func.csv" \
    --overwrite_output_dir 2>&1 | tee "$out/log_finetune"
  rm -rf "$out"/checkpoint-*  # keep only the final model to save disk
fi

score_name=$task
[[ $task == reveal && ${REVEAL_SPLIT:-carved} == full ]] && score_name=reveal-full
"$python" -I "$root/benchmarks/traced/score.py" --task "$task" --name "$score_name" --data "$data" --run "$out" | tee "$out/score.json"
# Fine-tuned weights are ~500 MB per run; keep them only when asked.
[[ ${KEEP_MODEL:-0} == 1 ]] || rm -rf "$out"/pytorch_model.bin "$out"/checkpoint-best-map "$out"/checkpoint-last
