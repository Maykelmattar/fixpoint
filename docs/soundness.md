# E1: Eva soundness check on executed CodeNet programs

Phase 2 quality controls 2 and 3 (docs/PLAN.md). Each CodeNet program with extracted facts runs once on its
problem's sample input (`$CODENET/derived/input_output/data/<problem>/input.txt`) under the K2 tracer, and the
values and lines it executes are checked against its Eva facts. A violation is an analyzer configuration bug
(machdep, libc stubs, options) to fix before training. Exit gate: no violation over at least 1,000 executed programs.

```sh
source ~/.config/fixpoint/framac.env   # or run inside the analyzer image
scripts/p2/soundness.py --manifest data/p2/codenet/manifest.jsonl --facts-root data/p2/codenet/facts \
    --codenet "$CODENET" --out data/p2/soundness --jobs 16
```

It writes one result per program under `programs/` (with the hash of the facts it checked; re-extracted facts
are checked again), resumes from them, and aggregates into `soundness.json` and
`soundness.md`. It exits nonzero if any violation is found.

## What is checked

- **Values.** At entry to a line, each variable the tracer shows is compared with Eva's `before` value facts of
  the line's real statements (loop, jump and block headers and empty instructions do not count). This is done
  only when every real statement on the line has such a fact for that variable. Whichever statement runs first,
  nothing on the line has run yet, so the observed value must lie in the union of those facts. This is what
  makes a `for` header sound: it is entered first with the value from before the loop, and later at `i++`.
  Integers (plain `char` is signed on x86_64) are checked against Eva's set or interval, including its
  congruence. Floats are checked against Eva's interval with a printing tolerance (relative 1e-6 for `float`,
  1e-11 for `double`: Eva prints 12 significant digits). Pointers are checked for NULL against possible targets, or as integers when Eva's value
  is integer-shaped.
- **Reachability.** A line that runs is a violation when every statement fact on it says unreachable, or when it
  has no statement facts and every property on it is dead. A function that runs is a violation when Eva says it is
  never called.
- **Precision.** For lines with one real statement: Eva's value width divided by the observed width over the run
  (max − min + 1 for integers), the share of singleton Eva values, and the share of unbounded ones, per type.

- **Undefined behavior.** Eva's facts cover executions without undefined behavior: after an alarm it keeps only
  the states where the alarm did not happen. Yet a run can still print the right output after reading an
  uninitialized local or overflowing an `int`. A run's first undefined behavior happens at a statement Eva still
  covers, so that statement carries an Eva alarm that is neither valid nor dead. So a violation at a step before
  any line with such an alarm has run is a real analyzer bug. Later violations are listed under `possible_ub`
  (with the first alarm's step and line). They are reported apart and do not fail the check.

## What is not checked (counted, never passed)

The `not_comparable` counts in `soundness.json` give the reasons:

- `no_fact` / `multi_statement_line`: the line has no real statement, or some real statement on it has no
  `before` fact for the variable. Eva prints values only for the lvalues a statement reads or writes, so most
  snapshot variables fall here. Comparing against only some statements' facts would be unsound: in
  `if (c) y = n;` the fact before `y = n` covers only runs where `c` holds.
- `multi_line_statement`: the line is not a complete source line (unbalanced parentheses, or it or the previous
  line does not end a statement or block). GCC can attribute the end of a multi-line statement to its first line
  after a call has run, so that snapshot is not the state before the statement.
- `shadowed_name`: CIL renamed a variable of this name in the function (`x_0`), so `x` in a fact may be another
  variable than the tracer's innermost `x`.
- `eva_uninitialized`: Eva says the variable may be uninitialized there, so the observed bits may be garbage.
- `unsupported_type` (arrays, structs, values neither side represents comparably), `unreadable`, `non_finite`,
  `unparsed_fact`.

Lvalues other than plain variables (`a[i]`, `*p`, fields) are not compared: the tracer records variables only.
Globals are not compared: the tracer records locals and parameters.

## Which runs are used

- `traced_ok`: fully compared.
- `truncated` (step cap): an execution prefix. Its values and executed lines are compared; its output is not
  checked.
- `output_mismatch`: skipped. The sample input may not suit that submission, or the run has undefined behavior
  that Eva assumes away after an alarm. A violation's `alarms` field counts the program's non-valid Eva alarms
  for the same reason.
- `timeout`, `runtime_error`, `compile_fail` and `check_error` are skipped and counted under `status`; rows
  without facts, input or expected output are counted under `skipped_rows`.

One sample input per problem exercises one path, so the check finds unsound facts on executed paths only. It
says nothing about lines the run does not reach.
