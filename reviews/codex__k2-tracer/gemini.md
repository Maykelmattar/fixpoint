Reviewed: 6a50fff981314f98beba0a8921d9816c1ee18cc6
VERDICT: REQUEST_CHANGES

- **major** — `src/fixpoint/_trace_gdb.py:104-106`
  - **What is wrong:** `set_breakpoints()` skips *every* line-table entry on the opening-brace line of any multi-line function (`entry.line == gdb.find_pc_line(block.start).line != gdb.find_pc_line(block.end - 1).line`) as a heuristic to skip stack-protector prologue instructions. This drops real executable statements written on the same line as `{`, silently corrupting the execution trace (and creating an inconsistency with `branch_coverage`).
  - **Concrete failure scenario:** On compact competitive-programming C code common in CodeNet, e.g.:
    ```c
    int max(int a, int b) { if (a > b) return a;
        return b;
    }
    ```
    or `int main(void) { int n; scanf("%d", &n);\n printf("%d\n", n);\n return 0;\n}`, `block.start` is on line 1 and `block.end - 1` is on line 3/4 (`!=`). Calling `max(5, 3)` executes line 1 and jumps straight to line 3 (`}`): `branch_coverage` records `{1: [1, 0]}`, yet line 1 (and its pre-line snapshot of `a`, `b`) is completely absent from `result.lines` / `result.values`. Downstream line-coverage / execution-estimation labels would falsely mark line 1 unexecuted.
  - **Suggested fix:** Ask GDB for each function's post-prologue PC once (e.g., via `gdb.decode_line(f"'{symtab.filename}':{block.function.name}")[1][0].pc`, cached per `block.function`) and skip only `entry.pc < prologue_end` (replacing both the `entry.pc == block.start` and opening-brace-line checks). Add a test in `tests/test_tracer.py` with a statement/branch on the opening-brace line of a multi-line function (and ideally an array local in that function to exercise stack-protector prologue skipping).

- **minor** — `src/fixpoint/_trace_gdb.py:129-131`
  - **What is wrong:** Computing call-stack `depth` by walking `frame.older()` to the bottom of the stack runs on every breakpoint hit (including merged intra-line stops), taking $O(\text{depth})$ GDB Python unwinds per stop. Also, recursive calls (the behavior `depth` guards) are not covered by `tests/test_tracer.py`.
  - **Concrete failure scenario:** A CodeNet DFS or recursive DP submission with recursion depth ~500–2,000 hitting several thousand breakpoints performs millions of `frame.older()` calls and can hit the 10 s wall-clock timeout well before the 10,000-step cap.
  - **Suggested fix:** Compare frame stack/base address (or only distinguish frames when `(frame.name(), location.line)` matches `previous`) if deep recursion shows up as timeouts in K2 validation, and add a small recursive-function test to `tests/test_tracer.py`.

- **minor** — `src/fixpoint/_trace_gdb.py:97-107`
  - **What is wrong:** `set_breakpoints()` does not filter `entry.line <= 0` (DWARF line-0 compiler-generated entries).
  - **Concrete failure scenario:** If GCC emits a line-0 entry inside a function block (e.g., for instrumentation/cleanup), `record()` would log line `0` into `result.lines`.
  - **Suggested fix:** Add `if entry.line <= 0: continue` in the `linetable()` loop.

- **minor** — `docs/decisions/2026-12-19-k2-tracer.md:31-32`
  - **What is wrong:** Line 32 ("Larger arrays use GDB's display and `UNKNOWN`.") is a stale sentence that contradicts line 31 ("other arrays are `UNKNOWN`, with a preview of their first 64 elements in row-major order"), since `encode()` formats all `UNKNOWN` arrays with `preview()` rather than GDB's `str(value)`.
  - **Concrete failure scenario:** Misleads a reader comparing the decision log against `_trace_gdb.py`'s output format.
  - **Suggested fix:** Remove the redundant sentence on line 32.
