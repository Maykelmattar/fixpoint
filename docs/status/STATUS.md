# Status (2026-12-24)

## Where we stand

- **M2 (data at scale) is done:** PRs 33 to 46, except 40 (plan-on-top), 42 (M1 on Kaggle) and 43 (E2/E3 pre-registration). They cover the soundness check (E1), decontamination, the CodeNet Eva corpus, MOPSA as a second analyzer, the balanced LLM tasks, and the encoder pretraining data (117,026 programs).
- **M1 (reproduction) is running on Kaggle's free T4 quota:** 34 of the encoder matrix's runs are recorded in `docs/reproductions.yaml`. The remaining seeds wait for GPU time (Kaggle's weekly quota). Execution estimation, missing from TRACED's release, has been regenerated (PR 47): test 6,552, valid 1,117 and train 15,197 examples, uploaded as a private Kaggle dataset.
- **M3 (encoder study) is prepared:** E2 and E3 are pre-registered (PR 43) and E25's encoder part is too (PR 48). The pretraining scripts are probed on Kaggle's two-GPU launch. The paired-bootstrap analysis is merged (PR 50). Pretraining (E2's four runs) comes first: on a Colab A100 from the owner's Google AI Pro plan (E2 Amendment 2, PR 51), or on Kaggle when its quota resets. PR 51 also fixed a schedule bug before any run: on two GPUs the learning rate reached 0 at step 595 of 1,190. The execution-estimation pipeline passed a Kaggle CPU smoke run (`agent-tasks/colab-pretrain.md`).
- **Reproduction gaps at the current seed counts:** ReVeal is 1.8 to 10.5 points below the paper for all four models, and the full-train diagnostic does not close it. On POJ-104, TRACED is 4.1 below the paper and CodeBERT and GraphCodeBERT about 3 above. They need explanations once the three seeds are in.
- **Compute:** only free tiers and the owner's existing subscription are used: Kaggle T4 x2 (about 30 h a week), the Colab compute units Google AI Pro includes, and this laptop's CPU. No cluster run and no RL step yet (M0's gate).

## Drift

- **red, protocol: protected files changed without the `human-approved` label.**
  - PRs merged 2026-12-19 and 12-20: setup/multi-agent (PR 1), codex/m1-primevul (21), codex/m1-encoder-matrix (23), codex/m1-semcoder-harness (27), gemini/reval-harness (29) and gemini/cruxeval-x-harness (30).
  - PRs merged 2026-12-23 and 12-24: claude/p2-meaningful-questions (39, `configs/protected_data.yaml`), claude/p3-exec-estimation (47, `configs/protected_data.yaml`, `docs/preregistration/E2.md`) and claude/colab-pretrain (51, `docs/preregistration/E2.md`, `E25.md`).
  - Cause: none of them carries the label, which agents never add. The first six predate the owner's delegation of approvals to Claude plus an independent reviewer agent (2026-12-23, "dont wait for my approval judge it yourself or a different agent and continue"); 47 and 51 were approved under it; 39 merged the same day.
  - Fix: the owner adds `human-approved` to the PRs they accept, or confirms the delegation and reads these items as recorded rather than unapproved. Review records are in `reviews/<agent>__<slug>/`.
- **red, data: K4-encoder and K4-llm arms, and `training/rl.toml` and `training/local.toml`, have no decontamination log.**
  - Cause: these configs predate the Phase 2 decontamination (PR 34), and the K4 pilots never ran. There are six items: four K4 arms and the two training configs.
  - Fix: write the logs with `scripts/p2` decontamination before any K4 or RL run. The encoder pretraining data already excludes every evaluation set.
- **amber, reproduction: nine rows outside tolerance.**
  - Rows: traced/unixcoder D2A, all four ReVeal rows, and traced/codebert/graphcodebert POJ-104.
  - Cause: one or two seeds so far; ±1 is the band until three seeds (PR 49).
  - Fix: run the remaining M1 seeds (`scripts/kaggle/plan.py`), then explain each miss that remains, as PLAN's exit gate requires.
- **amber, scope: drop-codex had no plan sections.** It is a tooling PR from 2026-12-19, and no fix is needed.

## Decisions waiting for the human

1. **The protocol items above:** add `human-approved` to the PRs you accept, or confirm the standing delegation.
2. **Colab runs:** the owner runs `notebooks/colab_pretrain.ipynb`, the probe first, then the four runs at the commit Claude pins after the probe.

## Work split

- **Codex and Gemini:** unavailable since 2026-12-19 and 2026-12-22.
- **Claude:**
  - implements every task since then;
  - a fresh Claude reviewer subagent reviews each PR, and blocking findings are fixed and re-checked before merge;
  - pre-registrations and methodology are approved the same way, under the owner's delegation.
- **Tasks in `agent-tasks/`:** Claude 20 done and 1 in progress, Gemini 11 done, Codex 9 done.
- **Why Claude implements far more than 15%:** both other agents are unavailable.
