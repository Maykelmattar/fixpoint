---
id: agent-helpers
title: Task status helper and pre-registration template
milestone: M0
plan_sections: ["Fairness rules for every decision 7"]
experiments: []
agent: gemini
risk: low
status: done
blocked_reason: ""
created: 2026-12-18
done: 2026-12-19
---

# 1. `scripts/agents/task_status.py`
Standard library + PyYAML. Executable, `#!/usr/bin/env python3`. Finds the repo root with `git rev-parse --show-toplevel` (or `--repo PATH`).
- No arguments: table of `agent-tasks/*.md` (front matter between the first two `---` lines) grouped by milestone, columns id, agent, risk, status, then counts per agent and status.
- `--json`: the same data as JSON `{"tasks": [...], "counts": {agent: {status: n}}}`.
- `--set <slug> <status>`: status in todo, in_progress, in_review, done, blocked. Rewrites only the `status:` line of `agent-tasks/<slug>.md` (and sets `done: <today, YYYY-MM-DD>` when status is done, `done: null` otherwise), keeping every other byte of the file. Unknown slug or status: exit 1 with a message.

Tests `tests/test_task_status.py` (in `tmp_path`, write them exactly):
1. Listing three planted tasks prints each id; `--json` counts match.
2. `--set foo in_review` changes only the status line (compare the file before/after line by line).
3. `--set foo done` sets `done:` to today's date; `--set foo todo` sets `done: null`.
4. Unknown slug exits 1; status `finished` exits 1; the file is unchanged.

# 2. `docs/preregistration/TEMPLATE.md`
Sections, each with a one-line instruction: Experiment id and title; Date committed; Hypothesis (with the RQ and its pre-registered prediction from docs/PLAN.md); Arms (what differs: only the training signal) and the control; Fixed budget (base, steps or tokens, data size, decoding); Seeds; Primary metric and benchmark split; Selection rule (validation split, fixed in advance); Statistical test (paired bootstrap CI over items, Holm correction across a table, McNemar where the plan says so); Decision rule; What counts as a negative result; Task class (all-or-some-executions or input-specific, per docs/preregistration/task-classes.md); Deviations (filled only after the fact, labeled exploratory).

# Constraints
Touch only these three files. `uv run ruff check .` and `uv run pytest -q` pass.
