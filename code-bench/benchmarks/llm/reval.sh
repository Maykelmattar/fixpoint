#!/usr/bin/env bash
# REval (Chen et al., ICSE 2025, arXiv:2403.16437) with the authors' evaluation.py,
# prompts and scoring (third_party/REval), served through a local vLLM OpenAI-compatible
# server in the `codebench` conda env.
#
# Paper settings and their sources:
#   PROMPT_TYPE=direct   Section IV-C & Table III (few-shot direct prompting; cot also supported)
#   TEMP=0.8             Section IV-D & evaluation.py / inference.py (default=0.8)
#   REPEATS=5            Section IV-D ("repeated five times") & batch_run.py (num_repeats=5)
#   max_tokens           256 (direct) / 1024 (cot), Section IV-D & inference.py (Model.__init__)
#   stop=['[/ANSWER]']   inference.py (VllmClientModel.infer)
#   DTYPE=auto, TP=1     start_server.sh (--dtype auto --tensor-parallel-size)
#   GPU_UTIL=0.9         benchmarks/llm/serve.sh
#
#   benchmarks/llm/reval.sh <HF id or local path> [name]
#   Results and score.json land in runs/llm/reval/<name>/.
set -euo pipefail
# FlashInfer's sampler JIT-compiles CUDA kernels and needs nvcc; vLLM's own sampler does not.
export VLLM_USE_FLASHINFER_SAMPLER=${VLLM_USE_FLASHINFER_SAMPLER:-0}

model=${1:?HF id or local checkpoint path}
name=${2:-$(basename "$model")}
root=$(cd "$(dirname "$0")/../.." && pwd)
reval=$root/third_party/REval
out=$root/runs/llm/reval/$name

prompt_type=${PROMPT_TYPE:-direct}
case $prompt_type in
  direct|cot) ;;
  *) echo "PROMPT_TYPE must be direct or cot, got: $prompt_type" >&2; exit 2 ;;
esac
temp=${TEMP:-0.8}
repeats=${REPEATS:-5}
port=${PORT:-8000}
dtype=${DTYPE:-auto}
tp=${TP:-1}
gpu_util=${GPU_UTIL:-0.9}
concurrent=${CONCURRENT:-1}
server_timeout=${SERVER_TIMEOUT:-600}

python=$(conda run -n codebench which python)
vllm=$(conda run -n codebench which vllm)

mkdir -p "$out"

server_pid=""
cleanup() {
  if [[ -n $server_pid ]] && kill -0 "$server_pid" 2>/dev/null; then
    kill "$server_pid" 2>/dev/null || true
    wait "$server_pid" 2>/dev/null || true
  fi
}
trap cleanup EXIT INT TERM

server_args=(
  serve "$model"
  --served-model-name "$name"
  --dtype "$dtype"
  --port "$port"
  --tensor-parallel-size "$tp"
  --gpu-memory-utilization "$gpu_util"
)
if [[ -n ${MAX_LEN:-} ]]; then
  server_args+=(--max-model-len "$MAX_LEN")
fi

"$vllm" "${server_args[@]}" >"$out/server.log" 2>&1 &
server_pid=$!

server_ready() {
  if command -v curl >/dev/null 2>&1; then
    curl -sf --max-time 2 "http://127.0.0.1:${port}/v1/models" >/dev/null 2>&1
  else
    python3 -c "import sys, urllib.request; urllib.request.urlopen(sys.argv[1], timeout=2).read()" \
      "http://127.0.0.1:${port}/v1/models" >/dev/null 2>&1
  fi
}

elapsed=0
while ! server_ready; do
  if ! kill -0 "$server_pid" 2>/dev/null; then
    echo "vLLM server exited before becoming ready. Log ($out/server.log):" >&2
    tail -n 50 "$out/server.log" >&2 || true
    exit 1
  fi
  if (( elapsed >= server_timeout )); then
    echo "Timed out after ${server_timeout}s waiting for vLLM server on port $port" >&2
    exit 1
  fi
  sleep 1
  elapsed=$((elapsed + 1))
done

write_configs() {
  local cfg_dir=$1
  python3 - "$cfg_dir" "$name" "$model" "$prompt_type" "$port" "$tp" "$temp" <<'PY'
import json
import sys
from pathlib import Path

cfg_dir = Path(sys.argv[1])
name, model, prompt_type = sys.argv[2], sys.argv[3], sys.argv[4]
port, tp, temp = int(sys.argv[5]), int(sys.argv[6]), float(sys.argv[7])
ordinals = list(range(tp))
for task in ("coverage", "state", "path", "output", "consistency"):
    cfg = {
        "task": task,
        "prompt_type": prompt_type,
        "port": port,
        "model_id": name,
        "model_path": model,
        "num_gpus": tp,
        "gpu_ordinals": ordinals,
        "temp": temp,
    }
    (cfg_dir / f"{task}.json").write_text(json.dumps(cfg, indent=2) + "\n")
PY
}

tasks=(coverage state path output)
for r in $(seq 1 "$repeats"); do
  run_dir=$out/run_$r
  mkdir -p "$run_dir/configs" "$run_dir/logs"
  ln -sfn "$reval/data" "$run_dir/data"
  ln -sfn "$reval/prompts" "$run_dir/prompts"
  write_configs "$run_dir/configs"

  if [[ $concurrent == 1 ]]; then
    pids=()
    for task in "${tasks[@]}"; do
      (
        cd "$run_dir"
        "$python" "$reval/evaluation.py" run -i "$run_dir/configs/${task}.json"
      ) >"$run_dir/logs/${task}.log" 2>&1 &
      pids+=($!)
    done
    fail=0
    for pid in "${pids[@]}"; do
      wait "$pid" || fail=1
    done
    if [[ $fail != 0 ]]; then
      echo "One or more REval tasks failed in repeat $r (see $run_dir/logs/)" >&2
      exit 1
    fi
  else
    for task in "${tasks[@]}"; do
      (
        cd "$run_dir"
        "$python" "$reval/evaluation.py" run -i "$run_dir/configs/${task}.json"
      ) >"$run_dir/logs/${task}.log" 2>&1
    done
  fi

  (
    cd "$run_dir"
    "$python" "$reval/evaluation.py" run -i "$run_dir/configs/consistency.json"
  ) >"$run_dir/logs/consistency.log" 2>&1
done

info=$(python3 -c 'import sys; print(f"{sys.argv[1]}_{sys.argv[2]}_temp{float(sys.argv[3])}")' "$name" "$prompt_type" "$temp")
"$python" -I "$root/benchmarks/llm/reval_score.py" \
  --run "$out" \
  --model "$model" \
  --name "$name" \
  --prompt-type "$prompt_type" \
  --temp "$temp" \
  --info "$info" \
  --output "$out/score.json"
