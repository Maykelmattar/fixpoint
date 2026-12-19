#!/usr/bin/env bash
# Human-run K3 sweep after the TRACED setup in code-bench/README.md.
# Then run uv run python scripts/power/collect.py and uv run python scripts/power/power_analysis.py.
set -euo pipefail
cd "$(dirname "$0")/../.."
if [[ ${SMOKE:-0} == 1 ]]; then
  echo "K3 requires full test splits. Unset SMOKE to launch." >&2
  exit 2
fi

for task in devign reveal d2a; do
  for model in unixcoder traced; do
    for seed in 42 43 44; do
      out="$PWD/runs/power/$model-$task-seed$seed"
      [[ -f "$out/result.json" ]] && continue
      mkdir -p "$out"
      {
        echo "$(date -u) $model $task seed=$seed commit=$(git rev-parse HEAD) data=ICSE_2024_release_20231110"
        if command -v nvidia-smi >/dev/null; then nvidia-smi -L; fi
        time SEED="$seed" code-bench/benchmarks/traced/run.sh "$task" "$model" "$out"
      } 2>&1 | tee -a "$out/launcher.log"
      uv run python scripts/power/collect.py --record "$out" "$model" "$seed"
    done
  done
done
