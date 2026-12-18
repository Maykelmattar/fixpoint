VERDICT: REQUEST_CHANGES

### 1. blocker — `scripts/dashboard/build.py:278` and `docs/plan_index.yaml:512-519`
- **What is wrong:** `pr_checks()` loads `protected_data(root)` from the untrusted PR snapshot (`root`) instead of the base repository (`repo`), and `docs/plan_index.yaml` omits `configs/protected_data.yaml` from `protected_paths` (even though `configs/protected_data.yaml:4` states that changing it is high risk and requires human approval). `protected_paths` also uses `docs/preregistration/E*.md`, which does not cover `docs/preregistration/task-classes.md` required by `docs/PLAN.md`.
- **Concrete failure scenario:** An open PR deletes or narrows globs in `configs/protected_data.yaml` in the same PR that adds a benchmark test file to a training manifest. `drift.protocol` does not fire (not in `protected_paths`), and `pr_checks()` evaluates the manifest against the PR's own weakened `protected_data.yaml`, so `drift.data` stays silent and benchmark leakage goes undetected. Likewise, modifying `docs/preregistration/task-classes.md` after seeing results does not trigger `drift.protocol`.
- **Suggested fix:** Add `configs/protected_data.yaml` and `docs/preregistration/task-classes.md` (or `docs/preregistration/*.md`, relying on the existing-file filter) to `protected_paths` in `docs/plan_index.yaml`. In `pr_checks()`, evaluate against `protected_data(repo)` (or the union of `repo` and `root`, flagging an empty/missing `configs/protected_data.yaml`).

### 2. major — `scripts/dashboard/build.py:157-159` and `scripts/dashboard/build.py:250-256`
- **What is wrong:** `arm_config()` reads only the leaf YAML/TOML file and does not resolve recursive `include:` (YAML) or `includes` (TOML) specified in `agent-tasks/fairness-checker.md`. `snapshot()` similarly inspects only the unmerged leaf file when discovering `data.manifest` / `data.decontamination_log` to copy into the PR snapshot, and only materializes files under `experiments/`, `configs/`, `docs/preregistration/`, and `pyproject.toml`.
- **Concrete failure scenario:** Experiment arms inherit common fields from `experiments/E2/configs/base.yaml` (which sets `selection.split: test`, or `data.manifest: configs/train.txt` containing `devign/test_func.csv` or omitting `data.decontamination_log`). Both local `build.py` and `pr_checks()` see empty `selection` and `data` sections and silently miss test-set selection and data-leakage drift; in `pr_checks()`, `snapshot()` also fails to copy the manifest, log, or included base config outside `experiments/`/`configs/` (e.g., `training/*.toml`), breaking `check_group()` on the snapshot.
- **Suggested fix:** Resolve `include`/`includes` recursively with deep table merge and cycle detection (sharing the loader with `scripts/fairness/check_group.py` once built) in both `arm_config()` and `snapshot()`, and copy every resolved include, manifest, and decontamination log path into the PR snapshot.

### 3. major — `scripts/agents/review.sh:17-25`
- **What is wrong:** Line 17 greps the first `^risk:` anywhere in `agent-tasks/${slug}.md` (not restricted to YAML front matter) and line 23 checks `if [ "$risk" = "high" ]; then` instead of `[ "$risk" != "low" ]`. It also reads `risk` solely from `origin/${branch}` rather than checking `$BASE`.
- **Concrete failure scenario:** A task spec has `risk: medium`, `risk: High`, or `risk: # tbd` (`awk '{print $2}'` outputs `#`). Because `$risk` is non-empty, `${risk:-high}` keeps the unknown token, `[ "$risk" = "high" ]` is false, and the script skips the mandatory Claude/Codex final review—violating `AGENTS.md` ("Unknown risk counts as high"). An implementer branch can also downgrade `risk: high` to `risk: low` in its own spec to bypass the second reviewer.
- **Suggested fix:** Extract `risk:` only between the first two `---` front-matter lines, default any value other than exact `low` to `high` (`if [ "$risk" != "low" ]; then risk="high"; ...`), and when `agent-tasks/${slug}.md` exists on `$BASE`, treat the task as `high` unless both `$BASE` and `origin/${branch}` declare `risk: low`.

### 4. major — `scripts/agents/finish-task.sh:9` and `scripts/agents/finish-task.sh:19-21`
- **What is wrong:** Line 9 runs `cd "$dir"` into the task worktree (`${root}-wt/${agent}-${slug}`) and never changes back to `$root`. Lines 19–21 then invoke `task_status.py`, `review.sh`, and `build.py`, all of which determine the repository root via `git rev-parse --show-toplevel` from the current working directory.
- **Concrete failure scenario:** After committing and pushing the branch, `task_status.py --set "$slug" in_review` modifies `$dir/agent-tasks/${slug}.md` (dirtying the worktree post-push and leaving `$root` stale), `review.sh` writes review reports to `$dir/reviews/` instead of `$root/reviews/` (so the main checkout and dashboard never see them), and `build.py` writes `$dir/dashboard/` instead of `$root/dashboard/`.
- **Suggested fix:** Add `cd "$root"` before line 19, and invoke `task_status.py` and `build.py` via `uv run python` so they use the repo's pinned Python 3.12 environment instead of system `python3`.

### 5. major — `scripts/dashboard/build.py:98-102`
- **What is wrong:** When `gh pr list --json files` omits `changeType` (which is its default output), `prepare_pr()` decides whether a merged PR modified an existing `docs/preregistration/*.md` by running `git log ref -1 --before=<createdAt> -- <path>`.
- **Concrete failure scenario:** A contributor commits a brand-new `docs/preregistration/E9.md` at 10:00, opens the PR at 10:01 (`createdAt`), and merges it (regular or rebase merge) at 10:05. Because the branch commit timestamp (10:00) precedes `createdAt` (10:01), `git log ref -1 --before=10:01` matches the PR's own adding commit, adds `E9.md` to `existing`, and permanently fires a false-positive red `protocol` violation on every merged pre-registration PR.
- **Suggested fix:** Request `mergeCommit` in `gh pr list --json ...` and check `exists(repo, f"{merge_oid}^:{path}")` (whether the file already existed on the first parent of the merge commit), rather than comparing commit timestamps against `createdAt`. Add a regression test in `tests/test_dashboard.py` for a merged PR adding a new `docs/preregistration/E9.md` without `changeType`.

### 6. major — `.github/workflows/ci.yml:11-12`, `.github/workflows/ci.yml:24-26`, and `.github/workflows/ci.yml:50-63`
- **What is wrong:**
  1. Every job runs `uv sync --frozen --no-default-groups --group dev` followed by `uv run ...` without `UV_NO_SYNC=1` or `--no-sync`. Because `pyproject.toml:20` sets `default-groups = ["dev", "env"]`, the very first `uv run` immediately re-syncs the `env` group (`verifiers==0.4.1.dev117` and `static-facts`), defeating the dev-only sync.
  2. Top-level `permissions: contents: read` sets `pull-requests` and `actions` to `none`, so the `dashboard` job's `GH_TOKEN: ${{ github.token }}` cannot query `gh pr list` or `gh run list`.
- **Concrete failure scenario:** CI downloads and builds the `verifiers` dev dependency in every job (and inside `test_repository`'s nested `uv run`), and every scheduled/`main` `dashboard` CI run gets 403 from GitHub's API, silently rendering `"GitHub unavailable (gh failed)"` with no PR or protocol checks.
- **Suggested fix:** Set `env: UV_NO_SYNC: "1"` at the workflow level (after each `uv sync` step, or pass `--no-sync` to `uv run` and set `UV_NO_SYNC: "1"` for `test_repository`), and add job-level `permissions: {contents: read, pull-requests: read, actions: read}` to the `dashboard` job.

### 7. major — `scripts/fairness/check_preregistration.py:17-33` and `scripts/fairness/check_preregistration.py:50-60`
- **What is wrong:** `first_add()` inspects only `history.splitlines()[0]` from `git log --reverse --topo-order --full-history --diff-filter=A`. Across merged incomparable branches, `--topo-order --reverse` order between commits on different branches is arbitrary.
- **Concrete failure scenario:** A result file `experiments/E2/results/a-seed42.json` is committed on branch B before `docs/preregistration/E2.md`, while branch A commits the pre-registration and then `a-seed42.json`, and the two branches are merged. If branch A's adding commit sorts ahead of branch B's in `--topo-order --reverse`, `first_add()` checks only branch A's commit and misses the pre-registration violation on branch B.
- **Suggested fix:** Return all adding commits for each result file and assert that every adding commit is a strict descendant of `registered`. Add a test covering this merged-branch case in `tests/test_preregistration.py`.

### 8. minor — `scripts/dashboard/build.py:157-159` and `scripts/dashboard/build.py:259-281`
- **What is wrong:** Outside `--github-json` fixtures, `pr_checks()` fetches and snapshots every open PR even if it touches no `experiments/`, `configs/`, or `docs/preregistration/` paths, duplicating any existing repo-level fairness/data issues under unrelated PRs. Also, `git fetch origin <head>` without an explicit refspec does not update `refs/remotes/origin/<head>` in single-branch clones; and in `arm_config()`, a missing `.toml` file raises `FileNotFoundError` (crashing local `build.py` and turning into an amber `availability` item in `pr_checks()`), whereas a missing `.yaml` returns `{}`.
- **Concrete failure scenario:** An existing fairness issue on `main` is duplicated onto every open docs/tooling PR; in a single-branch CI checkout, `snapshot(repo, "origin/<head>", ...)` fails because `origin/<head>` was not created; and a typo in a `.toml` arm config path crashes `build.py` locally.
- **Suggested fix:** Skip `pr_checks()` when an open PR touches no experiment/config/preregistration/manifest files, fetch using an explicit refspec `+refs/heads/{head}:refs/remotes/origin/{head}`, and handle missing `.toml` and `.yaml` arm configs uniformly as red fairness/data errors.

### 9. minor — `scripts/dashboard/build.py:176`
- **What is wrong:** `isinstance(value, (int, float))` accepts `bool` because `bool` subclasses `int` in Python.
- **Concrete failure scenario:** A result JSON containing `"metrics": {"converged": true}` averages booleans as `1.0` in the Experiments panel.
- **Suggested fix:** Change the check to `isinstance(value, (int, float)) and not isinstance(value, bool)`.

### 10. minor — `tests/test_dashboard.py:180-185`
- **What is wrong:** `test_repository()` runs `scripts/dashboard/build.py --no-github` without `--out`, overwriting `dashboard/data.json` and `dashboard/index.html` in the repository root as a side effect of `pytest`.
- **Concrete failure scenario:** Running `uv run pytest -q` clobbers a locally built dashboard (with GitHub data) or leaves generated files in the checkout.
- **Suggested fix:** Pass `--out`, `tmp_path` in `test_repository(tmp_path: Path)`.

### 11. minor — `configs/protected_data.yaml:16-34`
- **What is wrong:** `evaluation_projects` includes `**/2048.jsonl` but omits `**/semver.jsonl` and `**/khash.jsonl`, and directory-only patterns such as `**/cruxeval/**`, `**/reval/**`, `**/livecodebench/**`, and `**/evalplus/**` do not match flat files.
- **Concrete failure scenario:** A training manifest listing `out/semver.jsonl` or `data/cruxeval.jsonl` passes protected-data checks undetected.
- **Suggested fix:** Add `**/semver.jsonl`, `**/khash.jsonl`, and flat-file patterns (e.g., `**/cruxeval*`, `**/reval*`, `**/livecodebench*`, `**/evalplus*`, matching `**/humaneval*` and `**/mbpp*`).

### 12. minor — `scripts/agents/review.sh:8` and `docs/agents/WORKFLOW.md:86`
- **What is wrong:** Both state that `review.sh` writes `reviews/<branch>/claude.prompt.md`, whereas `scripts/agents/review.sh:36,46` actually writes `reviews/<branch>/review.prompt.md`.
- **Concrete failure scenario:** Someone following `WORKFLOW.md` looks for `claude.prompt.md`, which does not exist.
- **Suggested fix:** Update both references to `review.prompt.md`.
