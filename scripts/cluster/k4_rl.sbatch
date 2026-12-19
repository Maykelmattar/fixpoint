#!/bin/bash
#SBATCH --job-name=fixpoint-k4
#SBATCH --nodes=1
#SBATCH --gres=gpu:2
#SBATCH --cpus-per-task=16
#SBATCH --mem=128G
#SBATCH --time=06:00:00
#SBATCH --output=runs/k4-rl-%j.log
set -euo pipefail
source scripts/cluster/site.sh
case ${1:-} in
    fixpoint|shuffled) arm=$1 ;;
    *) echo "Expected arm fixpoint or shuffled" >&2; exit 2 ;;
esac
export IMAGE=$FIXPOINT_IMAGES/train.sif
for file in "$IMAGE" configs/k4/{facts.txt,decontamination.log} \
    runs/k4/{fixpoint.jsonl,fixpoint.balance.json,shuffled.jsonl} tasks/eval.jsonl; do
    [[ -s $file ]] || { echo "Missing or empty K4 input: $file" >&2; exit 1; }
done
exec bash scripts/train.sbatch training/rl.toml experiments/K4-llm/pilot.toml "experiments/K4-llm/$arm.toml"
