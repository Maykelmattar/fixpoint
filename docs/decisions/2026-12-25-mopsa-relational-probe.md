# MOPSA relational invariants: probe on 200 programs

## Context

The owner asked on 2026-12-24 to add MOPSA's relational facts (such as `i < n`) as a candidate for the second encoder
version, to be measured on a sample before deciding (`agent-tasks/encoder-pairwise.md`). E2 uses MOPSA only for
runtime-error proofs. Its value facts are Eva's intervals, one variable at a time. A relation links two or more
variables, which intervals cannot express.

## Method

`scripts/p3/mopsa_relational_probe.py` sampled 200 programs (seed 0) from those with Phase 2 facts and a sound
Phase 2 MOPSA run.

- **Instrumentation.**
  - Clang 18's AST finds each `for`, `while` and `do` whose body is a block in the program's own file.
  - `{ void _mopsa_print(void); _mopsa_print(); }` is inserted right after the body's `{`, on the same line, so line
    numbers do not move.
  - A loop whose body is a single statement without braces is not instrumented. The probe does not count those loops.
- **Analysis.**
  - MOPSA 1.2 runs with `c/cell-pack-rel-itv.json`: linear relations within each function's variables, plus
    intervals.
  - It prints its state at each instrumented point once per abstract iteration and calling context.
  - The unpacked `c/cell-rel-itv.json` was tried first: one program that only calls `scanf` ran for over 60 s at
    full CPU, against 0.3 s packed.
- **Which relations are kept.**
  - **Holds:** a relation counts only when every non-bottom state printed at that loop implies it (z3, over the
    reals). Together the prints cover every iteration and calling context: MOPSA prints the unrolled first iteration
    apart from its stable invariant, and each context apart. So a kept relation holds at every visit.
    - This is needed: a single print is not the invariant. The last state printed at a loop can hold a relation an
      earlier iteration breaks. A review found `9i + 2c ≤ 163` in an intermediate state of p02496/s208191593, false at
      i = 0, c = 'S'; the rule drops it.
    - Prints of intermediate iterations can only drop relations, never add one.
  - **New:** the intervals of the last printed state do not imply the relation.
  - **Beyond guard:** not every variable it links appears in the header of the loop or of an enclosing loop. A
    header is a `for`'s three parts, or a `while`'s or `do`'s condition, and its variables include function
    parameters. Relations among header variables mostly restate the guard (`n ≥ i + 1` for `i < n`), which the
    source already shows.
  - Only relations between two or more program variables count, not auxiliary cells such as `offset(p)`. A run
    with any MOPSA assumption would count as unsound and give no relations.

## Results

Outputs are in `data/p3/mopsa-rel-probe/` (not committed) and in `mopsa-rel-probe.summary.json`. Review fixed two
parser bugs before these numbers: function parameters were missing from the header variables, and an interval MOPSA
wraps onto a second line was dropped.

| measure | value |
|---|---:|
| sound runs | 200 of 200 |
| time per program, MOPSA only | median 0.36 s, mean 0.44 s, max 3.0 s (an earlier run of the same sample: mean 0.67 s) |
| loops instrumented and reached | 402 |
| loops with a new relation | 237 (59.0%) |
| loops with a relation beyond the guards | 67 (16.7%) |
| programs with a relation beyond the guards | 44 of 200 |
| relations kept / new / beyond the guards | 365 / 363 / 91 |

Most new relations restate a loop guard. The 75 distinct relations beyond the guards (counted once per program)
include:
- **Counters tied to the loop index:** `i ≥ count`, `i = cnt`, `count = i + 1`, `j ≤ i + 1`. These are the facts a
  relational domain adds. Intervals give `count` and `i` separate ranges, not their link.
- **Equalities between variables:** 16 of the 75, such as `v = x` and `newleft = left`. Some are counters too
  (`i = cnt`), and 3 are `x = x` once locations are stripped: two variables with the same name, such as a shadowed
  variable.
- **Convex-hull facets:** 10 of the 75 have a coefficient above 1, such as `2c ≥ 3i + 127` and `j + 3001i ≥ ans`.
  They are true (checked by hand on p02496/s208191593: they hold for all four (i, c) pairs), but they are an artifact
  of the hull rather than a fact a reader would state.

Two relations were checked by hand against their source:
- p03146/s501146232: `i = count` at the outer loop, and `count = i + 1` and `count ≥ j + 1` in the inner loop. All
  three are exact.
- p02496/s208191593: the hull facets above.

## Decision

MOPSA's relations stay a candidate for the second encoder version, decided when that version's families are
registered, together with `dependencies` and `pointer_targets`. If it is taken:
- **Label:** relations beyond the guards, at loop heads, as a pairwise variable–variable objective (linked or not,
  with the relation's kind as a class: `=`, `≤`, `≥`). Hull facets with a coefficient above 1 are left out.
- **Cost:** a mean of 0.44–0.67 s of MOPSA per program, plus about 20% for clang and z3. That is about 6–9 h for
  121,192 programs on 3 jobs, about twice the dependence plugin's 3.5 h (`docs/decisions/2026-12-24-pdg-probe.md`,
  from its mean with Eva).
- **Signal:** sparse. 16.7% of loops and 22% of programs (44 of 200) get a relation beyond the guards. The dependence
  plugin gives 58.5% of lines a data dependence, about 3.5 times as dense, and 67 loops here stand against about 1,500
  lines there. On its own it is a weak family.

Open questions for the label definition:
- Whether "new" should be measured against Eva's intervals, which E2's value facts already use, instead of MOPSA's own.
- Whether loops without braces are worth instrumenting, since the probe skips them.
