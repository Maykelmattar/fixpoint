# Loop bounds that come from an int's range, not from the program

**Finding.** In the CodeNet question set (`data/p2/tasks`, built 2026-12-23), 3,355 of the 21,674 kept `loop_bound`
answers (15.5%) are not bounds the program sets. When a loop's limit is an input Eva knows nothing about, such as a
`scanf`ed `n`, the Loop plugin's bound is the int range divided by the step, less the start:
- 2147483646 for `for (i = 1; i < n; i++)`: 2,185 answers, the most common;
- 1073741823 for a step of 2;
- 536870911 and 715827882 for steps of 4 and 3;
- 1073741824 for a step of 2 with a `<=` test;
- 46340 for `i * i <= n`, the square root of INT_MAX, and 23170 for `i <= sqrt(n)` with a step of 2.

The meaningful-question rules (`2026-12-23-meaningful-questions.md`) dropped only 2147483647 as "no bound". These
answers are just below it, so they were kept. An independent reviewer read about 60 dropped answers against their source: all
but one are such artefacts. They are `i < n` loops with an unconstrained limit, shell-sort gaps, `n * (n - 1) / 2` or
`n / 4` limits, and square-root loops.

**Rule (`fixpoint.meaning.type_bound`).** A `loop_bound` answer is dropped as `type_bound` when it lies in one of these
ranges:
- between 99.9% of INT_MAX / k and 2^31 / k + 1, for a step k from 1 to 16. The upper edge covers `<=` tests. The
  window is about 2.1 million wide at k = 1 and about 134,000 at k = 16, so it covers any start up to that.
- between 46330 and 46343, or between 23165 and 23171: square-root loops.

The results:
- Bounds such as 2000000, 1048576 or 1000001 stay. These come from the program: an array size, a `#define`, a clamp.
- After the rule, 18,319 answers remain in 11,394 programs.
- **One known wrong drop:** `rep(214748364) n--;` (`p03696/s199831900`) is a real constant behind a macro. It falls
  in the k = 10 window.
- **Artefacts of other shapes remain**, at roughly 1–2% of the set:
  - `short` and `unsigned short` counters (32767, 65535);
  - limits divided by a larger constant (`x / 100`), among the 464 bounds over 10⁶;
  - macro loops such as `repp(i, 3, a + 1, 2)` (1518500249).

| bound | 0–1 | 2–10 | 11–100 | 101–1,000 | 1,001–10⁴ | 10⁴–10⁶ | over 10⁶ |
|---|---|---|---|---|---|---|---|
| share | 1.6% | 21.5% | 26.3% | 16.9% | 10.6% | 20.6% | 2.5% |

**What it changes.**
- **No registered run.** No registered run uses `data/p2/tasks` yet, and E2's encoder data has no `loop_bound`
  labels. The frozen evaluation sets have no such answer: `tasks/eval.jsonl` (21 `loop_bound` tasks) and
  `tasks/eval_v2.jsonl` (7). `tasks/train.jsonl`, the OSCS v1 training split built before the meaningful-question
  rules, has four that the rules would drop (2147483647 twice, 2147483648, 2147483646). It is left as it is.
- **Before any use, the CodeNet question set is rebuilt** with `scripts/p2/build_tasks.py`, so the rule applies and the
  per-family caps are recomputed.
- **For the second encoder version's `loop_bound` label:** the distribution above is what a quantized label would
  see. The bound is still the Loop plugin's estimate (`certain: false`).
