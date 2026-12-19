---
id: k3-power
title: K3 power analysis script and 3-seed launcher
milestone: M0
plan_sections: ["Before kickoff: K3", "Evaluation rules"]
experiments: [E2, E3]
agent: codex
risk: high
status: done
blocked_reason: ""
created: 2026-12-19
done: 2026-12-19
---
# Goal
Smallest effect each benchmark can detect with 3 seeds at 80% power (alpha 0.05, two-sided), so we know whether
gains of 1 to 3 points are detectable.

# Deliverables (keep them small; research code)
1. `scripts/power/power_analysis.py`: inputs: a YAML of per-benchmark test-set size and per-seed scores
   (`configs/power_inputs.yaml`, prefilled from docs/reproductions.yaml with seed 42 only). Output: a markdown table
   (benchmark, n_test, metric, seed std or "1 seed", minimum detectable effect for 3 and 5 seeds). Method: two-sample
   t-test MDE from seed std when 2+ seeds exist; always also report the test-set sampling floor (binomial standard
   error of an accuracy at n_test, and a bootstrap-free approximation for F1 documented in the docstring).
2. `scripts/power/run_seeds.sh`: launches seeds 42, 43, 44 of the existing TRACED fine-tuning runs
   (code-bench/benchmarks/traced/run.sh) for Devign, ReVeal, D2A, UniXcoder and TRACED, writing one result JSON per
   run under runs/ in the format docs/reproductions.yaml expects. The human runs it; never run it yourself.
3. `scripts/power/collect.py`: turns those result files into configs/power_inputs.yaml.
4. Tests (tests/test_power.py): MDE on synthetic inputs equals a hand-computed value; sampling floor for n=2,732 and
   p=0.65; collect round-trips a fixture.
Do not write docs/power.md yet: it is written after the human's 3-seed runs.
