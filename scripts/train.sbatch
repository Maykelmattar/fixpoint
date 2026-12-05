#!/bin/bash
# Single-node RL with prime-rl inside the training image. Submit from the repository root:
#   sbatch scripts/train.sbatch training/rl.toml [more overlays...]
# prime-rl's local launcher splits the node's GPUs between vLLM inference and the trainer.
#SBATCH --job-name=fixpoint-rl
#SBATCH --nodes=1
#SBATCH --gres=gpu:8
#SBATCH --exclusive
#SBATCH --time=24:00:00
#SBATCH --output=runs/slurm-%j.log
set -euo pipefail

IMAGE=${IMAGE:-containers/train.sif}
configs=()
for config in "$@"; do configs+=(@ "/fixpoint/$config"); done

# Node-local compile caches, as prime-rl's own launcher sets them.
export TRITON_CACHE_DIR=/tmp/triton-$UID
export VLLM_CACHE_ROOT=/tmp/.vllm-cache-$UID

apptainer exec --nv -B "$PWD:/fixpoint" --pwd /app "$IMAGE" \
  /app/.venv/bin/rl "${configs[@]}" --no-monitors.prime
