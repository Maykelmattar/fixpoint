Reviewed: 520f9663529bb4880431249af472e4d0b061edb7
VERDICT: REQUEST_CHANGES

- **blocker** — [agent-tasks/k5-reference-facts.md:3](file:///tmp/tmp.quDYPKYqeT/agent-tasks/k5-reference-facts.md#L3) and [agent-tasks/part2-kickoff.md:3](file:///tmp/tmp.quDYPKYqeT/agent-tasks/part2-kickoff.md#L3): Both front-matter `title:` lines contain an unquoted `: ` (`title: K5 open items: ...` and `title: Part 2 kickoff: ...`), which is invalid YAML (`yaml.scanner.ScannerError: mapping values are not allowed here`).
  - **Failure scenario**: `uv run pytest -q` fails on `tests/test_dashboard.py::test_repository` (breaking CI), `scripts/dashboard/build.py` crashes when parsing `agent-tasks/*.md`, and `scripts/agents/task_status.py` crashes on load and cannot update task statuses.
  - **Suggested fix**: Wrap both `title` values in double quotes: `title: "K5 open items: TRACED effective batch and steps; CodeI/O stage-2 steps"` and `title: "Part 2 kickoff: milestone, research-artifact and review-round rules, K/M0 task specs"`.

- **major** — [agent-tasks/m0-bringup.md:25-29](file:///tmp/tmp.quDYPKYqeT/agent-tasks/m0-bringup.md#L25-L29): Deliverable 3 asks for a single `experiments/K4-pilot/` directory with `group.yaml` and arm configs covering both (a) a small encoder run (ReVeal / PrimeVul subset) and (b) Qwen3-1.7B RL steps, while requiring the configs to pass `scripts/fairness/check_group.py`.
  - **Failure scenario**: `scripts/fairness/check_group.py` enforces identical settings across all arms in one `group.yaml` and forbids any difference in budget keys from `configs/fairness_policy.yaml` (`model`, `lr`, `batch_size`, `max_steps`, `seq_len`, etc.) regardless of `allowed_differences`, so encoder and Qwen3-1.7B RL arms cannot share a `group.yaml` and pass. Conversely, nesting two subdirectories under `experiments/K4-pilot/` causes CI's `check_group.py --all experiments/` (`*/group.yaml`) and `check_preregistration.py experiments/` (`*/`) to miss them.
  - **Suggested fix**: Split the pilot into two top-level experiment groups (e.g., `experiments/K4-encoder/` and `experiments/K4-llm/`, each comparing its own matched arms/controls) with matching pre-registration files `docs/preregistration/K4-encoder.md` and `docs/preregistration/K4-llm.md` so both `check_group.py --all` and `check_preregistration.py` validate them.

- **minor** — [agent-tasks/k2-tracer.md:6](file:///tmp/tmp.quDYPKYqeT/agent-tasks/k2-tracer.md#L6): `experiments: [E3, E5, E6]` references E5 (`certain`-only ablation) and E6 (analyzer precision levels), neither of which depends on the C execution tracer in `docs/PLAN.md`.
  - **Failure scenario**: Experiment-to-task traceability points the tracer spec at static-only ablations instead of execution-dependent experiments (`E1`, `E3`, `E9`, `E14`, `E16`).
  - **Suggested fix**: Update `experiments` to `[E1, E3, E9, E14, E16]` (or the subset K2 directly feeds, e.g., `[E1, E3, E9, E14]`).

- **minor** — [agent-tasks/k5-reference-facts.md:7-8](file:///tmp/tmp.quDYPKYqeT/agent-tasks/k5-reference-facts.md#L7-L8): Assigns `agent: gemini` with `risk: high` to write a `docs/decisions/` entry, which diverges from `AGENTS.md` (Gemini implements `risk: low` tasks) and `docs/agents/WORKFLOW.md` (Claude writes decision log entries).
  - **Failure scenario**: `review.sh` still applies high-risk review (Codex + Claude), so tooling is unaffected, but role ownership drifts from documented policy.
  - **Suggested fix**: Reassign to `claude` or `codex`, or explicitly note the exception in the spec body.
