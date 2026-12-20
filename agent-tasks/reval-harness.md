---
id: reval-harness
title: "REval harness on the authors' code and its Phase 1 reproduction target"
milestone: M1
plan_sections: ["Phase 1: Reproducing the state of the art", "Benchmarks"]
experiments: [E7, E19]
agent: gemini
risk: high
status: done
blocked_reason: ""
created: 2026-12-20
done: 2026-12-20
---
# Goal
docs/PLAN.md lists REval (Chen et al., ICSE 2025, "Reasoning Runtime Behavior of a Program with LLM: How Far Are We?")
among the official LLM harnesses, with a Phase 1 check against the paper's numbers for one listed model. The authors'
replication package is now pinned as the submodule `code-bench/third_party/REval` (commit 2f148b91, already added in
this branch; do not change it, and do not copy its data into the repo).

# Work
1. `code-bench/benchmarks/llm/reval.sh <HF id or local path> [name]`: run all four REval tasks (coverage, state, path,
   output) plus incremental consistency with the authors' evaluation.py, prompts and scoring, through a local vLLM
   OpenAI-compatible server in the `codebench` conda env (reuse benchmarks/llm/serve.sh, or start it the way
   start_server.sh does), with the paper's settings (prompt type, temperature, repetitions, max tokens: read them from
   the paper and the code; record each with its source). Write results under `runs/llm/reval/<name>/` and a
   `score.json` with one number per task and the IC score. Stop the server on exit (trap). Add REval's Python
   requirements to benchmarks/llm/requirements.txt only if the codebench env lacks them, pinned, and `jq` to the docs.
2. If the upstream code needs changes to run on the vLLM and OpenAI client versions in requirements.txt, put them in a
   documented shim or patch under code-bench (like patches/livecodebench-semcoder.patch, applied idempotently by
   code-bench/scripts/setup_envs.sh), never edit the submodule in place.
3. Pick one model from REval's model_list.txt that fits a 24 GB GPU and appears in the paper's main results (prefer
   one also evaluated in the CRUXEval-X paper, e.g. a CodeLlama-7B variant). Replace the `base-reval` placeholder in
   docs/plan_index.yaml reproduction_targets with entries for that model: one per task (coverage, state, path,
   output) and one for IC, with the published values, metric names and exact table/section as `source`. Quote
   numbers exactly; if a value cannot be confirmed, set `published: null` and explain in `note`.
4. code-bench/README.md: a REval section (command, settings and their sources, deviations).

# Acceptance
- tests (no GPU, no network): reval.sh builds the expected server and evaluation commands (stub the python/vllm
  executables); the shim or patch applies to a tmp copy of the submodule and is idempotent; score.json is produced
  correctly from a small fake upstream output written in the authors' format; plan_index entries parse and have
  sources.
- ruff and the full pytest suite pass. Nothing executed on a GPU; say so in the PR.
