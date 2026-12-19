---
id: multi-agent
title: Multi-agent workflow setup (instructions, scripts, CI, dashboard)
milestone: M0
plan_sections: ["Fairness rules for every decision", "Evaluation rules 8", "Compute and infrastructure"]
experiments: []
agent: claude
risk: high
status: in_review
blocked_reason: ""
created: 2026-12-18
done: null
---

Setup file `fixpoint-multi-agent-setup.md` sections 2 to 5b: AGENTS.md, CLAUDE.md, GEMINI.md, agent scripts,
CI, protected data and fairness policy, dashboard (agent-tasks/dashboard.md, Codex), docs. Smoke test in
docs/agents/SMOKE_TEST.md. Adds configs/protected_data.yaml and configs/fairness_policy.yaml, so the PR needs the
human's `human-approved` label (protocol drift until then).

## Review round 3 (Codex re-review, 2026-12-19): implemented by Codex
Decisions by the orchestrator, one regression test per item:
1. `configs/protected_data.yaml`: add `**/tasks/tasks.jsonl` under evaluation_projects (all 250 records are the held-out
   2048 project). Test: the tracked file matches.
2. `configs/fairness_policy.yaml`: list every key path in `training/*.toml`; add segments for each one that sets
   the model, rollouts, sampling or token/compute budget (at least `model`, `group_size`, `max_completion_tokens`,
   `max_tokens`, `max_samples`, `rollouts*`, `num_generations`). Add a short comment per added group. Tests built on
   the structure of `training/rl.toml` (list-of-tables included) through the dashboard's budget handling; the
   fairness checker on codex/fairness-checker picks the policy up unchanged.
3. `.github/workflows/ci.yml`: `fetch-depth: 0` for the `test` job.
4. Dashboard PR filter also tracks normalized decontamination-log paths; test a deletion-only PR.
5. `scripts/agents/review.sh`: before running each reviewer, move its previous report to `<name>.prev.md`; every new
   report starts with `Reviewed: <full SHA of origin/<branch>>`; the claude placeholder path inside the Claude app
   moves the old claude.md away too, so no stale verdict is printed. The verdict summary prints the SHA.
6. `scripts/agents/guard-staged.sh`: secret and weight patterns apply to every path; only the data/output-directory
   pattern is exempt under `tests/fixtures/` and `docs/`. Tests (tests/test_agent_scripts.py, temp git repos):
   `docs/.env` and `tests/fixtures/credentials.json` refused; `tests/fixtures/data/x.json` allowed.
7. Dashboard: a malformed PR config (`arms: null`) marks that PR unavailable (amber) and the build continues.
