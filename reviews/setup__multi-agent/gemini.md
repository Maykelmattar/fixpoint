VERDICT: REQUEST_CHANGES

1. **major** — `scripts/dashboard/build.py:244-279`
   - **What is wrong:** `snapshot()` pins only `configs/protected_data.yaml` from the base checkout (`repo`), while copying `configs/fairness_policy.yaml` from the PR commit (`ref`) via `ls-tree ... configs`.
   - **Concrete failure scenario:** An open PR clears `budget_segments` in `configs/fairness_policy.yaml` and sets `allowed_differences: [optimizer.lr]` on `experiments/E2/group.yaml` with mismatched learning rates. `pr_checks()` runs `check_group()` against the PR's weakened `configs/fairness_policy.yaml` and reports zero fairness drift (the exact fairness analogue of the round-1 `protected_data.yaml` bypass).
   - **Suggested fix:** Pin both policy files `("configs/protected_data.yaml", "configs/fairness_policy.yaml")` in `snapshot()`: exclude both from the `ref` copy and copy both from `repo` when present. Add a test mirroring `test_fork_pr_checks_manifest_against_base` for `configs/fairness_policy.yaml`.

2. **major** — `scripts/dashboard/build.py:84-93`
   - **What is wrong:** `prepare_pr()` fails open when determining whether a `docs/preregistration/*` path already existed before a PR. If `before` is `None` (missing `mergeCommit`), refers to an unfetched commit (`<mergeCommit>^1`), or refers to an absent `refs/remotes/origin/<base>` (notice line 82 falls back to `refs/heads/<base>` / `HEAD` for `ref`, but line 84 does not for `before`), `exists(repo, f"{before}:{path}")` returns `False`. `drift.protocol()` then skips the file as newly added.
   - **Concrete failure scenario:** A PR edits an existing committed `docs/preregistration/E2.md` without `human-approved` and is merged on GitHub. Running `make dashboard` locally before `git fetch`/`git pull` gets the PR and `mergeCommit.oid` from `gh`, but `<mergeCommit>^1` is not in the local object store. `exists()` returns `False`, `existing` is empty, and `drift.protocol()` silently reports no protocol violation. The same happens for an open PR targeting a base branch whose `refs/remotes/origin/<base>` ref is missing locally.
   - **Suggested fix:** Verify `bool(before and exists(repo, before))` first (resolving open PRs with the same fallback/fetch as `ref`). Whenever `before` cannot be resolved locally, fail closed for `docs/preregistration/*.md` paths (treat them as `existing` or emit an amber/red warning) rather than assuming they are brand new, and add a regression test for an unfetched `mergeCommit` / missing remote base ref.

3. **major** — `configs/protected_data.yaml:57-60`
   - **What is wrong:** Four D2A evaluation projects (`libav`, `nginx`, `httpd`, `libtiff`) have only directory globs (`**/libav*/**`, `**/nginx*/**`, `**/httpd*/**`, `**/libtiff*/**`) and lack the flat-file globs (`**/ffmpeg*`, `**/qemu*`, `**/chromium*`, `**/openssl*`) used for the other evaluation projects immediately above them.
   - **Concrete failure scenario:** A training manifest includes a flat file such as `facts/nginx.jsonl`, `data/libtiff.c`, or `targets/oscs/httpd.yaml`. Because `**/nginx*/**` requires a `/` after `nginx*`, `drift.data()` and `check_group.py` fail to match it and allow D2A evaluation-project data into training.
   - **Suggested fix:** Add `**/libav*`, `**/nginx*`, `**/httpd*`, and `**/libtiff*` alongside the existing directory patterns.

4. **major** — `docs/plan_index.yaml:493-510`
   - **What is wrong:** `high_risk_paths` omits `configs/fairness_policy.yaml` (even though `configs/fairness_policy.yaml:4-5` states "Changing this file is risk: high" and `protected_paths` lists it next to `configs/protected_data.yaml`) as well as `tasks/train.jsonl` and `tasks/eval.jsonl` (also in `protected_paths`).
   - **Concrete failure scenario:** A task declared `risk: low` edits `configs/fairness_policy.yaml` or `tasks/eval.jsonl`. `scripts/agents/high_risk_paths.py` reports no matches, so `scripts/agents/review.sh` keeps `risk=low` and skips Claude's final review.
   - **Suggested fix:** Add `configs/fairness_policy.yaml`, `tasks/train.jsonl`, and `tasks/eval.jsonl` to `high_risk_paths` in `docs/plan_index.yaml`.

5. **major** — `scripts/agents/review.sh:27-33`
   - **What is wrong:** High-risk path escalation can fail open in two ways: (1) `git diff --name-only` enables rename detection by default and outputs only the destination path; (2) `|| true` swallows execution failures in `uv run --no-sync python scripts/agents/high_risk_paths.py` (e.g. missing `.venv`, broken YAML), leaving `escalate` empty and keeping `risk=low` instead of failing closed ("Unknown risk counts as high").
   - **Concrete failure scenario:** (a) A `risk: low` branch renames `configs/protected_data.yaml` to `misc/old.txt`; `git diff --name-only` prints only `misc/old.txt`, `high_risk_paths.py` finds no match, and Claude review is skipped. (b) Running `review.sh` in a checkout where `uv run --no-sync` fails produces empty stdout, masked by `|| true`, so a `risk: low` branch touching `src/fixpoint/scoring.py` stays `risk=low`.
   - **Suggested fix:** Pass `--no-renames` to `git diff --name-only`. Have `high_risk_paths.py` exit `0` whether or not paths matched (stdout non-empty means escalation) so `review.sh` can remove `|| true` and abort or escalate to `risk=high` on any non-zero exit.

6. **minor** — `scripts/agents/update-task.sh:14-17`
   - **What is wrong:** Despite the header comment claiming "(same artifact guard as finish-task.sh)", `update-task.sh` omits the 2 MB file-size check (`big`) present in `scripts/agents/finish-task.sh:18-24`. (Also, `finish-task.sh:18` interpolates `{}` directly into `sh -c`, which breaks on filenames containing quotes or `$`.)
   - **Concrete failure scenario:** During review fixes, an agent leaves a 20 MB `.jsonl` or `.csv` file outside `data/`/`outputs/` (e.g. `scratch/dump.jsonl`) in the worktree; `update-task.sh` stages it via `git add -A` and pushes it to the PR branch.
   - **Suggested fix:** Apply the same size guard in `update-task.sh` (or share a small helper script) and pass paths safely via positional arguments (`xargs -0 -r -n1 sh -c '[ -f "$1" ] && [ "$(wc -c < "$1")" -gt 2000000 ] && printf "%s\n" "$1"' _`).

7. **minor** — `scripts/agents/new-task.sh:17`
   - **What is wrong:** Calls bare `python3 "$root/scripts/agents/task_status.py"` instead of `uv run --no-sync python` (used in `scripts/agents/finish-task.sh:33`), even though `task_status.py` imports PyYAML and `docs/agents/VERSIONS.md` notes system `python3` (3.14.4) is separate from the repo's `uv` Python 3.12 environment.
   - **Concrete failure scenario:** When system `python3` does not have `PyYAML` installed, `task_status.py` fails with `ModuleNotFoundError`, swallowed by `|| true`, so newly dispatched tasks are never set to `in_progress`.
   - **Suggested fix:** Run `(cd "$root" && uv run --no-sync python scripts/agents/task_status.py --set "$slug" in_progress >&2) || true`.

8. **minor** — `scripts/dashboard/build.py:253-275`
   - **What is wrong:** `snapshot()` does not materialize `training/` in its `ls-tree` copy, and checks `exists(repo, f"{ref}:{name}")` without POSIX-normalizing `name` first.
   - **Concrete failure scenario:** Once `check_group.py`'s `load_config` is wired in, a PR whose arm config includes `../../../training/rl.toml` fails to resolve in the temporary snapshot and is reported as a missing config; likewise a manifest configured as `./configs/paths.txt` fails `git cat-file -e <ref>:./configs/paths.txt` and is reported as missing in PR checks even though it exists in the PR.
   - **Suggested fix:** Include `"training"` in the `ls-tree` path list and normalize `name` with `posixpath.normpath(name.replace("\\", "/"))` before `exists()`/`copy()`.
