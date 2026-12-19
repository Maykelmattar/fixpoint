---
id: agy-allowlist
title: "Fewer empty Gemini reviews (read_file-only review instruction, wider read-only allow-list)"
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
Three Gemini reviews came back empty because headless agy denied a command. Add common read-only commands to
configs/agy-settings.json and tell reviewers to run one plain command at a time.
