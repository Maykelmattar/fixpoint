---
id: review-tools
title: "Reviewer tool access: valid agy read_file grant; read_file-only rule for Gemini only"
milestone: M0
plan_sections: []
experiments: []
agent: claude
risk: low
status: in_review
blocked_reason: ""
created: 2026-12-19
done: null
---
agy ignores a bare `read_file` grant as invalid (`read_file(*)` works), and the read_file-only instruction must go to
Gemini only: Codex has no read_file tool and reads through its read-only shell sandbox.
