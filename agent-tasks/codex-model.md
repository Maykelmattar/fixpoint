---
id: codex-model
title: "Codex model: gpt-6-luna (gpt-6.3-astra no longer offered)"
milestone: M1
plan_sections: ["Compute and infrastructure"]
experiments: []
agent: claude
risk: low
status: done
blocked_reason: ""
created: 2026-12-19
done: 2026-12-19
---
Codex's refreshed model list for the ChatGPT subscription no longer includes gpt-6.3-astra (every call fails with
"not supported when using Codex with a ChatGPT account"). Switch configs/agents.env to gpt-6-luna, the top listed
model, verified with a one-line prompt. Subscription only, no API key.
