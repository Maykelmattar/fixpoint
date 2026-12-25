# Loop bounds that come from an int's range, not from the program

**Finding.** In the CodeNet question set (`data/p2/tasks`, built 2026-12-23), 3,217 of the 21,674 kept `loop_bound`
answers (14.8%) are not bounds the program sets. When a loop's limit is an input Eva knows nothing about, such as a
`scanf`ed `n`, the Loop plugin's bound is the int range divided by the step, less the start:
- 2147483646 for `for (i = 1; i < n; i++)`: 2,185 answers, the most common;
- 1073741823 for a step of 2;
- 536870911 and 715827882 for steps of 4 and 3;
- 46340 for `i * i <= n`, the square root of INT_MAX.

The meaningful-question rules (`2026-12-23-meaningful-questions.md`) dropped only 2147483647 as "no bound". These
answers are just below it, so they were kept. Sampled by hand: they are all `for (i = s; i < n; i += k)` loops with an
unconstrained limit, or `i * i <= n` loops.

**Rule (`fixpoint.meaning.type_bound`).** A `loop_bound` answer is dropped as `type_bound` when it lies within 0.1%
below INT_MAX / k for a step k from 1 to 16, or between 46330 and 46341.
- The window is wide enough for any start below about 2 million, and no program bound in the sample comes near it.
- Bounds such as 2000000, 1048576 or 1000001 stay. These come from the program: an array size, a `#define`, a clamp.
- After the rule, 18,457 answers remain in 11,485 programs.
- Some artefacts of other shapes may remain among the 552 bounds over 10⁶, such as 1518500249 from a
  `repp(i, 3, a + 1, 2)` macro loop. That is at most 3% of the set.

| bound | 0–1 | 2–10 | 11–100 | 101–1,000 | 1,001–10⁴ | 10⁴–10⁶ | over 10⁶ |
|---|---|---|---|---|---|---|---|
| share | 1.6% | 21.3% | 26.1% | 16.8% | 10.5% | 20.7% | 3.0% |

**What it changes.**
- **No registered run.** No registered run uses `data/p2/tasks` yet, and E2's encoder data has no `loop_bound`
  labels. The frozen evaluation sets have no such answer: `tasks/eval.jsonl` (21 `loop_bound` tasks) and
  `tasks/eval_v2.jsonl` (7). `tasks/train.jsonl`, the OSCS v1 training split built before the meaningful-question
  rules, has three (2147483647 twice, 2147483646 once). It is left as it is.
- **Before any use, the CodeNet question set is rebuilt** with `scripts/p2/build_tasks.py`, so the rule applies and the
  per-family caps are recomputed.
- **For the second encoder version's `loop_bound` label:** the distribution above is what a quantized label would
  see. The bound is still the Loop plugin's estimate (`certain: false`).
