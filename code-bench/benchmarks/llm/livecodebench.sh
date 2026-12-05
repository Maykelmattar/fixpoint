#!/usr/bin/env bash
# LiveCodeBench with its official runner (third_party/LiveCodeBench) and default sampling.
#
#   benchmarks/llm/livecodebench.sh <registered model> <scenario> [extra lcb_runner flags...]
#     registered model: a name from lcb_runner/lm_styles.py, e.g. Qwen/Qwen2.5-Coder-7B-Instruct.
#       To evaluate a fine-tuned checkpoint of that model with the same prompt style, set
#       LOCAL=<checkpoint path> and NAME=<label for the outputs>.
#     scenario: codegeneration | codeexecution | testoutputprediction | selfrepair
#   Example: benchmarks/llm/livecodebench.sh Qwen/Qwen2.5-Coder-7B-Instruct codegeneration
#   Results (generations, per-problem results, metrics) land in runs/llm/livecodebench/<NAME>/.
set -euo pipefail
# FlashInfer's sampler JIT-compiles CUDA kernels and needs nvcc; vLLM's own sampler does not.
export VLLM_USE_FLASHINFER_SAMPLER=${VLLM_USE_FLASHINFER_SAMPLER:-0}

model=${1:?model name registered in lcb_runner/lm_styles.py}
scenario=${2:?codegeneration | codeexecution | testoutputprediction | selfrepair}
shift 2
root=$(cd "$(dirname "$0")/../.." && pwd)
name=${NAME:-$(basename "$model")}
out=$root/runs/llm/livecodebench/$name
mkdir -p "$out"
local_args=()
[[ -n ${LOCAL:-} ]] && local_args=(--local_model_path "$LOCAL")

# Call the env's python directly: `conda run` would take lcb_runner's --n for its own --name.
python=$(conda run -n codebench which python)

# The runner reads its prompt files relative to the repository root.
cd "$root/third_party/LiveCodeBench"
"$python" -m lcb_runner.runner.main \
  --model "$model" \
  --scenario "$scenario" \
  --evaluate \
  "${local_args[@]}" \
  "$@"

# The runner always writes to output/<model repr>/ (--custom_output_file is an input, for scoring
# outputs produced elsewhere), so a fine-tuned run would overwrite its base model's: move them.
repr=$("$python" -c "from lcb_runner.lm_styles import LanguageModelStore as s; print(s['$model'].model_repr)")
mv output/"$repr"/"Scenario.${scenario}_"* "$out"/
grep -h '"pass@1"' "$out"/*_eval.json | head -1
