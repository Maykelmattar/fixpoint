---
id: encoder-pairwise
title: "Second encoder version: the fact families E2 leaves out, and the PDBERT-style arm"
milestone: M3
plan_sections: ["Phase 3: Training objectives and recipe"]
experiments: [E2]
agent: claude
risk: medium
status: todo
blocked_reason: ""
created: 2026-12-24
done: ""
---
# Goal
Build the second encoder version (`docs/decisions/2026-12-24-pairwise-objectives-later.md`). It adds PLAN's four fact
families that E2 leaves out, plus one candidate the owner asked for:
- **`dependencies`:** statement-level control and data dependence from a program dependence graph (for example
  Frama-C's PDG plugin), as pairwise token objectives.
- **`pointer_targets`:** from Eva's `address` facts, as pairwise token objectives.
- **`local_safety`:** a WP + RTE run over the corpus (Phase 2 ran Eva only), then a label design, or a recorded reason
  to leave it out.
- **`loop_bound`:** a label design from the existing Loop plugin facts, or a recorded reason to leave it out.
- **Candidate, from the owner (2026-12-24):** MOPSA's relational invariants (for example `i < n`), measured on a sample
  before deciding.

The same dependence labels feed the PDBERT-style arm (`docs/decisions/2026-12-19-k1-pdbert-arm.md`).

# Acceptance
- Decisions record each family's tool and label definition, with coverage measured on a sample.
- The labels are built for the corpus, and coverage and class counts are recorded.
- A pairwise head and collator are added to `scripts/p3/pretrain.py`, with CPU tests.
- The second version and the PDBERT-style arm are registered before any of their runs.

# Progress
- 2026-12-24: dependence tool probed (`docs/decisions/2026-12-24-pdg-probe.md`). The new plugin
  `frama_c/pdg/fixpoint_pdg.ml` and `scripts/p3/pdg_probe.py` analysed 200 of 200 sampled programs, at a median 0.26 s each.
  58.5% of lines have a data dependence and 54.4% a control dependence. Two open problems remain for the label
  definition.
- 2026-12-25: MOPSA relational candidate probed (`docs/decisions/2026-12-25-mopsa-relational-probe.md`,
  `scripts/p3/mopsa_relational_probe.py`). 200 of 200 runs were sound, at a mean of 0.44–0.67 s each. 16.7% of the 402
  loops get a relation beyond the loop guards, such as `i = cnt` or `count = i + 1`. It stays a candidate, decided
  with the other second-version families.
- 2026-12-25: dependence problem 1 fixed (`docs/decisions/2026-12-24-pdg-probe.md`). The plugin's new `prog_data` drops
  the data dependencies through libc state, such as one `printf` on another through stdout: 593 of 3,548 line pairs
  on the 200 sampled programs, plus 16 spurious ones, at no measurable cost. Problem 2 is settled by counting line
  pairs once. Two problems stay open: implicit zero initialisers, and libc specs without `\from` on the destination.
- 2026-12-25: pointer targets probed from Phase 2's Eva `address` facts (`docs/decisions/2026-12-25-pointer-targets-probe.md`,
  `scripts/p3/pointer_targets_probe.py`), with no new analysis. Of 5,000 sampled programs, 291 (5.8%) have a
  non-trivial pointer-target fact (1,278 facts). 85% of them go through a parameter, such as a `qsort` comparator
  reading the caller's array. Facts whose pointer is assigned or allocated in view are trivial. Coverage is thin; decided with the
  other families after E2.
- 2026-12-25: `loop_bound` data checked (`docs/decisions/2026-12-25-loop-bound-type-bounds.md`). 15.5% of the CodeNet
  set's kept bounds came from an int's range (2147483646 for `i < n` with an unconstrained `n`), not from the
  program. The new `type_bound` rule in `fixpoint.meaning` drops them, leaving 18,319 bounds in 11,394 programs.
  The CodeNet question set is rebuilt before any use.
- 2026-12-26: `local_safety` cost and coverage measured (`docs/decisions/2026-12-26-wp-probe.md`). On 60 CodeNet
  programs, WP + RTE took a median of 78 s per program, about 300 times Eva's cost, so a corpus run would take about
  3 months. It gives at most about 6.5 tasks per program. About 2.6 per program are checks Eva proves and WP does not,
  either from context dependence or from WP's weakness; 105 of those 156 checks are in `main`. Recommendation: a
  1,000-program sample (about 19 h at 2 jobs) if the family joins after E2. The frozen eval set's `local_safety`
  answers for `2048` were checked against a fresh WP run: all 44 match.
- 2026-12-26: dependence problems 3 and 4 fixed (`docs/decisions/2026-12-24-pdg-probe.md`, PR 71). A read of a
  brace-initialised local's implicit zeros now depends on its declaration, through a call too (the callee's
  operational inputs), and `strcat`/`strncat` on the writes of their destination. Both only add pairs: +5 on the
  200 sampled programs; +2.2% `prog_data` pairs on 150 programs using the brace idiom (34 of them change) and +6.4%
  on the 8 calling `strcat`. No pair is lost. The remaining approximations come from Frama-C's libc specifications
  (merged summaries, `scanf("%s")`, `realloc`).
- 2026-12-26: pairwise head and collator added (PR 72): PDBERT's line pooling, ReLU MLP and bilinear scorer per kind
  (`ctrl`, `data` from `prog_data`), BCE over the pairs of distinct lines, with `encoder_data.py --pdg-root` writing
  the fields. Off by default; without the weights the model matches E2's exactly. CPU tests run in a Python 3.8
  environment with TRACED's packages (`tests/test_p3_pretrain_pairs.py`).
- 2026-12-26: the pair heads no longer move the training random stream (PR pair-rng). TRACED seeds before building
  the model, and the same stream then shuffles the data and draws the masks, so building the heads from it would
  have given the PDBERT-style arm other batches and masks than `fixpoint` and `mlm`. They are now built from a copy
  of it and skipped by the weight initializer; a CPU test checks the stream is the same with and without them.
- 2026-12-26: the PDBERT-style arm registered (E2 Amendment 4, PR pdbert-arm): MLM with control 5 and data 20 as in
  PDBERT, the same init, data order, masks, budget, layout and selection as E2's arms; `fixpoint` against `pdbert`
  decides "beyond dependencies" on the four decision tasks. It runs if at least half of the training programs keep a
  control and a data pair after truncation (`scripts/p3/pair_coverage.py`; 85% on the 200-program probe). Launcher:
  `ARM=pdbert` in `pretrain_job.sh`, the `fixpoint-p3-encoder-deps` data set, `select_lr.py pdbert`.
  Registered before any fine-tuning result of `fixpoint`, `mlm` or `pdbert`; it runs with the second version, after
  E2's results, as the 2026-12-24 decision schedules, and is reported then.
- 2026-12-27: dependence labels on the whole corpus (PR pdg-corpus): the plugin ran on all 121,192 programs, with no
  timeout and no failure. `encoder_data.py --pdg-root` rebuilt E2's files, and `scripts/p3/check_deps_rows.py` found
  them equal to E2's row for row, apart from the four dependence fields. The coverage condition holds at 88.3% (94,267
  of 106,732 kept training programs; `pair_coverage.py`). Recorded in E2 Amendment 4 and the PDG probe record. The
  data is uploaded as the private Kaggle dataset `fixpoint-p3-encoder-deps` (2026-12-27; its three files' sizes
  match the local ones).
- 2026-12-29: CodeNet question set rebuilt with the `type_bound` rule (`data/p2/tasks-v2`, recorded in
  `docs/decisions/2026-12-25-loop-bound-type-bounds.md`): `loop_bound` falls from 21,674 to 18,319 tasks, the other
  families are unchanged. It replaces `data/p2/tasks` for every use.
