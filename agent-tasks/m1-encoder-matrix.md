---
id: m1-encoder-matrix
title: "M1 encoder reproduction launcher (3 seeds, 4 tasks, 4 models, PrimeVul, ReVeal full train)"
milestone: M1
plan_sections: ["Phase 1: Reproducing the state of the art"]
experiments: [E2, E3]
agent: codex
risk: high
status: in_progress
blocked_reason: ""
created: 2026-12-19
done: null
---
# Goal
Give the human one command per cluster step to run every Phase 1 encoder reproduction, then collect the results.
Do not run any cluster job yourself.

# Deliverables
1. `configs/m1_encoders.yaml`: seeds [42, 43, 44] (PLAN Phase 1: 42 plus two more, fixed in config). TRACED-suite
   tasks [poj104, devign, reveal, d2a] and models [traced, unixcoder, codebert, graphcodebert]. PrimeVul with model
   unixcoder and its own seeds [123456, 42, 43] (123456 is the authors' seed).
2. `scripts/cluster/m1_encoders.sbatch`: a Slurm array with one GPU per element, following the style of the existing
   scripts/cluster/*.sbatch and scripts/cluster/site.sh. Each element maps to one (benchmark, task, model, seed) from
   the config, runs code-bench/benchmarks/traced/run.sh or code-bench/benchmarks/primevul/run.sh into
   runs/m1/<task>/<model>-seed<seed>/, then calls scripts/power/collect.py --record on that run. A `--list` mode (or a
   small Python helper) prints the array in order, so the human can check the size and use --array=0-(N-1).
   Skip elements whose score.json already exists.
3. The ReVeal full-train variant (PLAN Phase 1, "ReVeal gap"): train on the full ReVeal train split with TRACED's
   selection rule, beside the current carved split. Find how benchmarks/traced/run.sh and prepare_data.py build the
   carved validation split (code-bench/README.md explains it). Add an opt-in switch (e.g. REVEAL_SPLIT=full) that
   writes to a separate run name (task reveal-full), and add reveal-full to the matrix. Document it in
   code-bench/README.md as a listed deviation with its reason. The existing default must not change.
4. `docs/cluster.md`: a new section "6. M1 encoder reproductions" (renumber the following sections) with the exact
   commands: setup, fetch_data.sh traced primevul, sbatch with the array size, and collection
   (`scripts/power/collect.py --runs runs/m1 ... --reproductions docs/reproductions.yaml`). Also replace the stale
   "PrimeVul dependency" text in section 5: the runner now exists (code-bench/benchmarks/primevul/run.sh <model>
   [output_dir], SEED=42 and PAIRS=100 for K4). Keep the K4 commands otherwise unchanged.
5. Make sure scripts/power/collect.py and the dashboard accept every target the matrix produces, including
   reveal-full and poj104 (MAP@R). Add the matching reproduction_targets in docs/plan_index.yaml for each
   model/task pair that has a published number in code-bench/README.md's table, citing it as source. Do not invent
   numbers: leave out pairs with no published number.

# Acceptance
- Tests: the config expands to the expected array (count and order); --list output; collect accepts poj104 and
  reveal-full results; the ReVeal switch only changes the split and the run name. Bash files pass `bash -n`.
- `uv run ruff check .` and `uv run pytest -q` pass.
