#!/usr/bin/env bash
# Send the clean repository checkout and verified PrimeVul files to an SSH GPU host
# (or a local directory) via rsync.
#
#   scripts/gpu/send.sh <dest>
#     <dest>        rsync destination, e.g. user@host:fixpoint or /path/to/dir
#     PRIMEVUL_DIR  local directory holding the 4 verified PrimeVul JSONL files
#                   (default: $HOME/data/primevul/download)
set -euo pipefail

dest=${1:?Usage: scripts/gpu/send.sh <dest>}
if [[ $dest != "/" ]]; then
  dest=${dest%/}
fi

repo=$(git rev-parse --show-toplevel)
cd "$repo"

if [[ -n $(git status --porcelain --untracked-files=no --ignore-submodules=dirty -- . ':!agent-tasks') ]]; then
  echo "Refusing to send: tracked files have uncommitted changes. Commit or stash them first." >&2
  git status --short --untracked-files=no --ignore-submodules=dirty -- . ':!agent-tasks' >&2
  exit 1
fi

rsync_opts=(-a --mkpath)
if [[ $dest == *:* ]]; then
  rsync_opts+=(-z)
fi

rsync "${rsync_opts[@]}" \
  --exclude='.venv/' \
  --exclude='runs/' \
  --exclude='.review/' \
  --exclude='/code-bench/data/' \
  --exclude='__pycache__/' \
  --exclude='node_modules/' \
  --exclude='/third_party/prime-rl/' \
  --exclude='/.git/worktrees/' \
  --exclude='/.git/modules/third_party/prime-rl/' \
  ./ "$dest/"

primevul_dir=${PRIMEVUL_DIR:-$HOME/data/primevul/download}
primevul_files=(
  primevul_train.jsonl
  primevul_valid.jsonl
  primevul_test.jsonl
  primevul_test_paired.jsonl
)

if [[ -d $primevul_dir ]]; then
  present=()
  missing=()
  for f in "${primevul_files[@]}"; do
    if [[ -f $primevul_dir/$f ]]; then
      present+=("$primevul_dir/$f")
    else
      missing+=("$f")
    fi
  done
  if (( ${#present[@]} > 0 )); then
    rsync "${rsync_opts[@]}" "${present[@]}" "$dest/code-bench/data/primevul/"
  fi
  if (( ${#missing[@]} > 0 )); then
    echo "Note: missing PrimeVul files in $primevul_dir: ${missing[*]} (fetch_data.sh will download them)."
  fi
else
  echo "Skipping PrimeVul transfer: $primevul_dir not found (fetch_data.sh will download it on the GPU machine)."
fi

echo
echo "Transfer complete ($(git rev-parse --short HEAD) -> $dest)."
echo "Next steps:"
if [[ $dest == *:* ]]; then
  host=${dest%%:*}
  rpath=${dest#*:}
  echo "  1. ssh $host"
  echo "  2. cd ${rpath:-~} && tmux new -s fixpoint"
  echo "  3. bash scripts/gpu/run.sh all"
  echo "  4. (locally, when done) bash scripts/gpu/fetch.sh $dest"
else
  echo "  1. cd $dest"
  echo "  2. bash scripts/gpu/run.sh all"
  echo "  3. (locally, when done) bash scripts/gpu/fetch.sh $dest"
fi
