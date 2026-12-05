#!/usr/bin/env bash
# Download TRACED's release (fine-tuning data + pre-trained checkpoint, 246 MB, from the
# Google Drive link in its README) and lay it out under data/traced/ for benchmarks/traced.
# The LLM benchmarks and SWE-bench fetch their own data from Hugging Face on first use.
set -euo pipefail

root=$(cd "$(dirname "$0")/.." && pwd)
raw=$root/data/raw/traced
release=$raw/ICSE_2024_release_20231110

if [[ ! -d $release ]]; then
  mkdir -p "$raw"
  conda run -n codebench gdown 13hZj84I5a5R7ODvWJnW4mux9xS3kY9SU -O "$raw/traced_data.zip"
  unzip -q -o "$raw/traced_data.zip" -x '__MACOSX/*' '*.DS_Store' -d "$raw"
  rm "$raw/traced_data.zip"
fi
python3 -I "$root/benchmarks/traced/prepare_data.py" --release "$release" --out "$root/data/traced"
