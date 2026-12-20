---
id: cruxeval-x-harness
title: "CRUXEval-X harness on the authors' code and its Phase 1 reproduction target"
milestone: M1
plan_sections: ["Phase 1: Reproducing the state of the art", "Benchmarks"]
experiments: [E7]
agent: gemini
risk: high
status: done
blocked_reason: ""
created: 2026-12-20
done: 2026-12-20
---
# Goal
docs/PLAN.md lists CRUXEval-X (Xu et al., ACL 2025, arXiv 2408.13001) among the official LLM harnesses; the study
mainly uses its C++ split (language transfer from C training), and Phase 1 checks one listed model against the
published numbers. The authors' repository is now pinned as the submodule `code-bench/third_party/cruxeval-x`
(commit 5c005eb7, already added in this branch; do not change it, and do not copy its data into the repo).

# Work
1. `code-bench/benchmarks/llm/cruxeval_x.sh <HF id or local path> [name]`: run input and output reasoning with the
   authors' inference code (inference/infer_vllm.py, script/infer_vllm.bash) and their scoring, offline vLLM in the
   `codebench` conda env, with the authors' settings (few-shot examples, temperature, samples, max tokens, stop
   strings; record each with its source). LANGS selects languages (default `cpp`; `all` = the 19). Scoring executes
   generated code: use the toolchains the authors' docker image uses for the selected languages and stop with a clear
   message if one is missing (for cpp: g++ with the same standard flags). Write results under
   `runs/llm/cruxeval-x/<name>/` and a `score.json` with pass@1 per language and task.
2. If the upstream code needs changes for the pinned vLLM version, put them in a documented shim or patch under
   code-bench applied idempotently by code-bench/scripts/setup_envs.sh; never edit the submodule in place.
3. Pick one model evaluated in the CRUXEval-X paper or official leaderboard that fits a 24 GB GPU (prefer one also in
   REval's model_list.txt, e.g. a CodeLlama-7B variant). Replace the `base-cruxeval-x` placeholder in
   docs/plan_index.yaml reproduction_targets with entries for that model's C++ input and C++ output pass@1 (plus the
   all-language average if published), with exact published values and table as `source`. If a value cannot be
   confirmed, set `published: null` and explain in `note`.
4. code-bench/README.md: a CRUXEval-X section (command, settings and their sources, deviations).

# Acceptance
- tests (no GPU, no network): the wrapper builds the expected inference and scoring commands (stub executables);
  any shim or patch applies to a tmp copy of the submodule and is idempotent; score.json is computed correctly from a
  small fake upstream output in the authors' format, including a failing and a passing C++ sample when g++ exists
  (skip that case otherwise); plan_index entries parse and have sources.
- ruff and the full pytest suite pass. Nothing executed on a GPU; say so in the PR.
