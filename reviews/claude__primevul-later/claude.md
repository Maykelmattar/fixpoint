Reviewed: 9384eb8

Independent Claude reviewer (fresh subagent), three rounds.

- **Round 1: request changes.**
  - The training size is 184,427, not 175k.
  - The 40 GB memory need was missing.
  - The quota figures were unexplained.
  - Fairness rules 7 and 9 were not applied.
- **Round 2 (758057b):** approved the deferral record, and its wording points were applied.
- **Decision changed:** the owner then changed the decision in chat ("we can do the primevul on the google collab
  A100"). The record was replaced by docs/decisions/2026-12-24-primevul-colab.md.
- **Round 3 (9384eb8): approve.**
  - No amendment is needed, because E2 registers no fine-tuning GPU.
  - The 40 GB caveat, the estimate's labelling, and the order and scope were checked.
  - The recommended wording on unit expiry (a third-party figure, not checked) was applied after this round.
