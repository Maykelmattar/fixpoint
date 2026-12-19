Reviewed: ebe43d438d1085287326d3b04e996f2f801e7f8f
VERDICT: REQUEST_CHANGES

- **major** `scripts/power/collect.py:29-50,84` (and `code-bench/benchmarks/primevul/score.py:93-94`)
  - **What is wrong:** `collect.py` cannot collect the PrimeVul records that `record()` emits, and it assigns the unpaired test size (`n_test`) to `primevul-pc`. Specifically:
    1. `record()` writes `result-<target>.json` for PrimeVul (`result-unixcoder-primevul-f1.json`, `result-unixcoder-primevul-pc.json`), but `main()` at line 84 only globs `*/result.json`.
    2. Even if those files are passed to `collect()`, line 47 parses `task = target.split("-")[-1]`, yielding `"f1"` and `"pc"`, neither of which is in `TASKS` (`{"devign", "reveal", "d2a", "primevul"}`), raising `KeyError`.
    3. `record()` copies `score["n_test"]` (the unpaired test set size) into both `primevul-f1` and `primevul-pc`, while `score.py` does not record the paired count (`len(pair_rows) // 2`). `tests/test_primevul.py:71-81` only calls `collect.record()` and never exercises `collect.collect()` or the CLI round-trip.
  - **Concrete failure scenario:** Running `collect.py --record <run> unixcoder 123456` followed by `collect.py --runs <runs> --output <out>` either exits with `No result files` (if only PrimeVul runs exist) or silently drops all PrimeVul runs; passing the emitted dicts to `collect()` crashes with `KeyError: 'f1'`; and even after fixing lookup, `unixcoder-primevul-pc` receives the ~23k unpaired `n_test` instead of 564 (or `PAIRS`) pairs, understating test-set standard error in `power_analysis.py` (which also only knows `"Acc"` and `"F1"`).
  - **Suggested fix:** Emit `"n_paired": len(pair_rows) // 2` in [score.py](file:///tmp/tmp.udCUAJ1Qmy/code-bench/benchmarks/primevul/score.py#L93-L94). In [collect.py](file:///tmp/tmp.udCUAJ1Qmy/scripts/power/collect.py#L18-L84), map `"primevul-f1"` -> `(None, "F1")` using `score["n_test"]` and `"primevul-pc"` -> `(None, "P-C")` using `score["n_paired"]`, parse two-part `primevul-*` task keys (or match known suffixes from `TASKS`), and glob both `*/result.json` and `*/result-*.json` in `main()`. Extend `test_power_collect_emits_plan_index_primevul_targets` in [test_primevul.py](file:///tmp/tmp.udCUAJ1Qmy/tests/test_primevul.py#L71-L81) to verify the full `--record` -> `--runs` -> `--output` (and `--reproductions`) round-trip.

- **major** `code-bench/benchmarks/primevul/train.py:67,88-91`
  - **What is wrong:** `best_f1` is initialized to `0.0` and checkpoint saving uses `if f1 > best_f1 or not (args.out / "model").exists():` to force saving when validation F1 is `0.0`. Relying on filesystem state breaks whenever `$out/model` already exists.
  - **Concrete failure scenario:** Rerunning `run.sh` into an existing output directory that still has `model/` (e.g., from a previous `KEEP_MODEL=1` run or an interrupted run) when the new run gets validation `f1 == 0.0` at every evaluation (common on PrimeVul's ~3% positive rate or on short/smoke runs) causes every `evaluate()` check to skip saving; line 109 then silently loads and evaluates the stale checkpoint from the earlier run (potentially a different arm or seed).
  - **Suggested fix:** Initialize `best_f1 = -1.0` at [train.py:67](file:///tmp/tmp.udCUAJ1Qmy/code-bench/benchmarks/primevul/train.py#L67) and change line 88 to `if f1 > best_f1:`, so the first evaluation always overwrites `args.out / "model"` cleanly regardless of prior directory contents.

- **major** `code-bench/benchmarks/primevul/score.py:39`
  - **What is wrong:** `if first.get("commit_id") != second.get("commit_id"):` treats missing or `None`/`""` `commit_id` values on both consecutive rows as equal (`None != None` is `False`).
  - **Concrete failure scenario:** If the PrimeVul paired JSONL file uses a different field name or contains `null`/empty `commit_id` entries, every consecutive `{1, 0}` pair silently passes validation without verifying that the two functions belong to the same commit, violating the spec's requirement that a wrong assumption about the file format fail loudly.
  - **Suggested fix:** Check that `commit_id` is present and non-empty on both rows:
    ```python
    commit_id = first.get("commit_id")
    if not commit_id or commit_id != second.get("commit_id"):
        raise ValueError(f"Invalid pair at row index {2 * index}: missing or mismatched commit_id")
    ```
    Add a regression test in [test_primevul.py](file:///tmp/tmp.udCUAJ1Qmy/tests/test_primevul.py#L48-L51) passing consecutive `{1, 0}` rows with missing/`None` `commit_id`.

- **major** `code-bench/benchmarks/primevul/run.sh:8-9` and `code-bench/scripts/fetch_data.sh:26-38`
  - **What is wrong:** `run.sh` sets `data=$root/data/primevul/smoke` when `SMOKE=1`, and `code-bench/README.md:81-82` states that the cluster smoke run is the first end-to-end execution, but `fetch_data.sh` only unzips `primevul.zip` into `$root/data/primevul` and never creates `data/primevul/smoke/` (unlike TRACED's `prepare_data.py`).
  - **Concrete failure scenario:** After the human supplies `primevul.zip` and runs `fetch_data.sh primevul`, invoking `SMOKE=1 bash code-bench/benchmarks/primevul/run.sh unixcoder` fails immediately in `train.py` with `FileNotFoundError: .../code-bench/data/primevul/smoke/primevul_train.jsonl`.
  - **Suggested fix:** Add a small preparation step invoked by [fetch_data.sh](file:///tmp/tmp.udCUAJ1Qmy/code-bench/scripts/fetch_data.sh#L36-L38) (like `benchmarks/traced/prepare_data.py`) that creates `data/primevul/smoke/primevul_{train,valid,test,test_paired}.jsonl` using an even row count of validated pairs for `primevul_test_paired.jsonl`.

- **major** `code-bench/benchmarks/primevul/train.py:26-27` and `code-bench/README.md:64-83`
  - **What is wrong:** `train.py` tokenizes raw `row["func"]` without collapsing whitespace (`' '.join(text.split())`), whereas PrimeVul's upstream `os_expr/run_ft.py` (forked from CodeXGLUE's `convert_examples_to_features`) normalizes whitespace with `' '.join(js['func'].split())` before truncating to `block_size=512`. This deviation is neither matched nor documented in `code-bench/README.md` (violating `docs/PLAN.md` Phase 1 "No silent deviations").
  - **Concrete failure scenario:** Indented multi-line C functions in PrimeVul spend a substantial share of the 512-token window on newline/indentation tokens, truncating functions earlier than the authors' baseline and risking a missed reproduction of UniXcoder's published 21.43 F1 / 1.60 P-C.
  - **Suggested fix:** Normalize with `text = " ".join(text.split())` in [train.py:26](file:///tmp/tmp.udCUAJ1Qmy/code-bench/benchmarks/primevul/train.py#L26) to match PrimeVul's `os_expr/run_ft.py` (or verify against the exact upstream script and document any intentional difference in [code-bench/README.md](file:///tmp/tmp.udCUAJ1Qmy/code-bench/README.md#L64-L83)).

- **minor** `code-bench/benchmarks/primevul/train.py:57` and `code-bench/benchmarks/primevul/run.sh:1`
  - **What is wrong:** `train.py` hardcodes `batch_size=64` in FP32 with `padding="max_length"` (512 tokens) and no gradient accumulation, which needs ~35–45 GB VRAM for a 125M RoBERTa encoder (OOM on 24–32 GB GPUs); also `run.sh` has mode `100644` instead of `100755` (unlike `traced/run.sh` and `fetch_data.sh`) and does not log training output to `$out/log_finetune`.
  - **Concrete failure scenario:** Running `run.sh` on a 24 GB GPU OOMs on step 1, and invoking `benchmarks/primevul/run.sh` directly without `bash` fails with permission denied.
  - **Suggested fix:** Add a `--grad-accum` (or micro-batch size keeping effective batch 64) if targeting <40 GB GPUs, `chmod +x` [run.sh](file:///tmp/tmp.udCUAJ1Qmy/code-bench/benchmarks/primevul/run.sh), and optionally tee `train.py` output to `$out/log_finetune`.

- **minor** `code-bench/benchmarks/primevul/score.py:29`
  - **What is wrong:** Return annotation is `tuple[list[dict], list[dict]]`, whereas `indices` is a list of 2-element ID lists (`list[list]`).
  - **Concrete failure scenario:** Static type checkers report a mismatch against `indices.append([...])`.
  - **Suggested fix:** Change the return annotation in [score.py:29](file:///tmp/tmp.udCUAJ1Qmy/code-bench/benchmarks/primevul/score.py#L29) to `tuple[list[dict], list[list[object]]]`.
