# Status (2026-12-29)

## Where we stand

- **M2 (data at scale) is done.** On 2026-12-29 the CodeNet question set was rebuilt with the `type_bound` rule as
  `data/p2/tasks-v2`: `loop_bound` went from 21,674 to 18,319 tasks, and the other families are unchanged (PR 83).
  Dependence labels cover 88.3% of training programs, which meets E2 Amendment 4's condition for the PDBERT-style arm
  (PR 77).
- **M1 (reproduction):** `docs/reproductions.yaml` has 20 rows holding 34 of the matrix's 60 runs, so 26 are missing.
  - Twelve of them are the `unixcoder` and `traced` runs E2 needs, planned for Kaggle from the 2027-01-02 reset
    (`agent-tasks/e2-finetune-path.md`, PR 80).
  - The CodeBERT and GraphCodeBERT seeds, and two ReVeal-full seeds, are not scheduled yet.
  - Nine rows are outside tolerance, and ReVeal is low for all four models.
- **M3 (encoder study) is running.**
  - Pretraining: three of E2's four runs are done, and `fixpoint`'s rate is 5e-5. `mlm` at 5e-5 waits for the Kaggle
    reset. Fine-tuning has not started.
  - PrimeVul at seed 123456, exploratory under bf16, F1: `fixpoint` 20.95, `unixcoder` 19.70, `traced` 19.11. No
    bootstrap difference is significant (PRs 78 and 81).
  - E2's decision rule (`scripts/p3/decide.py`, PR 79) is written before any decision-task result.
- **M5 (LLM study) is reduced by the owner's decision of 2026-12-29** (`docs/decisions/2026-12-29-llm-compute.md`).
  - It is now the K4-llm pilot on one Colab A100. Only if the pilot shows a signal does it add one registered
    Qwen3-1.7B comparison of Fixpoint RL against the format control.
  - Ready: K4-llm Amendment 1, a one-GPU TRL trainer and a notebook (PRs 82 and 83), plus the registered analysis
    (PR 85, open). The pilot has not run.
- **Compute (free tiers only):**
  - Kaggle had about 28.6 of 30 h used this week as of 2026-12-26 (`agent-tasks/e2-pretrain-runs.md`), and it
    resets 2027-01-02.
  - Colab had 8.08 units on 2026-12-29, and the next grant comes 2027-01-04.
  - A PrimeVul run costs about 59 units in practice, so PrimeVul's remaining 9 runs end with the March grant (PR 84).

## Drift

- **red, protocol: protected files changed without the `human-approved` label.** 14 merged PRs:
  - setup/multi-agent;
  - codex/m1-primevul, codex/m1-encoder-matrix and codex/m1-semcoder-harness;
  - gemini/reval-harness and gemini/cruxeval-x-harness;
  - claude/p2-meaningful-questions, p3-exec-estimation, colab-pretrain, primevul-probe, primevul-precision,
    pdbert-arm, pdg-corpus and llm-pilot.
  - Cause: agents never add the label. The owner delegated approvals on 2026-12-23, about PR 43 ("dont wait for my
    approval judge it yourself or a different agent and continue").
  - Since then, each such PR (47 to 83) was approved by an independent Claude reviewer (`reviews/<agent>__<slug>/`).
  - The Codex, Gemini and setup PRs predate the delegation. So does PR 39 (claude/p2-meaningful-questions): it was
    reviewed, but it merged that morning, a few hours before the delegation, without the label.
  - Fix: the owner adds `human-approved` to the PRs they accept, or confirms the delegation, so these items read as
    recorded rather than unapproved.
- **red, data: no decontamination log for six arms or configs.** They are K4-encoder `fixpoint` and `mlm`, K4-llm
  `fixpoint` and `shuffled`, `training/rl.toml` and `training/local.toml`.
  - Cause: `experiments/K4-*/base.yaml` points at `configs/k4/decontamination.log`, which does not exist, and the
    training configs predate Phase 2's decontamination.
  - K4-llm's runs no longer use that manifest. Amendment 1 trains on a sample of the decontaminated CodeNet set, whose
    log is `data/p2/decontam/decontamination.log` (not committed).
  - Fix: point K4-llm's config at a committed record of that log before its run. Write logs for K4-encoder and the
    training configs before any run of theirs.
- **amber, reproduction: nine rows outside tolerance.** They are traced/unixcoder D2A, all four ReVeal rows, and
  traced/codebert/graphcodebert POJ-104.
  - Cause: one or two seeds so far; ±1 is the band until three seeds (PR 49).
  - Fix: the twelve `unixcoder` and `traced` runs from the 2027-01-02 reset, then the CodeBERT and GraphCodeBERT
    seeds through `scripts/kaggle/plan.py`, which cover the other four rows. Then explain each miss that remains.
- **amber, scope: claude/k4-analysis (PR 85) has no `agent-tasks/k4-analysis.md`.** Its progress is logged in
  `agent-tasks/llm-pilot.md`, the task it belongs to. Fix: none needed, or a pointer task file.
- **amber, scope: claude/status-dec29 (PR 86, this page) has no `agent-tasks/status-dec29.md`.** Its progress is
  logged in `agent-tasks/status-dec24.md`. Fix: none needed.
- **amber, scope: drop-codex has no plan sections.** It is a tooling PR from 2026-12-19, and no fix is needed.

## Decisions waiting for the human

1. **The protocol items above:** add `human-approved` to the PRs you accept, or confirm the standing delegation.
2. **Kaggle from 2027-01-02:** push `mlm` at 5e-5 and the two M1 sessions, with the commands in
   `agent-tasks/e2-finetune-path.md`.
3. **Colab from 2027-01-04:**
   - `mlm`'s PrimeVul run at seed 123456, once its rate is selected, then seed 42's runs, three per grant.
   - The LLM pilot (`notebooks/colab_llm_pilot.ipynb`, about 10 to 13 units, estimated) fits after January's three
     runs.

## Work split

- **Codex and Gemini:** unavailable since 2026-12-19 and 2026-12-22.
- **Claude:**
  - implements every task since then;
  - a fresh Claude reviewer subagent reviews each PR, and blocking findings are fixed and re-checked before merge;
  - pre-registrations and methodology are approved the same way, under the owner's delegation.
- **Tasks in `agent-tasks/`:** Claude 28 done, 4 in progress and 1 to do; Gemini 11 done; Codex 9 done.
- **Why Claude implements far more than 15%:** both other agents are unavailable.
