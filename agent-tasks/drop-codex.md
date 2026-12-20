---
id: drop-codex
title: "Route work and reviews away from Codex"
milestone: M1
plan_sections: []
experiments: []
agent: claude
risk: low
status: done
blocked_reason: ""
created: 2026-12-19
done: 2026-12-19
---
Human, 2026-12-19: Codex is no longer available; exclude it. `CODEX_AVAILABLE=0` in configs/agents.env makes
dispatch.sh refuse Codex and review.sh skip it. Default reviewers become Gemini for Claude's work and Claude for
Gemini's work, with Claude as final reviewer on high-risk changes. CLAUDE.md, AGENTS.md and docs/agents/WORKFLOW.md
are updated. Acceptance: agent-script tests pass, including a test that Codex is skipped when unavailable.
