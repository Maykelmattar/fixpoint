#!/bin/bash
#SBATCH --job-name=fixpoint-images
#SBATCH --nodes=1
#SBATCH --gres=gpu:1
#SBATCH --cpus-per-task=8
#SBATCH --mem=64G
#SBATCH --time=06:00:00
#SBATCH --output=runs/images-%j.log
set -euo pipefail
source scripts/cluster/site.sh

mkdir -p "$FIXPOINT_IMAGES"
for image in train analyzers; do
    apptainer build "$FIXPOINT_IMAGES/$image.sif" "containers/$image.def"
    sha256sum "$FIXPOINT_IMAGES/$image.sif"
done
