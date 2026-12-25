# Pointer-target labels for the second encoder version: coverage probe

This is a measurement for `agent-tasks/encoder-pairwise.md`, not yet the label decision. That decision follows E2
(`2026-12-24-pairwise-objectives-later.md`), with the other second-version families.

## Source
The labels need no new analysis. Phase 2's Eva run already wrote an `address` fact for the lvalues it evaluated: the
line, the lvalue as CIL prints it, and the memory bases it may designate, for example
`*(v + p)` → `{{ __malloc_run_l42 -> ... }}`. The facts are sound for the analysed entry point, like the other Eva
facts.

## Candidate label
A pointer-target label links an occurrence of a pointer to the variables it may point to. PLAN puts it as "variable
occurrence to candidate variable".
- Only lvalues read through a pointer count. CIL prints `p[i]` for a pointer `p` as `*(p + i)` and keeps `a[i]` for
  an array `a`, so the lvalue starts with `*` or contains `->`. The pointer is its first identifier, and it must be a
  source identifier: CIL's temporaries, such as `tmp` for `*p++`, are skipped.
- Each target is classified:
  - `variable`: a program variable with another name, with CIL's renamings undone (`b_0` is `b`, `main_xx` is a static
    `xx` of `main`);
  - `same_name`: a variable with the pointer's own name, such as an array parameter `int n[]` given the caller's `n`;
  - `heap`: a `malloc`-family block, named by its call's line (`__malloc_main_l14`), so the label points at that call;
  - `other`: string literals, `va_list` state and libc variables.
- A fact is **non-trivial** when a name match in the source cannot give it: a `variable` target, or a `heap` target
  whose allocation line does not name the pointer. In `p = malloc(...)` followed by `p[i]`, the target is read off the
  source.

## Sample (5,000 Phase 2 programs, seed 0)
`scripts/p3/pointer_targets_probe.py` reads the facts of 5,000 programs drawn from the 121,192 with facts. Facts are
counted once per line, pointer and target set.

| | |
|---|---|
| programs with any `address` fact | 2,710 (54.2%) |
| `address` facts | 23,453 |
| read through a pointer | 4,768 (20%); the rest are direct variable and array accesses |
| target kinds (facts with at least one) | `heap` 2,961, `variable` 1,225, `same_name` 590, `other` 10; no target 24 |
| `heap` facts whose allocation line names the pointer | 2,628 of 2,961 (89%) |
| non-trivial facts | 1,553, in 344 programs (6.9%) |
| pointer is a parameter of its function | 1,399 facts in 375 programs; 915 of them with a `variable` target |
| several targets | 262 facts |

Checked by hand on sampled facts: the `variable` targets reached through a parameter are what the label is for. Some
examples:
- `qsort` comparators reading the caller's array, `*(long long *)a` → `a` of `main`;
- `swap(&score[i], &score[j])`, `*num1` → `score`;
- a struct passed by pointer, `dp->top` → `d0`;
- a queue's `*pValue` → `v`.

On the corpus this scales to about 37,600 non-trivial facts in about 8,300 programs (6.9% of 121,192).

## What it means for the decision
- **Cost:** none beyond the label build. The facts exist.
- **Coverage is thin.** CodeNet's competitive-programming C uses arrays more than pointers, so 93% of programs have no
  non-trivial pointer-target fact. By comparison, the dependence labels cover 52.6% of lines
  (`2026-12-24-pdg-probe.md`), and MOPSA's beyond-guard relations cover 16.7% of loops
  (`2026-12-25-mopsa-relational-probe.md`).
- **Where it is informative, it is interprocedural.** Most non-trivial facts go through a parameter, where the
  targets come from the callers. A per-function syntactic view cannot give them.
- If kept, the family would be a small pairwise objective, with the `heap` facts named on their allocation line
  dropped by the meaningful-question rule. If left out, the record should say so for this reason.

The choice is made with the other families after E2.
