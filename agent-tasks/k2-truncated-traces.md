---
id: k2-truncated-traces
title: "K2: keep step-capped traces truncated"
milestone: M0
plan_sections: ["Before kickoff: K2"]
experiments: [E1, E3, E9, E14]
agent: claude
risk: high
status: done
blocked_reason: ""
created: 2026-12-19
done: 2026-12-19
---
# K2: keep step-capped traces truncated

Human decision (2026-12-19, in chat): a run that reaches the 10,000-step cap keeps its first 10,000 steps with status
`truncated` instead of producing no trace. Raise the default wall-clock budget to 60 s so the step cap, not machine
speed, ends runs. Rerun the 100-program validation and update the K2 status.

Also: pin the SHA-256 of the four downloaded PrimeVul files in code-bench/scripts/fetch_data.sh (download approved by
the human in chat), and record the check of the real data against the runner's assumptions.

Acceptance: the step-limit test expects `truncated` with the steps kept and no exit code, matched or branch coverage;
validation gives 99 of 100 usable traces; all tests pass.
