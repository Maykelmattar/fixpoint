# PrimeVul for E2: decided after E2's decision tasks

**Decision (project owner, 2026-12-24).** How E2 runs PrimeVul is decided once E2's four decision tasks have
results. Until then no PrimeVul run is planned, and E2's registration is unchanged. This covers all 12 of E2's
PrimeVul runs, including the three `unixcoder` runs M1 was to provide: they are the same runs, and the same limits
apply to them.

**The problem.**
- **Runs:** E2 registers PrimeVul for every arm (`unixcoder`, `traced`, `fixpoint`, `mlm`) at seeds 123456, 42 and
  43, so 12 runs (`docs/preregistration/E2.md`, "Arms" and "Seeds"; `configs/m1_encoders.yaml`).
- **Recipe:** the authors' recipe, 10 epochs over the pinned training split. That split is 184,427 functions
  (`primevul_train.jsonl`, sha256-pinned in `code-bench/scripts/fetch_data.sh`).
  `code-bench/benchmarks/primevul/train.py` runs it at batch 64 and 512 tokens, in full precision, on one device,
  without gradient accumulation, and with no resume.
- **Memory:** this needs about 40 GB of GPU memory (`docs/gpu.md`): an A100 or H100, not a T4 (about 16 GB). So it
  cannot run on Kaggle as written, whatever the time.
- **Time:** the Kaggle planner costs a run at 60 D2A runs, about 24 h on one T4 (`scripts/kaggle/plan.py`, from
  175k functions; the real split is about 5% larger). That would also be twice Kaggle's 12 h session.
- **Colab:** 12 runs would need roughly 600 compute units, about three months of the owner's allowance. The estimate
  assumes about 5 h per run on an A100 × 12 runs × 9.59 units/h. It is rough; no PrimeVul run has been timed on an
  A100.

**Why this can wait.** PrimeVul is a secondary benchmark in E2. It is reported with its own test, outside the Holm
family of the four decision tasks, and no E2 or E3 decision rule depends on it.

**Options for later.**
1. **One seed per arm** (4 runs), by an amendment to E2.
2. **Kaggle:** make the recipe fit a T4 and resume across sessions. That needs fp16 or gradient accumulation, or both
   GPUs, plus a resume. It changes the code, and the precision may change results, so it needs an amendment.
   - If both GPUs hold one run, 12 runs of about 24 h each (planner estimate) take about 288 session-hours, about 10
     weeks of quota.
   - If one run per GPU fits, they take about 5 weeks.
3. **Colab, all 12 runs** on one hardware type, priced by a probe first.
4. **Drop PrimeVul from E2,** by an amendment.

An amendment must come before any PrimeVul run of the new arms. Whatever is chosen will be chosen after the decision
tasks' results are known. By fairness rule 7 (`docs/PLAN.md`), PrimeVul results that follow a changed plan (options
1, 2 or 4) are therefore labelled exploratory. If E2 is reported before PrimeVul has run, its PrimeVul runs are
listed as missing (fairness rule 9).
