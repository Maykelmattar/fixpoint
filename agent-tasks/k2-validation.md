---
id: k2-validation
title: "K2: validate the gdb tracer on 100 CodeNet programs"
milestone: M0
plan_sections: ["Before kickoff: K2"]
experiments: [E1, E3, E9, E14]
agent: claude
risk: low
status: done
blocked_reason: ""
created: 2026-12-19
done: 2026-12-19
---
Run scripts/trace/validate.py on 100 CodeNet programs with TRACED's sample inputs, explain every non-traced outcome
against a native run, and record the result in docs/status/k2-validation.md and docs/plan_index.yaml.
