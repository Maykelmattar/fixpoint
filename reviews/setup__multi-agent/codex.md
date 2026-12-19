VERDICT: REQUEST_CHANGES

1. **blocker — `configs/protected_data.yaml:33`**  
   The protected paths omit `tasks/tasks.jsonl`. I verified that all 250 records in this tracked file belong to the held-out 2048 project and that none of the configured globs matches its path. It is also the default input in `environments/static_facts/static_facts/taskset.py:46`. A training manifest referencing it would pass the dashboard’s path check and introduce evaluation-project code into training. Add `**/tasks/tasks.jsonl` and a regression test covering this existing file.

2. **blocker — `configs/fairness_policy.yaml:7`**  
   The budget policy misses keys used by the repository’s actual training configurations. `model.name`, `orchestrator.train.group_size`, and `orchestrator.train.sampling.max_completion_tokens` contain no protected segment. An `allowed_differences` entry covering these keys could permit different base models, rollout counts, or token budgets. Protect the corresponding segments or exact dotted paths and add acceptance tests using the structure of `training/rl.toml`.

3. **major — `.github/workflows/ci.yml:22`**  
   The `test` job uses a shallow checkout, but `tests/test_dashboard.py:300` runs the history-dependent pre-registration checker against that checkout. Once a valid experiment has committed results, Git will attribute both its registration and results to the shallow boundary commit, causing a false same-commit violation. I confirmed this behavior using a simulated shallow boundary on files with distinct creation commits. Set `fetch-depth: 0` for the `test` job as well.

4. **major — `scripts/dashboard/build.py:322`**  
   The PR filter tracks manifest paths but omits decontamination-log paths. If an arm references `logs/E2.txt` and a PR deletes only that file, the PR is skipped and the missing log produces no data-drift warning. Collect normalized log paths alongside manifest paths and add a deletion-only PR regression test.

5. **major — `scripts/agents/review.sh:65`**  
   Previous review reports remain available when a new review is pending. After a high-risk branch changes, running the script inside the Claude app leaves the previous `claude.md` intact, and line 83 prints its old approval alongside the new review. This can misrepresent an unreviewed revision as approved. Archive or invalidate previous reports before each requested review and associate verdicts with the reviewed commit SHA.

6. **major — `scripts/agents/guard-staged.sh:7`**  
   The blanket exclusion for `docs/` and `tests/fixtures/` also exempts secrets and model weights. A small `docs/.env` or `tests/fixtures/credentials.json` passes the guard and is automatically committed and pushed by `finish-task.sh`. Apply secret and weight checks independently of fixture exemptions, restrict exemptions to approved data fixtures, and test both rejected and permitted paths.

7. **minor — `scripts/dashboard/build.py:341`**  
   Malformed but syntactically valid PR configuration can abort the entire dashboard build. For example, `arms: null` raises `TypeError` during snapshot construction, which the exception handler does not catch. Validate configuration shapes before iterating and report the affected PR as unavailable while continuing to inspect other PRs. Add a fixture containing one malformed PR and one valid PR.