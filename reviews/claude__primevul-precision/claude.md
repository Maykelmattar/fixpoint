Reviewed: a4eae01

Independent Claude reviewer (fresh subagent), two rounds. The owner delegated approvals on 2026-12-23, so no
`human-approved` label is added. This review approves E2 Amendment 3.

- **Round 1 (e80ef5e): request changes.**
  - `tf32` keeps fp32 tensors, so the notebook must refuse it on the 40 GB card.
  - The decision record's fallback contradicted "one mode for all 12 runs".
  - A probe where only `bf16` succeeds was reported as a failure.
  - Recommended: probe provenance, the stop reminder on failure, no preset real-run mode, the budget rule, an E2
    amendment, and the stale task-file line.
- **Round 2 (a4eae01): approve.**
  - All the above were applied. The probe block was run with a stub for each failing-mode case, and the
    preregistration tests pass.
  - Follow-ups applied after this round:
    - the approval paragraph of Amendment 3;
    - `bf16` is chosen only when `tf32` ran out of memory, and other `tf32` failures mean a rerun;
    - the probe runs on the 80 GB card;
    - real runs accept only `tf32` or `bf16`.
