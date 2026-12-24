#!/usr/bin/env bash
# Run M1 setup, encoder reproductions, and SemCoder evaluations on an SSH GPU host.
# Safe to rerun after a crash or disconnect: finished runs are skipped.
#
#   scripts/gpu/run.sh <setup|m1|semcoder|codellama|all>
#     FORCE=1        run even if nvidia-smi reports active GPU compute processes
#     NUM_GPUS=N     override GPU count detected from `nvidia-smi -L` (m1)
#     INDICES="0 5"  restrict m1 to a space-separated subset of matrix indices
set -euo pipefail

mode=${1:-}
case "$mode" in
  setup|m1|semcoder|codellama|all) ;;
  *)
    echo "Usage: scripts/gpu/run.sh <setup|m1|semcoder|codellama|all>" >&2
    exit 2
    ;;
esac

mkdir -p runs
{
  git rev-parse HEAD
  git submodule status
  nvidia-smi -L
} > runs/revision.txt

nvidia-smi

if [[ ${FORCE:-0} != 1 ]]; then
  procs=$(nvidia-smi --query-compute-apps=pid,process_name,used_memory --format=csv,noheader 2>/dev/null \
    | grep -v -i 'not supported' | sed '/^[[:space:]]*$/d' || true)
  if [[ -n $procs ]]; then
    echo "Refusing to run: GPU compute processes are already active (set FORCE=1 to override):" >&2
    echo "$procs" >&2
    exit 1
  fi
fi

run_setup() {
  bash code-bench/scripts/setup_envs.sh traced codebench
  uv sync --frozen
  bash code-bench/scripts/fetch_data.sh traced traced-full primevul
}

run_m1_worker() {
  local gpu=$1
  local num_gpus=$2
  shift 2
  local status=0
  local i log
  for i in "$@"; do
    if (( 10#$i % num_gpus != gpu )); then
      continue
    fi
    log="$m1_root/logs/${i}.log"
    if ! {
      echo "=== $(date -Iseconds) m1 index=$i gpu=$gpu ==="
      CUDA_VISIBLE_DEVICES=$gpu uv run python scripts/cluster/m1_encoders.py --index "$i"
    } >>"$log" 2>&1; then
      echo "$i" >> "$m1_root/failed.txt"
      status=1
    fi
  done
  return "$status"
}

run_m1() {
  # The matrix's own root (runs/m1, or runs/e2 under MATRIX_CONFIG=configs/e2_finetune.yaml): logs and failures of
  # one matrix never land in another's.
  m1_root=$(uv run python scripts/cluster/m1_encoders.py --root)
  mkdir -p "$m1_root/logs"
  local num_gpus
  if [[ -n ${NUM_GPUS:-} ]]; then
    num_gpus=$NUM_GPUS
  else
    num_gpus=$(nvidia-smi -L | grep -c '^GPU ')
  fi
  if ! [[ $num_gpus =~ ^[1-9][0-9]*$ ]]; then
    echo "Could not determine a positive GPU count (got: '$num_gpus')" >&2
    exit 1
  fi

  local -a indices=()
  if [[ -n ${INDICES:-} ]]; then
    read -r -a indices <<< "$INDICES"
  else
    mapfile -t indices < <(uv run python scripts/cluster/m1_encoders.py --list | cut -f1)
  fi
  if (( ${#indices[@]} == 0 )); then
    echo "No M1 indices selected." >&2
    exit 1
  fi
  local i
  for i in "${indices[@]}"; do
    if ! [[ $i =~ ^[0-9]+$ ]]; then
      echo "Invalid M1 index: $i" >&2
      exit 2
    fi
  done

  if [[ -f $m1_root/failed.txt ]]; then
    if [[ -z ${INDICES:-} ]]; then
      rm -f "$m1_root/failed.txt"
    else
      local tmp_failed line keep
      tmp_failed=$(mktemp)
      while IFS= read -r line; do
        [[ -z $line ]] && continue
        keep=1
        for i in "${indices[@]}"; do
          if [[ $line == "$i" ]]; then
            keep=0
            break
          fi
        done
        (( keep )) && echo "$line" >> "$tmp_failed"
      done < "$m1_root/failed.txt"
      if [[ -s $tmp_failed ]]; then
        mv "$tmp_failed" "$m1_root/failed.txt"
      else
        rm -f "$tmp_failed" "$m1_root/failed.txt"
      fi
    fi
  fi

  local -a pids=()
  local g
  for ((g = 0; g < num_gpus; g++)); do
    run_m1_worker "$g" "$num_gpus" "${indices[@]}" &
    pids+=($!)
  done

  local status=0
  local pid
  for pid in "${pids[@]}"; do
    if ! wait "$pid"; then
      status=1
    fi
  done
  return "$status"
}

has_lcb_eval() {
  local dir=$1
  local f
  shopt -s nullglob
  for f in "$dir"/*_eval.json; do
    if [[ -s $f ]]; then
      shopt -u nullglob
      return 0
    fi
  done
  shopt -u nullglob
  return 1
}

copy_lcb_eval() {
  local src_dir=$1
  local dst_dir=$2
  local f
  mkdir -p "$dst_dir"
  shopt -s nullglob
  for f in "$src_dir"/*_eval.json; do
    [[ -s $f ]] && cp "$f" "$dst_dir/"
  done
  shopt -u nullglob
}

run_semcoder_cruxeval() {
  local target=$1
  local model=$2
  local task=$3
  local mode=${task%_prediction}
  local name
  name=$(basename "$model")
  local cb_dir="code-bench/runs/llm/cruxeval/$name/monologue_temp0.2_$mode"
  local dst_dir="runs/llm/cruxeval/$name/monologue_temp0.2_$mode"
  local log="runs/llm/logs/${target}.log"

  if [[ -s $cb_dir/scored_results.json ]]; then
    echo "Skipping existing $cb_dir/scored_results.json" >>"$log"
    mkdir -p "$dst_dir"
    cp "$cb_dir/scored_results.json" "$dst_dir/scored_results.json"
    return 0
  fi
  if [[ -s $dst_dir/scored_results.json ]]; then
    echo "Skipping existing $dst_dir/scored_results.json" >>"$log"
    return 0
  fi

  if ! {
    echo "=== $(date -Iseconds) semcoder target=$target gpu=0 ==="
    CUDA_VISIBLE_DEVICES=0 MONOLOGUE=1 PRECISION=fp16 MAX_LEN=4096 TASKS=$task \
      bash code-bench/benchmarks/llm/cruxeval.sh "$model"
  } >>"$log" 2>&1; then
    return 1
  fi

  if [[ ! -s $cb_dir/scored_results.json ]]; then
    echo "Missing scored output: $cb_dir/scored_results.json" >>"$log"
    return 1
  fi
  mkdir -p "$dst_dir"
  cp "$cb_dir/scored_results.json" "$dst_dir/scored_results.json"
}

run_semcoder_lcb() {
  local target=$1
  local model=$2
  local name
  name=$(basename "$model")
  local cb_dir="code-bench/runs/llm/livecodebench/$name"
  local dst_dir="runs/llm/livecodebench/$name"
  local log="runs/llm/logs/${target}.log"

  if has_lcb_eval "$cb_dir"; then
    echo "Skipping existing LiveCodeBench eval in $cb_dir" >>"$log"
    copy_lcb_eval "$cb_dir" "$dst_dir"
    return 0
  fi
  if has_lcb_eval "$dst_dir"; then
    echo "Skipping existing LiveCodeBench eval in $dst_dir" >>"$log"
    return 0
  fi

  if ! {
    echo "=== $(date -Iseconds) semcoder target=$target gpu=0 ==="
    CUDA_VISIBLE_DEVICES=0 \
      bash code-bench/benchmarks/llm/livecodebench.sh "$model" codeexecution \
      --cot_code_execution --n 1 --stop "[/ANSWER]" --dtype float16
  } >>"$log" 2>&1; then
    return 1
  fi

  if ! has_lcb_eval "$cb_dir"; then
    echo "Missing scored output: $cb_dir/*_eval.json" >>"$log"
    return 1
  fi
  copy_lcb_eval "$cb_dir" "$dst_dir"
}

run_semcoder() {
  mkdir -p runs/llm/logs
  if [[ -f runs/llm/failed.txt ]]; then
    grep -v '^semcoder' runs/llm/failed.txt > runs/llm/failed.tmp || true
    mv runs/llm/failed.tmp runs/llm/failed.txt
  fi
  local status=0
  local pair model prefix
  for pair in "semcoder/semcoder_1030:semcoder" "semcoder/semcoder_s_1030:semcoder-s"; do
    model=${pair%%:*}
    prefix=${pair#*:}
    if ! run_semcoder_cruxeval "${prefix}-cruxeval-i" "$model" input_prediction; then
      echo "${prefix}-cruxeval-i" >> runs/llm/failed.txt
      status=1
    fi
    if ! run_semcoder_cruxeval "${prefix}-cruxeval-o" "$model" output_prediction; then
      echo "${prefix}-cruxeval-o" >> runs/llm/failed.txt
      status=1
    fi
    if ! run_semcoder_lcb "${prefix}-livecodebench-code-execution" "$model"; then
      echo "${prefix}-livecodebench-code-execution" >> runs/llm/failed.txt
      status=1
    fi
  done
  return "$status"
}

# REval and CRUXEval-X (C++) Phase 1 checks on CodeLlama-7B-Instruct, on GPU 0.
# Outputs and score.json stay under code-bench/runs/llm/ (fetched by fetch.sh).
run_codellama() {
  local model=codellama/CodeLlama-7b-Instruct-hf
  local name=CodeLlama-7b-Instruct-hf
  local status=0 target score
  mkdir -p runs/llm/logs
  if [[ -f runs/llm/failed.txt ]]; then
    grep -v -x -e codellama-reval -e codellama-cruxeval-x-cpp runs/llm/failed.txt > runs/llm/failed.tmp || true
    mv runs/llm/failed.tmp runs/llm/failed.txt
  fi
  for target in codellama-reval codellama-cruxeval-x-cpp; do
    if [[ $target == codellama-reval ]]; then
      score=code-bench/runs/llm/reval/$name/score.json
    else
      score=code-bench/runs/llm/cruxeval-x/$name/score.json
    fi
    if [[ -s $score ]]; then
      echo "Skipping existing $score" >>"runs/llm/logs/${target}.log"
      continue
    fi
    {
      echo "=== $(date -Iseconds) $target gpu=0 ==="
      if [[ $target == codellama-reval ]]; then
        CUDA_VISIBLE_DEVICES=0 bash code-bench/benchmarks/llm/reval.sh "$model"
      else
        CUDA_VISIBLE_DEVICES=0 LANGS=cpp bash code-bench/benchmarks/llm/cruxeval_x.sh "$model"
      fi
    } >>"runs/llm/logs/${target}.log" 2>&1 || echo "exit status $?" >>"runs/llm/logs/${target}.log"
    if [[ ! -s $score ]]; then
      echo "$target" >> runs/llm/failed.txt
      status=1
    fi
  done
  return "$status"
}

case "$mode" in
  setup)
    run_setup
    ;;
  codellama)
    run_codellama
    ;;
  m1)
    run_m1
    ;;
  semcoder)
    run_semcoder
    ;;
  all)
    run_setup
    overall=0
    run_m1 || overall=1
    run_semcoder || overall=1
    run_codellama || overall=1
    exit "$overall"
    ;;
esac
