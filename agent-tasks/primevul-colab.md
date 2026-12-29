---
id: primevul-colab
title: "E2's PrimeVul runs on a Colab A100: notebook, job and probe"
milestone: M3
plan_sections: ["Phase 3: Training objectives and recipe"]
experiments: [E2]
agent: claude
risk: medium
status: in_progress
blocked_reason: ""
created: 2026-12-24
done: ""
---
# Goal
Run E2's 12 PrimeVul fine-tuning runs on a Colab A100 (`docs/decisions/2026-12-24-primevul-colab.md`): 4 arms × 3
seeds, using the authors' recipe as `code-bench/benchmarks/primevul/run.sh` has it. A probe comes first, and the owner
sees its unit price before any real run.

# Change
- **`train.py --probe-steps N`** (default 0, so the registered recipe is unchanged).
  - It times N training steps (the first 10 are warm-up) and one validation pass.
  - It records the GPU memory peak.
  - It projects the full run: its steps, an evaluation every 1,000 steps and at each epoch's end, and the test
    and paired predictions.
  - It writes `probe-<precision>.json` and stops, with no test predictions.
- **`scripts/colab/primevul_job.sh`:** clones the repository at a pinned commit and sets up the `traced` env. It
  fetches PrimeVul (sizes and SHA-256 checked), then runs the probe or `run.sh`. It refuses seeds outside E2's.
- **`notebooks/colab_primevul.ipynb`:** for `fixpoint` and `mlm`, it downloads the selected pretraining kernel's
  output and checks its sha256 against `select_lr.py`'s. Results (no weights) become the private Kaggle dataset
  `fixpoint-primevul-<arm>-seed<seed>`, or `fixpoint-primevul-probe`. Each holds `provenance.txt`: the commit,
  model and seed, plus the checkpoint's sha256 for fixpoint and mlm, whose kernel is in `checkpoint.txt`.

# Steps
1. Probe (`PROBE = True`, `MODEL = "unixcoder"`, on an A100). Pass: status 0, which means 200 steps and a validation
   pass fit the card. Every batch is padded to 512 tokens, so every step has the same shape.
2. Claude prices the 12 runs as (`projected_hours` + the job's setup time from its timestamps) × the A100's units per
   hour × 12, and the owner decides.
3. The real runs: `unixcoder` and `traced` at 123456, 42 and 43, then `fixpoint` and `mlm` after the selection.

# Progress
- 2026-12-25: first probe on an A100-SXM4-80GB at ed60c27 (fp32, UniXcoder, seed 123456).
  - Memory: 41.4 GiB peak allocated, 45.4 GiB reserved.
  - Speed: 1.392 s per step and 196.6 s per validation pass, about 13.3 h per run.
  - Cost: far beyond the included units, so the owner chose lower precision and three instalments
    (`docs/decisions/2026-12-25-primevul-precision.md`).
  - Next: a second probe measures `tf32` and `bf16`.
- 2026-12-25: second probe at 717422e on an A100-SXM4-40GB (UniXcoder, seed 123456).
  - `tf32` ran out of GPU memory: 37.5 GiB allocated of 39.5 GiB.
  - `bf16`: 31.0 GiB peak allocated, 34.8 GiB reserved; 0.465 s per step and 79.6 s per validation pass, 4.59 h
    projected per run.
  - Mode: `bf16` for all 12 runs, by the record's rule (`tf32` ran out of memory in the probe). It fits the 40 GB
    card, the cheaper one.
  - Price per run on the 40 GB card: about (4.59 h + about 0.4 h setup) x 9.59 units/h, so about 48 units. Seed
    123456's `unixcoder` and `traced` runs, about 96 units, fit the 2026-12-25 balance (189 before the probe).
    Of that seed's four runs, three fit the balance; the fourth waits for the 2027-01-04 grant.
- 2026-12-26: seed 123456's `unixcoder` and `traced` runs are done. Both ran at 717422e in bf16, on the owner's Colab
  A100. Their results (no weights) are in the private Kaggle datasets `fixpoint-primevul-unixcoder-seed123456` and
  `fixpoint-primevul-traced-seed123456`.
  - Both have all 25,911 test predictions, and both have the same 564 test pairs (`selected_pairs.json` is
    byte-identical).

  | Arm | F1 | VD-S | Acc | P-C | P-V | P-B | P-R |
  |---|---|---|---|---|---|---|---|
  | `unixcoder` | 19.70 | 90.22 | 96.85 | 1.24 (7 pairs) | 10.28 | 87.59 | 0.89 |
  | `traced` | 19.11 | 90.50 | 96.90 | 1.77 (10 pairs) | 9.40 | 87.77 | 1.06 |
  | UniXcoder, PrimeVul paper | 21.43 | | | 1.60 | | | |

  - These results are exploratory, as `docs/decisions/2026-12-25-primevul-precision.md` (rule 7) requires: bf16
    differs from the authors' precision.
  - `unixcoder` is 1.7 F1 below the paper's figure, from a single seed. Its P-C is 7 pairs, against about 9 (1.60% of
    564) in the paper.
  - With one seed per arm the spread is unknown, so no comparison is drawn before seeds 42 and 43.
  - Next:
    - Seed 123456's `fixpoint` run, once `fixpoint-p3-fixpoint-5em5` finishes and `select_lr.py` picks `fixpoint`'s
      rate. The rule is per arm (`docs/preregistration/E2.md`, selection rule), so it does not wait for `mlm`.
    - `mlm`'s run, the seed's fourth, waits for both its rate (the `mlm` 5e-5 pretraining run, after Kaggle's
      2027-01-02 reset) and the 2027-01-04 units grant.
    - Seed 42 comes after the 2027-01-04 grant, and seed 43 after the grant after that.
- 2026-12-27: `scripts/p3/compare.py` gains PrimeVul's two tests: `primevul_f1` (F1 over the test functions) and
  `primevul_pc` (P-C over the paired test's pairs, each validated and oriented by the authors' `score.py`). Pass
  `--family 1`, because PrimeVul has its own unadjusted test. Its point estimates for seed 123456's `traced` and
  `unixcoder` runs equal their `score.json` (F1 19.11 and 19.70, P-C 1.77 and 1.24). No comparison is drawn
  before seeds 42 and 43.
- 2026-12-27: **seed 123456's `fixpoint` run done** (Colab A100, bf16, private Kaggle dataset
  `fixpoint-primevul-fixpoint-seed123456`, outputs in `data/p3/primevul/fixpoint-seed123456`, not committed).
  - Provenance: rev 717422e, seed 123456, bf16, kernel `fixpoint-p3-fixpoint-5em5`, checkpoint sha256
    `f5b273030632d0dc31cbf1387d01be756d433feeee2c4285a0e8e6a7d11ae226` (the rate `select_lr.py` chose).
  - All 25,911 test predictions and 564 pairs; `selected_pairs.json` is byte-identical to `traced`'s and `unixcoder`'s.
  - `train.log`: only the pretraining heads (`lm_head`, `line_cls`, `abs_value_cls`, `value_type_cls`, `var_type_cls`)
    are unused, and only `classifier.*` is newly initialized, so the whole encoder was loaded.

  | Arm | F1 | VD-S | Acc | Precision | Recall | P-C | P-V | P-B | P-R |
  |---|---|---|---|---|---|---|---|---|---|
  | `fixpoint` | 20.95 | 87.77 | 97.06 | 37.55 | 14.53 | 1.42 (8 pairs) | 11.35 | 86.17 | 1.06 |
  | `unixcoder` | 19.70 | 90.22 | 96.85 | 31.25 | 14.39 | 1.24 (7 pairs) | 10.28 | 87.59 | 0.89 |
  | `traced` | 19.11 | 90.50 | 96.90 | 31.77 | 13.67 | 1.77 (10 pairs) | 9.40 | 87.77 | 1.06 |

  - `scripts/p3/compare.py --family 1`, exploratory with one seed per arm (paired bootstrap, 10,000 resamples):
    - F1, `fixpoint` against `unixcoder`: Δ +1.25, 95% CI [−1.42, 3.84], p 0.357; against `traced`: Δ +1.84,
      [−0.97, 4.70], p 0.196.
    - P-C, against `unixcoder`: Δ +0.18, [−0.53, 1.06], p 0.819; against `traced`: Δ −0.35, [−1.42, 0.53], p 0.601.
  - McNemar on each item's correctness (reported, not used in decisions, `docs/preregistration/E2.md`; one seed):
    - F1's functions, against `unixcoder`: `fixpoint` only right on 151, `unixcoder` only on 98, p 0.00094; against
      `traced`: 148 and 106, p 0.00996.
    - P-C's pairs, against `unixcoder`: 3 and 2, p 1.0; against `traced`: 3 and 5, p 0.727.
  - No bootstrap difference is significant. McNemar on F1's functions is below 0.05 against both baselines, but it
    tests per-function correctness (accuracy), not F1, ignores the spread across seeds, and is not a decision test.
  - These results are exploratory, as `docs/decisions/2026-12-25-primevul-precision.md` (rule 7) requires (bf16), and
    with one seed the spread across seeds is unknown, so no comparison is drawn before seeds 42 and 43. `mlm`'s run, the seed's fourth, still waits for its rate and the 2027-01-04 grant.
- 2026-12-29: **Colab balance 8.08 units** (the owner's Resources panel, no session running); Colab refused a GPU
  that day ("usage limits"). On 2026-12-25 it was 189 before the second probe. The probe and seed 123456's three runs used
  about 181 units. Taking about 5 for the probe ("about 184 left after the probe", `docs/decisions/2026-12-25-primevul-precision.md`),
  a run costs about 58 to 59 units in practice, not the 48 priced. That is inferred from the balance, not measured per
  run; it assumes no other Colab use and covers setup and the card each run got. Revised schedule, at about 59 units a run and three runs per grant:
  - 2027-01-04 grant (about 208 available): `mlm` at seed 123456, then two of seed 42's four runs.
  - 2027-02-04 grant: seed 42's other two runs and one of seed 43's.
  - 2027-03-04 grant: seed 43's other three runs.
  - The remaining 9 runs, about 530 units, end with the March grant, one grant later than planned. After each
    grant's three runs about 31, 54 and 77 units remain. So the LLM pilot (`notebooks/colab_llm_pilot.ipynb`, about
    10 to 13 units, estimated) fits after January's runs without delaying any PrimeVul run.
