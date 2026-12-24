# PrimeVul for E2: decided after E2's decision tasks

**Decision (project owner, 2026-12-24).** How E2 runs PrimeVul is decided once E2's four decision tasks have
results. Until then no PrimeVul run is planned, and E2's registration is unchanged.

**The problem.**
- E2 registers PrimeVul for every arm: `unixcoder`, `traced`, `fixpoint` and `mlm`, at seeds 123456, 42 and 43. That
  is 12 runs; M1 runs the three `unixcoder` ones (`docs/preregistration/E2.md`, "Arms" and "Seeds").
- One run is the authors' recipe: 10 epochs over about 175k functions, batch 64, length 512
  (`code-bench/benchmarks/primevul/run.sh`). The Kaggle planner costs it at 60 D2A runs, about 24 h on one T4
  (`scripts/kaggle/plan.py`). That is twice Kaggle's 12 h session, and the training script does not resume.
- On Colab, 12 runs would need roughly 600 compute units, about three months of the owner's allowance. This is a
  rough estimate, not a measurement.

**Why this can wait.** PrimeVul is a secondary benchmark in E2. It is reported with its own test, outside the Holm
family of the four decision tasks, and no E2 decision rule depends on it.

**Options for later.**
1. One seed per arm (4 runs), by an amendment to E2.
2. Make runs resumable across Kaggle sessions (free, about 10 weeks of quota for 12 runs).
3. Colab for all 12 runs, on one hardware type, priced by a probe first.
4. Drop PrimeVul from E2, by an amendment.

An amendment must come before any PrimeVul run of the new arms.
