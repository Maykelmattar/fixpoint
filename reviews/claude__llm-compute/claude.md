Reviewed: a4e0291098aebf2156a85907e7e9130433df1131

Reviewer: a fresh Claude reviewer subagent (read-only), two rounds.

- Round 1 (be193c2): BLOCK, three findings.
  - B1: the per-run lower bound of 50 units did not follow from the doc's inputs (2.6–29 h at 9.59–13.1 units/h).
  - B2: "Kaggle until about the end of January" was attributed to `agent-tasks/e2-finetune-path.md`, which gives no
    end date.
  - B3: "January to early March" contradicted `docs/decisions/2026-12-25-primevul-precision.md` (584 units over three
    grants).
  - Verified correct: the 2-GPU requirement, FlashAttention 2 on Turing, the 16 bytes per parameter memory figures,
    the rl.toml inputs and token arithmetic, the arm count, the PLAN quotes and the frontmatter.
- Fix (a4e0291): 25–380 units per run and 125–1,900 for five arms, generation alone, with what is not counted listed.
  The Kaggle line is labelled an estimate. PrimeVul is put on the December balance and the January and February
  grants. Also taken: prime-rl's FlashAttention-only config type, bf16 compute parameters, the pinned 2-GPU code
  paths, the 40 GB and offload caveats, the 4B-config assumption, and E23/E24 in the frontmatter.
- Round 2 (a4e0291): APPROVE. All figures recomputed and citations checked against prime-rl a566e5d8e. Nit, not
  blocking: the 28M eval-token figure assumes one rollout per eval task.
