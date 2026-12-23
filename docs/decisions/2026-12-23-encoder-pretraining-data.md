# Encoder pretraining data (Fixpoint-UniXcoder, Phase 3)

`scripts/p3/encoder_data.py` writes the Fixpoint-UniXcoder pretraining data from the Phase 2 facts. It uses the
format of TRACED's `run_pretrain_traced.py`, so the trainer can follow TRACED's recipe and change only the signal
(Phase 3: "differences come from the signal, not from the recipe").

## Format

TRACED's format is followed exactly:
- `src_seq` is the code, one space between C tokens, with comments dropped and whitespace inside literals
  replaced by `_`. Each word then maps to the RoBERTa tokens that follow one `Ġ`.
- Each label sequence holds one label per word, with `##` for no label.
- `entry_variables` comes before the code. It holds the program's input in TRACED and is empty here: static facts
  hold for every input.

| sequence | TRACED, from one trace | Fixpoint, from Eva (and MOPSA) |
|---|---|---|
| `var_type_seq` | basic, array or pointer | the same, from the lval's C type |
| `value_type_seq` | int, float, double, char, bool, void | the same, from the lval's C type |
| `abstract_value_seq` | the value seen in that execution, quantized | Eva's set of values over all executions, quantized |
| `reach_seq` | - | can the statement line ever run: REACHABLE or UNREACHABLE |
| `branch_seq` | - | feasible outcomes of the line's condition: BOTH, ONLY_TRUE, ONLY_FALSE or NEITHER |
| `rte_seq` | - | runtime checks of the line: PROVED (Eva valid, or MOPSA safe for every check of the kind) or MAY_FAIL |

The last three label the line's first token, or its second token when the first is `}`. TRACED gets coverage only
from a trace, never as a fact over all executions, so these three heads are what a static signal adds.

## Quantized values

TRACED's categories describe one value, while Eva gives a set. The set's category:

| Eva's set | category | TRACED's category |
|---|---|---|
| {0} | ZERO | ZERO |
| {c}, c ≠ 0 | CONSTANT | POSITIVE-* or NEGATIVE-*, by magnitude |
| all > 0 / all < 0 | POSITIVE / NEGATIVE | POSITIVE-VS/REG/VL, NEGATIVE-VS/REG/VL |
| [0, n] / [-n, 0] | NON_NEGATIVE / NON_POSITIVE | - |
| both signs, less than a whole type | BOTH_SIGNS | - |
| a whole integer type, a float bound at or past FLT_MAX, NaN or infinities | UNBOUNDED | UNKNOWN |
| char letters only / no letters | ALPHA / NOT_ALPHA | ALPHA / NOT_ALPHA |
| bool constant | TRUE / FALSE | TRUE / FALSE |
| pointer NULL only / never NULL / maybe NULL | NULL / NOT_NULL / UNKNOWN | NULL / NOT_NULL / - |
| variable on a line that never runs | NOT_REACHED | NOT_REACHED |

TRACED's magnitude split (very small, regular, very large) is dropped, because one set can span all three. An
uninitialized value gets no label.

## Only facts with a reason

A token gets a value, reachability, branch or runtime label only when the matching Phase 2 question has a reason to
be asked, under `fixpoint.meaning`, the same rules that select the tasks (PR #39). The other tokens get `##`. For
example, these get no label:
- the counter of a `for` at its own header;
- a named constant;
- a line that runs whenever an earlier line of its block runs.

Float and pointer values have no Phase 2 question family, so they go through the same rules as value questions of
their own. The variable kind and the value type label every occurrence that has a value fact, as in TRACED. On a
3,000-program sample, the rules cut `reach_seq` from 30,595 labels to 9,854 and leave the other heads mostly intact.

## Split and size

95 problems are held out for validation, as in TRACED, chosen with seed 0. The corpus has 117,026 programs over
2,457 problems. TRACED pretrained on 121,319 traces of 1,805 problems (K5), so the head-to-head is about 3.5% short
of fairness rule 6's matched size.

## Decided

On 2026-12-23 the project owner accepted:
- the quantized categories above, including the added categories and the dropped magnitude split;
- 117,026 programs as the matched size for the head-to-head (fairness rule 6).

## Still open

**Class imbalance.** On the sample, the line heads stay one-sided after the rules: REACHABLE is 99.9% and BOTH is
99%. The trainer needs class weights or a balanced sample for those heads, decided and pre-registered before
pretraining (fairness rule 7).

## Not yet

- Pointer targets and dependencies as pairwise token objectives (Phase 3 lists them).
- The trainer: TRACED's model with three more heads, its loss weights, and the budget of 1,190 steps at effective
  batch 1,024 (K5).
