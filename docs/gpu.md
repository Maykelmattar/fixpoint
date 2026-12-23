# Running M1 reproductions on a rented SSH GPU machine

When no Slurm cluster is available (see [docs/cluster.md](cluster.md) for Slurm), use the three scripts under `scripts/gpu/` to send a clean checkout to a rented Linux GPU machine, run all ready M1 encoder, SemCoder, REval and CRUXEval-X evaluations unattended and resumably, and pull the scored results back locally.

## Requirements

### Software on the GPU host
- Linux with NVIDIA driver (`nvidia-smi` working)
- `conda`, `uv`, `git`, `rsync`, and `g++` (CRUXEval-X C++ scoring compiles the model's answers)
- `tmux` (recommended) or `nohup` for unattended sessions
- Outbound network access for PyTorch/pip wheels, Hugging Face checkpoints/datasets, and Google Drive (TRACED release; PrimeVul too if not transferred locally)

### Hardware (GPU memory)
- **PrimeVul encoder runs** (indices 60–62; batch 64, 512 tokens): **~40 GB VRAM** — use an **A100 40/80 GB** or **H100**.
- **Other M1 encoder runs** (indices 0–59: POJ-104, Devign, ReVeal, D2A, ReVeal full): **16 GB+ VRAM**.
- **SemCoder 6.7B** (`semcoder/semcoder_1030`, `semcoder/semcoder_s_1030`, fp16 via vLLM): **24 GB+ VRAM**.

- **CodeLlama-7B-Instruct** (REval, CRUXEval-X C++; fp16 via vLLM): **24 GB+ VRAM**.

Multi-GPU machines speed up `m1` linearly: `run.sh m1` launches one worker per GPU (`i % N == g`). `semcoder` and `codellama` run sequentially on GPU 0.

### Disk space
Plan for **150 GB** of free disk space on the GPU host:
- Conda envs (`traced`, `codebench`) + `.venv`: ~20–25 GB
- Hugging Face cache (four RoBERTa-size encoders, two 6.7B SemCoder checkpoints, CodeLlama-7B-Instruct, datasets): ~45–50 GB
- TRACED and PrimeVul data: ~2 GB
- Encoder training outputs and checkpoints under `runs/m1/` (63 runs): ~35–45 GB

Local disk needed after `fetch.sh` is a few hundred MB (model weights and optimizer states are excluded).

### Expected wall time (approximate)
| Stage | 1× A100 40/80 GB | 4× A100 | 8× A100 |
|---|---:|---:|---:|
| `setup` (conda envs, apex, `uv sync`, data fetch) | ~15–25 min | ~15–25 min | ~15–25 min |
| `m1` (63 encoder runs: 60 TRACED-suite + 3 PrimeVul) | ~15–30 h | ~4–8 h | ~2–4 h |
| `semcoder` (6 evaluations on GPU 0) | ~2–4 h | ~2–4 h | ~2–4 h |
| `codellama` (REval × 5 repeats, CRUXEval-X C++) | ~1–3 h | ~1–3 h | ~1–3 h |

## End-to-end commands

### 1. Send the checkout and PrimeVul data (locally)

Run from the repository root with a clean tracked tree (commit or stash tracked edits first so the run maps to a commit). Task-status edits under `agent-tasks/` do not count: they never affect a run. If the four verified PrimeVul JSONL files are already at `${PRIMEVUL_DIR:-$HOME/data/primevul/download}`, they are synced into `code-bench/data/primevul/` so `fetch_data.sh` verifies their sizes and SHA-256 digests and skips Google Drive.

```bash
bash scripts/gpu/send.sh user@host:fixpoint
# Or with a custom local PrimeVul directory:
PRIMEVUL_DIR=/path/to/primevul bash scripts/gpu/send.sh user@host:fixpoint
```

### 2. Run unattended on the GPU host

Connect over SSH, start a persistent session, and launch `run.sh`:

```bash
ssh user@host
cd fixpoint
tmux new -s fixpoint
bash scripts/gpu/run.sh all
```

Detach from tmux with `Ctrl-b d` and reattach later with `tmux attach -t fixpoint`. If `tmux` is not installed, use `nohup`:

```bash
mkdir -p runs
nohup bash scripts/gpu/run.sh all > runs/run.log 2>&1 &
```

You can also run phases separately: `setup`, `m1`, `semcoder` or `codellama`. `all` runs them in that order. `run.sh` writes `runs/revision.txt` (git HEAD, submodule status, `nvidia-smi -L`), prints `nvidia-smi`, and refuses to start if any GPU already has active compute processes (override with `FORCE=1`).

### Watch progress

From another shell on the GPU host:

```bash
tail -f runs/m1/logs/0.log                                  # follow a specific M1 index
tail -f runs/llm/logs/semcoder-cruxeval-i.log               # follow a SemCoder evaluation
tail -f runs/llm/logs/codellama-reval.log                   # follow REval (or codellama-cruxeval-x-cpp)
ls runs/m1/*/*/score.json | wc -l                           # completed M1 encoder runs (out of 63)
cat runs/m1/failed.txt runs/llm/failed.txt 2>/dev/null      # failed runs so far
```

### 3. Fetch results and aggregate (locally)

Run from your local repository root once the remote job finishes (or mid-way for a partial snapshot):

```bash
bash scripts/gpu/fetch.sh user@host:fixpoint
```

This rsyncs `<src>/runs/` into local `runs/` and the LLM generations in `<src>/code-bench/runs/` into `code-bench/runs/`, without weights or optimizer states (`*.bin`, `*.safetensors`, `*.pt`, `*.pth`, `*.ckpt`, `checkpoint-*/`, `global_step*/`), updates `configs/power_inputs.yaml` and `docs/reproductions.yaml` via `scripts/power/collect.py`, and prints a read-only summary table via `scripts/gpu/summary.py`.

## On failure and resuming

- **Disconnect or crash:** Rerun `bash scripts/gpu/run.sh all` (or `m1` / `semcoder` / `codellama`). Finished encoder runs (`score.json` present and nonempty), finished SemCoder runs (`scored_results.json` or `*_eval.json` present and nonempty) and finished REval and CRUXEval-X runs (`score.json`) are skipped automatically.
- **Inspecting failures:** Failed M1 indices are recorded in `runs/m1/failed.txt` with logs in `runs/m1/logs/<i>.log`. Failed SemCoder targets are recorded in `runs/llm/failed.txt` with logs in `runs/llm/logs/<target>.log`. `run.sh` continues through the remaining jobs and exits nonzero at the end if anything failed.
- **Retrying specific M1 indices:**
  ```bash
  INDICES="60 61 62" bash scripts/gpu/run.sh m1
  # Or retry everything listed in runs/m1/failed.txt:
  INDICES="$(tr '\n' ' ' < runs/m1/failed.txt)" bash scripts/gpu/run.sh m1
  ```
- **GPU selection / overrides:** Set `NUM_GPUS=N` to cap how many GPUs `m1` uses (default: count from `nvidia-smi -L`). Set `FORCE=1` only if an existing GPU process reported by `nvidia-smi` is expected and safe to share the host with.
- **Corrupted partial output:** If a run crashed while writing `score.json` or a scored JSON file, remove that run's directory before rerunning so it is recomputed cleanly.
- **REval and CRUXEval-X outputs** stay under `code-bench/runs/llm/{reval,cruxeval-x}/CodeLlama-7b-Instruct-hf/`; a run counts as finished when its `score.json` exists. CRUXEval-X's comparable number is `aligned_scores` (the 501 problems present in all 19 languages); `scores` is diagnostic.

## Kaggle (free tier)

The same M1 runs on Kaggle's free GPU T4 x2 sessions: 12 hours at most per session, and about 30 hours a week
shared by the account's sessions. Free tier only: `scripts/kaggle/push.sh` always asks for GPU T4 x2, never a paid
machine. It needs the `kaggle` CLI signed in (`~/.kaggle`) and a phone-verified account (for GPU and internet).

```bash
uv run python scripts/kaggle/plan.py --done <finished indices>   # sessions of at most 10 h per GPU, seed 42 first
bash scripts/kaggle/push.sh m1-s0 "12 15 18 21 0 3 36 39"        # one private kernel per session
bash scripts/kaggle/fetch.sh m1-s0                               # runs/ into this checkout, then the summary
```

Each kernel clones the public repository at a pushed commit (origin/main by default), builds the `traced` env and
downloads the data (3 minutes), and runs `scripts/gpu/run.sh m1` on its indices, one GPU per index parity. `runs/`
lives in `/kaggle/working`, which Kaggle saves, and every score is also printed to the log as a `RESULT` line.
The 2026-12-23 smoke session ran two D2A runs in parallel in 24 minutes, so the 60 TRACED-suite runs need about
57 session-hours. The three PrimeVul runs (10 epochs over 175k functions) do not fit a 12-hour session.
A collaborator can run a session on their own account, from the `kernel.py` that `NO_PUSH=1 scripts/kaggle/push.sh` writes, and
share the kernel with ours; `scripts/kaggle/fetch.sh <owner>/<kernel>` then reads it.

### Encoder pretraining (Phase 3, E2/E3)

Each of the four pretraining runs (`fixpoint` and `mlm`, each at learning rate 2e-5 and 5e-5) is one Kaggle
session. A run uses K5's budget and the fixed 4 x 2 x 128 layout (`scripts/kaggle/pretrain_job.sh`), and must fit
in 12 hours, because there is no resume.

```bash
PROBE=1 scripts/kaggle/push_pretrain.sh fixpoint 2e-5  # first: peak GPU memory and seconds per micro-batch
scripts/kaggle/upload_data.sh data/p3/encoder        # private dataset fixpoint-p3-encoder, or a new version
scripts/kaggle/push_pretrain.sh fixpoint 2e-5        # also: fixpoint 5e-5, mlm 2e-5, mlm 5e-5
kaggle kernels output <user>/fixpoint-p3-fixpoint-2em5 -p runs/p3/
```

The pre-registration (`docs/preregistration/E2.md`) must be committed before the first of these runs.
