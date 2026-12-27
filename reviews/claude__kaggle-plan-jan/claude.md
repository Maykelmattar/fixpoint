Reviewed: 3a658a8

Reviewer: a fresh Claude subagent (general-purpose), 2026-12-27. Verdict: approved, no blocking finding.

- **Missing runs:** exactly M1 indices 1, 2, 4, 5, 13, 14, 16, 17, 26, 29, 37 and 40 have no folder under
  `runs/m1`. The other 12 have full predictions: POJ-104 12,000 lines, Devign 2,732, ReVeal 4,535, D2A 618.
- **Harness unchanged:** `git diff` from 1a57be2 and from f54df5a is empty for `code-bench/benchmarks/traced`,
  `code-bench/third_party`, `code-bench/envs` and `configs/m1_encoders.yaml`.
  - The submodule SHAs match the revision files, and `scripts/power` and `uv.lock` are unchanged too.
  - The `run.sh` and `job.sh` changes only move logs.
  - `model_path()` returns the model name for M1, so its command is the same. E2.md:56 is respected.
- **Plan figures:** they match `plan.py`: M1 sessions of 9.8 h and 4.8 h; the E2 matrix in 3 sessions, about 25 h;
  `fixpoint` alone in 2, about 17 h. Past sessions ran under their estimates (8.7 h against 9.8 h, 11.0 h against
  12.1 h).
- **Commands and order:** both match the scripts' usage lines, and the kernel names are right. The week comes to
  about 24 h of 30, with no session over 12 h. Pretraining goes first, the M1 seeds beside it, and execution
  estimation last.

Nits, all taken after the review:
- The record now names `code-bench/scripts/setup_envs.sh` (dda141d): it only skips apex without a GPU.
- `mlm`'s session is given as about 9.7 h, as `mlm` at 2e-5 took.
- The first `fixpoint` session is planned with `plan.py --budget 5`, so it fits the about 6 h left and is not cut.
- The following weeks are written out plainly.
