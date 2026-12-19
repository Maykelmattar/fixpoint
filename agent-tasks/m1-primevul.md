---
id: m1-primevul
title: "PrimeVul benchmark runner for encoder checkpoints"
milestone: M1
plan_sections: ["Phase 1: Reproducing the state of the art", "Benchmarks", "Before kickoff: K4"]
experiments: [E2, E3, E11]
agent: codex
risk: high
status: in_progress
blocked_reason: ""
created: 2026-12-19
done: null
---
# Goal
docs/PLAN.md Phase 1 adds PrimeVul (Ding et al., ICSE 2025), "use the authors' release and metrics", reproducing the
paper's number for a UniXcoder-size model. The K4 encoder pilot (docs/preregistration/K4-encoder.md) also needs
pairwise accuracy on the first 100 complete vulnerable/patched pairs of the official chronological paired test split.

# Work
Add code-bench/benchmarks/primevul/, following code-bench/benchmarks/traced/ (same env, SEED, SMOKE, DEVICE, PYTHON,
KEEP_MODEL conventions):
- `run.sh <model> [output_dir]` (it predicts both the test and the paired test split): fine-tune an encoder (traced | unixcoder | codebert | graphcodebert | HF id or
  local path) for binary vulnerability detection on PrimeVul's train split, select on its validation split, and test.
  Use the hyperparameters the PrimeVul paper or release states for its encoder baselines. Record each one's source in
  code-bench/README.md with the reason for any deviation.
- `score.py`: the authors' metrics, matching their evaluation code: accuracy, precision, recall, F1, VD-S (FNR at
  FPR <= 0.5%) on the test split, and the pairwise metrics P-C, P-V, P-B, P-R on the paired test split. Write
  score.json in the same shape as traced/score.py, so scripts/power/collect.py can read it.
- `--pairs N` (or PAIRS=N): score only the first N pairs of the paired test split in file order. Pairs are consecutive
  rows with labels {1, 0} and the same commit_id; any other row raises (orchestrator decision: a wrong assumption
  about the file must fail loudly). Write both members' IDs to the output dir.
- Data: extend code-bench/scripts/fetch_data.sh with a PrimeVul step, but do not download anything yourself. You have
  no network; the orchestrator gets the human's approval and runs it. Pin the release by file name and checksum
  placeholders that the fetch step verifies.
- The paper's UniXcoder numbers are reproduction targets in docs/plan_index.yaml (orchestrator decision: seedless rows
  stay out of docs/reproductions.yaml).

# Acceptance
- tests/test_primevul.py, CPU only, on a small synthetic fixture:
  - score.py metric values checked by hand (including a VD-S case and each pairwise outcome);
  - pair selection keeps first-occurrence order and drops incomplete pairs;
  - run.sh passes `bash -n`.
- `uv run ruff check .` and `uv run pytest -q` pass.
- No cluster jobs and no downloads.
