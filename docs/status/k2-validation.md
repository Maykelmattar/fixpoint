# K2 validation: the gdb tracer on 100 CodeNet programs (2026-12-19)

**Result: K2 passes.** In every one of the 100 sampled programs that ran to the end, the trace matches what the program
does outside gdb. The only losses are executions longer than the step cap.

## Setup

- Data: `Project_CodeNet.tar.gz` (8,343,137,473 bytes, sha256 `7e96620307f874269a62cc0225f2a5a13d2de2b3c368cf61319c87ec276620fb`).
  The README of IBM's Project_CodeNet repository links it on IBM Cloud Object Storage; the old dax-cdn address no longer
  resolves. Only metadata and C submissions were extracted: 3,366 problems, 754,058 files. The data lives outside the
  repository and is not committed.
- Inputs: TRACED's `tracer/all_input_output.json` (3,999 problems), first sample pair.
- Command, run locally with GCC 15.2 and gdb 17.1 (`ptrace_scope=1`):
  `scripts/trace/validate.py --codenet <extract>/Project_CodeNet --inputs code-bench/third_party/TRACED_ICSE_24/tracer/all_input_output.json -n 100 --seed 0`
  It ran in 2 min 21 s. The full summary is in `docs/status/k2-validation.json`.

## Outcomes

| Status | Count | Cause |
| --- | --- | --- |
| traced_ok | 81 | Median 54 steps |
| output_mismatch | 8 | All 8 print the same output when built identically and run natively. Six are judge-equivalent answers: float format or precision (p00370, p02291, p02705, p01730), a trailing space (p02954), a construction problem with many valid outputs (p03402). Two come from TRACED's sample file: p01643's "input" is the placeholder `n k\na`, and p00505's sample gives a different answer natively too |
| timeout | 10 | Every one finishes natively in under 0.03 s. Three hit the 10,000-step cap. Seven ran out of the 10 s budget first, because each gdb stop costs about 1 to 30 ms. With 60 s, six of those seven reach the step cap and one (p00717, 840 steps) completes |
| runtime_error | 1 | p03334 segfaults natively too: its stack use exceeds the default 8 MB limit |
| compile_fail | 0 | `-fpermissive` accepts CodeNet's missing includes |

## Consequences for M1 and M2

- **Fidelity.** No case was found where the trace disagrees with native execution.
- **Output matching** needs the judges' rules for TRACED-style labels: float tolerance and trailing whitespace. Only
  checking against our own native run is exact. Problems with many valid outputs, or with placeholder samples, cannot
  be checked against the sample output at all.
- **Long executions** (about 10% here) are dropped by the 10,000-step cap. TRACED's maximum length of 1,024 tokens
  only ever shows a prefix of a trace. Before regenerating execution-estimation data in M1, decide whether to keep
  truncated traces, recording the truncation, instead of dropping them. Raise the wall-clock budget to about 60 s so
  the step cap, not gdb's speed, decides.
- **Single-line loops** (`docs/decisions/2026-12-19-k2-tracer.md`) did not appear among the 19 failures; how often they
  occur among the 81 successes is not measured.
