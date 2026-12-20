---
id: k2-line-entries
title: "K2 tracer: every DWARF line row as a breakpoint; per-call stop merging; for-header counters"
milestone: M0
plan_sections: ["Before kickoff: K2"]
experiments: [E1, E3, E9, E14]
agent: claude
risk: high
status: done
blocked_reason: ""
created: 2026-12-19
done: 2026-12-19
---
The K2 validation review found that loops written on one line lost their iterations: 30 of 89 completed traces had
a line whose gcov condition count exceeded its visits in the trace. GDB's line table keeps only the first address of
consecutive rows for one line. Read every row with objdump instead, merge stops against the last stop in the same
call, and show a line's own declarations once the line has run in the call. Acceptance: under-recorded lines fall
to 0 on the same 100 programs, and the existing tracer tests pass with new tests for both loop shapes.
