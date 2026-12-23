# Every question needs a reason to be asked; eval v2

## Context

On 2026-12-23 Maykel asked: "every question asked should have a reason to be there and if you removed duplicates
add questions that cover an uncovered aspect and that are meaningful". Three findings motivated it:

- `tasks/eval.jsonl` (v1, 564 questions) repeats questions (9 prompts asked more than once; one with two different
  answers) and asks 38 questions about khash, whose code is the `KHASH_MAP_INIT_INT` macro of `khash.h`, which no
  prompt shows: 16 of them ask about line 3, the macro call, for functions the prompt never names.
- The Phase 2 CodeNet tasks were dominated by questions whose answer reads off one line: 83% of `dependencies`
  answers are "none" (`main` returning 0), most `pointer_targets` name the array they index, most `loop_bound`
  questions are `for (i = 0; i < 10; i++)`, and 10% of `loop_bound` answers are 2147483647 (the Loop plugin found
  no bound: the question has no answer).
- E1 found that Frama-C's `scanf` model writes only the first character for `%[...]` and `%Nc` (N > 1); every
  E1 violation without an Eva alarm came from such a program (10 programs).

## Decision

`src/fixpoint/meaning.py` decides, from the task alone (the code it shows and its question), whether a question
has a reason to be asked, and states the reason in a new `reason` field. The rules never read the answer, except
that a loop bound of 2147483647 means "no bound found" and that the same question with two answers is dropped
(neither favours an answer class), so a model cannot learn the selection from the answers.

| rule | families | why the question goes |
|---|---|---|
| `function_not_shown` | all | the prompt does not show the function asked about (macro-expanded functions) |
| `line_not_in_function` | all but dependencies | the line asked about is not in that function |
| `mid_statement` | reachability, value_range | "before line L" or "can line L run" means nothing in the middle of an expression |
| `conflicting_answers`, `repeated_question` | all | the same question twice, with the same or different answers |
| `same_fact_as_another` | reachability | every line of a block runs if any does, up to an exit (`return`, `goto`, `break`, `exit`, `assert`, ...) or a label (`case`, `default`, `L:`) in it, and every top-level line of a called function runs if it is called: one question per block, exit, label and function. A one-line `else x;` and a braceless body get their own question. Loop macros (`rep(i, n) {`) count as blocks |
| `always_runs` | reachability | straight-line code at the top of the entry function |
| `callers_not_shown` | reachability, value_range, branch, runtime_error | in a function shown alone: a top-level line (the answer is whether unseen code calls it), or an expression over parameters that the function has not changed by that line (only the unseen arguments matter) |
| `set_by_constant_just_before` | value_range | `x = 0;` on the line before |
| `named_constant` | value_range | an object-like `#define`, an enum constant or a `const` variable of the shown code; in a function shown alone, also an upper-case name it neither declares nor receives (a macro defined elsewhere). An upper-case variable such as `N` read by `scanf` is not a constant |
| `counter_at_its_for` | value_range | "`i` just before `for (i = 0; ...)`": before the initialization, or at each test? |
| `constant_condition`, `constant_loop_condition` | branch | no variables, or the test of a constant `for` header |
| `plain_variable_access`, `constant_check` | runtime_error, local_safety | `\valid(&x)` on a plain variable; no variables |
| `constant_result` | dependencies | every `return` returns the same literal |
| `no_inputs` | dependencies | no parameters and no global read: the answer can only be "none" |
| `constant_loop`, `no_bound` | loop_bound | the bound reads off the header; or there is no bound |
| `plain_variable_access`, `names_its_array` | pointer_targets | `x`, `s.f`, or `a[i]` / `*(a + i)` where `a` is an array in the function's scope (a local or global array, not a parameter or pointer): the access can only touch the variable it names |

Kept questions carry their reason, for example "inside the `if` block opened at line 240: needs whether some
execution gets there", or "`*p` goes through the pointer `p`: needs what it can point to".

### Phase 2 CodeNet tasks

`scripts/p2/build_tasks.py` applies the rules before the per-program, per-family cap, so a program keeps up to 50
questions with a reason per family, and drops programs with an unmodelled `scanf` conversion (status
`unmodelled_scanf`). The data card lists the questions dropped per family and rule.

Rebuilt on 2026-12-23 into `data/p2/tasks`; the build with the old rules is kept next to it in `data/p2/tasks-old-rules`
for comparison:

| | old rules | these rules |
|---|---|---|
| programs used | 117,145 | 117,026 (119 dropped for `unmodelled_scanf`) |
| tasks | 3,858,088 | 3,263,681 |
| `dependencies` majority answer | 83.0% (`[]`) | 20.4% |
| `pointer_targets` majority answer | 12.4% | 7.0% |

About 1.7M candidate questions were dropped before the cap. The largest groups:

| family | rule | questions |
|---|---|---|
| reachability | `always_runs` | 566,385 |
| reachability | `same_fact_as_another` | 414,301 |
| pointer_targets | `names_its_array` | 327,223 |
| value_range | `counter_at_its_for` | 170,166 |
| dependencies | `constant_result` | 105,925 |

167 questions the parser could not read are counted as `unparsed`. `value_range` (1.71M) and `runtime_error` (1.43M)
now make up most of the tasks. `branch` (11,700) and `reachability` (3,375) stay small, because almost every line and
branch of an accepted program can run: the `always_runs` and `same_fact_as_another` rules shrink the pool, and the 60% balance cap removes most of the rest.

### Eval v2

`scripts/p2/eval_v2.py` writes `tasks/eval_v2.jsonl` and `tasks/eval_v2.report.json`:

1. khash questions go (hidden definitions); the others go through `meaning.select`.
2. New candidates come from facts re-extracted today for 2048 and semver (Frama-C 32.1, `--tools eva,wp`). Today's
   facts reproduce every v1 answer for these two projects (526 of 526). The OSCS sources were read from a local
   copy of the artifact, identical to the code in the v1 prompts (14,767 lines, no difference).
3. A new question must cover an aspect no kept question covers: (project, family, function, check kind, answer class
   for yes/no and pair families). Each family gets as many new questions as it lost, one per uncovered aspect,
   functions not yet asked about first; leftover slots go to the other families.
4. A new question must also have a trustworthy answer. No range as wide as an integer type (2^31 values or more, or a full 8- or 16-bit range) for `value_range`: Eva gives that when
   a libc specification says nothing, for example `ver.major` after `semver_parse("1.2.3", &ver)`, whose value is 1.
   No unproved "can fail" for `runtime_error`: an alarm Eva cannot discharge, such as `\initialized(&endptr)` after
   `strtol`, is not evidence the check fails.

Result: 388 of the 564 v1 questions are kept, 40 are added, 428 in all. Of the 176 removed, 38 are khash's, 10 ask
the fact of another kept question, and 128 have no reason to be asked (96 of them depend only on callers a
function-only prompt does not show; the 6 repeated semver questions are among those). The 40 additions more than
replace the duplicates; the remaining 136 slots stay empty because no further uncovered aspect with a trustworthy
answer exists in these projects:
`local_safety`, `dependencies`, `loop_bound` and `pointer_targets` have fewer than 50 facts per project, so v1
already used all of them. Per-family counts: `tasks/eval_v2.report.json`.

Kept v1 questions keep their ids, content and relative order (plus `reason`); new ones have ids `<project>:<family>:v2-N`.
Uncertain answers kept from v1 stay as they are (`certain: false`), as the v1 design scores against the analyzer.

`tasks/eval.jsonl` (v1) does not change: the K4-llm pre-registration scores "`tasks/eval.jsonl` at the registration
commit (564 tasks)". `configs/protected_data.yaml` now also protects `tasks/eval_v2*` from training manifests.

## Needs the human

- Approve the change of `configs/protected_data.yaml` (a protected path; it only adds a pattern).
- Decide whether later experiments (and K4, if not run yet, by amending its pre-registration) use eval v2. The
  Qwen3-1.7B baseline (mean 0.456) was measured on v1 and must be rerun on v2 for comparisons.
