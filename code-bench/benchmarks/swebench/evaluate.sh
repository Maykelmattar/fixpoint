#!/usr/bin/env bash
# Score SWE-bench Verified predictions with the official harness (Docker, prebuilt images).
#
#   benchmarks/swebench/evaluate.sh <preds.json | gold> <run_id> [extra harness flags...]
#     gold     evaluates the reference patches, to check the harness itself
#   WORKERS    parallel containers (default 4)
#   Example:   benchmarks/swebench/evaluate.sh gold harness-check -i psf__requests-1142
set -euo pipefail

predictions=${1:?preds.json or gold}
run_id=${2:?run id}
shift 2
here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/../.." && pwd)
reports=$root/runs/swebench/reports/$run_id
mkdir -p "$reports"
[[ $predictions == gold ]] || predictions=$(realpath "$predictions")
cd "$reports"  # the harness writes its per-instance logs under ./logs

uv run --project "$here" python -m swebench.harness.run_evaluation \
  --dataset_name SWE-bench/SWE-bench_Verified \
  --split test \
  --predictions_path "$predictions" \
  --max_workers "${WORKERS:-4}" \
  --run_id "$run_id" \
  --report_dir "$reports" \
  "$@"
