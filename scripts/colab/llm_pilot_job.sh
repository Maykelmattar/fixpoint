#!/usr/bin/env bash
# Runs on a Colab A100 (notebooks/colab_llm_pilot.ipynb): the K4-llm pilot as its Amendment 1 registers it, with
# scripts/llm/grpo_pilot.py (TRL GRPO, vLLM in the same process, one GPU).
#   REV=<commit> TRAIN=<train.jsonl> TRAIN_SHA256=<sha256> OUT_ROOT=<dir> bash llm_pilot_job.sh
# Order: the initial policy's evaluation (v0), then each arm's 10 updates and its final evaluation (v10).
# Output: <OUT_ROOT>/llm-pilot with provenance.txt, versions.txt, eval-*.jsonl and per arm settings.json and
# log_history.json (no model weights).
set -euo pipefail
: "${REV:?}" "${TRAIN:?}" "${TRAIN_SHA256:?}" "${OUT_ROOT:?}"
MODEL=${MODEL:-Qwen/Qwen3-1.7B}
start=$(date +%s)
stamp() { echo "=== $(date -Iseconds) +$(( $(date +%s) - start ))s $* ==="; }

stamp start; nvidia-smi
echo "$TRAIN_SHA256  $TRAIN" | sha256sum -c -  # the registered training sample
repo=/tmp/fixpoint
rm -rf "$repo"
git clone -q https://github.com/Maykelmattar/fixpoint "$repo"
git -C "$repo" checkout -q "$REV"
cd "$repo"
stamp env
python -m venv /tmp/pilot-env
py=/tmp/pilot-env/bin/python
"$py" -m pip install -q -U pip
"$py" -m pip install -q trl==1.21.0 vllm==0.35.0
out=$OUT_ROOT/llm-pilot
rm -rf "$out"; mkdir -p "$out"
"$py" -m pip freeze > "$out/versions.txt"
printf 'rev %s\nmodel %s\ntrain sha256 %s\ngpu %s\n' "$REV" "$MODEL" "$TRAIN_SHA256" \
  "$(nvidia-smi --query-gpu=name,memory.total --format=csv,noheader)" > "$out/provenance.txt"
cp "$TRAIN" "$out/train.jsonl"
run() { stamp "$*"; "$py" scripts/llm/grpo_pilot.py "$@" 2>&1 | tee -a "$out/job.log"; return "${PIPESTATUS[0]}"; }
run eval --model "$MODEL" --eval tasks/eval.jsonl --out "$out/eval-v0.jsonl"
for arm in fixpoint shuffled; do
  run train --model "$MODEL" --train "$out/train.jsonl" --arm "$arm" --out "$out/$arm"
  run eval --model "$out/$arm/final" --eval tasks/eval.jsonl --out "$out/eval-$arm-v10.jsonl"
  rm -rf "$out/$arm/final"  # weights stay on the runtime only
done
stamp done
ls -la "$out"
