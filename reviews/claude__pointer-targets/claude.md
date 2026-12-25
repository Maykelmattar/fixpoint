Reviewed: a9af817

Independent Claude reviewer (a fresh subagent), two rounds.

Round 1 (at 5add3b2): CHANGES REQUESTED.
- Blocking, all fixed:
  - "Non-trivial" counted variable targets the source assigns to the pointer (`p = buf`, `pt = &start`). An
    assignment rule like the heap rule is added: non-trivial goes from 1,553 facts in 344 programs (6.9%) to 1,278
    in 291 (5.8%).
  - The first example (`*(long long *)a` → `a`) was a `same_name` fact the probe counts as trivial. It is replaced.
  - The parameter share mixed denominators. It is now 1,082 of 1,278 non-trivial facts (85%), in 254 of 291
    programs.
- Nits, applied: variable-length arrays are lowered to allocations and make up most `heap` facts; multi-level
  dereferences take the outer variable (about 3%); local aliases of parameters make the parameter share a lower bound;
  the comparison with other families now states its units.
- Checked correct: the probe reproduces, target parsing is clean on all 23,453 strings, the heap regex matches every
  allocation name, parameter detection agrees with a full declarator parse on 1,966 of 1,966 facts, and the scaling
  arithmetic holds.

Round 2 (at a9af817): APPROVE, no blocking findings. The reviewer's own copy of the rule gives 1,288 / 293 / 1,082
/ 254, matching within rounding.
- Noted for the label build, not changed here: the `assigned` regex has some conservative false positives (stores
  through the pointer such as `*a = *b`, struct fields, and no function scoping). Worst case, non-trivial is about
  1,290–1,315 instead of 1,278, and the conclusions are unchanged. A label build should add a lookbehind for `*`, `.`
  and `->`, and search only the fact's function.
- The `vla` flag is descriptive only, and it also catches macro allocations such as `NEW(A, N)`.
- Applied after review: the long docstring line is rewrapped.
