# Status (2026-12-19)

## Where we stand

- Milestone: before kickoff (K1 to K5) and M0, cluster bring-up. Gate: one real RL step and an analyzer-image extraction of the clamp fixture.
- K1 and K5 are done. K2 (tracer merged; 100-program validation pending) and K3 (script merged; 3-seed runs pending) are partial.
- M0 and the K4 pilots are prepared in PR 13, which waits on human approval of the two K4 pre-registrations. Nothing has run on the cluster.
- The minimum detectable effect is still unknown. Test-set noise alone is about 2 points on D2A and ReVeal, so PrimeVul and Devign carry more weight.
- Details and proposed docs/PLAN.md text: docs/status/kickoff-results.md.

## Drift

- **red, data: training/rl.toml and training/local.toml, missing decontamination log.**
  - Cause: decontamination against every evaluation set is Phase 2 work (M2). These configs predate it.
  - Fix: produce the log in M2 before any real training run. Until then they are probe configs only.
- **red, data: K4-encoder and K4-llm arms, missing decontamination log** (and duplicate rl/local entries from PR 13).
  - Cause: `configs/k4/decontamination.log` is written when the K4 corpus is prepared on the cluster (`docs/cluster.md`, step 4). PR 13 is not merged.
  - Fix: run the step-4 preparation and commit the reviewed log before the K4 runs.
- **red, protocol: setup/multi-agent (PR 1) changed `configs/fairness_policy.yaml` and `configs/protected_data.yaml` without the human-approved label.**
  - Cause: the setup PR created these protected files, and only the human may attest approval.
  - Fix: the human reviews the two files in PR 1 and adds the `human-approved` label.
- **amber, reproduction: TRACED on D2A (60.7 vs 62.1), Devign (64.6 vs 65.9) and ReVeal (45.1 vs 50.4); UniXcoder on ReVeal (44.1 vs 47.4).**
  - Cause: single seed 42. ReVeal is also scored on a carved-out validation split.
  - Fix: the 3-seed runs for K3 (`scripts/power/run_seeds.sh`) give means to compare against the papers' tolerance.
- **amber, scope: agy-allowlist and review-tools had no plan sections.** Fixed in this change: they are tagged "Compute and infrastructure".

## Decisions waiting for the human

1. **PR 13:** approve the K4 pre-registrations (`docs/preregistration/K4-encoder.md`, `K4-llm.md`), then merge.
2. **CodeNet download** (about 8 GB, `Project_CodeNet.tar.gz`), for K2's 100-program validation.
3. **docs/PLAN.md:** adopt the proposed "Results so far" text in docs/status/kickoff-results.md, which includes the PDBERT-arm refinement and three companion edits so PLAN.md stays consistent.
4. **ExecVerify:** keep it as a reproduction target only, or add an ExecVerify-style arm.
5. **PR 1:** add `human-approved` after reviewing the two protected configs.
6. **Cluster runs:** K3's `run_seeds.sh`, M0's smoke run and the K4 pilots. Agents never run cluster jobs.

## Work split

- **Codex:** K2 tracer, K3 power analysis, M0 cluster bring-up and the K4 pilots, plus review fixes for each.
- **Gemini:** K5 reference facts, first-pass reviews.
- **Claude:**
  - K1 decision entries, assigned to Claude by the kickoff plan as judgment-heavy literature work;
  - orchestration fixes to the review tooling (PRs 7, 10, 14);
  - this status;
  - K2's round-1 fixes and round-2 major, because Codex reached its usage limit mid-task and the fixes were small. Codex wrote the round-1 regression tests.
- Claude implemented more than 15% of this milestone's tasks. Most of them are orchestration and tooling, not research code. The research implementation stayed with Codex.
