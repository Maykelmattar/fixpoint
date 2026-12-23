#!/usr/bin/env bash
# Upload the encoder pretraining data (train.json, valid.json, card.json) as a PRIVATE Kaggle dataset, or a new
# version of it, for scripts/kaggle/push_pretrain.sh.
#   scripts/kaggle/upload_data.sh <dir>     e.g. data/p3/encoder
# The data is CodeNet code (CDLA-Permissive-2.0) with Eva/MOPSA labels. It stays private to the account.
set -euo pipefail
dir=${1:?data dir}
for f in train.json valid.json card.json; do [[ -s $dir/$f ]] || { echo "missing $dir/$f" >&2; exit 1; }; done
user=$(kaggle config view 2>/dev/null | sed -n 's/^- username: //p')
[[ -n $user ]] || { echo "kaggle CLI not signed in" >&2; exit 1; }
stage=$(mktemp -d)
cp "$dir"/{train.json,valid.json,card.json} "$stage/"
cat > "$stage/dataset-metadata.json" <<JSON
{"title": "fixpoint-p3-encoder", "id": "$user/fixpoint-p3-encoder", "licenses": [{"name": "other"}]}
JSON
if kaggle datasets status "$user/fixpoint-p3-encoder" >/dev/null 2>&1; then
  kaggle datasets version -p "$stage" -m "$(sha256sum "$stage/train.json" | cut -c1-12)" --dir-mode zip
else
  kaggle datasets create -p "$stage" --dir-mode zip  # private unless --public is given
fi
rm -rf "$stage"
