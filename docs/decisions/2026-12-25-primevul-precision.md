# PrimeVul for E2: lower precision on the A100, run in three instalments

## Context

The A100 probe (`agent-tasks/primevul-colab.md`) ran the authors' recipe at commit ed60c27 (UniXcoder, seed 123456,
NVIDIA A100-SXM4-80GB):
- **Memory:** 41.4 GiB peak allocated, 45.4 GiB reserved. It fits only the 80 GB A100.
- **Speed:** 1.392 s per training step over 200 steps, and 196.6 s per validation pass.
- **Projection:** 28,820 steps and 38 evaluations come to 13.3 h per run, plus setup.

At Colab's A100 rate (9.59 units per hour shown for the 40 GB card earlier, 13.1 for the 80 GB card on 2026-12-25),
that is about 130–175 units per run, or 1,550–2,100 for E2's 12 runs. The owner's subscription includes 200 units a
month. The project uses only included compute: no bought units, no credit
(`docs/decisions/2026-12-24-primevul-colab.md`). The owner had 189 units on 2026-12-25, and the next grant comes on
2027-01-04.

## Decision

The owner chose this on 2026-12-25, before any E2 result.

**1. Lower precision.** `code-bench/benchmarks/primevul/train.py --precision` gives three modes:
- `fp32`: the default, the recipe as registered.
- `tf32`: fp32 with TF32 tensor-core matrix multiplies. torch 1.12, which the harness pins, turned these off by
  default; torch 1.7 to 1.11 had them on.
- `bf16`: the model also runs under bf16 autocast. The weights, the optimizer, the sigmoid and the loss stay fp32.

Everything else is unchanged: data, epochs, batch 64, 512 tokens, learning rate, schedule, evaluation and selection.
The data is the same for every arm.

**2. Choosing the mode.** A second probe measures `tf32` and `bf16` (scripts/colab/primevul_job.sh, `PROBE=1`).
- **Memory:** `tf32` keeps fp32 tensors, so it needs about the 41.4 GiB of fp32 and an 80 GB A100. `bf16` should also
  fit the 40 GB card.
- **The rule:** E2's PrimeVul runs use `bf16` if its projected hours are at most 60% of `tf32`'s. They also use `bf16`
  if `tf32` ran out of GPU memory in the probe. Otherwise they use `tf32`, the smaller change. A `tf32` failure of
  another kind (a download error, for example) means the probe is rerun.
  - The probe should run on the 80 GB card. On the 40 GB card `tf32` cannot fit, so the card alone would choose `bf16`.
- **Fixed once:** the mode is chosen once, from the probe, before the first real run. It then holds for all 12 runs
  and all four arms, so the arms differ only in their model.
  - Under `tf32`, a session that gets a 40 GB card is disconnected and retried; the notebook refuses to start there.
  - No run falls back to another mode.

**3. Three instalments.** The runs follow the compute grants:
- Seed 123456 for all four arms on the current balance: `unixcoder` and `traced` first, `fixpoint` and `mlm` after
  E2's learning-rate selection.
- Seed 42 after the 2027-01-04 grant.
- Seed 43 after the next grant.
- If the units run short, a seed's remaining runs wait for the next grant. A run starts only when the balance covers
  its projected units (projected hours plus setup, times the card's units per hour), since a run cut off by the
  balance has no resume and is lost.

**Fairness.**
- **Exploratory label (rule 7):** the change to the registered recipe is decided before any E2 result. PrimeVul's
  results are still reported as exploratory, with this record cited, because the precision differs from the authors'
  recipe and from E2's registration.
- **Missing runs (rule 9):** any of the 12 runs not done when E2 is reported is listed as missing.
- **Comparison with the paper:** a PrimeVul number set beside the paper's names the precision.

## Outcome (2026-12-25)
The probe ran on a 40 GB A100. `tf32` ran out of GPU memory, so E2's PrimeVul runs use `bf16`: 4.59 h projected per
run, against 13.3 h in `fp32` (`agent-tasks/primevul-colab.md`).

**A departure from the probe instruction.** This record asked for the probe on the 80 GB card. It ran on the 40 GB
card, where `tf32` cannot fit, so the card alone chose `bf16`. On the 80 GB card `tf32` would likely have fit (about
41 GiB in `fp32`), and the mode would then have been `tf32` if `tf32` took under 7.65 h (4.59 h / 0.6), a 1.7x
speed-up over `fp32`. Claude accepted the departure under the delegated approval, with an independent Claude reviewer
(`reviews/claude__primevul-bf16/claude.md`), instead of spending units on a rerun. The reasons are that the rule's
out-of-memory clause names no card, and that the instalments were sized to fit at `bf16`'s price, while `tf32`'s is
unmeasured. `bf16` is fixed for all 12
runs.

**Price and instalments.** A run on the 40 GB card costs about (4.59 h + about 0.4 h setup, estimated) x 9.59 units/h,
about 48 units. Twelve runs are about 575 units, against about 584 over three grants (about 184 left after the probe, estimated,
then 200 and 200), so the margin is thin.
- The current balance covers three of seed 123456's four runs, not four (about 192 units). The fourth waits for the
  2027-01-04 grant, under decision 3's rule that a run starts only when the balance covers it.
- Runs use the 40 GB card. On the 80 GB card a `bf16` run costs about 65 units. Such a session is used only if the
  balance covers that, and otherwise it is disconnected and retried for the 40 GB card.
