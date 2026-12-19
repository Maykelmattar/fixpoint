#!/usr/bin/env bash
# Download TRACED's release (fine-tuning data + pre-trained checkpoint, 246 MB, from the
# Google Drive link in its README) and lay it out under data/traced/ for benchmarks/traced.
# The LLM benchmarks and SWE-bench fetch their own data from Hugging Face on first use.
# Usage: fetch_data.sh [traced] [traced-full] [primevul] (default: traced).
set -euo pipefail

targets=${*:-traced}
for target in $targets; do
  [[ $target == traced || $target == traced-full || $target == primevul ]] || { echo "Unknown fetch target: $target" >&2; exit 2; }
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
if [[ " $targets " == *" traced-full "* ]]; then
  [[ -d $release ]] || { echo "Fetch traced data first" >&2; exit 1; }
  python3 -I "$root/benchmarks/traced/prepare_data.py" --release "$release" --out "$root/data/traced-full" --reveal-full
fi

# PrimeVul, original release used in the paper (Google Drive folder 19iLaNDS0z99N8kB_jBRTmDLehwZBolMY, linked as
# "PrimeVul" in the authors' README; not v0.1). The runner needs four of its six JSONL files. Sizes and SHA-256
# are pinned (downloaded and checked 2026-12-19); any other file stops the script.
[[ " $targets " == *" primevul "* ]] || exit 0
prime=$root/data/primevul
mkdir -p "$prime"
while read -r file id size sha256; do
  [[ -f $prime/$file ]] || conda run -n codebench gdown "$id" -O "$prime/$file"
  actual=$(stat -c %s "$prime/$file")
  [[ $actual == "$size" ]] || { echo "$file: $actual bytes, expected $size" >&2; exit 2; }
  echo "$sha256  $prime/$file" | sha256sum --check --status || { echo "$file: SHA-256 mismatch" >&2; exit 2; }
done <<'FILES'
primevul_train.jsonl 1qRO_Qdy7KXcZbJJAu5J3VZWkRVvT4Kbu 343487568 9fea452f1b7c7ffafb28d6131789f722ad820c1032d3bcd90b7fc17da3d9b117
primevul_valid.jsonl 1CMQ185Ww_bsBWGbJe4sZW0vzceWnmNE7 52185805 56b91474fb7d75b313013766e0f5d1d8150c98e70961cf2b26df93875e87fb27
primevul_test.jsonl 1fVybeCHhFfBMOHQ5rGSA-mzu9Egri38H 54720055 7f0db8408bdd614f7eb8b4df145d7bc7dbfda0243f7a29c7caa6f89b9a756245
primevul_test_paired.jsonl 1rNDKb65Yn1rCBURzHeBcH4jVVdQ1oD4r 7172787 54a16a5ab663d11d1ffa5f48a98b0f996e82ee85f48a2b999334f6c1a7d96e41
FILES
python3 -I "$root/benchmarks/primevul/prepare_smoke.py" --data "$prime"
