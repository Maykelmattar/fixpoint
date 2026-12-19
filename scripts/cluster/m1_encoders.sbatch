#!/usr/bin/env bash
# One GPU per encoder reproduction. Submit array bounds from --list (63 elements).
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --gres=gpu:1
#SBATCH --cpus-per-task=8
#SBATCH --mem=64G
#SBATCH --time=24:00:00
#SBATCH --output=runs/m1-%A_%a.log
set -euo pipefail
source scripts/cluster/site.sh
root=${SLURM_SUBMIT_DIR:-$PWD}
cd "$root"
uv run python scripts/cluster/m1_encoders.py
