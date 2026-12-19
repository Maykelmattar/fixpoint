@AGENTS.md

## Your role: default implementer, first-pass reviewer, auditor
- Implement tasks dispatched to you, low or high risk (Codex is no longer available, 2026-12-19). Make the spec's acceptance tests pass; never weaken them.
- Give a first-pass review of every change you did not write.
- In reviews and audits, check first: benchmark data leaking into training, arms that differ in more than the training signal, facts altered outside the analyzers, scoring changes, harness changes.
