#!/usr/bin/env bash
# Create every environment the suite needs. Safe to rerun: existing conda envs are kept.
#
#   scripts/setup_envs.sh [traced] [codebench] [uv]   (default: all three)
#
#   traced     conda, Python 3.8: TRACED's fine-tuning scripts at their pinned versions
#   codebench  conda, Python 3.11: vLLM serving + CRUXEval/EvalPlus/LiveCodeBench/REval harnesses
#   uv         uv projects: approach/ (verifiers) and benchmarks/swebench/ (mini-swe-agent, swebench)
set -euo pipefail

root=$(cd "$(dirname "$0")/.." && pwd)
targets=${*:-traced codebench uv}
has_env() { conda env list | awk '{print $1}' | grep -qx "$1"; }

apply_patch() {
  local repo=$1 patch=$2 label=$3
  if git -C "$repo" apply --check "$patch" 2>/dev/null; then
    git -C "$repo" apply "$patch"
  elif ! git -C "$repo" apply --reverse --check "$patch" 2>/dev/null; then
    echo "$label checkout does not match the pinned commit or applied patch" >&2
    exit 1
  fi
}

git -C "$root" submodule update --init
apply_patch "$root/third_party/LiveCodeBench" "$root/patches/livecodebench-semcoder.patch" LiveCodeBench
apply_patch "$root/third_party/REval" "$root/patches/reval-vllm.patch" REval
apply_patch "$root/third_party/cruxeval-x" "$root/patches/cruxeval-x.patch" CRUXEval-X

for target in $targets; do
  case $target in
    traced)
      has_env traced || conda create -n traced python=3.8.13 -y
      pip=$(conda run -n traced which pip)
      "$pip" install torch==1.12.1+cu113 --extra-index-url https://download.pytorch.org/whl/cu113
      "$pip" install -r "$root/benchmarks/traced/requirements.txt" patchelf
      # glibc >= 2.41 refuses libraries that ask for an executable stack, which torch 1.12's
      # libtorch_cpu.so does ("cannot enable executable stack"). Clearing the flag is harmless.
      lib=$(conda run -n traced python -c 'import site; print(site.getsitepackages()[0])')/torch/lib/libtorch_cpu.so
      "$(dirname "$pip")/patchelf" --clear-execstack "$lib"
      # TRACED's clone script needs apex.amp for --fp16; 22.03 still has it and builds python-only.
      # Its setup.py fails on a machine without a GPU (a Kaggle CPU smoke session), where nothing runs with --fp16,
      # so it is installed only where nvidia-smi sees a GPU.
      if nvidia-smi -L >/dev/null 2>&1; then
        tmp=$(mktemp -d)
        git clone -q --depth 1 --branch 22.03 https://github.com/NVIDIA/apex.git "$tmp/apex"
        "$pip" install --no-build-isolation --no-cache-dir "$tmp/apex"
        rm -rf "$tmp"
        (cd /tmp && conda run -n traced python -c 'import torch, apex.amp')
      else
        echo "setup_envs: no GPU, apex not installed (only --fp16 runs of TRACED's clone script need it)" >&2
      fi
      ;;
    codebench)
      has_env codebench || conda create -n codebench python=3.11 -y
      pip=$(conda run -n codebench which pip)
      "$pip" install -r "$root/benchmarks/llm/requirements.txt"
      "$pip" install --no-deps -e "$root/third_party/LiveCodeBench"
      ;;
    uv)
      (cd "$root/approach" && uv sync)
      (cd "$root/benchmarks/swebench" && uv sync)
      ;;
    *) echo "unknown target: $target" >&2; exit 2 ;;
  esac
done
