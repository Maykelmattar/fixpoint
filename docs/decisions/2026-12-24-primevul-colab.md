# PrimeVul for E2: all 12 runs on a Colab A100

**Decision (project owner, 2026-12-24).** E2's PrimeVul runs go on a Colab A100, using the compute units included in
the owner's Google AI Pro subscription (none are bought, and never an H100).
- **Scope:** all 12 runs, so that one benchmark's runs share one hardware type: every arm (`unixcoder`, `traced`,
  `fixpoint`, `mlm`) at seeds 123456, 42 and 43 (`docs/preregistration/E2.md`, "Arms" and "Seeds"). That includes
  the three `unixcoder` runs M1 was to provide.
- **No amendment:** the recipe, seeds, metrics and selection rule stay as registered, and E2 does not register a
  fine-tuning GPU.
- **History:** the owner first chose to decide this after E2's decision tasks, then chose Colab the same day, before
  any E2 result. So this plan is not decided after seeing results (fairness rule 7).

**Why not Kaggle.**
- **Recipe:** the authors' recipe is 10 epochs over the pinned training split. That split is 184,427 functions
  (`primevul_train.jsonl`, sha256-pinned in `code-bench/scripts/fetch_data.sh`). `code-bench/benchmarks/primevul/train.py`
  runs it at batch 64 and 512 tokens, in full precision, on one device, without gradient accumulation or resume.
- **Memory:** that needs about 40 GB of GPU memory (`docs/gpu.md`), more than a T4 (about 16 GB; two give about 32).
- **Time:** the Kaggle planner also costs a run at about 24 h on one T4 (`scripts/kaggle/plan.py`, from 175k
  functions). That is twice a Kaggle session.

**Before the runs.**
- **A probe on the A100 comes first.** It measures peak memory and time per step, then prices the 12 runs in units.
  - The "about 40 GB" is a documented figure, not a measurement here. Colab's A100 may have 40 GB, so the probe must
    show that the run fits.
  - The rough estimate before the probe: about 5 h per run × 12 × 9.59 units/h ≈ 600 units, about three months of the
    allowance. Units reportedly expire 90 days after each monthly grant (a third-party figure, not checked), so the runs would be spread over those months.
- **The owner sees the probe's price before any real run.**
- **Order:** the six `unixcoder` and `traced` runs need no pretraining and can run first. The six `fixpoint` and
  `mlm` runs follow E2's learning-rate selection.
- **If the units or the A100 run out before all 12 finish,** the finished runs are kept and the rest wait for the
  next grant. If PrimeVul cannot finish on the A100 at all, its plan changes by an amendment. Any PrimeVul run not
  done when E2 is reported is listed as missing (fairness rule 9).
