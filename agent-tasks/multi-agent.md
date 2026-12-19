---
id: multi-agent
title: Multi-agent workflow setup (instructions, scripts, CI, dashboard)
milestone: M0
plan_sections: ["Fairness rules for every decision", "Evaluation rules 8", "Compute and infrastructure"]
experiments: []
agent: claude
risk: high
status: in_review
blocked_reason: ""
created: 2026-12-18
done: null
---

Setup file `fixpoint-multi-agent-setup.md` sections 2 to 5b: AGENTS.md, CLAUDE.md, GEMINI.md, agent scripts,
CI, protected data and fairness policy, dashboard (agent-tasks/dashboard.md, Codex), docs. Smoke test in
docs/agents/SMOKE_TEST.md. Adds configs/protected_data.yaml and configs/fairness_policy.yaml, so the PR needs the
human's `human-approved` label (protocol drift until then).
