---
id: colab-rerun
title: "Pretraining job: a second run in the same Colab session starts from a fresh clone"
milestone: M3
plan_sections: ["Compute and infrastructure"]
experiments: [E2]
agent: claude
risk: low
status: done
blocked_reason: ""
created: 2026-12-24
done: 2026-12-24
---
# Goal
The owner's second probe in the same Colab session stopped at once: `git clone` found `/tmp/fixpoint` from the first
run (exit status 128). `pretrain_job.sh` now removes it before cloning, so every run checks out `$REV` afresh. Kaggle
sessions start empty and are unchanged.

# Acceptance
- a rerun in the same session clones and checks out `$REV`.
- the notebook empties `/content/out` before each run.
