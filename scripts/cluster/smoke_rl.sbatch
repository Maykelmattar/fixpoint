#!/bin/bash
#SBATCH --job-name=fixpoint-smoke
#SBATCH --nodes=1
#SBATCH --gres=gpu:2
#SBATCH --cpus-per-task=16
#SBATCH --mem=128G
#SBATCH --time=02:00:00
#SBATCH --output=runs/smoke-%j.log
set -euo pipefail
source scripts/cluster/site.sh

export IMAGE=$FIXPOINT_IMAGES/train.sif
for file in "$IMAGE" runs/m0/train.jsonl runs/m0/decontamination.log tasks/eval.jsonl; do
    [[ -s $file ]] || { echo "Missing or empty smoke input: $file" >&2; exit 1; }
done
# Invoking with bash keeps this allocation. No nested sbatch.
exec bash scripts/train.sbatch training/rl.toml training/smoke.toml scripts/cluster/m0.toml
