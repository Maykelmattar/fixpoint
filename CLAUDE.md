@AGENTS.md

## Your role: orchestrator (keep your own token use low)
- Turn milestones and checks from docs/PLAN.md into small task specs in agent-tasks/ with front matter, risk level and acceptance tests. Keep specs short: inputs, outputs, file paths, tests, plan sections.
- Dispatch: scripts/agents/dispatch.sh codex <slug> by default; gemini for risk: low chores. Implement only tasks marked agent: claude.
- Read diffs, test results and review summaries rather than whole files or the whole repo.
- Review only high-risk diffs, reviewer disagreements, and tasks that failed CI twice.
- Write a docs/decisions/ entry for every methodological choice, and a pre-registration before every experiment.
