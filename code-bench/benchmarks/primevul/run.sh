#!/usr/bin/env bash
# PrimeVul encoder fine-tuning, using the authors' standard binary-classification recipe.
set -euo pipefail
model=${1:?model: traced | unixcoder | codebert | graphcodebert | HF id or path}
root=$(cd "$(dirname "$0")/../.." && pwd)
seed=${SEED:-123456}
python=${PYTHON:-$(conda run -n traced which python)}
data=$root/data/primevul
[[ ${SMOKE:-0} == 1 ]] && data=$root/data/primevul/smoke
[[ ${DEVICE:-cuda} == cpu ]] && export CUDA_VISIBLE_DEVICES=""
case $model in
  traced) model_path=$root/data/raw/traced/ICSE_2024_release_20231110/checkpoints/traced_2e-5 ;;
  unixcoder) model_path=microsoft/unixcoder-base-nine ;;
  codebert) model_path=microsoft/codebert-base ;;
  graphcodebert) model_path=microsoft/graphcodebert-base ;;
  *) model_path=$model ;;
esac
name=$(basename "$model")
suffix=$([[ ${SMOKE:-0} == 1 ]] && echo -smoke || true)
out=${2:-$root/runs/primevul/$name-seed$seed$suffix}
mkdir -p "$out"
epochs=10
[[ ${SMOKE:-0} == 1 ]] && epochs=1
"$python" "$root/benchmarks/primevul/train.py" --model "$model_path" --data "$data" --out "$out" --seed "$seed" --epochs "$epochs" \
  --precision "${PRECISION:-fp32}"
"$python" -I "$root/benchmarks/primevul/score.py" --predictions-test "$out/predictions_test.jsonl" --predictions-paired "$out/predictions_paired.jsonl" --run "$out" ${PAIRS:+--pairs "$PAIRS"} | tee "$out/score.json"
[[ ${KEEP_MODEL:-0} == 1 ]] || rm -rf "$out/model"
