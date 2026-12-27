#!/usr/bin/env bash
# Upload Fixpoint data as a PRIVATE Kaggle dataset, or a new version of it.
#   scripts/kaggle/upload_data.sh <dir>          the encoder pretraining data (data/p3/encoder) as fixpoint-p3-encoder,
#                                                for scripts/kaggle/push_pretrain.sh
#   scripts/kaggle/upload_data.sh <dir> deps     the same with the dependence fields (encoder_data.py --pdg-root) as
#                                                fixpoint-p3-encoder-deps, for the pdbert arm
#   scripts/kaggle/upload_data.sh <dir> exec     execution estimation (data/p3/exec) as fixpoint-p3-exec,
#                                                for scripts/kaggle/push_exec.sh
# The data is CodeNet code (CDLA-Permissive-2.0) with analyzer or trace labels. It stays private to the account.
set -euo pipefail
dir=${1:?data dir}
case ${2:-encoder} in
  encoder) name=fixpoint-p3-encoder; files=(train.json valid.json card.json) ;;
  deps) name=fixpoint-p3-encoder-deps; files=(train.json valid.json card.json) ;;
  exec) name=fixpoint-p3-exec; files=(train.jsonl valid.jsonl test.jsonl train.counts.json valid.counts.json test.counts.json) ;;
  *) echo "dataset: encoder, deps or exec" >&2; exit 2 ;;
esac
for f in "${files[@]}"; do [[ -s $dir/$f ]] || { echo "missing $dir/$f" >&2; exit 1; }; done
user=$(kaggle config view 2>/dev/null | sed -n 's/^- username: //p')
[[ -n $user ]] || { echo "kaggle CLI not signed in" >&2; exit 1; }
stage=$(mktemp -d)
for f in "${files[@]}"; do cp "$dir/$f" "$stage/"; done
cat > "$stage/dataset-metadata.json" <<JSON
{"title": "$name", "id": "$user/$name", "licenses": [{"name": "other"}]}
JSON
if kaggle datasets status "$user/$name" >/dev/null 2>&1; then
  kaggle datasets version -p "$stage" -m "$(sha256sum "$stage/${files[0]}" | cut -c1-12)" --dir-mode zip
else
  kaggle datasets create -p "$stage" --dir-mode zip  # private unless --public is given
fi
rm -rf "$stage"
