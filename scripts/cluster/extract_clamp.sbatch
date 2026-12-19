#!/bin/bash
#SBATCH --job-name=fixpoint-clamp
#SBATCH --nodes=1
#SBATCH --cpus-per-task=2
#SBATCH --mem=8G
#SBATCH --time=00:30:00
#SBATCH --output=runs/clamp-%j.log
set -euo pipefail
source scripts/cluster/site.sh

# Unlike the OSCS array, this is a single self-contained spec.
image=$FIXPOINT_IMAGES/analyzers.sif
[[ -s $image ]] || { echo "Missing analyzer image: $image" >&2; exit 1; }
analyze=(apptainer run -B "$PWD:/fixpoint" --pwd /fixpoint "$image")
mkdir runs/m0
"${analyze[@]}" extract tests/fixtures/clamp.yaml --out runs/m0 --tools eva,wp \
    --jobs "${SLURM_CPUS_PER_TASK:-2}" --timeout 600
test -s runs/m0/clamp/facts.jsonl
apptainer exec "$image" frama-c -version > runs/m0/clamp/version.txt
cp tests/fixtures/clamp.yaml runs/m0/clamp/
# Keep the smoke corpus separate from both the pilot and tracked task files.
"${analyze[@]}" tasks runs/m0/clamp/facts.jsonl --balance 0.6 --seed 42 --out runs/m0/train.jsonl
test -s runs/m0/train.jsonl
