---
id: k2-tracer
title: K2 gdb-based C execution tracer, validated on CodeNet programs
milestone: M0
plan_sections: ["Before kickoff: K2", "Before kickoff: Results so far (K2 informed, K5)"]
experiments: [E1, E3, E9, E14]
agent: codex
risk: high
status: done
blocked_reason: ""
created: 2026-12-19
done: 2026-12-19
---
# Goal
Traces of C programs (values of variables per executed line, branch coverage) for the execution control, the
combined arm and TRACED's objectives on our corpus. TRACED used `gcc -O0 -g` builds traced with gdb; its tracer
(code-bench/third_party/TRACED_ICSE_24/tracer, marked work in progress) is the reference.

# Approach (simplest that works)
Prefer reusing or wrapping TRACED's 02_trace scripts if they run with the installed gcc and gdb 17; otherwise a
small gdb Python script that steps line by line in the program's own functions and records locals. Per-program
timeout and a step cap; stdin from the CodeNet input.

# Deliverables
1. `src/fixpoint/tracer.py` with `trace(source: Path, stdin: str, timeout: float) -> Trace` and a CLI; output JSON
   per run: lines executed in order, per-line variable values (TRACED's value categories), branch coverage, exit
   status, stdout, and whether stdout matched the expected output.
2. `scripts/trace/validate.py --codenet DIR --inputs code-bench/third_party/TRACED_ICSE_24/tracer/all_input_output.json -n 100 --seed 0`:
   samples problems with inputs, picks one accepted C submission each, traces it, writes a summary (traced ok,
   compile fail, timeout, runtime error, output mismatch) to stdout and `runs/k2/summary.json` (gitignored).
3. Tests with small C fixtures under tests/fixtures/tracer/ (loop, branch, function call, array, reading stdin):
   exact expected line order and values for at least the loop and branch cases. Skip tests if gdb is missing.
CodeNet itself is not on this machine yet; the validation run on 100 programs happens once the human has
downloaded it. Do not download anything.

# Acceptance
Tests pass; validate.py runs end to end on the fixtures directory laid out like CodeNet (add one tiny fake problem
fixture). Target for the later real run: at least 90% of sampled programs that compile produce a trace.
