#!/usr/bin/env bash
# Runs on a Kaggle GPU session (GPU T4 x2): continued pretraining of one encoder arm with scripts/p3/pretrain.py.
#   REV=<commit> ARM=fixpoint|mlm|pdbert LR=2e-5|5e-5 DATA=/kaggle/input/<dataset> [INIT=unixcoder|traced] bash pretrain_job.sh
# GPUS=1 runs on one GPU (notebooks/colab_pretrain.ipynb, a Colab A100; E2 Amendment 2): 4 per device x 1 x 256,
# the same effective batch. OUT_ROOT replaces /kaggle/working.
# INIT=traced starts from TRACED's released checkpoint traced_2e-5 (E25) instead of unixcoder-base-nine (E2).
# DATA holds train.json and valid.json from scripts/p3/encoder_data.py (a private Kaggle dataset).
# Budget (K5): 1,190 optimizer steps at effective batch 1,024 (4 per device x 2 GPUs x 128), unpacked programs,
# max length 1,024. The same layout for every arm, so both see the same batches in the same order. 4 per device,
# not TRACED's 8: a batch padded to 1,024 tokens at 8 needs about 16 GB, more than a T4 has.
#   PROBE=1 ... the real launch for 4 optimizer steps (TRACED's loop also steps at micro-batch 0, so
#               3 x accumulation micro-batches) on synthetic programs that all fill 1,024 tokens:
#               peak GPU memory (nvidia-smi) and seconds per optimizer step, DDP all-reduce included.
# One run fits one session. There is no resume: TRACED's step resume skips micro-batches but counts them as
# optimizer steps, and its epoch resume restarts the step count, so with accumulation both would change the budget.
# A run that is cut is rerun from the start.
set -euo pipefail
: "${REV:?}" "${ARM:?}" "${LR:?}" "${DATA:?}"
# Kaggle mounts a dataset at /kaggle/input/<name> or, on newer images, under /kaggle/input/datasets/<owner>/<name>.
if [[ ! -d $DATA && -d /kaggle/input ]]; then
  DATA=$(find /kaggle/input -maxdepth 4 -type d -name "$(basename "$DATA")" 2>/dev/null | head -1 || true)
fi
[[ ${PROBE:-0} == 1 || ( -s $DATA/train.json && -s $DATA/valid.json ) ]] || { echo "no train.json/valid.json in $DATA" >&2; ls -R /kaggle/input | head -20 >&2; exit 1; }
start=$(date +%s)
stamp() { echo "=== $(date -Iseconds) +$(( $(date +%s) - start ))s $* ==="; }

stamp start; nvidia-smi
repo=/tmp/fixpoint
# A second run in the same Colab session finds the first run's clone; a fresh one keeps the run at $REV.
rm -rf /tmp/fixpoint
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
py=$(conda run -n traced which python)

case ${INIT:-unixcoder} in
  unixcoder) init=(--model_name_or_path microsoft/unixcoder-base-nine) ;;
  traced)
    conda env list | awk '{print $1}' | grep -qx codebench || conda create -n codebench python=3.11 -y -q
    conda run -n codebench pip install -q gdown
    bash code-bench/scripts/fetch_data.sh traced
    # The release's abstract-value head has 17 classes, E2's 16: that head starts fresh (E25).
    ckpt=$repo/code-bench/data/raw/traced/ICSE_2024_release_20231110/checkpoints/traced_2e-5
    echo "fca0789aaadb423417f23b0ba51d2b1588200d441ba6a2f22baaa094fc1e8329  $ckpt/pytorch_model.bin" | sha256sum -c -
    init=(--model_name_or_path "$ckpt" --ignore_mismatched_sizes) ;;
  *) echo "INIT: unixcoder or traced" >&2; exit 2 ;;
esac
case $ARM in
  fixpoint) weights=() ;;
  mlm) weights=(--var_type_weight 0 --value_type_weight 0 --abs_value_weight 0
                --reach_weight 0 --branch_weight 0 --rte_weight 0) ;;
  # E2 Amendment 4: MLM and PDBERT's dependence objectives at PDBERT's weights, every fact head at 0
  pdbert) [[ ${INIT:-unixcoder} == unixcoder ]] || { echo "ARM=pdbert starts from unixcoder only (E2 Amendment 4)" >&2; exit 2; }
          weights=(--var_type_weight 0 --value_type_weight 0 --abs_value_weight 0
                   --reach_weight 0 --branch_weight 0 --rte_weight 0 --ctrl_dep_weight 5 --data_dep_weight 20) ;;
  *) echo "ARM: fixpoint, mlm or pdbert" >&2; exit 2 ;;
esac
[[ $LR == 2e-5 || $LR == 5e-5 ]] || { echo "LR: 2e-5 or 5e-5 (K5 grid)" >&2; exit 2; }
root_out=${OUT_ROOT:-/kaggle/working}
out=$root_out/p3/$ARM-lr$LR; [[ ${INIT:-unixcoder} == traced ]] && out=$root_out/p3/traced-$ARM-lr$LR
case ${GPUS:-2} in
  2) launch=(--multi_gpu --num_processes 2); accumulation=128 ;;
  1) launch=(--num_processes 1); accumulation=256 ;;  # 4 x 1 x 256 = 1,024, as 4 x 2 x 128 (E2 Amendment 2)
  *) echo "GPUS: 1 or 2" >&2; exit 2 ;;
esac
steps=1190
if [[ ${PROBE:-0} == 1 ]]; then
  # PROBE_LENGTHS (word counts, sampled at random) gives the programs a real length distribution; without it every program
  # is ~1,100 words, so every batch is cut at 1,024 tokens: the worst case for memory and time.
  DATA=/tmp/probe_data; out=$root_out/p3/probe; steps=4; mkdir -p "$DATA"
  PROBE_LENGTHS=${PROBE_LENGTHS:-1098} "$py" - "$DATA" <<'PY'
import json, os, random, sys
random.seed(0)
lengths = [int(x) for x in os.environ["PROBE_LENGTHS"].split()]
pattern = ["x", "=", "y", "+", "1", ";"]
with open(f"{sys.argv[1]}/train.json", "w") as tr, open(f"{sys.argv[1]}/valid.json", "w") as va:
    for i in range(3200):
        n = max(lengths[random.randrange(len(lengths))], 12)
        words = (pattern * (n // 6 + 1))[:n]
        def seq(choices):
            return " ".join(random.choice(choices) if k % 6 == 0 else "##" for k in range(n))
        row = {"entry_variables": "", "src_seq": " ".join(words),
               "var_type_seq": seq(["basic_type", "pointer"]), "value_type_seq": seq(["int", "double"]),
               "abstract_value_seq": seq(["POSITIVE", "ZERO"]), "reach_seq": seq(["REACHABLE", "UNREACHABLE"]),
               "branch_seq": seq(["BOTH", "ONLY_TRUE"]), "rte_seq": seq(["PROVED", "MAY_FAIL"])}
        if os.environ.get("ARM") == "pdbert":  # one statement per 6 words; each depends on the one before
            lines = range(1, (n + 5) // 6 + 1)
            row.update(line_seq=" ".join(str(k // 6 + 1) for k in range(n)), dep_lines=" ".join(map(str, lines)),
                       ctrl_pairs=" ".join(f"{a}:1" for a in lines if a > 1),
                       data_pairs=" ".join(f"{a}:{a - 1}" for a in lines if a > 1))
        (va if i < 64 else tr).write(json.dumps(row) + "\n")
PY
  (while sleep 2; do nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits; done) > /tmp/gpu_mem.txt &
  memwatch=$!
fi
mkdir -p "$out"
stamp "pretrain $ARM lr=$LR init=${INIT:-unixcoder}"
set +e  # keep going after a failed run, to list what was saved
"$(dirname "$py")/accelerate" launch "${launch[@]}" --mixed_precision fp16 scripts/p3/pretrain.py \
  "${init[@]}" \
  --train_file "$DATA/train.json" --validation_file "$DATA/valid.json" --output_dir "$out" \
  --per_device_train_batch_size 4 --per_device_eval_batch_size 4 --gradient_accumulation_steps "$accumulation" \
  --max_train_steps "$steps" --learning_rate "$LR" --max_seq_length 1024 --seed 42 \
  --loss_logging_steps 10 --cache_dir /tmp/cache --preprocessing_num_workers 4 \
  "${weights[@]}" 2>&1 | tr '\r' '\n' | tee "$out/train.log" | grep -v "it/s\]\|s/it\]"
# tqdm redraws with \r, so the log lines share a line with the bar until tr splits them; the full log is kept.
status=${PIPESTATUS[0]}
set -e
stamp "done status=$status"
if [[ ${PROBE:-0} == 1 ]]; then
  kill "$memwatch" 2>/dev/null || true
  echo "PROBE peak_gpu_mib=$(sort -n /tmp/gpu_mem.txt | tail -1) of $(nvidia-smi --query-gpu=memory.total --format=csv,noheader,nounits | head -1)"
  echo "PROBE steps=$steps elapsed_s=$(( $(date +%s) - start )) (includes setup; step times are in train.log)"
  # seconds per optimizer step = (time of "Running evaluation" - time of "Running training") / 3
  grep -E "Running training|Running evaluation|Total optimization|eval_loss|Error|out of memory" "$out/train.log" | head -20
fi
ls -la "$out"
exit "$status"
