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

This record asked for the probe on the 80 GB card, where `tf32` may have fit, so `tf32`'s speed was not measured. The
rule is applied as written, since its out-of-memory clause names no card. Measuring `tf32` on the 80 GB card could
only change the mode if `tf32` came under 7.65 h (4.59 h / 0.6). Even then, a `tf32` run on that card would cost more
units than a `bf16` run on the 40 GB card unless it took under 3.4 h, faster than `bf16` itself (13.1 units/h
against 9.59). The instalments are sized for `bf16` on the 40 GB
card: 12 runs at about 48 units, about 580 units over three grants.
