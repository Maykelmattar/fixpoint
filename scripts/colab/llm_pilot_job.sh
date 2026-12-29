#!/usr/bin/env bash
# Runs on a Colab A100 (notebooks/colab_llm_pilot.ipynb): the K4-llm pilot as its Amendment 1 registers it, with
# scripts/llm/grpo_pilot.py (TRL GRPO, vLLM in the same process, one GPU).
#   REV=<commit> TRAIN=<train.jsonl> TRAIN_SHA256=<sha256> OUT_ROOT=<dir> [MICRO_BATCH=4] bash llm_pilot_job.sh
# Order: the initial policy's evaluation (v0), then each arm's 10 updates and its final evaluation (v10).
# MICRO_BATCH may be lowered (2, then 1) only after an out-of-memory failure (Amendment 1); it does not change an
# update, which still uses 16 rollouts.
# Output: <OUT_ROOT>/llm-pilot with provenance.txt, versions.txt, job.log, eval-*.jsonl and per arm settings.json and
# log_history.json and memory.json (no model weights).
set -euo pipefail
: "${REV:?}" "${TRAIN:?}" "${TRAIN_SHA256:?}" "${OUT_ROOT:?}"
MICRO_BATCH=${MICRO_BATCH:-4}
[[ $MICRO_BATCH == 4 || $MICRO_BATCH == 2 || $MICRO_BATCH == 1 ]] || { echo "MICRO_BATCH: 4, 2 or 1" >&2; exit 2; }
out=$OUT_ROOT/llm-pilot
rm -rf "$out"; mkdir -p "$out"
start=$(date +%s)
stamp() { echo "=== $(date -Iseconds) +$(( $(date +%s) - start ))s $* ===" | tee -a "$out/job.log"; }

stamp start; nvidia-smi | tee -a "$out/job.log"
echo "$TRAIN_SHA256  $TRAIN" | sha256sum -c -  # the registered training sample
repo=/tmp/fixpoint
rm -rf "$repo"
git clone -q https://github.com/Maykelmattar/fixpoint "$repo"
git -C "$repo" checkout -q "$REV"
cd "$repo"
stamp env
# uv builds the environment: it needs no ensurepip, which Colab's system Python may lack.
pip install -q uv
uv venv -q -p 3.12 /tmp/pilot-env
py=/tmp/pilot-env/bin/python
uv pip install -q --python "$py" trl==1.21.0 vllm==0.35.0
uv pip freeze --python "$py" > "$out/versions.txt"
# One frozen snapshot of the model for every step; its revision is recorded.
model=$("$py" -c "from huggingface_hub import snapshot_download; print(snapshot_download('Qwen/Qwen3-1.7B'))")
printf 'rev %s\nmodel Qwen/Qwen3-1.7B\nmodel revision %s\ntrain sha256 %s\nmicro batch %s\ngpu %s\n' "$REV" \
  "$(basename "$model")" "$TRAIN_SHA256" "$MICRO_BATCH" \
  "$(nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader)" > "$out/provenance.txt"
cp "$TRAIN" "$out/train.jsonl"
run() { stamp "$*"; "$py" scripts/llm/grpo_pilot.py "$@" 2>&1 | tee -a "$out/job.log"; return "${PIPESTATUS[0]}"; }
run eval --model "$model" --eval tasks/eval.jsonl --out "$out/eval-v0.jsonl"
for arm in fixpoint shuffled; do
  run train --model "$model" --train "$out/train.jsonl" --arm "$arm" --out "$out/$arm" --micro-batch "$MICRO_BATCH"
  run eval --model "$out/$arm/final" --eval tasks/eval.jsonl --out "$out/eval-$arm-v10.jsonl"
  rm -rf "$out/$arm/final"  # weights stay on the runtime only
done
stamp done
ls -la "$out"
