#!/usr/bin/env bash
# Download TRACED's release (fine-tuning data + pre-trained checkpoint, 246 MB, from the
# Google Drive link in its README) and lay it out under data/traced/ for benchmarks/traced.
# The LLM benchmarks and SWE-bench fetch their own data from Hugging Face on first use.
set -euo pipefail

targets=${*:-traced}
for target in $targets; do
  [[ $target == traced || $target == primevul ]] || { echo "Unknown fetch target: $target" >&2; exit 2; }
done

root=$(cd "$(dirname "$0")/.." && pwd)
raw=$root/data/raw/traced
release=$raw/ICSE_2024_release_20231110

if [[ " $targets " == *" traced "* && ! -d $release ]]; then
  mkdir -p "$raw"
  conda run -n codebench gdown 13hZj84I5a5R7ODvWJnW4mux9xS3kY9SU -O "$raw/traced_data.zip"
  unzip -q -o "$raw/traced_data.zip" -x '__MACOSX/*' '*.DS_Store' -d "$raw"
  rm "$raw/traced_data.zip"
fi
if [[ " $targets " == *" traced "* ]]; then
  python3 -I "$root/benchmarks/traced/prepare_data.py" --release "$release" --out "$root/data/traced"
fi

# PrimeVul original release. The human supplies the approved archive and checksum.
[[ " $targets " == *" primevul "* ]] || exit 0
prime_raw=$root/data/raw/primevul
prime_archive=$prime_raw/primevul.zip
prime_sha256=CHECKSUM_PLACEHOLDER
if [[ ! -f $prime_archive ]]; then
  echo "PrimeVul archive missing: $prime_archive (fetch only after human approval)" >&2
  exit 2
fi
[[ $prime_sha256 != CHECKSUM_PLACEHOLDER ]] || { echo "Set approved PrimeVul SHA-256 first" >&2; exit 2; }
echo "$prime_sha256  $prime_archive" | sha256sum --check --status
mkdir -p "$root/data/primevul"
unzip -q -o "$prime_archive" -d "$root/data/primevul"
