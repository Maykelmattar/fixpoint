#!/usr/bin/env bash
# Runs on a Colab A100 (notebooks/colab_primevul.ipynb): one PrimeVul fine-tuning run of E2, with the authors' recipe
# as code-bench/benchmarks/primevul/run.sh has it (docs/decisions/2026-12-24-primevul-colab.md).
#   REV=<commit> MODEL=unixcoder|traced|<checkpoint folder> NAME=<arm> SEED=123456|42|43 OUT_ROOT=<dir> bash primevul_job.sh
#   PRECISION=fp32|tf32|bf16   train.py --precision (default fp32, the authors' recipe; docs/decisions/2026-12-25-primevul-precision.md)
#   PROBE=1 ...   200 training steps and one validation pass in each of PROBE_PRECISIONS (default "tf32 bf16"): GPU
#                 memory peak, time per step and the projected time of a full run, in <out>/probe-<precision>.json
# Output: <OUT_ROOT>/primevul/<NAME>-seed<SEED> with score.json and the predictions (no model weights).
set -euo pipefail
: "${REV:?}" "${MODEL:?}" "${NAME:?}" "${SEED:?}" "${OUT_ROOT:?}"
PRECISION=${PRECISION:-fp32}
[[ $PRECISION == fp32 || $PRECISION == tf32 || $PRECISION == bf16 ]] || { echo "PRECISION: fp32, tf32 or bf16" >&2; exit 2; }
[[ $SEED == 123456 || $SEED == 42 || $SEED == 43 ]] || { echo "SEED: 123456, 42 or 43 (E2's PrimeVul seeds)" >&2; exit 2; }
[[ $NAME =~ ^[a-z0-9-]+$ ]] || { echo "NAME: lower-case letters, digits and -" >&2; exit 2; }
start=$(date +%s)
stamp() { echo "=== $(date -Iseconds) +$(( $(date +%s) - start ))s $* ==="; }

stamp start; nvidia-smi
repo=/tmp/fixpoint
rm -rf "$repo"  # a second run in the same Colab session starts from a fresh clone at $REV
git clone -q https://github.com/Maykelmattar/fixpoint "$repo"
git -C "$repo" checkout -q "$REV"
cd "$repo"
if ! command -v conda >/dev/null; then
  mkdir -p /tmp/mm/bin
  curl -fsSL https://micro.mamba.pm/api/micromamba/linux-64/latest | tar -xj -C /tmp/mm bin/micromamba
  export MAMBA_ROOT_PREFIX=/tmp/mm/root
  cat > /tmp/mm/bin/conda <<'SHIM'
#!/usr/bin/env bash
if [[ $1 == create ]]; then shift; exec /tmp/mm/bin/micromamba create -c conda-forge "$@"; fi
exec /tmp/mm/bin/micromamba "$@"
SHIM
  chmod +x /tmp/mm/bin/conda
  export PATH=/tmp/mm/bin:$PATH
fi
stamp env
bash code-bench/scripts/setup_envs.sh traced
# fetch_data.sh downloads with `conda run -n codebench gdown`.
conda env list | awk '{print $1}' | grep -qx codebench || conda create -n codebench python=3.11 -y -q
conda run -n codebench pip install -q gdown
stamp data
targets=primevul; [[ $MODEL == traced ]] && targets="traced primevul"
bash code-bench/scripts/fetch_data.sh $targets  # sizes and SHA-256 are checked there
py=$(conda run -n traced which python)
if [[ $MODEL == traced ]]; then  # the release checkpoint E2 registers (as scripts/kaggle/pretrain_job.sh checks it)
  ckpt=$repo/code-bench/data/raw/traced/ICSE_2024_release_20231110/checkpoints/traced_2e-5
  echo "fca0789aaadb423417f23b0ba51d2b1588200d441ba6a2f22baaa094fc1e8329  $ckpt/pytorch_model.bin" | sha256sum -c -
fi
out=$OUT_ROOT/primevul/$NAME-seed$SEED
rm -rf "$out"; mkdir -p "$out"
if [[ ${PROBE:-0} == 1 ]]; then mode="probe ${PROBE_PRECISIONS:-tf32 bf16}"; else mode=$PRECISION; fi
printf 'rev %s\nmodel %s\nseed %s\nprecision %s\n' "$REV" "$MODEL" "$SEED" "$mode" > "$out/provenance.txt"
[[ -f $MODEL/pytorch_model.bin ]] && echo "sha256 $(sha256sum "$MODEL/pytorch_model.bin" | cut -d' ' -f1)" >> "$out/provenance.txt"
stamp "primevul $NAME ($MODEL) seed=$SEED precision=$PRECISION probe=${PROBE:-0}"
set +e
if [[ ${PROBE:-0} == 1 ]]; then
  case $MODEL in
    traced) path=$repo/code-bench/data/raw/traced/ICSE_2024_release_20231110/checkpoints/traced_2e-5 ;;
    unixcoder) path=microsoft/unixcoder-base-nine ;;
    *) path=$MODEL ;;
  esac
  # A mode that fails (tf32 runs out of memory on a 40 GB card) is logged; the probe succeeds if any mode measured.
  for precision in ${PROBE_PRECISIONS:-tf32 bf16}; do
    stamp "probe $precision"
    "$py" code-bench/benchmarks/primevul/train.py --model "$path" --data code-bench/data/primevul --out "$out" \
      --seed "$SEED" --probe-steps 200 --precision "$precision" 2>&1 | tee -a "$out/train.log"
    s=${PIPESTATUS[0]}
    [[ $s == 0 ]] || { echo "probe $precision failed: status $s" | tee -a "$out/train.log" "$out/probe-failed.txt"; }
    rm -rf "$out/model"
  done
  status=1
  compgen -G "$out/probe-*.json" >/dev/null && status=0
else
  SEED=$SEED PYTHON=$py PRECISION=$PRECISION bash code-bench/benchmarks/primevul/run.sh "$MODEL" "$out" 2>&1 | tee "$out/train.log"
  status=${PIPESTATUS[0]}
  [[ $status == 0 && ! -s $out/score.json ]] && status=1
fi
set -e
stamp "done status=$status"
ls -la "$out"
exit "$status"
