---
id: e25-prereg
title: "E25 pre-registration, encoder part: TRACED + Fixpoint against TRACED + MLM and TRACED"
milestone: M4
plan_sections: ["Phase 4: Comparison and ablations", "Experiment matrix"]
experiments: [E25]
agent: claude
risk: high
status: done
blocked_reason: ""
created: 2026-12-24
done: 2026-12-24
---
# Goal
Register E25's encoder comparison before any run: arms, budget, learning-rate rule, decision tasks, the
non-inferiority test on execution estimation, decision and negative-result rules.

# Work
docs/preregistration/E25.md; INIT=traced in scripts/kaggle/pretrain_job.sh and push_pretrain.sh, with the
checkpoint's SHA-256 checked.

# Acceptance
- the preregistration check passes; an independent reviewer approves (owner delegation of 2026-12-23).
