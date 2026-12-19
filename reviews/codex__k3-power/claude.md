Reviewed: f9ba82a8c01ab2c9b9b4d87a30bee1b58ca55251
# Claude review: codex/k3-power (risk high)

VERDICT: APPROVE

Checked independently:
- MDE constants: Monte Carlo of the noncentral t (400k draws) gives power 0.7997 (3 seeds/arm, df 4) and 0.8004
  (5 seeds/arm, df 8) at the hard-coded deltas 3.7611 and 3.2009; MDE = delta * sd * sqrt(2/n) is the right form.
- F1 sampling floor: simulation of ReVeal (n 4,535, positive rate 1/11, F1 about 0.47) gives SE 0.0220 vs formula 0.0215.
- Test sizes: Devign 2,732; ReVeal 4,535 (paper split, prepare_data.py); D2A 618 (local split, PLAN.md).
- run_seeds.sh calls code-bench/benchmarks/traced/run.sh <task> <model> <out> with SEED, as run.sh documents; it
  refuses SMOKE=1; agents never run it.
No findings.
