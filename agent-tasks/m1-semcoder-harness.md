---
id: m1-semcoder-harness
title: "Harness patch for the SemCoder check and LiveCodeBench code execution"
milestone: M1
plan_sections: ["Phase 1: Reproducing the state of the art"]
experiments: [E7, E8]
agent: codex
risk: high
status: in_progress
blocked_reason: ""
created: 2026-12-19
done: null
---
# Goal
Implement the Decision section of docs/decisions/2026-12-19-m1-semcoder-eval.md, items 1 and 2, exactly as written,
including every verbatim prompt detail it lists (line labels `# [L{i + 4}]`, CRUXEval-I's `PYTHON]` without `[`,
LCB's `assert f({input}) == ??`, the quote handling, and the `process_cruxeval.py` extraction). The decision document
cites the upstream files and line ranges. Read the authors' code at the commits it names through raw GitHub URLs
(raw.githubusercontent.com); do not clone.

# Deliverables
1. CRUXEval: opt-in `MONOLOGUE=1`, plus `PRECISION`, `MAX_LEN`, `N_SAMPLES` and `BATCH_SIZE` knobs, in
   code-bench/benchmarks/llm/cruxeval.sh and a SemCoder module beside cruxeval_main.py. The defaults must stay
   byte-identical for every other model: leave code-bench/third_party/cruxeval untouched.
2. LiveCodeBench: one documented patch to code-bench/third_party/LiveCodeBench (lm_styles.py, prompts/code_execution.py):
   remove the six dead LMStyle references, add the GenericBase, CodeQwenInstruct and SemCoder branches, and register
   semcoder/semcoder_1030 and semcoder/semcoder_s_1030. For GenericBase and CodeQwenInstruct, follow the authors' fork
   (GenericBase returns the prompt). If CodeQwenInstruct needs a chat format, derive it from how upstream
   LiveCodeBench formats CodeQwenInstruct for code generation, and state that in the README. If code-bench/third_party/LiveCodeBench is a git
   submodule, put the patch in code-bench/patches/ and apply it from setup, rather than committing inside the submodule;
   check how the repository already handles its LiveCodeBench pins.
3. code-bench/README.md lists every deviation from upstream, with its reason. docs/cluster.md or code-bench/README.md
   gives the exact SemCoder commands (CRUXEval-I, CRUXEval-O and LCB-Exec, for both checkpoints).
4. Tests without a GPU: the prompt builders against hand-written expected strings, taken from the decision's verbatim
   formats; the extraction on sample generations (including the `\nANSWER]` fallback and rfind); the LCB prompt
   dispatch for SemCoder, GenericBase and CodeQwenInstruct (import the vendored module directly if possible); and the
   unchanged default prompts.

# Acceptance
`uv run ruff check .` and `uv run pytest -q` pass. No change to defaults for models other than SemCoder, except that
code execution no longer crashes for GenericBase and CodeQwenInstruct.
