Reviewed: 3aee383ef938b57a3a9ae9614a14fe5ecf902acf
VERDICT: APPROVE

No blockers or majors found. Fairness, leakage, soundness/scoring, and benchmark faithfulness checks pass: `run_codellama` invokes `reval.sh` and `LANGS=cpp cruxeval_x.sh` with the authors' official settings, and `summary.py` reads REval metrics and CRUXEval-X `aligned_scores` (the 501-problem aligned set) matching `docs/plan_index.yaml`.

### Findings

1. **minor** — [scripts/gpu/summary.py:33-39](file:///tmp/tmp.M9G6w4SSkI/scripts/gpu/summary.py#L33-L39), [scripts/gpu/summary.py:231-233](file:///tmp/tmp.M9G6w4SSkI/scripts/gpu/summary.py#L231-L233) (with [scripts/gpu/run.sh:277-297](file:///tmp/tmp.M9G6w4SSkI/scripts/gpu/run.sh#L277-L297)):
   - **What is wrong:** `run.sh` writes run-level names (`codellama-reval`, `codellama-cruxeval-x-cpp`) to `runs/llm/failed.txt`, whereas `summary.py` checks `target not in llm_failed_set` against the 7 plan-index target IDs (`codellama-7b-instruct-reval-*`, `codellama-7b-instruct-cruxeval-x-cpp-*`).
   - **Concrete failure scenario:** When `codellama-reval` fails on the GPU host, `summary.py` reports `Failed llm runs (runs/llm/failed.txt): codellama-reval` and also lists all 5 `codellama-7b-instruct-reval-*` targets under `Missing runs` (unlike SemCoder failures, which are excluded from `Missing runs`).
   - **Suggested fix:** Associate each `SCORE_JSON_TARGETS` entry with its `failed.txt` key (e.g., `"codellama-reval"` or `"codellama-cruxeval-x-cpp"`) and check that key against `llm_failed_set` when building both `status` and `missing_targets`.

2. **minor** — [scripts/gpu/summary.py:203-206](file:///tmp/tmp.M9G6w4SSkI/scripts/gpu/summary.py#L203-L206):
   - **What is wrong:** REval rows hardcode `n = 1` and omit `± std`, even though `reval_score.py` writes `repeats` (5 by default) and `std[metric]` into `score.json` and the Phase 1 tolerance rule is `|mean - published| <= max(1.0, 2 * std)`.
   - **Concrete failure scenario:** After a 5-repeat REval run, the summary table displays `| codellama-7b-instruct-reval-state | 25.1 | 25.50 | 1 | — |`, hiding the repeat count and standard deviation needed to eyeball tolerance.
   - **Suggested fix:** If `score.json` contains `repeats` and `std[key]`, format REval rows as `mean ± std` with `n = repeats` (matching encoder rows).

3. **minor** — [scripts/gpu/run.sh:2-5](file:///tmp/tmp.M9G6w4SSkI/scripts/gpu/run.sh#L2-L5), [docs/gpu.md:27](file:///tmp/tmp.M9G6w4SSkI/docs/gpu.md#L27), [docs/gpu.md:97](file:///tmp/tmp.M9G6w4SSkI/docs/gpu.md#L97):
   - **What is wrong:** Minor stale docs/comments: `run.sh`'s header comment still lists `<setup|m1|semcoder|all>`, `docs/gpu.md` omits `codellama` in the resume bullet (`m1 / semcoder`), and the HF cache disk breakdown does not mention the ~13.5 GB CodeLlama-7B-Instruct weights (bringing the 120 GB lower bound closer to actual usage).
   - **Concrete failure scenario:** A user reading the top of `run.sh` or the resume section of `docs/gpu.md` may not notice the `codellama` phase or may provision a 120 GB disk that runs tight.
   - **Suggested fix:** Update the header comment in `run.sh` and those two lines in `docs/gpu.md`.
