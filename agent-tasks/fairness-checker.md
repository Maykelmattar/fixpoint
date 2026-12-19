---
id: fairness-checker
title: Fairness checker for experiment groups
milestone: M0
plan_sections: ["Fairness rules for every decision 1, 5, 8", "Evaluation rules 3, 5"]
experiments: []
agent: codex
risk: high
status: done
blocked_reason: ""
created: 2026-12-18
done: 2026-12-19
---

# Goal
`scripts/fairness/check_group.py <group.yaml> | --all <dir>` enforces fairness rules 1, 5 and 8 mechanically. CI runs `uv run python scripts/fairness/check_group.py --all experiments/`.

# Behavior
- Load `group.yaml` (schema: `id`, `comparison`, `allowed_differences` (dotted keys; a key also allows everything below it), `arms: [{name, config}]` with config paths relative to the group's directory, `seeds`, optional `arm_seeds: {arm: [..]}`, optional `gate`).
- Load each arm config, YAML (`.yaml`/`.yml`) or TOML (`.toml`, via `tomllib`). Resolve includes recursively before comparing: a top-level `include:` (YAML, string or list) or `includes = [...]` (TOML), paths relative to the including file, later files and the including file override earlier ones (deep merge of tables; lists replaced). Detect include cycles (error).
- Flatten to dotted keys (lists stay values). Arms fail when any key outside `allowed_differences` is missing in one arm or has different values.
- Fail when `arm_seeds` gives different seed lists per arm (all arms share `seeds` otherwise).
- Fail when any arm's `selection.split` contains `test` (case-insensitive). A missing `selection.split` is a warning, not a failure.
- Fail when an arm's `data.manifest` (text file, one path per line, `#` comments and blank lines ignored, relative to the repo root = the nearest parent with `pyproject.toml`) lists a path matching `configs/protected_data.yaml` (`benchmark_test` or `evaluation_projects` globs; POSIX-normalized, lowercased, `fnmatch`, where `**/` also matches zero directories). Fail when a manifest is missing.
- Output: one line per problem, e.g. `E2: arms differ outside allowed_differences: optimizer.lr: unixcoder=2e-05 fixpoint=5e-05`, `E2: manifest configs/m.txt line 3 'code-bench/data/traced/vul_detect/devign/test_func.csv' matches benchmark_test '**/vul_detect/**/test*'`. Exit 1 if any problem, else 0 and `OK <id>` per group.
- `--all <dir>`: every `<dir>/*/group.yaml`; a missing or empty dir is OK (exit 0).
- Expose `check_group(path: Path) -> list[str]` (problems) for reuse by `scripts/dashboard/drift.py`.

# Acceptance tests: `tests/test_fairness.py` (fixtures under `tests/fixtures/fairness/`; write them exactly, do not weaken)
1. Two arms with identical configs pass (exit 0).
2. Arms differing in `optimizer.lr` fail; output contains `optimizer.lr`.
3. Arms differing only in `stage_a.objective`, with `allowed_differences: [stage_a.objective]`, pass; with `allowed_differences: [stage_a]` also pass.
4. `arm_seeds` with `[42, 43, 44]` and `[42, 43]` fails.
5. `selection.split: test` fails; `selection.split: valid` passes.
6. A manifest containing `code-bench/data/traced/vul_detect/devign/test_func.csv` fails and the output names that path; a manifest containing `data/codenet/p00001/s1.c` passes; a manifest containing `targets/oscs/khash/main.yaml` fails (evaluation project).
7. An lr difference hidden in an included base file (TOML arm including a TOML base, and a YAML arm including a YAML base) fails; identical includes pass; an include cycle exits 1 with `cycle` in the output.
8. `--all` over a dir with one passing and one failing group exits 1 and prints `OK` for the passing one; `--all` over a nonexistent dir exits 0.

# Constraints
Do not modify `configs/protected_data.yaml`. Standard library + PyYAML only. `uv run ruff check .` and `uv run pytest -q` pass.

# Review round 1 (setup-branch reviews by Codex and Gemini): implement and test
9. Budget keys: read `configs/fairness_policy.yaml` (`budget_segments`). A differing flattened key fails even when `allowed_differences` covers it if any of its dotted segments (lowercased) is a budget segment; an `allowed_differences` entry that is itself a budget key is reported. Tests: `allowed_differences: [optimizer]` with an `optimizer.lr` difference fails; `[training]` with a `training.max_steps` difference fails; `[stage_a]` with a `stage_a.objective` difference passes; `[stage_a]` with a `stage_a.batch_size` difference fails; `[stage_a.objective]` with a `stage_a.objective` difference still passes.
10. Expose `load_config(path: Path) -> tuple[dict, list[Path]]`: the include-resolved config and every file read (includes first), for reuse by the dashboard. Test it on the include fixtures.
11. A missing arm config, include, or `configs/fairness_policy.yaml` is a reported problem (exit 1), never a traceback. Test each.
