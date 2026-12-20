---
id: gpu-kit
title: "Send, run and retrieve the M1 GPU jobs on a rented SSH GPU machine"
milestone: M1
plan_sections: ["Phase 1: Reproducing the state of the art", "Compute"]
experiments: [E1, E2, E3]
agent: gemini
risk: medium
status: done
blocked_reason: ""
created: 2026-12-20
done: 2026-12-20
---
# Goal
The human has no Slurm cluster at hand and will rent one Linux GPU machine reached over SSH (one or more GPUs,
conda, uv, git, rsync and an NVIDIA driver installed). Give them three commands: send the checkout and data, run all
ready M1 GPU jobs there unattended and resumably, and bring the results back and aggregate them. docs/cluster.md
(Slurm) stays as is.

# Work
1. `scripts/gpu/send.sh <dest>` run locally from the repo root. `<dest>` is an rsync destination such as
   `user@host:fixpoint` (a plain local directory must also work, for tests).
   - Refuse if tracked files are modified (`git status --porcelain --untracked-files=no`), so a run maps to a commit.
   - rsync the checkout including `.git` and initialised submodule checkouts, excluding `.venv/`, `runs/`, `.review/`,
     `code-bench/data/`, `**/__pycache__/`, `node_modules/`, `third_party/prime-rl/` (M1 does not need it).
   - rsync the four verified PrimeVul files from `${PRIMEVUL_DIR:-$HOME/data/primevul/download}` into
     `<dest>/code-bench/data/primevul/` (fetch_data.sh then re-checks size and SHA-256 and skips the Drive download).
     Skip with a message if PRIMEVUL_DIR is missing.
   - Print the commands to run next.
2. `scripts/gpu/run.sh <setup|m1|semcoder|all>` run on the GPU machine from the repo root (`all` = setup, m1,
   semcoder). It must be safe to rerun after a crash or a lost connection: finished runs are skipped.
   - Always first write `runs/revision.txt` (git HEAD, `git submodule status`, `nvidia-smi -L`) and print `nvidia-smi`.
     If any GPU already has compute processes, stop with a message unless FORCE=1.
   - setup: `bash code-bench/scripts/setup_envs.sh traced codebench`, `uv sync --frozen`, then
     `bash code-bench/scripts/fetch_data.sh traced traced-full primevul`.
   - m1: the 63 elements of `scripts/cluster/m1_encoders.py --list`. Run one worker per GPU (count from
     `nvidia-smi -L`, override with NUM_GPUS); worker g takes indices i with i % N == g, sets CUDA_VISIBLE_DEVICES=g
     and runs `uv run python scripts/cluster/m1_encoders.py --index i` (it already skips finished runs), logging to
     `runs/m1/logs/<i>.log`. A failed index is appended to `runs/m1/failed.txt` and the worker continues. Exit nonzero
     at the end if any index failed. INDICES="0 5 7" restricts the set.
   - semcoder: the six commands of code-bench/README.md "SemCoder reproduction commands", on GPU 0, each skipped when
     its scored output already exists (`scored_results.json` for CRUXEval, `*_eval.json` for LiveCodeBench), logs in
     `runs/llm/logs/`. Failures are recorded like m1 and do not stop the rest.
3. `scripts/gpu/fetch.sh <src>` run locally: rsync `<src>/runs/` into local `runs/` without model weights or optimizer
   state (exclude `*.bin`, `*.safetensors`, `*.pt`, `*.pth`, `*.ckpt`, `checkpoint-*/`, `global_step*/`), then run
   `uv run python scripts/power/collect.py --runs runs/m1 --output configs/power_inputs.yaml --reproductions docs/reproductions.yaml`
   and `uv run python scripts/gpu/summary.py`.
4. `scripts/gpu/summary.py`: print one table of every reproduction target in docs/plan_index.yaml that has a local
   result: id, published, ours (mean and std over seeds for encoders; single value for LLM runs), n runs, and
   missing or failed runs (from runs/m1/failed.txt, runs/llm/failed.txt). For the six SemCoder targets read pass@1 from
   the CRUXEval `scored_results.json` and the LiveCodeBench `*_eval.json` written by the existing wrappers. Read those
   upstream file formats from the vendored code (code-bench/third_party/cruxeval/evaluation/evaluate_generations.py,
   code-bench/third_party/LiveCodeBench/lcb_runner) rather than guessing. Do not write any file.
5. `docs/gpu.md`: the three commands end to end (send, `ssh` + `tmux new -s fixpoint` or `nohup ... &`, run, watch
   with `tail -f`, fetch), requirements, disk needed, expected wall time, and what to do on failure. Hardware: the
   PrimeVul element (batch 64, 512 tokens) needs about 40 GB, so A100 40/80 GB or H100; other encoder elements need
   16 GB+; SemCoder 6.7B in fp16 needs 24 GB+. Point to it from README.md and docs/cluster.md section 6.

# Acceptance
- tests/test_gpu_kit.py, no GPU and no network: send.sh to a tmp dir copies tracked files and .git but none of the
  excluded paths, and refuses on a dirty tree; fetch.sh from a fake tmp `runs/` tree drops weights and keeps
  score.json/result*.json (stub collect.py and summary.py, or run them on the fake tree); run.sh m1 with a stub
  `nvidia-smi` (2 GPUs) and a stub `uv` on PATH assigns each index to exactly one worker, skips nothing it should run,
  records a failing index in failed.txt and exits nonzero; summary.py prints published vs ours on a fake results tree
  for one encoder target and one SemCoder target.
- `bash -n` on all scripts, ruff, and the full pytest suite pass.
- Do not change harnesses, benchmark versions, configs/m1_encoders.yaml, metrics or collect.py semantics.
