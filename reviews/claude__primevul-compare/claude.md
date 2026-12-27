Reviewed: 301ff19

Reviewer: a fresh Claude subagent (general-purpose), 2026-12-27. Verdict: approved, no blocking finding.

- **Metrics:** `primevul_f1` gives score.py's F1 in points. `primevul_pc` uses the authors' own `select_pairs` and
  `pairwise_metrics`, so validation and orientation are the scorer's.
  - On seed 123456's real runs, both reproduce `score.json`: F1 19.1147 and 19.7044, P-C 1.7730 and 1.2411, on
    564 pairs and 25,911 functions.
- **`PAIRS`:** ignored correctly. Every pair is used, which is the full paired test E2 names; E2's runs did not
  set `PAIRS`.
- **Pairing:** ordered `idx` keys (with the target for F1). They are unique on the test split, so runs on other
  items, or in another order, are refused.
- **Bootstrap:** it resamples functions for F1 and pairs for P-C, as E2.md says.
- **Tests:** meaningful. They cover every P-C outcome, the vulnerable function coming second, a hand-checkable F1,
  McNemar and two refusals.
- **Progress lines:** accurate. `fixpoint-p3-encoder-deps` is private, and its three files match the local ones to
  the byte.

Nits fixed after the review:
- (a) A run whose `score.json` counts fewer pairs (scored with `PAIRS`) is refused.
- (b) `--family` defaults to 1 for PrimeVul and 4 otherwise.
- (c) A test now refuses pairs with the same labels but other `idx`, and the subset case.
- (d) The docstring says McNemar is on each item's correctness.

Left as is: (e) score.py is loaded once per run, which is harmless.

415 passed, 25 skipped; ruff clean. The traced/unixcoder P-C point estimate is unchanged after the fixes.
