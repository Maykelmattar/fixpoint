#!/usr/bin/env bash
# Runs on a Kaggle GPU session (GPU T4 x2): continued pretraining of one encoder arm with scripts/p3/pretrain.py.
#   REV=<commit> ARM=fixpoint|mlm LR=2e-5|5e-5 DATA=/kaggle/input/<dataset> bash pretrain_job.sh
# DATA holds train.json and valid.json from scripts/p3/encoder_data.py (a private Kaggle dataset).
# Budget (K5): 1,190 optimizer steps at effective batch 1,024 (4 per device x 2 GPUs x 128), unpacked programs,
# max length 1,024. The same layout for every arm, so both see the same batches in the same order. 4 per device,
# not TRACED's 8: a batch padded to 1,024 tokens at 8 needs about 16 GB, more than a T4 has.
#   PROBE=1 ... only measures peak GPU memory and seconds per micro-batch at 4 x 1,024 tokens, then exits.
# One run fits one session. There is no resume: TRACED's step resume skips micro-batches but counts them as
# optimizer steps, and its epoch resume restarts the step count, so with accumulation both would change the budget.
# A run that is cut is rerun from the start.
set -euo pipefail
: "${REV:?}" "${ARM:?}" "${LR:?}" "${DATA:?}"
[[ ${PROBE:-0} == 1 || ( -s $DATA/train.json && -s $DATA/valid.json ) ]] || { echo "no train.json/valid.json in $DATA" >&2; ls /kaggle/input >&2; exit 1; }
start=$(date +%s)
stamp() { echo "=== $(date -Iseconds) +$(( $(date +%s) - start ))s $* ==="; }

stamp start; nvidia-smi
repo=/tmp/fixpoint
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
if [[ ${PROBE:-0} == 1 ]]; then
  "$py" - <<'PY'
import sys, time, torch
sys.path[:0] = ["scripts/p3", "code-bench/third_party/TRACED_ICSE_24"]
sys.argv = ["probe"]
import pretrain
model = pretrain.FixpointModel.from_pretrained("microsoft/unixcoder-base-nine", num_abs_value=len(pretrain.ABS_VALUE)).cuda()
opt = torch.optim.AdamW(model.parameters(), lr=2e-5)
scaler = torch.cuda.amp.GradScaler()
b, n = 4, 1024
def labels(k):
    return torch.randint(0, k, (b, n)).cuda()
times = []
for i in range(6):
    torch.cuda.synchronize(); t = time.time()
    with torch.autocast("cuda", dtype=torch.float16):
        out = model(input_ids=torch.randint(5, 50000, (b, n)).cuda(), attention_mask=torch.ones(b, n, dtype=torch.long).cuda(),
                    mlm_labels=labels(50000), var_type_labels=labels(3), value_type_labels=labels(6),
                    abs_value_labels=labels(len(pretrain.ABS_VALUE)), reach_labels=labels(2), branch_labels=labels(4), rte_labels=labels(2))
    scaler.scale(out[0]).backward(); scaler.step(opt); scaler.update(); opt.zero_grad()
    torch.cuda.synchronize(); times.append(time.time() - t)
print(f"PROBE peak_gb={torch.cuda.max_memory_allocated() / 2**30:.2f} of {torch.cuda.get_device_properties(0).total_memory / 2**30:.2f}"
      f" sec_per_microbatch_at_1024={sum(times[2:]) / len(times[2:]):.3f}")
PY
  exit $?
fi

case $ARM in
  fixpoint) weights=() ;;
  mlm) weights=(--var_type_weight 0 --value_type_weight 0 --abs_value_weight 0
                --reach_weight 0 --branch_weight 0 --rte_weight 0) ;;
  *) echo "ARM: fixpoint or mlm" >&2; exit 2 ;;
esac
[[ $LR == 2e-5 || $LR == 5e-5 ]] || { echo "LR: 2e-5 or 5e-5 (K5 grid)" >&2; exit 2; }
out=/kaggle/working/p3/$ARM-lr$LR
mkdir -p "$out"
stamp "pretrain $ARM lr=$LR"
set +e  # keep going after a failed run, to list what was saved
"$(dirname "$py")/accelerate" launch --multi_gpu --num_processes 2 --mixed_precision fp16 scripts/p3/pretrain.py \
  --model_name_or_path microsoft/unixcoder-base-nine \
  --train_file "$DATA/train.json" --validation_file "$DATA/valid.json" --output_dir "$out" \
  --per_device_train_batch_size 4 --per_device_eval_batch_size 4 --gradient_accumulation_steps 128 \
  --max_train_steps 1190 --learning_rate "$LR" --max_seq_length 1024 --seed 42 \
  --loss_logging_steps 10 --cache_dir /tmp/cache --preprocessing_num_workers 4 \
  "${weights[@]}" 2>&1 | tr '\r' '\n' | tee "$out/train.log" | grep -v "it/s\]\|s/it\]"
# tqdm redraws with \r, so the log lines share a line with the bar until tr splits them; the full log is kept.
status=${PIPESTATUS[0]}
set -e
stamp "done status=$status"
ls -la "$out"
exit "$status"
