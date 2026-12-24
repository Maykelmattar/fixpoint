---
id: p2-tasks
title: "Phase 2: balanced CodeNet training tasks with quality controls and a data card"
milestone: M2
plan_sections: ["Phase 2: Static-fact data at scale"]
experiments: [E1]
agent: claude
risk: medium
status: done
blocked_reason: ""
created: 2026-12-22
done: 2026-12-22
---
# Goal
Turn the CodeNet Eva facts into the Phase 2 LLM training tasks (docs/PLAN.md outputs), applying the quality
controls: balance answers per family (<= 60%, natural rate kept), drop targets where Eva stops early (dead-code
ratio), and write a data card (counts per family, balance, certainty, decontamination and E1 summaries).

# Work
scripts/p2/build_tasks.py, streaming (14 GB machine): parallel per-chunk quality check and generation with
`fixpoint.tasks.generate`, global `tasks.balance` on light records, sharded output. Also drops programs where Eva
cuts paths that real runs take (invalid property, Nonterm statement, E1 flag), whose "never executes" answers would
contradict real runs; fixes reachability answers on lines with several statements and drops questions generated
twice with different answers (both quirks of tasks.py, left unchanged there because it made tasks/eval.jsonl).

# Acceptance
- tests: the build yields exactly the tasks of `fixpoint tasks --balance 0.6` on the same programs; each drop reason.
- ruff and pytest pass; run on the full extraction, data card reviewed.
