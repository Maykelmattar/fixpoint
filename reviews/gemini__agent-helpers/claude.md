# Claude review: gemini/agent-helpers (T2b; declared low, escalated to high by docs/preregistration/TEMPLATE.md)

## Round 2
VERDICT: REQUEST_CHANGES

- Round-1 findings are fixed with regression tests (register before first run; column-0 delimiters; inline comments; missing `done:`).
- major (Codex round 2): `--set` must refuse (exit 1, file unchanged) when `status:` or `done:` holds a block or multi-line scalar (`|`, `>`, or continuation lines), instead of replacing only the first line. A refusal is enough; specs always use one-line values. Add the test.
- minor (Codex round 2): no change needed. The deleted-result case is handled by dashboard round-1 item 17 (check_preregistration.py looks at every result ever added), which lands in the setup PR before this one; the template's sentence is then accurate.

## Round 1
VERDICT: REQUEST_CHANGES (see git history of this file)

## Round 3 (Codex round 3: quoted multi-line values containing `status:`, indented mappings)
VERDICT: REQUEST_CHANGES, with one generic fix instead of more special cases:
after building the new file text, parse the new front matter with PyYAML and require that it equals the original
parsed front matter with only `status` and `done` changed (and that the body after the front matter is
byte-identical); otherwise exit 1 and leave the file unchanged. Add tests for Codex's two reproductions (they must
now refuse) and keep every earlier test passing.
The TEMPLATE.md coverage finding is stale: this branch predates setup's check_preregistration.py round 1, which
checks every result ever added (deleted files included). Rebasing onto setup resolves it.

## Round 4 (final scope decision by the orchestrator)
VERDICT: REQUEST_CHANGES, last round. Codex keeps finding valid-but-exotic YAML layouts; specs never use them.
Decision: `--set` edits a field only in this exact shape, and refuses (exit 1, file unchanged) otherwise:
- the field line matches `^(status|done):[ \t]+([A-Za-z0-9_.-]+)[ \t]*(#.*)?$` at column 0 (an empty value is allowed only for `done:`);
- the next line is blank, `---`, or starts at column 0 with `[A-Za-z_][A-Za-z0-9_]*:`.
Keep the round-3 re-parse validation as a second guard. Refusing an unusual but valid file is correct behavior;
tests: Codex's round-4 reproduction (`status: "todo\n# waiting"`) refuses; `status: "todo"` followed by an indented
comment refuses (accepted limitation, assert exit 1 and unchanged bytes); every earlier test still passes.
TEMPLATE.md (Codex minor, valid): Deviations section must say a committed pre-registration is amended only through
a PR the human approves (label human-approved), with a docs/decisions/ entry; post-hoc analyses are labeled exploratory.

## Round 5 (final)
VERDICT: APPROVE
Strict field shape and re-parse guard in place; amendments to committed pre-registrations require the human's
approval. Codex approves. Its two remaining minors (duplicate keys accepted by the listing; a comment line after
`status:` makes `--set` refuse) are accepted limitations of the strict rule: the tool refuses unusual layouts and
never damages a file. 34 task_status tests pass.
