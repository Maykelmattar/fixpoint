---
id: review-tools
title: "Reviewer tool access: valid agy read_file grant; read_file-only rule for Gemini only"
milestone: M0
plan_sections: ["Compute and infrastructure"]
experiments: []
agent: claude
risk: low
status: done
blocked_reason: ""
created: 2026-12-19
done: 2026-12-19
---
agy ignores a bare `read_file` grant as invalid (`read_file(*)` works), and the read_file-only instruction must go to
Gemini only: Codex has no read_file tool and reads through its read-only shell sandbox.
