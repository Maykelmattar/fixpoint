---
id: llm-compute
title: "LLM regime on the free tiers: what fits, and the owner's options"
milestone: M5
plan_sections: ["Compute and infrastructure", "Milestones and order of work"]
experiments: [E7, E8, E9, E10, E22, E23, E24, E25]
agent: claude
risk: low
status: blocked
blocked_reason: "owner's choice among the options in docs/decisions/2026-12-29-llm-compute.md"
created: 2026-12-29
done: ""
---
# Goal
Check what the LLM regime needs against the allowed compute (Kaggle free T4 x2, the Colab units included in Google
AI Pro, the laptop), record it, and give the owner the options. Docs only: no run, no registered change.

# Acceptance
- Each limit is cited from the repository (prime-rl's code, HANDOFF.md, the Colab task log) or labelled an estimate
  with its assumptions.

# Progress
- 2026-12-29: recorded in `docs/decisions/2026-12-29-llm-compute.md`. prime-rl runs on neither free tier as set up
  (two GPUs needed; bf16 and FlashAttention 2 on Kaggle's T4s). Full fine-tuning at 7 to 8B fits no free GPU. One
  1.7B RL run is estimated at about 25 to 380 Colab units for generation alone, not measured. PrimeVul's runs take
  the December balance and the January and February grants. Waits for the owner's choice.
