Reviewed: 39d6d3f7d282d44c1564030bfd5835e1d7a1cb38
VERDICT: APPROVE

1. **minor** — `configs/fairness_policy.yaml:36`
   - **What is wrong:** `budget_segments` lists `optimizer` but not `optim`, whereas `training/rl.toml` configures optimization under `[trainer.optim]`.
   - **Concrete failure scenario:** `trainer.optim.lr` and `trainer.optim.weight_decay` are currently protected via `lr` and `weight_decay`, but if an experiment adds another optimizer parameter under `[trainer.optim]` (for example `type`, `betas`, `eps`, or `max_norm`) and puts `trainer.optim` in `allowed_differences`, `check_group.py` will allow arms to differ in optimizer settings.
   - **Suggested fix:** Add `- optim` next to `- optimizer` in `configs/fairness_policy.yaml`.

2. **minor** — `scripts/dashboard/build.py:254-258`
   - **What is wrong:** `collect_groups()` validates `group.yaml` and arm configs (raising `ValueError` so `pr_checks()` degrades cleanly to an amber `availability` item at line 363), but does not validate parsed `results/*.json` payloads before calling `result.get("split")`, `splits.add(...)`, or `result.get("metrics", {}).items()` (line 223).
   - **Concrete failure scenario:** An open PR commits a malformed result JSON such as `experiments/E2/results/fixpoint-seed42.json` containing `null`, `[]`, `{"metrics": null}`, or `{"split": {}}`. `collect_groups()` / `arm_state()` raises `AttributeError` or `TypeError`, which escapes `pr_checks()`'s `except (OSError, ValueError, KeyError, subprocess.SubprocessError, yaml.YAMLError)` and aborts the entire `build.py` run instead of marking that PR unavailable and continuing to other PRs.
   - **Suggested fix:** Validate in `collect_groups()` that `isinstance(result, dict)`, `isinstance(result.get("metrics", {}), dict)`, and `result.get("split") is None or isinstance(result.get("split"), str)`, raising `ValueError` otherwise.

3. **minor** — `scripts/agents/guard-staged.sh:5`
   - **What is wrong:** The `restricted` regex includes the unanchored substring `token`, which applies to every staged path.
   - **Concrete failure scenario:** In an LLM/encoder repository whose plan explicitly includes token-aligned labels and token budgets, staging a legitimate file such as `src/fixpoint/tokenizer.py`, `tests/test_token_labels.py`, or `docs/decisions/2026-12-20-token-budget.md` triggers `guard-staged.sh`, unstaging all changes and blocking `finish-task.sh` and `update-task.sh`.
   - **Suggested fix:** Narrow the token match to secret-like filenames (for example `(^|[/_.-])(auth|api|access|bearer|gh|hf|oauth)[_-]?token|\.token$`) rather than matching `token` anywhere in a path.

4. **minor** — `.gitignore:12-14`
   - **What is wrong:** `scripts/agents/review.sh:67` rotates previous reports to `reviews/<branch>/<reviewer>.prev.md` (and `scripts/dashboard/build.py:366` ignores `.prev.md`), but `.gitignore` only ignores `reviews/**/*.log`, `reviews/**/*.prompt.md`, and `reviews/**/diff.patch`.
   - **Concrete failure scenario:** After any second-round review, `reviews/<branch>/*.prev.md` remains untracked in the working tree and can be accidentally staged and committed alongside updated reviews, polluting git history with superseded review reports.
   - **Suggested fix:** Add `reviews/**/*.prev.md` to `.gitignore`.
