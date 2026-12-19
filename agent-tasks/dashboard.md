---
id: dashboard
title: Master dashboard, drift rules, pre-registration check and plan index draft
milestone: M0
plan_sections: ["Fairness rules for every decision", "Evaluation rules", "Experiment matrix", "Milestones and order of work"]
experiments: []
agent: codex
risk: high                   # drift rules and the pre-registration check are high risk; the page is low
status: in_progress
blocked_reason: ""
created: 2026-12-18
done: null
---

# Goal
One self-contained page showing where the research stands, computed from the repository and GitHub. Setup file sections 5b.1 to 5b.5 (`docs/agents/` copy not needed; everything you need is below). Standard library + PyYAML only. No network requests from the page.

# Files to create
- `docs/plan_index.yaml`: machine-readable draft of `docs/PLAN.md` (schema below). Copy facts from PLAN.md only; do not invent numbers. Where PLAN.md gives no value, write `null` and a `note`.
- `docs/reproductions.yaml`: our measured reproduction numbers. Initial content: the "Reproductions (seed 42, one run)" row of PLAN.md ("Current state of the repository"), one entry per (benchmark, model).
- `scripts/fairness/check_preregistration.py <experiments dir>`: exit 1 with a readable message for every experiment that breaks rule P below; exit 0 otherwise.
- `scripts/dashboard/drift.py`: pure functions, one per drift rule, each `(state) -> list[DriftItem]`.
- `scripts/dashboard/build.py`: collects state, writes `dashboard/data.json` and `dashboard/index.html`. Flags: `--repo PATH` (default: git top level), `--out DIR` (default `dashboard/`), `--github-json PATH` (read GitHub state from a file instead of `gh`), `--no-github`, `--no-write-status` (do not update task front matter). Executable, `#!/usr/bin/env python3`.
- `Makefile` with target `dashboard`: `uv run python scripts/dashboard/build.py && xdg-open dashboard/index.html || true`.
- `tests/test_dashboard.py` and `tests/test_preregistration.py`: acceptance tests below. Tests build planted repos in `tmp_path` with `git init` (set user.name/email locally); they never call `gh` or the network.

# Inputs and schemas
`docs/plan_index.yaml` (top-level keys):
```yaml
current_milestone: M0
milestones:   [{id: M0, title: ..., gate: ..., core: true}]          # M0..M7
checks:       [{id: K1, title: ..., output: ..., status: done|partial|todo|blocked, note: ...}]  # K1..K5, status from "Results so far"
research_questions: [{id: RQ1, title: ..., prediction: ..., experiments: [E2, E7]}]  # RQ1..RQ10
experiments:  [{id: E0, question: ..., compares: ..., primary_metric: ..., tag: core|extension}]  # E0..E24; core = E0-E9, E14, E16, E17, E22-E24
reproduction_targets: [{id: traced-d2a, benchmark: D2A, model: TRACED, metric: Acc, published: 62.1, source: "PLAN.md Phase 1"}]
tolerance_rule: "pass if |mean - published| <= max(1.0, 2 * std)"    # PLAN.md Phase 1 protocol 2; std = sample std (n-1), 0 for one seed
high_risk_paths: [...]          # globs, from AGENTS.md "Risk levels"
protected_paths: [...]          # protocol-drift globs, see rule Protocol below
decision_points: [{id: M3-decision, milestone: M3, condition: ..., action: ...}]
```
`docs/reproductions.yaml`: `[{target: traced-d2a, seeds: {42: 60.7}, explanation: null, used_in_results: false}]`.

Task specs: `agent-tasks/*.md`, YAML front matter between the first two `---` lines (fields as in this file).

Experiments: `experiments/<E-id>/group.yaml`:
```yaml
id: E2
comparison: "..."
allowed_differences: ["stage_a.objective"]
arms: [{name: fixpoint, config: configs/fixpoint.yaml}]   # paths relative to the experiment dir
seeds: [42, 43, 44]
gate: {metric: acc, arm: fixpoint, baseline: control, min_delta: 0.0, on_fail: "text of the plan's prescribed action"}  # optional
```
Results: `experiments/<E-id>/results/<arm>-seed<seed>.json` with keys `metrics` (dict), `split`, `config_hash`, `data_hash`, `code_commit`, `gpu_hours`, `date`.
Arm configs (YAML or TOML) may contain `selection.split`, `data.manifest` (a text file, one path per line, `#` comments, path relative to the repo root) and `data.decontamination_log` (path).
`configs/protected_data.yaml`: lists `benchmark_test` and `evaluation_projects` globs (already written; read it, do not change it). Match each manifest line, normalized to POSIX and lowercased, with `fnmatch` where `**/` also matches zero directories.
If `scripts/fairness/check_group.py` exists, import and use its group check for the fairness rule; otherwise the fairness rule reports one `info` item "fairness checker not built".
Reviews: `reviews/<branch with / replaced by __>/<reviewer>.md`; verdict = first line matching `VERDICT:\s*(APPROVE|REQUEST_CHANGES)` (markdown emphasis allowed); blockers = lines matching `\bblocker\b` case-insensitively.
GitHub (via `gh pr list --state all --limit 200 --json number,title,headRefName,baseRefName,state,labels,files,createdAt,mergedAt,closedAt,url` and `gh run list --branch main --limit 20 --json ...`; same shape in `--github-json` under keys `prs` and `runs`). If `gh` fails, continue with GitHub panels marked unavailable.

# Drift rules (each item: type, severity in {red, amber, info}, subject, link, reason)
- **Fairness (red):** group check fails; rule P fails; arms with unequal numbers of result files; an arm config whose `selection.split` contains "test".
- **P, result before pre-registration:** an experiment with a results file whose earliest adding commit is not a strict descendant of the commit that added `docs/preregistration/<E-id>.md`; or the pre-registration is missing; or the result file is uncommitted while the pre-registration is missing or uncommitted. Same commit = violation.
- **Data (red):** an arm with `data.manifest` but no existing `data.decontamination_log`; a manifest line matching a protected glob (reason names the line and the glob).
- **Protocol (red):** an open PR, or a PR merged on or after 2026-12-18, touching `protected_paths` (`code-bench/benchmarks/**`, `code-bench/approach/**/scor*`, `src/fixpoint/scoring.py`, `training/*.toml`, `tasks/train.jsonl`, `tasks/eval.jsonl`, and any *modified* existing `docs/preregistration/E*.md`) without label `human-approved`.
- **Reproduction (amber, red if `used_in_results`):** a reproduction outside tolerance (std = 0 with one seed) without `explanation`.
- **Scope (amber):** an open PR whose head branch `<agent>/<slug>` has no `agent-tasks/<slug>.md` in the PR's files or on the base; a task with empty `plan_sections`.
- **Schedule (amber):** task `in_progress`/`in_review` whose spec file's last commit is more than 7 days old; every `blocked` task, with its `blocked_reason` (info).
- **Results (red, shown first):** a group with `gate` whose results exist for all arms and seeds and where mean(arm metric) - mean(baseline metric) <= min_delta; reason includes `on_fail`. A triggered decision point counts the same way when an experiment's gate names it.
For open PRs, evaluate the fairness and data rules on the PR head too: `git fetch origin <head>` then read changed `experiments/**` and `configs/**` files with `git show origin/<head>:<path>` into a temp directory and run the same checks; items carry the PR link.

# Page panels (setup file 5b.2)
Overview (current milestone and gate, K1-K5 status, tasks done/total, last update); Experiments (E0-E24 tag, pre-registered yes/no + date, arms x seeds done, mean ± 95% CI per arm for the primary metric when results exist, gate result); Reproductions (published, ours mean/std/n, pass or not, explanation link); Fairness and drift (red first); Agents (per agent: tasks by status, reviews given, blockers raised and received); Activity (last 30 events from git log on the current branch, PRs, reviews); Narrative (`docs/status/STATUS.md` rendered as preformatted text, labeled stale if its last commit or mtime is older than the newest input). Inline CSS and vanilla JS only; charts as inline SVG.
When a PR with head `<agent>/<slug>` is merged and the task status is not `done`, set `status: done` and `done: <merge date>` in the front matter (skip with `--no-write-status`).

# Acceptance tests (write them exactly; do not weaken)
`tests/test_preregistration.py`, planted git repos:
1. Pre-registration committed, result committed in a later commit -> exit 0.
2. Result committed in the same commit as the pre-registration -> exit 1.
3. Result committed, no pre-registration file -> exit 1, output names the experiment id.
4. Experiment dir with `group.yaml` and no `results/` -> exit 0.

`tests/test_dashboard.py`: for each rule, one planted state where it fires (assert at least one item of that type, and for red rules severity == "red") and one clean state where it is silent (assert no item of that type):
5. Fairness: unequal result counts across arms fires; equal counts silent. `selection.split: test` fires; `valid` silent.
6. Data: manifest listing `code-bench/data/traced/vul_detect/devign/test_func.csv` fires and the reason contains that path; manifest listing `data/codenet/p00001.c` with an existing decontamination log is silent; manifest without decontamination log fires.
7. Protocol: open PR touching `training/rl.toml` without label fires; same PR with label `human-approved` silent; PR adding a new `docs/preregistration/E9.md` silent.
8. Reproduction: published 62.1, seeds {42: 60.7} fires (|diff| 1.4 > max(1.0, 0)); seeds {42: 61.5} silent; seeds {42: 60.0, 43: 62.0, 44: 64.0} silent (std 2.0, tolerance 4.0); failing with `explanation: docs/decisions/x.md` silent.
9. Scope: open PR `codex/foo` without `agent-tasks/foo.md` fires; with it silent.
10. Schedule: `in_progress` task last committed 8 days ago (use `GIT_COMMITTER_DATE`) fires; 2 days ago silent.
11. Results: gate with arm mean 0.50, baseline mean 0.55, min_delta 0 fires and reason contains `on_fail`; arm 0.60 vs 0.55 silent; missing seeds -> silent (gate not evaluated).
12. `build.py --repo <planted> --out <tmp> --github-json <fixture> --no-write-status` exits 0, writes `index.html` and `data.json`; `index.html` contains no `http://` or `https://` references to scripts, styles or fetches (`<script src`, `<link`, `fetch(`, `XMLHttpRequest` absent); `data.json` has keys `overview`, `experiments`, `reproductions`, `drift`, `agents`, `activity`, `narrative`.
13. Merged PR `codex/foo` with task `foo` in `in_review` -> after build without `--no-write-status`, the front matter says `status: done`.
14. `uv run python scripts/fairness/check_preregistration.py experiments/` and `uv run python scripts/dashboard/build.py --no-github` both exit 0 on this repository.

# Constraints
- Do not modify any file outside the list above, except adding `pyyaml` to nothing (it is already a dependency). No new dependencies.
- `uv run ruff check .` and `uv run pytest -q` must pass.

# Review round 1 (reviews/setup__multi-agent/{gemini,codex,claude}.md): fix all, add the tests
Config includes (YAML `include`, TOML `includes`) are resolved by T2's `scripts/fairness/check_group.py`; not here.
15. `pr_checks()` must match manifests against `configs/protected_data.yaml` from the **base** (`repo`), never the PR snapshot. Test: a PR that empties `protected_data.yaml` and adds a Devign test file to a manifest still fires data drift.
16. Protocol rule, "existing" pre-registration: for merged PRs, a path existed if `git cat-file -e <mergeCommit>^1:<path>` succeeds (request `mergeCommit` from `gh pr list`); for open PRs, if it exists on `origin/<baseRefName>`. No timestamp comparisons. Test: merged PR adding a new `docs/preregistration/E9.md` without `changeType`, whose commit predates `createdAt`, is silent.
17. `check_preregistration.py`: consider every commit that added any file under `experiments/<E>/results/` in history, deleted files included (`git log --diff-filter=A --name-only -- experiments/<E>/results/`), and require each to be a strict descendant of the registration's adding commit. Tests: (a) result committed, deleted, registration committed, new result under another name -> exit 1; (b) two merged branches, one with a result before the registration -> exit 1.
18. Split consistency: all result files of a group must report the same `split`; otherwise one red fairness item and the gate is not evaluated. Test: arm `valid`, baseline `test` -> fairness fires, no results item.
19. Open PRs: fetch `+refs/pull/<number>/head:refs/remotes/origin/pr/<number>` (explicit refspec), check its SHA equals `headRefOid` (request it), inspect that commit; skip PRs whose files touch none of `experiments/`, `configs/`, `docs/preregistration/` or a manifest path. Test: fixture PR from a fork whose head branch is `main` is inspected at its own commit, not `origin/main`.
20. A missing arm config (YAML or TOML) is one red fairness item, never a crash.
21. Booleans are not metrics (`isinstance(v, bool)` excluded from means).
22. `test_repository` writes to `tmp_path` via `--out`, never to the repo's `dashboard/`.

## Review round 2 (Gemini re-review of the setup PR, 2026-12-19)
23. `snapshot()` pins **both** policy files from the base checkout: `configs/protected_data.yaml` and
    `configs/fairness_policy.yaml`. A PR that empties `budget_segments` must still be checked against the base policy.
    Test mirroring `test_fork_pr_checks_manifest_against_base`.
24. `prepare_pr()` fails closed: if the "before" commit (`mergeCommit^1`, or the base ref for an open PR, with the
    same fallback and fetch as `ref`) cannot be resolved locally, every changed `docs/preregistration/*.md` counts as
    existing (protocol drift) and an amber item says the history was unavailable. Tests: unfetched mergeCommit, missing
    remote base ref.
25. `snapshot()` also materializes `training/`, and normalizes config and manifest names with
    `posixpath.normpath(name.replace("\\", "/"))` before `exists()` and `copy()`. Tests: an arm including
    `../../../training/rl.toml`; a manifest written as `./configs/paths.txt`.
