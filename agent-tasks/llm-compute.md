---
id: llm-compute
title: "LLM regime on the free tiers: what fits, and the owner's options"
milestone: M5
plan_sections: ["Compute and infrastructure", "Milestones and order of work"]
experiments: [E7, E8, E9, E10, E22, E23, E24, E25]
agent: claude
risk: low
status: done
blocked_reason: ""
created: 2026-12-29
done: 2026-12-29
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
- 2026-12-29: the owner chose option 1, "Encoder + 1.7B pilot". The pilot's trainer, PLAN change and registration
  follow in `agent-tasks/llm-pilot.md`.
