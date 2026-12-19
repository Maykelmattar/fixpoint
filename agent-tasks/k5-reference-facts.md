---
id: k5-reference-facts
title: "K5 open items: TRACED effective batch and steps; CodeI/O stage-2 steps"
milestone: M0
plan_sections: ["Before kickoff: K5", "Fairness rules for every decision"]
experiments: [E2]
agent: gemini
risk: high
status: done
blocked_reason: ""
created: 2026-12-19
done: 2026-12-19
---
# Goal
Exception to the role split, by the kickoff plan: Gemini drafts this decision entry; it is reviewed as high risk (Codex, then Claude).
Close the two open K5 items so the matched budget for fairness rule 6 is fixed.

# Inputs
- code-bench/third_party/TRACED_ICSE_24 (run_pretrain_traced.py, README, utils/parse_args.py): per-device batch,
  gradient accumulation, GPU count, epochs, max length, dataset size (121,319 traces).
- The TRACED paper (ICSE 2024) and the CodeI/O paper, if you can read them; otherwise say so.

# Output
`docs/decisions/2026-12-19-k5-reference-facts.md` with a table: quantity, value, how derived (formula), source
(file:line or paper section/page), status (confirmed / derived / unresolved). Required rows:
1. TRACED effective batch = per-device batch x GPUs x gradient accumulation; optimizer steps = ceil(121,319 /
   effective batch) x 10 epochs. Show the arithmetic.
2. CodeI/O stage-2 step count, or "unresolved" with the conflicting numbers quoted.
3. The resulting matched budget for our head-to-head (steps, effective batch, max length 1024, epochs 10).
Do not edit docs/PLAN.md.

# Acceptance
Every number has a source or is marked unresolved; arithmetic checks out; `uv run pytest -q` passes.
