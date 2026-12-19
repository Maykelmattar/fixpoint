#!/usr/bin/env bash
# CRUXEval with the official inference and scoring code (third_party/cruxeval), using the
# settings of its run scripts: raw prompts (no chat template) through offline vLLM,
# 10 samples per problem at T=0.2, bf16; pass@1 and pass@5 from evaluate_generations.py.
# cruxeval_main.py runs upstream main.py with two API shims for current vLLM/transformers.
#
#   benchmarks/llm/cruxeval.sh <HF id or local path> [name]
#   TASKS     "output_prediction input_prediction" (default: both)
#   COT=1     chain-of-thought prompts (max_length_generation 2048, as upstream)
#   LIMIT     only the first N problems, to check the pipeline (scores are then partial)
set -euo pipefail
# FlashInfer's sampler JIT-compiles CUDA kernels and needs nvcc; vLLM's own sampler does not.
export VLLM_USE_FLASHINFER_SAMPLER=${VLLM_USE_FLASHINFER_SAMPLER:-0}

model=${1:?HF id or local checkpoint path}
name=${2:-$(basename "$model")}
root=$(cd "$(dirname "$0")/../.." && pwd)
crux=$root/third_party/cruxeval
python=$(conda run -n codebench which python)
cot=${COT:-0}
monologue=${MONOLOGUE:-0}
end=${LIMIT:-800}
precision=${PRECISION:-bf16}
if [[ -n ${MAX_LEN:-} ]]; then
  max_len=$MAX_LEN
elif [[ $monologue == 1 ]]; then
  max_len=4096
elif [[ $cot == 1 ]]; then
  max_len=2048
else
  max_len=1024
fi
n_samples=${N_SAMPLES:-10}
batch_size=${BATCH_SIZE:-10}

prefix=""
if [[ $monologue == 1 ]]; then
  prefix=monologue_
elif [[ $cot == 1 ]]; then
  prefix=cot_
fi

for task in ${TASKS:-output_prediction input_prediction}; do
  mode=${task%_prediction}
  run=$root/runs/llm/cruxeval/$name/${prefix}temp0.2_$mode
  mkdir -p "$run"
  extra=()
  if [[ $cot == 1 && $monologue != 1 ]]; then extra=(--cot); fi
  "$python" "$root/benchmarks/llm/cruxeval_main.py" "$crux/inference" \
    --model "$model" \
    --trust_remote_code \
    --tasks "$task" \
    --batch_size "$batch_size" \
    --n_samples "$n_samples" \
    --max_length_generation "$max_len" \
    --precision "$precision" \
    --limit 800 \
    --temperature 0.2 \
    --save_generations \
    --save_generations_path "$run/shard_0.json" \
    --start 0 \
    --end "$end" \
    --shuffle \
    --tensor_parallel_size 1 \
    "${extra[@]}"
  # SemCoder's process_cruxeval.py extraction, otherwise upstream generation handling.
  if [[ $monologue == 1 ]]; then
    "$python" -I -c 'import json,sys; sys.path.insert(0,sys.argv[3]); from cruxeval_semcoder import extract; d=json.load(open(sys.argv[1])); mode=sys.argv[4]; json.dump({f"sample_{k}":[extract(x,mode) for x in v] for k,v in d.items()}, open(sys.argv[2], "w"), indent=4)' \
      "$run/shard_0_raw.json" "$run/generations.json" "$root/benchmarks/llm" "$mode"
  else
    "$python" -I -c 'import json,sys; d=json.load(open(sys.argv[1])); json.dump({f"sample_{k}": v for k, v in d.items()}, open(sys.argv[2], "w"), indent=4)' \
      "$run/shard_0.json" "$run/generations.json"
  fi
  if [[ $end != 800 ]]; then
    echo "LIMIT=$end: generations in $run (the official scorer needs all 800 problems)"
    continue
  fi
  (cd "$crux/evaluation" && "$python" evaluate_generations.py \
    --generations_path "$run/generations.json" \
    --scored_results_path "$run/scored_results.json" \
    --mode "$mode")
done
