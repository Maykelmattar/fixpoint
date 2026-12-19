Reviewed: 1d20ca77532f5d5d50e2f97b8174cdda3f95e919
VERDICT: REQUEST_CHANGES

No fairness, data-leakage, or benchmark-harness issues were found (this change adds the K2 execution tracer, validation script, decision doc, and tests without touching static-analyzer facts, `code-bench/`, or training configs). Three correctness/labeling bugs on realistic CodeNet inputs should be fixed before merge:

1. **major** — `src/fixpoint/_trace_gdb.py:15-19`
   - **What is wrong:** `encode()` checks `hi - lo >= 64` only on the outermost array dimension and discards inner categories via `[encode(value[i])[0] ...]`, unconditionally labeling the outer array `"KNOWN"`. In addition, calling `str(value)` on large multi-dimensional arrays uses GDB's default `print elements = 200` *per dimension*, and recursing into `<= 64`-per-dimension multi-dimensional arrays has no total-element cap.
   - **Concrete failure scenario:** A CodeNet rolling-array DP submission with `int dp[2][100]` passes the outer check (`2 <= 64`), encodes each inner row as `(str(row), "UNKNOWN")`, and returns `(["{...}", "{...}"], "KNOWN")` — mislabeling the TRACED category and violating `docs/decisions/2026-12-19-k2-tracer.md`. Similarly, `int dp[200][200]` formats up to 40,000 elements via `str(dp)` on every step, and `int a[64][64]` performs 4,096 GDB reads per step, causing trace bloat and wall-clock timeouts on routine CodeNet DP problems.
   - **Suggested fix:** Check/propagate `"UNKNOWN"` whenever any element encodes as `"UNKNOWN"` (or cap total array elements, e.g., 64 total, before recursing), and set a tight GDB `print elements` limit (or return `None`) for `"UNKNOWN"` arrays so large 2D arrays cannot blow up per-step serialization. Add tests for a `> 64`-element 1D array and a 2D array such as `int a[2][65]`.

2. **major** — `src/fixpoint/_trace_gdb.py:52-55`
   - **What is wrong:** `record()` calls `seen.add(name)` before the `if not symbol.is_argument and symbol.line >= line: continue` filter. When an inner lexical block declares a shadowing variable on a later line, the inner symbol is skipped *and* prevents the live outer variable of the same name from being recorded.
   - **Concrete failure scenario:** In `int x = 1; { int y = x; int x = 2; return x + y; }`, at the `int y = x;` line both `y` and inner `x` belong to the inner block; inner `x` is skipped (`symbol.line > line`), yet `"x"` is already in `seen`, so outer `x = 1` is silently dropped from the snapshot on the line that reads it.
   - **Suggested fix:** Move `seen.add(name)` to after `if not symbol.is_argument and symbol.line >= line: continue`, and add a test covering a use of an outer variable before a same-block shadowing declaration.

3. **major** — `src/fixpoint/tracer.py:100-102`
   - **What is wrong:** Output comparison strips only one trailing `\r\n` (`removesuffix("\n").removesuffix("\r")`), leaving internal `\r\n` untouched.
   - **Concrete failure scenario:** Multi-line `sample_output` strings in CodeNet / TRACED's `all_input_output.json` commonly contain `\r\n` line endings (e.g., `"1\r\n2\r\n"`), while Linux C binaries emit `"1\n2\n"`. Comparing `"1\n2"` to `"1\r\n2"` falsely marks accepted submissions as `output_mismatch`, lowering the validation pass rate and dropping valid traces.
   - **Suggested fix:** Normalize `\r\n` to `\n` before stripping one trailing newline: `result.stdout.replace("\r\n", "\n").removesuffix("\n") == expected.replace("\r\n", "\n").removesuffix("\n")`, and add a test with a multi-line CRLF `expected` value.

4. **minor** — `src/fixpoint/tracer.py:60-62`
   - **What is wrong:** `os.killpg(proc.pid, signal.SIGKILL)` is not guarded against `ProcessLookupError`.
   - **Concrete failure scenario:** If a subprocess exits right as `communicate()` times out, `ProcessLookupError` escapes `trace()` instead of returning `status="timeout"`.
   - **Suggested fix:** Wrap `os.killpg(...)` in `try ... except ProcessLookupError: pass`.

5. **minor** — `src/fixpoint/_trace_gdb.py:101-106`
   - **What is wrong:** Consecutive-stop merging uses `key = (frame.name(), location.line)` without distinguishing stack frames.
   - **Concrete failure scenario:** If a recursive function returns to a higher PC on the same source line as the recursive call, `previous == key` and `frame.pc() > last_pc` merges the caller frame's continuation with the callee frame.
   - **Suggested fix:** Include a frame identifier such as `int(gdb.parse_and_eval("$sp"))` in `key`.

6. **minor** — `tests/test_tracer.py:93-104` and `tests/test_tracer.py:135-136`
   - **What is wrong:** Signal-terminated runs (`_trace_gdb.py:84-86`, `tracer.py:125-127`) are untested, and `test_codenet_style_missing_includes_compile` duplicates the module-level `pytestmark` `gdb` skip guard from line 15.
   - **Concrete failure scenario:** A regression in GDB `SignalEvent` handling or negative signal `exit_code` reporting would not fail `pytest`.
   - **Suggested fix:** Add a crash test (e.g., `SIGSEGV` or `SIGFPE`) checking `status == "runtime_error"` and negative `exit_code`, and remove the redundant skip check at lines 135-136.
