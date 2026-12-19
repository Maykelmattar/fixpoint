# Sourced by the jobs and before submission. Slurm reads SBATCH_* on the submit host.
: "${SBATCH_PARTITION:?export SBATCH_PARTITION for this job}"
: "${SBATCH_ACCOUNT:?export SBATCH_ACCOUNT for this job}"
: "${FIXPOINT_IMAGES:?export FIXPOINT_IMAGES as an absolute shared directory}"
[[ $FIXPOINT_IMAGES == /* ]] || { echo "FIXPOINT_IMAGES must be absolute" >&2; exit 1; }
