#!/usr/bin/env bash
# Download TRACED's release (fine-tuning data + pre-trained checkpoint, 246 MB, from the
# Google Drive link in its README) and lay it out under data/traced/ for benchmarks/traced.
# The LLM benchmarks and SWE-bench fetch their own data from Hugging Face on first use.
# Usage: fetch_data.sh [traced] [primevul] (default: traced). PrimeVul is described below.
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

# PrimeVul, original release used in the paper (Google Drive folder 19iLaNDS0z99N8kB_jBRTmDLehwZBolMY, linked as
# "PrimeVul" in the authors' README; not v0.1). The runner needs four of its six JSONL files. Sizes are pinned;
# a download of another size stops the script. Fetch only after human approval.
[[ " $targets " == *" primevul "* ]] || exit 0
prime=$root/data/primevul
mkdir -p "$prime"
while read -r file id size; do
  [[ -f $prime/$file ]] || conda run -n codebench gdown "$id" -O "$prime/$file"
  actual=$(stat -c %s "$prime/$file")
  [[ $actual == "$size" ]] || { echo "$file: $actual bytes, expected $size" >&2; exit 2; }
done <<'FILES'
primevul_train.jsonl 1qRO_Qdy7KXcZbJJAu5J3VZWkRVvT4Kbu 343487568
primevul_valid.jsonl 1CMQ185Ww_bsBWGbJe4sZW0vzceWnmNE7 52185805
primevul_test.jsonl 1fVybeCHhFfBMOHQ5rGSA-mzu9Egri38H 54720055
primevul_test_paired.jsonl 1rNDKb65Yn1rCBURzHeBcH4jVVdQ1oD4r 7172787
FILES
python3 -I "$root/benchmarks/primevul/prepare_smoke.py" --data "$prime"
