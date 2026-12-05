#!/usr/bin/env bash
# Export a prime-rl checkpoint to Hugging Face safetensors (<checkpoint>/weights), the format
# code-bench's benchmarks load with vLLM:
#   scripts/export.sh runs/rl/checkpoints/step_300
#   ~/Workspace/code-bench/benchmarks/llm/evalplus.sh $PWD/runs/rl/checkpoints/step_300/weights
set -euo pipefail

checkpoint=${1:?prime-rl checkpoint directory}
IMAGE=${IMAGE:-containers/train.sif}
apptainer exec --nv -B "$PWD:/fixpoint" --pwd /app "$IMAGE" \
  /app/.venv/bin/python /app/tools/convert_dcp_to_bf16.py "/fixpoint/$checkpoint"
