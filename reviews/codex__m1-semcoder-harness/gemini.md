Reviewed: b917cc9f08f7f0482d8840a4896d4fc0de644be5
VERDICT: REQUEST_CHANGES

1. **blocker** — `code-bench/benchmarks/llm/cruxeval.sh:52-54`
   - **What is wrong:** When `MONOLOGUE=1`, `cruxeval_semcoder.extract` is run on `$run/shard_0.json` instead of `$run/shard_0_raw.json`. Because `cruxeval.sh:33` omits `--cot` when `MONOLOGUE=1`, upstream `InputPrediction.postprocess_generation` / `OutputPrediction.postprocess_generation` already runs with `self.cot=False` before writing `shard_0.json`, splitting blindly on the first `"=="` across the entire monologue and discarding the `[ANSWER]` block. This contradicts `docs/decisions/2026-12-19-m1-semcoder-eval.md` (row A3: run `process_cruxeval.py` extraction on `shard_0_raw.json`).
   - **Concrete failure scenario:** On any CRUXEval-O or CRUXEval-I problem where SemCoder's monologue contains an equality check such as `if x == 0:` before `[ANSWER]\nassert f(3) == 4`, upstream `postprocess_generation` writes only the substring before or between the first two `==` tokens into `shard_0.json`. Running `extract()` on `shard_0.json` then receives truncated monologue text with no `[ANSWER]` or real answer, silently depressing CRUXEval pass@1.
   - **Suggested fix:** Pass `"$run/shard_0_raw.json"` (instead of `"$run/shard_0.json"`) to the `cruxeval_semcoder.extract` invocation on line 54, and add a test feeding realistic `prompt + monologue + [ANSWER] ...` strings (as stored in `shard_0_raw.json`, including `==` inside the monologue and the prompt's own `[ANSWER]`/`[/ANSWER]` text) into `extract()`.

2. **blocker** — `code-bench/benchmarks/llm/cruxeval.sh:30`
   - **What is wrong:** The nested command substitution `$([[ $monologue == 1 ]] && echo monologue_ || $([[ $cot == 1 ]] && echo cot_ || true))` places the inner `$(...)` in command position of the `||` branch.
   - **Concrete failure scenario:** Running the existing non-SemCoder CoT path (`COT=1 benchmarks/llm/cruxeval.sh Qwen/Qwen2.5-Coder-7B-Instruct`, where `MONOLOGUE=0` and `COT=1`) evaluates the inner substitution to the string `cot_`, which the outer subshell then tries to execute as a command (`cot_: command not found`, exit 127), aborting the script under `set -euo pipefail`.
   - **Suggested fix:** Compute the prefix without nested command substitution:
     ```bash
     prefix=""
     if [[ $monologue == 1 ]]; then
       prefix=monologue_
     elif [[ $cot == 1 ]]; then
       prefix=cot_
     fi
     run=$root/runs/llm/cruxeval/$name/${prefix}temp0.2_$mode
     ```

3. **major** — `code-bench/patches/livecodebench-semcoder.patch:66-69`
   - **What is wrong:** The `LMStyle.CodeQwenInstruct` branch returns `f"{PromptConstants.SYSTEM_MESSAGE_CODEQWEN}\n\n{prompt}"`. In `lcb_runner/prompts/code_generation.py:23-25`, `SYSTEM_MESSAGE_CODEQWEN` is `"<|im_start|>system\nYou are a helpful assistant.<|im_end|>\n<|im_start|>user"`. Unlike `code_generation.py:134-146` (where `get_codeqwen_question_template_answer` closes the user message and opens the assistant turn with `<|im_end|>\n<|im_start|>assistant\n`), this branch leaves `<|im_start|>user` unclosed and never emits `<|im_start|>assistant\n`.
   - **Concrete failure scenario:** Evaluating any `CodeQwenInstruct` model (every registered Qwen2.5-Coder / Qwen instruct checkpoint) on `codeexecution` feeds an unclosed user turn ending in `[/PYTHON]\n[ANSWER]\n` (or `[THOUGHT]\n`). The model either immediately emits `<|im_end|>` (empty completion) or continues writing user-turn text instead of an assistant response, corrupting LCB-Exec scores for all Qwen instruct arms.
   - **Suggested fix:** Close the ChatML user turn and start the assistant turn (matching `code_generation.py:134-146` and `LLaMa3` in `code_execution.py:100-119`):
     ```python
     return f"{PromptConstants.SYSTEM_MESSAGE_CODEQWEN}\n\n{prompt}<|im_end|>\n<|im_start|>assistant\n"
     ```
     Update `code-bench/README.md` to state the exact ChatML framing used, and test against the real `SYSTEM_MESSAGE_CODEQWEN` constant rather than a `"QWEN SYSTEM"` stub.

4. **major** — `code-bench/benchmarks/llm/cruxeval_semcoder.py:20-23` and `code-bench/patches/livecodebench-semcoder.patch:31-36`
   - **What is wrong:** Both `make_output_prompt` and `make_semcoder_output_prompt` label code lines with `for i, line in enumerate(code.splitlines())` and `f"{line}  # [L{i + 4}]"`, which starts line labels at `[L4]`. `docs/decisions/2026-12-19-m1-semcoder-eval.md` (Section 1.2, "Exact prompt body & quirks") explicitly documents that upstream annotates lines with `# [L{i + 4}]` **starting at `L5`** (1-based `i`, or after a leading newline).
   - **Concrete failure scenario:** Every line label in CRUXEval-O and LCB-Exec prompts for `semcoder/semcoder_1030` and `semcoder/semcoder_s_1030` is shifted off by 1 (`# [L4]`, `# [L5]`, ... instead of `# [L5]`, `# [L6]`, ...), deviating from the authors' verbatim monologue prompt format required for Phase 1 reproduction.
   - **Suggested fix:** Verify the exact line-numbering loop (1-based start index, spacing before `# [L...]`, and blank-line handling) against `ARiSE-Lab/SemCoder/experiments/cruxeval_prompts.py:33-49` and `Robin-Y-Ding/LiveCodeBench/lcb_runner/prompts/code_execution.py:37-53` at the pinned commits cited in the decision doc, fix both prompt builders, and update the expected strings in `tests/test_semcoder_harness.py`.

5. **major** — `tests/test_semcoder_harness.py:42-83`
   - **What is wrong:** `test_lcb_dispatch_and_default_prompt` imports `lcb_runner.lm_styles` and `lcb_runner.prompts.code_execution` directly from `code-bench/third_party/LiveCodeBench`, which is unpatched at its pinned submodule commit `28fef95e` (the patch is only applied by `scripts/setup_envs.sh`) and empty when submodules are not initialized. In addition, the test injects stub modules into `sys.modules` and `sys.path` without teardown, mocks `SYSTEM_MESSAGE_CODEQWEN` as `"QWEN SYSTEM"` (which masked Finding 3), and omits tests required by the spec (`agent-tasks/m1-semcoder-harness.md` deliverable 4) for CRUXEval's unchanged default prompts (`MONOLOGUE=0`), `LanguageModelStore` registration of both SemCoder checkpoints, and quote back-conversion (`"` -> `'`) in `extract()`.
   - **Concrete failure scenario:** On any clean checkout or worktree (before `scripts/setup_envs.sh` mutates the LiveCodeBench submodule), `uv run pytest -q` fails immediately in `test_lcb_dispatch_and_default_prompt` with `ModuleNotFoundError: No module named 'lcb_runner'` or `ImportError: cannot import name 'make_semcoder_output_prompt'`.
   - **Suggested fix:** Apply `code-bench/patches/livecodebench-semcoder.patch` to a `tmp_path` copy of the pinned LiveCodeBench files (skipping only if the submodule itself is not checked out) and import from `tmp_path` using `monkeypatch` so `sys.path`/`sys.modules` stay clean and the test verifies both patch applicability and behavior on a clean repo. Also add assertions for `LanguageModelStore["semcoder/semcoder_1030"]` / `["semcoder/semcoder_s_1030"]`, `extract()` quote back-conversion and raw-prompt input, and CRUXEval default prompts when `MONOLOGUE=0`.

6. **minor** — `code-bench/benchmarks/llm/cruxeval.sh:23-26`
   - **What is wrong:** `max_len` is computed on line 23 before `monologue` is set on line 26, and defaults to `1024` rather than `4096` when `MONOLOGUE=1` and `MAX_LEN` is unset, contrary to `docs/decisions/2026-12-19-m1-semcoder-eval.md` row A4.
   - **Concrete failure scenario:** Running `MONOLOGUE=1 PRECISION=fp16 benchmarks/llm/cruxeval.sh semcoder/semcoder_1030` without `MAX_LEN=4096` truncates monologues at 1024 total tokens instead of 4096.
   - **Suggested fix:** Define `monologue=${MONOLOGUE:-0}` before `max_len` and default `max_len` to `4096` when `monologue == 1`, `2048` when `cot == 1`, and `1024` otherwise.

7. **minor** — `code-bench/README.md:116` and `code-bench/scripts/setup_envs.sh:18-20`
   - **What is wrong:** `code-bench/README.md:116` still states that `codeexecution` crashes with `AttributeError: MagiCoder` for Qwen models, immediately above the new section stating that `setup_envs.sh` patches it; and `setup_envs.sh:18` runs `git apply --check` without redirecting stderr, printing `error: patch failed` noise on every idempotent rerun.
   - **Concrete failure scenario:** Rerunning `scripts/setup_envs.sh` prints alarming patch failure errors even when the patch is already applied cleanly, and readers of `code-bench/README.md` get contradictory information about Qwen `codeexecution`.
   - **Suggested fix:** Update line 116 to note that `codeexecution` is patched by `setup_envs.sh` (only `testoutputprediction` remains unpatched), and redirect `2>/dev/null` on the two `git apply ... --check` probes in `setup_envs.sh`.
