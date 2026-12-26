Reviewed: 321009c

Reviewer: a fresh Claude subagent (general-purpose), 2026-12-26, in three rounds (d1d218e, bccf968, 321009c).
Verdict: approved at 321009c.

Round 1 (d1d218e) had one blocking finding: at a call, the zero rule used Inout's inputs of the callee, which also
cover what the callee writes before reading.
- Failing input: `fill(h, n)` with `p[3] = n; g = p[3];` gained a dependency on `int h[8] = {0};`.
- A recursive call gained the caller's own declaration.
- Fix (bccf968): for the zero rule, a call reads its callee lval, its arguments and the callees' operational inputs,
  without their formals and locals. `program_reads`, and so the prog_data filter, is unchanged.

Seven nits, all applied:
- strcat's whole-object over-approximation (other rows, other fields);
- at least 10 of the 45 strcat pairs come from merged libc summaries;
- memset at several call sites is not an exact write;
- the 98 of 116 brace programs whose line pair already existed;
- a goto past a declaration;
- realloc as a libc-specification limit (22 of 5,000 programs);
- the plugin header's soundness claim, now qualified by the libc specifications.

Round 2 (bccf968) had one blocking finding: a call initialising a declaration (`int r = fill(h, n);`, a CIL
`Local_init` with `ConsInit`) was missed. It also picked up the later `int k[8] = {0};` through Inout's merged inputs.
- Fix (321009c): a `call` helper matches both forms, for the zero rule and for strcat.
- The CALLS test covers it and fails on bccf968's plugin.

Round 3 (321009c) checked:
- t11, t13 (`char *r = strcat(e, "c");` and `int s = sum(k);`), and the earlier repro programs;
- the doc paragraph, which is accurate.

Its one nit, the comment on `zero_reads` naming only defined functions (the path applies to libc calls too), was
applied after 321009c.

The reviewer recomputed the measurements from the pair sets:
- 200 programs: data 3,548→3,553, prog_data 2,939→2,944.
- Brace programs: 4,185→4,277, 34 of 150 change.
- strcat programs: 707→752, 7 of 8 change.
- No pair is lost, prog_data ⊆ data, and ctrl and addr are unchanged.

The figures are the same after each fix.
