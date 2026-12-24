Reviewed: 990dc64

Independent Claude reviewer (fresh subagent), two rounds; owner delegation of 2026-12-23, no `human-approved` label.

Round 1 (025a112): request changes.
- B1: `holm` rejected at an adjusted p of exactly 0.05; E2's decision rule needs p < 0.05, and bootstrap p-values
  (steps of 2/10000) can land on it. Fixed: `q < alpha`, with a boundary test.
- Checked: multinomial weights equal resampling items with replacement; one weight matrix per batch is shared by
  every run of both arms; p, percentile intervals, Bonferroni level, E25's 2.5th-percentile bound, McNemar and Holm
  match the registrations; an independent index-resampling implementation agrees within Monte Carlo error; point
  scores equal score.json for all M1 runs (F1 differs by about 5e-4 points from TRACED's epsilon-smoothed
  formula; MAP@R by score.json's rounding); execution-estimation metrics equal exec_finetune.score().
- Non-blocking, applied: exec runs checked per example id and run type, example counts reported, duplicate seeds
  refused, p resolution reported, `--family` documented.

Round 2 (990dc64): approve.
