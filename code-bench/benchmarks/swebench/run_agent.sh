#!/usr/bin/env bash
# Run mini-swe-agent (the SWE-bench bash-only leaderboard scaffold) on SWE-bench Verified.
# Every model, ours or a baseline, goes through the same scaffold and config, so the
# resolved rates are comparable with each other and with the bash-only leaderboard.
#
#   benchmarks/swebench/run_agent.sh <model> [extra mini-extra flags...]
#     model: the name the model is served under. Local/cluster vLLM models use
#            local-vllm.yaml; hosted ones (e.g. anthropic/claude-...) skip it with HOSTED=1.
#   OUT      output directory (default runs/swebench/<model>)
#   CONFIG   mini-swe-agent config (default swebench.yaml, which needs tool calls: serve with
#            --enable-auto-tool-choice --tool-call-parser <parser>; swebench_backticks.yaml does not)
#   WORKERS  parallel instances (default 4)
#   Examples:
#     benchmarks/swebench/run_agent.sh Qwen/Qwen2.5-Coder-7B-Instruct --slice 0:5
#     HOSTED=1 benchmarks/swebench/run_agent.sh anthropic/claude-sonnet-4-5-20250929
set -euo pipefail

model=${1:?model name as served}
shift
here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/../.." && pwd)
out=${OUT:-$root/runs/swebench/${model//\//__}}
configs=(-c "${CONFIG:-swebench.yaml}")
[[ ${HOSTED:-0} == 1 ]] || configs+=(-c "$here/local-vllm.yaml")

uv run --project "$here" mini-extra swebench \
  "${configs[@]}" \
  --model "$model" \
  --subset verified \
  --split test \
  --workers "${WORKERS:-4}" \
  --output "$out" \
  "$@"
echo "predictions: $out/preds.json"
