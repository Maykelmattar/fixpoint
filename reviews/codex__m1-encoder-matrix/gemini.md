Reviewed: eff3accf058c78cc99c7c931061832bbbe5a7b15
VERDICT: REQUEST_CHANGES

### Findings

1. **major** — [docs/cluster.md:213](file:///tmp/tmp.Y2tCnm6OcO/docs/cluster.md#L213) (and [code-bench/scripts/fetch_data.sh:26](file:///tmp/tmp.Y2tCnm6OcO/code-bench/scripts/fetch_data.sh#L26))
   - **What is wrong:** Section 6 ("M1 encoder reproductions") instructs the user to run `bash code-bench/scripts/fetch_data.sh traced primevul` before submitting `sbatch --array=0-62 scripts/cluster/m1_encoders.sbatch`. However, `fetch_data.sh` gates `code-bench/data/traced-full` behind a separate `traced-full` target, so `fetch_data.sh traced primevul` never creates `data/traced-full`.
   - **Concrete failure scenario:** Following Section 6 verbatim prepares only `code-bench/data/traced` and `code-bench/data/primevul`. When the 63-element Slurm array runs, all 12 `reveal-full` elements (indices 48–59) invoke `REVEAL_SPLIT=full bash code-bench/benchmarks/traced/run.sh reveal ...`, which sets `data=$root/data/traced-full` ([code-bench/benchmarks/traced/run.sh:24-26](file:///tmp/tmp.Y2tCnm6OcO/code-bench/benchmarks/traced/run.sh#L24-L26)) and immediately crashes with missing `code-bench/data/traced-full/vul_detect/ReVEAL/train_func.csv`.
   - **Suggested fix:** Either change `docs/cluster.md:213` to `bash code-bench/scripts/fetch_data.sh traced traced-full primevul`, or have the `traced` target in `code-bench/scripts/fetch_data.sh` also build `data/traced-full` so `fetch_data.sh traced primevul` prepares everything the M1 matrix needs.

2. **major** — [docs/cluster.md:198](file:///tmp/tmp.Y2tCnm6OcO/docs/cluster.md#L198)
   - **What is wrong:** In Section 5 ("K4 encoder"), replacing the PrimeVul placeholder command dropped the `"${gpu[@]}"` Slurm `srun` wrapper (`PAIRS=100 bash code-bench/benchmarks/primevul/run.sh ...`), whereas the `pretrain.py` and `traced/run.sh` loops directly above it run via `"${gpu[@]}"`.
   - **Concrete failure scenario:** On a Slurm cluster submit/login node, running the Section 5 loop launches three 10-epoch PrimeVul fine-tuning jobs (184,427 examples each) directly on the login node without a GPU allocation instead of on a compute GPU, causing them to fail or run on CPU.
   - **Suggested fix:** Restore `"${gpu[@]}"` and pass `PAIRS=100` into the allocation:
     ```bash
     "${gpu[@]}" env PAIRS=100 bash code-bench/benchmarks/primevul/run.sh "$model" "$PWD/runs/K4-encoder/primevul/$arm"
     ```

3. **major** — [docs/plan_index.yaml:327-372](file:///tmp/tmp.Y2tCnm6OcO/docs/plan_index.yaml#L327-L372)
   - **What is wrong:** The four `*-reveal-full` diagnostic entries (`traced-reveal-full`, `unixcoder-reveal-full`, `codebert-reveal-full`, `graphcodebert-reveal-full`) set `published` to TRACED Table 4's validated-split F1 scores (`50.4`, `47.4`, `47.3`, `46.6`), contradicting [code-bench/README.md:61](file:///tmp/tmp.Y2tCnm6OcO/code-bench/README.md#L61) ("The paper selected on an unreleased 2,268-row validation split (TRACED Table 2), so this run does not reproduce TRACED") and the spec rule not to assign published targets where no published number exists for that protocol.
   - **Concrete failure scenario:** `scripts/dashboard/drift.py:97-118` evaluates `abs(mean - published) <= max(1.0, 2 * std)` for every `reproduction_targets` row with a non-null `published` value (and `scripts/dashboard/build.py` does not display the `note` field). After `collect.py --reproductions docs/reproductions.yaml` runs, any `*-reveal-full` diagnostic run that happens to land within tolerance gets a green `pass` reproduction badge despite not implementing TRACED's protocol, and any row outside tolerance triggers spurious amber `reproduction` drift alerts.
   - **Suggested fix:** Set `published: null` on the four `*-reveal-full` entries in `docs/plan_index.yaml` (keeping TRACED's Table 4 number in `note` as context) and update `tests/test_m1_encoders.py` accordingly.

4. **minor** — [scripts/cluster/m1_encoders.py:64-66](file:///tmp/tmp.Y2tCnm6OcO/scripts/cluster/m1_encoders.py#L64-L66)
   - **What is wrong:** After executing `command`, `collect.py --record` is guarded by `if not all(path.is_file() for path in expected):`.
   - **Concrete failure scenario:** If `score.json` was removed or emptied to force a rerun while an older `result.json` remained in `runs/m1/<task>/<model>-seed<seed>/`, `m1_encoders.py` reruns the benchmark to produce a new `score.json` but skips `--record`, leaving the stale `result.json` in place.
   - **Suggested fix:** Run `collect.py --record` unconditionally after `subprocess.run(command, ...)` succeeds, keeping the `if not all(...)` check only in the skip branch at line 51.

5. **minor** — [scripts/power/power_analysis.py:29](file:///tmp/tmp.Y2tCnm6OcO/scripts/power/power_analysis.py#L29)
   - **What is wrong:** `sampling_floor` now returns `None` for `MAP@R` ([line 43](file:///tmp/tmp.Y2tCnm6OcO/scripts/power/power_analysis.py#L43)), but its return type annotation is still `-> float`.
   - **Concrete failure scenario:** Static type checkers flag `return None` as incompatible with `-> float`.
   - **Suggested fix:** Update the signature to `def sampling_floor(n_test: int, p: float, metric: str) -> float | None:`.

6. **minor** — [tests/test_m1_encoders.py:20-23](file:///tmp/tmp.Y2tCnm6OcO/tests/test_m1_encoders.py#L20-L23) (and [lines 64-80](file:///tmp/tmp.Y2tCnm6OcO/tests/test_m1_encoders.py#L64-L80))
   - **What is wrong:** `test_matrix_order_and_list` calls `m1_encoders.py --list` twice identically and discards the first call. Also, `test_full_reveal_score_name_and_shell_syntax` checks `run.sh` and `m1_encoders.py` via source-text substrings rather than executing `prepare_data.py --reveal-full` or `collect.py --runs` on nested `runs/m1/<task>/<model>-seed<seed>/` paths, and omits `code-bench/scripts/fetch_data.sh` from the `bash -n` check.
   - **Concrete failure scenario:** A syntax error in `fetch_data.sh` or a behavioral regression in `prepare_data.py --reveal-full` or nested `rglob` collection would pass `tests/test_m1_encoders.py`.
   - **Suggested fix:** Remove the duplicate `--list` call, add `code-bench/scripts/fetch_data.sh` to the `bash -n` loop, and add a small test exercising `prepare_data.py --reveal-full` and nested `collect.py --runs`.
