---
id: p2-soundness
title: "Phase 2 / E1: soundness spot check and precision tracking of Eva facts on executed CodeNet programs"
milestone: M2
plan_sections: ["Phase 2: Static-fact data at scale", "Experiments"]
experiments: [E1]
agent: gemini
risk: high
status: done
blocked_reason: ""
created: 2026-12-22
done: 2026-12-22
---
# Goal
docs/PLAN.md Phase 2 quality controls 2 and 3 and experiment E1: on CodeNet programs that have test inputs, run them
and check that every observed value lies inside Eva's range and every executed line is marked reachable; a
violation is an analyzer configuration bug (machdep, libc stubs) to fix before training. Also measure how wide
Eva's ranges are compared with observed values. Exit gate: the check passes on at least 1,000 executed programs.
CodeNet's sample inputs and outputs are in `$CODENET/derived/input_output/data/<problem>/{input.txt,output.txt}`
(one sample per problem). Frama-C is not installed here yet: develop against facts files in the real
facts.jsonl format (src/fixpoint/facts.py, tests/test_extract.py, tests/fixtures/clamp.*) that tests construct
by hand.

# Work
1. `src/fixpoint/soundness.py`: given a C file, its facts.jsonl and an input, run it with the K2 tracer
   (src/fixpoint/tracer.py, same compile flags and step limit; truncated traces count as executed prefixes only)
   and compare:
   - values: every observed value of a variable at entry to a line against the Eva `value` fact for the same
     function, line, lvalue and `when: before` (see facts.py and values.py for the parsed range or set format;
     integers, floats, pointers and arrays as far as both sides represent them). Out of range = violation. State
     exactly which observations are not comparable and count them separately; never count them as passes.
   - reachability: every executed line must not be dead/unreachable in the facts (statement facts, Dead
     properties); executed functions must not be unreachable.
   - also check the program's output matches output.txt (skip comparisons for runs that do not, and count them).
   - precision: per compared value, Eva range width / observed range width over that program's run, plus the share
     of singleton Eva values; aggregate per family.
   Mind the snapshot semantics in docs/decisions/2026-12-19-k2-tracer.md (a line's own declarations, previous
   iteration values) so that a correct Eva fact is never reported as a violation.
2. `scripts/p2/soundness.py --manifest ... --facts-root ... --codenet ... --out ...`: parallel over programs,
   resumable, writes per-program results and `soundness.json` (programs executed, comparable values, violations
   with full context, non-comparable counts by reason, precision summary) and a short markdown report. Exit
   nonzero if any violation.
3. docs: what the check covers and does not, in docs/ (E1).

# Acceptance
- tests: gdb and gcc are present locally (skip if absent): a hand-written facts file for a small program where
  ranges hold passes; one where a range excludes an observed value is a violation; a line the facts call dead but
  that executes is a violation; a loop variable on a one-line loop and a declaration line do not produce false
  violations; non-comparable values are counted, not passed; precision ratio computed on a known example.
- ruff and the full pytest suite pass. Do not change tracer semantics or the facts format.
