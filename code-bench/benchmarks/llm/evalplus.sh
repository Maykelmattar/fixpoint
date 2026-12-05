#!/usr/bin/env bash
# HumanEval+ and MBPP+ with the official EvalPlus CLI (greedy decoding, as on its leaderboard).
#
#   benchmarks/llm/evalplus.sh <HF id or local path> [extra evalplus.evaluate flags...]
#   DATASETS  "humaneval mbpp" (default: both)
set -euo pipefail
# FlashInfer's sampler JIT-compiles CUDA kernels and needs nvcc; vLLM's own sampler does not.
export VLLM_USE_FLASHINFER_SAMPLER=${VLLM_USE_FLASHINFER_SAMPLER:-0}

model=${1:?HF id or local checkpoint path}
shift
root=$(cd "$(dirname "$0")/../.." && pwd)
out=$root/runs/llm/evalplus
mkdir -p "$out"

for dataset in ${DATASETS:-humaneval mbpp}; do
  conda run -n codebench --no-capture-output python -m evalplus.evaluate \
    --model "$model" \
    --dataset "$dataset" \
    --backend vllm \
    --greedy \
    --root "$out" \
    "$@"
done
