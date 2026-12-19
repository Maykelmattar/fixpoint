# K2 validation: the gdb tracer on 100 CodeNet programs (2026-12-19)

**Result:** 99 of the 100 sampled programs give a usable trace, above the task's 90% target.
- 89 are complete (81 `traced_ok` and 8 `output_mismatch`). Each prints the same stdout, with the same exit status,
  as the same build run natively.
- 10 are `truncated`: they run past the 10,000-step cap and keep their first 10,000 steps (human decision,
  2026-12-19).
- 1 program also crashes natively.

What was checked:
- **Output and exit status** against a native run.
- **Line coverage of loops** against gcov.

Variable values were not compared against an independent tracer.

## Setup

- **Data:** `Project_CodeNet.tar.gz` (8,343,137,473 bytes, sha256
  `7e96620307f874269a62cc0225f2a5a13d2de2b3c368cf61319c87ec276620fb`).
  - The README of IBM's Project_CodeNet repository links it on IBM Cloud Object Storage. The old dax-cdn address no
    longer resolves.
  - Only metadata and C submissions were extracted: 3,366 problems, 754,058 files.
  - The data lives outside the repository and is not committed.
- **Inputs:** TRACED's `tracer/all_input_output.json` (3,999 problems), first sample pair.
- **Tracer:** the version after PR 20, which reads every DWARF line row, with step-capped runs kept as `truncated`. Run locally with GCC 15.2 and gdb 17.1.
- **Command:** `scripts/trace/validate.py --codenet <extract>/Project_CodeNet --inputs code-bench/third_party/TRACED_ICSE_24/tracer/all_input_output.json -n 100 --seed 0 --timeout 60`.
  The summary is in `docs/status/k2-validation.json`.

## Outcomes (60 s budget per program)

| Status | Count | Cause |
| --- | --- | --- |
| traced_ok | 81 | |
| output_mismatch | 8 | Same stdout as the identical build run natively. Four are float format or precision (p00370, p02291, p02705, p01730); one is a trailing space (p02954); one is a construction problem with many valid outputs (p03402). Two come from TRACED's sample file: p01643's "input" is the placeholder `n k\na`, and p00505 prints the same (different) answer natively too |
| truncated | 10 | Each reaches the 10,000-step cap and keeps those steps; each finishes natively in under 0.03 s |
| timeout | 0 | |
| runtime_error | 1 | p03334 segfaults natively too: its stack use exceeds the default 8 MB limit |
| compile_fail | 0 | `-fpermissive` accepts CodeNet's missing includes |

With the earlier 10 s default, the budget (13 timeouts), not the step cap, ended some runs: each gdb stop costs about
1 to 30 ms. The default is now 60 s, so the step cap decides.

## Loop coverage against gcov

For every completed trace, a line is under-recorded if gcov counts more evaluations of its condition than the trace
has visits to that line.
- Before PR 20, 30 of 89 completed traces under-recorded at least one line. GDB's line table keeps only the first
  address of consecutive rows for one line, which drops the back-edges of loops written on one line. Four programs
  written on a single line traced as one step.
- After PR 20 (every DWARF row is a breakpoint), 0 of 89 completed traces under-record a line (60 s run). The one
  remaining 1-step trace (p03817) is a two-line program with no loop.

## Consequences for M1 and M2

- **Output matching** for TRACED-style labels needs the judges' rules: float tolerance and trailing whitespace. Only
  checking against our own native run is exact. Problems with many valid outputs, or with placeholder samples, cannot
  be checked against the sample output at all.
- **Truncated traces** (10 of 100) have no exit code, output check or gcov branch coverage, so they cannot label a
  line as unexecuted. TRACED's 1,024-token inputs only show a prefix of a trace anyway.
