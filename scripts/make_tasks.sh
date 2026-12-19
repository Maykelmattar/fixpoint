#!/usr/bin/env bash
# Build tasks/train.jsonl and tasks/eval.jsonl from out/**/facts.jsonl, holding out whole
# projects for evaluation so it measures transfer to code the model never trained on.
#   scripts/make_tasks.sh                      # eval projects: 2048 semver khash
#   EVAL_PROJECTS="2048 jsmn" MAX_PER_FAMILY=100 scripts/make_tasks.sh
# For balanced training data, add --balance 0.6 to the train command below.
# This caps yes/no and pair answer shares and writes tasks/train.balance.json.
# FIXPOINT is the CLI to call (the analyzers image sets it to its own; default: uv run fixpoint).
set -euo pipefail
read -ra fixpoint <<< "${FIXPOINT:-uv run fixpoint}"

cd "$(dirname "$0")/.."
eval_projects=" ${EVAL_PROJECTS:-2048 semver khash} "
train=() eval=()
while IFS= read -r facts; do
  project=${facts#out/}
  project=${project%%/*}
  if [[ $eval_projects == *" $project "* ]]; then eval+=("$facts"); else train+=("$facts"); fi
done < <(find out -name facts.jsonl | sort)

args=(--max-per-family "${MAX_PER_FAMILY:-50}" --max-lines "${MAX_LINES:-300}")
"${fixpoint[@]}" tasks "${train[@]}" --out tasks/train.jsonl "${args[@]}"
"${fixpoint[@]}" tasks "${eval[@]}" --out tasks/eval.jsonl "${args[@]}"
