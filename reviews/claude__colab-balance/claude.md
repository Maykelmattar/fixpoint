Reviewed: 6869e7676c1eb5f294899b4a7184ac90defb87d1

Reviewer: a fresh Claude reviewer subagent (read-only), one round: APPROVE.

- Verified:
  - 189 − 8.08 ≈ 181 units used, and (181 − about 5 for the probe) / 3 ≈ 58.7 per run.
  - The schedule fits: three runs per grant, 208 / 231 / 254 available, leaving 31 / 54 / 77. Nine runs × 59 ≈ 531.
  - Decision 3 holds before every run, the smallest pre-run balance being 90.
  - The LLM pilot fits after January's runs even at twice its estimate.
  - No other Colab use is recorded since 2026-12-25.
- Non-blocking, applied after approval as wording only (not re-reviewed):
  - the probe's ~5 units are named;
  - "inferred from the balance, not measured per run" is added;
  - "Colab refused a GPU that day (usage limits)" replaces the causal claim;
  - an update pointer is added to `docs/decisions/2026-12-29-llm-compute.md`, whose 48-unit and 430-unit figures were
    stale.
