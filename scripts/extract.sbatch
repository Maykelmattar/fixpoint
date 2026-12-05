#!/bin/bash
# Fact extraction for a directory of target specs inside the analyzers image, one array task
# per spec. Submit from the repository root:
#   OSCS=/path/to/open-source-case-studies \
#   sbatch --array=0-$(( $(ls targets/oscs/*.yaml | wc -l) - 1 )) scripts/extract.sbatch targets/oscs
# $OSCS is bound at /oscs and exported as OSCS=/oscs, so specs that name sources as ${OSCS}/...
# (targets/oscs) and specs written by `fixpoint import-oscs /oscs/...` inside the image both work.
#SBATCH --job-name=fixpoint-extract
#SBATCH --cpus-per-task=16
#SBATCH --mem=32G
#SBATCH --time=04:00:00
#SBATCH --output=runs/extract-%A_%a.log
set -euo pipefail

IMAGE=${IMAGE:-containers/analyzers.sif}
mapfile -t specs < <(ls "$1"/*.yaml)
spec=${specs[$SLURM_ARRAY_TASK_ID]}

apptainer run -B "$PWD:/fixpoint" -B "${OSCS:?set OSCS to the case studies checkout}:/oscs" --env OSCS=/oscs --pwd /fixpoint "$IMAGE" \
  extract "/fixpoint/$spec" --out /fixpoint/out --jobs "$SLURM_CPUS_PER_TASK" --timeout 7200
