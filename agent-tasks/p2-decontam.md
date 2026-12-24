---
id: p2-decontam
title: "Phase 2: decontamination of training corpora against every evaluation set"
milestone: M2
plan_sections: ["Phase 2: Static-fact data at scale", "Fairness rules"]
experiments: [E2, E3, E7, E13]
agent: gemini
risk: high
status: done
blocked_reason: ""
created: 2026-12-22
done: 2026-12-22
---
# Goal
docs/PLAN.md Phase 2 "Decontamination (before any training)": remove every project in an evaluation set, filter
near duplicates (MinHash on normalized tokens) between the training corpus and every evaluation set, and log what
was removed and why so the filter can be reviewed. Training corpora are lists of C files (first the CodeNet
manifest from the p2-codenet-corpus task: manifest.jsonl with submission_id, problem_id, path, sha256; later
library projects).

# Work
1. `src/fixpoint/decontam.py`: C token normalization (strip comments and whitespace; map identifiers and literals
   to placeholders, keep keywords and operators; document the scheme), k-token shingles, MinHash with banded LSH
   implemented with numpy or the standard library (no new dependency unless already in uv.lock), then exact
   Jaccard verification of candidate pairs. Threshold and k in a committed config (`configs/p2_decontam.yaml`);
   justify the defaults (cite the literature or CodeNet's own derived/duplicates settings, which are at
   `$CODENET/derived/duplicates/C/Project_CodeNet-C-tokenize.conf` and `.sh`).
2. Evaluation-set loaders, each returning (eval_set, item_id, code): POJ-104, Devign, ReVeal, D2A and TRACED's
   CodeNet execution-estimation split (from the TRACED release laid out by code-bench/scripts/fetch_data.sh under
   code-bench/data/traced; read code-bench/benchmarks/traced/prepare_data.py for paths), PrimeVul (code-bench/data/primevul or
   $PRIMEVUL_DIR), the held-out static-facts sources (tasks/eval.jsonl and the targets it names), and the C++ split
   of CRUXEval-X (code-bench/third_party/cruxeval-x datasets). Each data set that is missing stops the run, unless
   it is listed in `--allow-missing`, and every allowed gap is recorded in the log.
3. Problem- and project-level exclusions: every CodeNet problem whose submissions appear in an evaluation set
   (by problem id where the eval data carries it, and by near-duplicate match otherwise), plus its twins from
   `$CODENET/derived/duplicates/identical_problem_clusters`; the project list from PLAN (FFmpeg, QEMU, Chromium,
   the Debian packages used by ReVeal, D2A's projects, PrimeVul's projects, held-out static-facts projects) in a
   committed `configs/p2_excluded_projects.yaml` with sources.
4. `scripts/p2/decontaminate.py --manifest ... --out ...`: writes `kept.jsonl`, `removed.jsonl` (item,
   reason: project | problem | near_dup, matched eval set and item, Jaccard), `exclude_problems.txt` (for
   configs/p2_codenet.yaml), and `decontamination.log` in the human-readable form docs/cluster.md section 4
   expects (counts per reason and eval set, settings, input hashes). Parallel over CPU cores; must handle about
   300k training files against about 100k evaluation functions in hours on 16 threads, not days (state measured
   throughput on a synthetic benchmark).

# Acceptance
- tests (no network): normalization invariance (renamed identifiers, reformatted code match), a known near
  duplicate is caught and an unrelated file is not, LSH recall check against brute force on a small random set,
  missing eval set stops unless allowed, identical_problem_clusters twins are excluded, log and outputs have the
  stated fields. Use small fixtures; real data paths only via arguments.
- ruff and the full pytest suite pass.
