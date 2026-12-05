#!/usr/bin/env bash
# Serve a model with vLLM's OpenAI-compatible server, for mini-swe-agent and verifiers evals.
#
#   benchmarks/llm/serve.sh <HF id or local path> [extra vllm serve flags...]
#   NAME     served model name (default: the model argument)
#   PORT     default 8000
#   MAX_LEN  max model length (default 32768)
set -euo pipefail
# FlashInfer's sampler JIT-compiles CUDA kernels and needs nvcc; vLLM's own sampler does not.
export VLLM_USE_FLASHINFER_SAMPLER=${VLLM_USE_FLASHINFER_SAMPLER:-0}

model=${1:?HF id or local checkpoint path}
shift
exec conda run -n codebench --no-capture-output vllm serve "$model" \
  --served-model-name "${NAME:-$model}" \
  --port "${PORT:-8000}" \
  --max-model-len "${MAX_LEN:-32768}" \
  --gpu-memory-utilization "${GPU_UTIL:-0.9}" \
  "$@"
