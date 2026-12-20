#!/usr/bin/env bash
# CRUXEval-X with the authors' inference (third_party/cruxeval-x/inference/infer_vllm.py,
# matching script/infer_vllm.bash) and MultiPL-E execution scoring:
#   - 3-shot raw completion prompts (datasets/examples/<lang>.json; no chat template)
#   - greedy decoding (temperature=0, n=1, max_tokens=512, stop=["[/ANSWER]"])
#   - max_model_len=2048, max_num_batched_tokens=2048, max_num_seqs=10, gpu_memory_utilization=0.85
#   - tot_data_num=800 (all available problems per language; 733 for cpp)
#
#   benchmarks/llm/cruxeval_x.sh <HF id or local path> [name]
#   LANGS         space- or comma-separated languages, or "all" for all 19 (default: cpp)
#   TOT_DATA_NUM  upstream --tot_data_num (default: 800)
set -euo pipefail
# FlashInfer's sampler JIT-compiles CUDA kernels and needs nvcc; vLLM's own sampler does not.
export VLLM_USE_FLASHINFER_SAMPLER=${VLLM_USE_FLASHINFER_SAMPLER:-0}

model=${1:?HF id or local checkpoint path}
name=${2:-$(basename "$model")}
langs=${LANGS:-cpp}
tot_data_num=${TOT_DATA_NUM:-800}

root=$(cd "$(dirname "$0")/../.." && pwd)
crux=$root/third_party/cruxeval-x
out_root=$root/runs/llm/cruxeval-x
run=$out_root/$name
scorer=$root/benchmarks/llm/cruxeval_x_score.py
python=$(conda run -n codebench which python)

# Validate LANGS, format as Python list literal for infer_vllm.py, and check toolchains before GPU load.
langs_py=$("$python" -I "$scorer" --format-langs --langs "$langs")
"$python" -I "$scorer" --check-toolchains --langs "$langs"

mkdir -p "$run"
(cd "$crux" && "$python" "$crux/inference/infer_vllm.py" \
  --langs "$langs_py" \
  --model_name "$name" \
  --model_path "$model" \
  --tot_data_num "$tot_data_num" \
  --data_root "$crux/datasets/cruxeval-x" \
  --data_input_output "$crux/datasets/cruxeval_preprocessed" \
  --example_root "$crux/datasets/examples" \
  --example_input_output "$crux/datasets/examples_preprocessed" \
  --output_dir "$out_root")

"$python" -I "$scorer" \
  --run "$run" \
  --langs "$langs" \
  --cruxeval-x-dir "$crux" \
  --model "$model" \
  --output "$run/score.json"
