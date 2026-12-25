# Pointer-target labels for the second encoder version: coverage probe

This is a measurement for `agent-tasks/encoder-pairwise.md`, not yet the label decision. That decision follows E2
(`2026-12-24-pairwise-objectives-later.md`), with the other second-version families.

## Source
The labels need no new analysis. Phase 2's Eva run already wrote an `address` fact for the lvalues it evaluated: the
line, the lvalue as CIL prints it, and the memory bases it may designate, for example
`*(v + p)` → `{{ __malloc_run_l42 -> ... }}`. The facts are sound for the analysed entry point, like the other Eva
facts.

Phase 2's question set for the LLM side already asks the same thing in text (`pointer_targets`, 65,886 kept CodeNet
questions; `fixpoint.meaning` drops accesses that name their own array). This probe is about the encoder's token-pair
label, which needs the stricter triviality test below.

## Candidate label
A pointer-target label links an occurrence of a pointer to the variables it may point to. PLAN puts it as "variable
occurrence to candidate variable".
- Only lvalues read through a pointer count. CIL prints `p[i]` for a pointer `p` as `*(p + i)` and keeps `a[i]` for
  an array `a`, so the lvalue starts with `*` or contains `->`. A variable-length array `int a[n]` is the exception:
  CIL lowers it to an allocation, so its accesses also print as `*(a + i)`. The pointer is the lvalue's first
  identifier, and it must be a source identifier: CIL's temporaries, such as `tmp` for `*p++`, are skipped.
- Each target is classified:
  - `variable`: a program variable with another name, with CIL's renamings undone (`b_0` is `b`, `main_xx` is a static
    `xx` of `main`);
  - `same_name`: a variable with the pointer's own name, such as an array parameter `int n[]` given the caller's `n`;
  - `heap`: a `malloc`-family block or a variable-length array, named by its line (`__malloc_main_l14`), so the label
    points at that line;
  - `other`: string literals, `va_list` state and libc variables.
- A fact is **non-trivial** when a name match in the source cannot give it. That means a `variable` target the source
  does not assign to the pointer, or a `heap` target whose allocation line does not name it.
  - Trivial: `p = buf`, `pt = &start` or `int *p = &x` before `*p`. The test is a regex, `p = ...x...` anywhere in the
    file.
  - Trivial: `p = malloc(...)` or `int a[n]` before `p[i]` or `a[i]`.

## Sample (5,000 Phase 2 programs, seed 0)
`scripts/p3/pointer_targets_probe.py` reads the facts of 5,000 programs drawn from the 121,192 with facts. Facts are
counted once per line, pointer and target set.

| | |
|---|---|
| programs with any `address` fact | 2,710 (54.2%) |
| `address` facts | 23,453 |
| read through a pointer | 4,768 (20%), variable-length arrays included; the rest are direct variable and array accesses |
| target kinds (facts with at least one) | `heap` 2,961, `variable` 1,225, `same_name` 590, `other` 10; no target 24 |
| `heap` facts whose line names the pointer | 2,628 of 2,961 (89%); 1,634 of the 2,961 are variable-length arrays |
| `variable` facts the source assigns to the pointer | 275 |
| non-trivial facts | 1,278, in 291 programs (5.8%) |
| non-trivial facts whose pointer is a parameter of its function | 1,082 of 1,278 (85%), in 254 of the 291 programs |
| several targets (informative facts) | 262 |

Checked by hand on sampled facts: the `variable` targets reached through a parameter are what the label is for. Some
examples:
- `qsort` comparators reading the caller's array, `((P *)a)->y` → `ps` of `main` (`p02956/s586432413`);
- `swap(&score[i], &score[j])`, `*num1` → `score`;
- a struct passed by pointer, `dp->top` → `d0`;
- a queue's `*pValue` → `v`.

On the corpus this scales to about 31,000 non-trivial facts in about 7,100 programs (5.8% of 121,192, within about
0.7 points).

**Limits of the probe** (from the review):
- The pointer is the lvalue's first identifier. For a multi-level dereference such as `(queue->head)->data` or
  `*(*(S + t) + i1)`, that is the outer variable, not the pointer read: about 3% of the non-trivial facts. A label
  build needs the pointer expression.
- A local alias of a parameter (`E *p = (E *)a;` in a comparator) is not counted as a parameter, so the parameter
  share is a lower bound.

## What it means for the decision
- **Cost:** none beyond the label build. The facts exist.
- **Coverage is thin.** CodeNet's competitive-programming C uses arrays more than pointers, so 94% of programs have no
  non-trivial pointer-target fact. The other families' probes count other units, so they do not compare directly:
  - dependence labels cover 52.6% of statement lines (`2026-12-24-pdg-probe.md`);
  - MOPSA's beyond-guard relations cover 16.7% of loops, in 44 of 200 programs (`2026-12-25-mopsa-relational-probe.md`).
- **Where it is informative, it is interprocedural.** 85% of non-trivial facts go through a parameter, where the
  targets come from the callers. A per-function syntactic view cannot give them.
- If kept, the family would be a small pairwise objective, with the trivial facts (the pointer assigned or allocated
  in view) dropped by the meaningful-question rule. If left out, the record should say so for this reason.

The choice is made with the other families after E2.
