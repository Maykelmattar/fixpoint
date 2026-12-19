---
id: m1-semcoder-eval
title: "How SemCoder was evaluated on CRUXEval and LiveCodeBench, against our harness"
milestone: M1
plan_sections: ["Phase 1: Reproducing the state of the art"]
experiments: [E7, E8]
agent: gemini
risk: high
status: in_progress
blocked_reason: ""
created: 2026-12-19
done: null
---
# Goal
PLAN Phase 1 requires the SemCoder checkpoints (semcoder/semcoder_1030, semcoder/semcoder_s_1030) to reproduce their
NeurIPS numbers on our harness: SemCoder CRUXEval-I 62.5, CRUXEval-O 65.1, LCB execution 59.7; SemCoder-S 63.6, 63.9,
61.2. Find out exactly how the SemCoder authors evaluated, and what our harness must do to match.

# Deliverable
`docs/decisions/2026-12-19-m1-semcoder-eval.md` with:
1. The authors' evaluation setup for CRUXEval-I, CRUXEval-O and LiveCodeBench code execution, from their paper
   (arXiv 2406.01006, NeurIPS 2024 version) and their repository (github.com/ARiSE-Lab/SemCoder): prompt format (chat
   template or plain completion, any instruction prefix, few-shot or zero-shot, chain of thought or not), sampling
   (greedy or temperature, n, pass@1 estimator), max new tokens, stop sequences, and which harness version. Quote file
   paths and line ranges for every claim. Mark anything you could not confirm as unconfirmed.
2. What our harness does today: code-bench/benchmarks/llm/cruxeval.sh, cruxeval_main.py, livecodebench.sh,
   serve.sh, and the vendored code under code-bench/third_party/cruxeval and LiveCodeBench.
3. A table of every difference, and the exact change needed for each (a flag, a prompt branch, a pinned version).
   Separate the changes that only affect the SemCoder check from those that would change results for other models.
4. Whether the PLAN's LiveCodeBench item ("Patch the Qwen prompt branch (document it) or pick a supported base")
   interacts with SemCoder, which is DeepSeek-Coder based.
Do not edit any harness code. Read files only.
