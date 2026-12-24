---
id: p2-codenet-corpus
title: "Phase 2: CodeNet C corpus selection and resumable batch extraction"
milestone: M2
plan_sections: ["Phase 2: Static-fact data at scale", "Fairness rules"]
experiments: [E1, E2, E3, E12]
agent: gemini
risk: high
status: done
blocked_reason: ""
created: 2026-12-22
done: 2026-12-22
---
# Goal
docs/PLAN.md Phase 2: extract static facts from Project CodeNet C submissions with whole-program Eva from `main`,
standard input unknown (sound over-approximation). The head-to-head corpus must reach TRACED's pretraining size,
121,319 C programs (docs/decisions/2026-12-19-k5-reference-facts.md; TRACED: 1,805 challenges, at most 200 per
challenge), and the larger E12 corpus is built separately. CodeNet is at `$CODENET` (here /home/maykel/data/codenet/extract/Project_CodeNet: data/,
metadata/, derived/; never copy its data into the repo). Frama-C is not installed on this machine yet, so build
and test everything without it; extraction will later run with a local Frama-C or the analyzer image
(containers/analyzers.def), on this 16-thread PC or a CPU cluster.

# Work
1. `configs/p2_codenet.yaml` (committed): seed, per-problem cap 200, machdep x86_64, Eva args (the project
   default `-eva-precision 1` unless the code justifies otherwise), per-program Frama-C timeout, WP on or off
   for CodeNet (state the choice and reason), compile flags = the K2 tracer's (src/fixpoint/tracer.py), and an
   `exclude_problems` list filled by the decontamination task later (empty now, but honored).
2. `scripts/p2/codenet_corpus.py`: from metadata/*.csv (skip problem_list.csv) pick language C, status
   Accepted; drop submissions that do not compile with the tracer's flags (gcc only, parallel, cached), problems in
   `exclude_problems` and in derived/input_output/no_solutions.txt and unverified_accepted_solutions.txt (record
   counts per reason); collapse exact duplicates after whitespace/comment normalization; then sample at most 200
   per problem with the seed, deterministically. Write to `${P2_OUT:-data/p2/codenet}` (untracked; add to
   .gitignore if needed): `manifest.jsonl` (submission_id, problem_id, path, sha256, n_lines) in stable order,
   one target spec YAML per submission in the existing src/fixpoint/spec.py format, and `selection.json` with
   counts and the config hash. Report how many programs survive (the pool must exceed 121,319 with margin for
   extraction failures; say so if not).
3. `scripts/p2/extract_codenet.sh`: run `fixpoint extract` over the manifest in parallel (JOBS, default
   nproc), one output dir per submission, resumable (skip when its facts.jsonl and summary.json exist), per-program
   timeout, failures appended to a log with the reason, and a `--shard i/N` option so a Slurm array or several
   machines can split the work. Works with `FRAMAC=...` on PATH or inside the analyzer image (document both).
   Record the Frama-C version and settings once per output root.
4. docs: a short "Phase 2 CodeNet extraction" section in README.md or docs/cluster.md with the commands, expected
   CPU time per program (estimate, labeled as such) and disk use.

# Acceptance
- tests (no Frama-C, no network) on a tiny fake CodeNet tree under tests/fixtures (reuse
  tests/fixtures/tracer/codenet layout where possible): selection filters, cap and seed determinism, exact-dup
  collapse, exclusion lists, compile failure handling (gcc available locally; skip otherwise), spec YAML loads with
  fixpoint.spec, extract_codenet.sh resumes and shards correctly with a stub `fixpoint`.
- ruff and the full pytest suite pass. Do not modify OSCS or existing extraction semantics in src/fixpoint.
