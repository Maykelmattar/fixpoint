---
id: gpu-kit-llm
title: "GPU kit: run and summarize the REval and CRUXEval-X Phase 1 checks"
milestone: M1
plan_sections: ["Phase 1: Reproducing the state of the art", "Compute"]
experiments: [E7]
agent: claude
risk: medium
status: done
blocked_reason: ""
created: 2026-12-20
done: 2026-12-20
---
# Goal
Extend scripts/gpu (PR 28) with the REval (PR 29) and CRUXEval-X (PR 30) reproduction runs on
CodeLlama-7B-Instruct, so one `run.sh all` covers every ready Phase 1 GPU job.

# Work
- run.sh `codellama` mode (also last in `all`): reval.sh and `LANGS=cpp cruxeval_x.sh` on GPU 0, skipped when their
  score.json exists, failures recorded in runs/llm/failed.txt; each suite now clears only its own stale failure
  entries.
- summary.py reads the REval score.json (coverage, state, path, output, ic) and the CRUXEval-X aligned_scores for
  the C++ targets.
- docs/gpu.md: g++ requirement, memory, timing, logs.

# Acceptance
tests/test_gpu_kit.py covers skip, failure recording and preserved entries for `codellama`, and the summary rows
(CRUXEval-X read from the aligned set). Full suite and ruff pass.
