# Encoder pretraining data (Fixpoint-UniXcoder, Phase 3)

`scripts/p3/encoder_data.py` writes the Fixpoint-UniXcoder pretraining data from the Phase 2 facts. It uses the
format of TRACED's `run_pretrain_traced.py`, so the trainer can follow TRACED's recipe and change only the signal
(Phase 3: "differences come from the signal, not from the recipe").

## Format

TRACED's format is followed exactly:
- `src_seq` is the code, one space between C tokens, with comments dropped and whitespace inside literals
  deleted (`"Server has %d"` becomes `"Serverhas%d"`). That is how TRACED's fine-tuning data (Devign, ReVeal, D2A)
  is written, and TRACED's README asks for the same preprocessing in pretraining and fine-tuning. Each word then maps to the RoBERTa tokens that follow one `Ġ`.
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
| `rte_seq` | - | runtime checks of the line: PROVED (Eva valid, or MOPSA safe for every check of the kind, for the kinds of `tasks.MOPSA_PROVES`) or MAY_FAIL |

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

## Full corpus (built 2026-12-24)

`scripts/p3/encoder_data.py` on the Phase 2 programs, Eva facts and MOPSA checks. The MOPSA proofs follow PR #45
(`docs/decisions/2026-12-24-mopsa-second-analyzer.md`): only sound runs, only lines that hold whole statements, and
only the kinds of `tasks.MOPSA_PROVES`. The data is the private Kaggle dataset `fixpoint-p3-encoder`, version 2.

| | train | valid |
|---|---:|---:|
| programs written | 111,672 | 5,354 |
| kept by TRACED's filter (each of its three sequences has two or more distinct labels) | 106,732 | 5,048 |
| words per kept program, median / p90 / p99 | 139 / 394 / 1,371 | 133 / 331 / 970 |

So 1,190 steps of 1,024 examples are about 11.4 epochs of the kept training programs. Programs longer than 1,024
tokens are cut, as in TRACED.

Labels over both splits, in words (`card.json`):

| head | labels |
|---|---|
| `var_type_seq` | basic_type 2,339,250, pointer 187,528, array 7,122 |
| `value_type_seq` | int 2,314,048, double 86,677, char 60,710, void 10,933, float 10,352, bool 1,531 |
| `abstract_value_seq` | UNBOUNDED 635,930, NON_NEGATIVE 550,612, POSITIVE 242,603, BOTH_SIGNS 185,091, NOT_NULL 172,293, ZERO 31,051, UNKNOWN 19,494, CONSTANT 15,623, ALPHA 2,494, NOT_ALPHA 2,056, NON_POSITIVE 1,670, NEGATIVE 1,563, NOT_REACHED 1,221, FALSE 178, TRUE 165 |
| `reach_seq` | REACHABLE 560,096, UNREACHABLE 1,487 |
| `branch_seq` | BOTH 394,006, ONLY_TRUE 1,576, ONLY_FALSE 678 |
| `rte_seq` | MAY_FAIL 311,685, PROVED 294,439 |

As on the sample, `reach_seq` (99.7% REACHABLE) and `branch_seq` (99.4% BOTH) are one-sided, which the class weights
below address. `rte_seq` is balanced. NULL never occurs. Eva prints a pointer that can only be null as `p ∈ {0}`,
which parses as an integer set, so it gets ZERO.

## Decided

On 2026-12-23 the project owner accepted:
- the quantized categories above, including the added categories and the dropped magnitude split;
- 117,026 programs as the matched size for the head-to-head (fairness rule 6).

## Class imbalance of the line heads

On the sample, the line heads stay one-sided after the rules: REACHABLE is 99.9% and BOTH is 99%. Without
weights, a head can be nearly always right while learning nothing about the rare classes, which are the facts that
matter (dead code, impossible branches). Full inverse-frequency weights, about 1000x, make training unstable.

Decision, delegated by the project owner on 2026-12-23: `scripts/p3/pretrain.py` weights the classes of the three
line heads by 1/sqrt(frequency) in the training data, normalized to mean 1 (`--line_class_weights inverse_sqrt`,
the default). TRACED's three heads keep TRACED's unweighted loss. To be fixed in the E2/E3 pre-registration.

## The MLM control (UniXcoder + MLM)

The control arm of E2 is the same script on the same files, with every non-MLM loss weight at 0:
`--var_type_weight 0 --value_type_weight 0 --abs_value_weight 0 --reach_weight 0 --branch_weight 0 --rte_weight 0`.
It sees the same code, packing, steps and schedule. The heads stay in the model, but nothing trains them, and
fine-tuning drops them.

## The training loop is TRACED's, quirks included

`scripts/p3/pretrain.py` runs TRACED's `main()` as it is. K5 (note 3) found that this loop also steps the
optimizer at micro-step 0 and at the last micro-step of an epoch, on a partial accumulation. K5 advised Fixpoint's
own trainer not to copy that. With the loop reused, both Fixpoint arms (static facts and MLM) inherit it, exactly
as TRACED had it. The effect is a few updates per epoch on part of a batch, with the loss scaled by 1/64. We keep
it, because matching TRACED's recipe is the point of Phase 3.

## Budget: K5's

The budget follows K5 (decision of 2026-12-19), not TRACED's packed count:
- one program per sequence (`pretrain.py` packs only with `--pack`);
- 1,190 optimizer steps at effective batch 1,024, max length 1,024;
- the learning rate picked from {2e-5, 5e-5} by a validation rule fixed in the pre-registration.

`scripts/kaggle/pretrain_job.sh` runs one arm at one rate in one Kaggle session: 4 per device x 2 T4 x 128
accumulation, the same layout for every arm. That is half of TRACED's per-device 8: a batch padded to 1,024 tokens
at 8 needs about 16 GB, more than a T4 has. K5 allows any layout that gives 1,024. `PROBE=1` measures the peak
memory and the speed before the first run. The full training log is kept in the run's output (`train.log`).

The job does not resume, because TRACED's step resume miscounts under accumulation and its epoch resume restarts the
step count. A cut run is rerun from the start.

**Measured on a free T4** (single GPU, every program 1,024 tokens): peak memory 9.4 GB of 14.6 GB, 0.475 s per
micro-batch of 4. A run makes about 152,000 micro-batches per GPU.

**Gradient sync.** TRACED's loop syncs the two GPUs' gradients on every micro-batch: it has no `no_sync`, so DDP
all-reduces about 500 MB each time. `pretrain.py` syncs only on the micro-batches where TRACED's loop then steps the
optimizer (`SyncAtStepAccelerator`). Gradients add up locally in between and are averaged at the sync, so the
updates are the same up to floating-point rounding. Only the communication changes, and it changes the same way for
every arm.

A CPU test on Kaggle (24 programs, 2 steps, `inverse_sqrt`) ran TRACED's environment end to end:
- all seven losses are finite;
- the saved model reloads with its seven heads.

UniXcoder's checkpoint has no MLM head, so that head starts random, as it did for TRACED.

## Not yet

- Pointer targets and dependencies as pairwise token objectives (Phase 3 lists them).
- A GPU run of the trainer at the matched budget: 1,190 steps at effective batch 1,024 and max length 1,024 (K5).
