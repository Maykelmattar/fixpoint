---
id: send-ignore-status
title: "send.sh: ignore task-status bookkeeping in the clean-tree check"
milestone: M1
plan_sections: ["Compute"]
experiments: []
agent: claude
risk: low
status: done
blocked_reason: ""
created: 2026-12-20
done: 2026-12-20
---
# Goal
finish-task.sh updates agent-tasks/*.md status fields in the main checkout after every merge, which made
scripts/gpu/send.sh refuse to send. Those files never affect a run, so the clean-tree check skips agent-tasks/.
This PR also commits the pending status updates.
