# code-bench

Benchmarks for comparing our code models against TRACED, the CodeXGLUE baselines and state-of-the-art LLMs, plus the training side of our approach.

- `benchmarks/` runs every benchmark **the way its authors do**: their code, prompts, hyperparameters and scorers, pinned. Only small wrappers are ours, so the numbers stay comparable with published ones.
- `approach/` is where our approach lives, built on Prime Intellect's [verifiers](https://github.com/PrimeIntellect-ai/verifiers) (tasksets for training and evaluation with prime-rl). It is not used to produce benchmark numbers.

```
benchmarks/traced/     TRACED + CodeXGLUE encoder tasks (TRACED's own scripts, CodeXGLUE evaluators)
benchmarks/primevul/   PrimeVul encoder fine-tuning and authors' vulnerability metrics
benchmarks/llm/        vLLM server + official CRUXEval, EvalPlus, LiveCodeBench and REval harnesses
benchmarks/swebench/   SWE-bench Verified: mini-swe-agent scaffold + official harness
approach/              verifiers project (uv): our tasksets, e.g. environments/understanding/cruxeval
third_party/           pinned upstream code (git submodules)
scripts/               environment setup and data download
data/, runs/           downloaded data and results (git-ignored)
```

## Setup

```bash
git submodule update --init
scripts/setup_envs.sh          # conda envs `traced` and `codebench`, uv projects
scripts/fetch_data.sh          # TRACED release -> data/traced
```

Three environments, because the upstream code pins incompatible stacks:

| Environment | What runs in it | Key pins |
|---|---|---|
| conda `traced` (Python 3.8) | TRACED's fine-tuning scripts | torch 1.12.1+cu113, transformers 4.24.0, apex 22.03 |
| conda `codebench` (Python 3.11) | vLLM server, CRUXEval, EvalPlus, LiveCodeBench, REval | vllm 0.32.0, torch 2.13.0 |
| uv `approach/`, uv `benchmarks/swebench/` | verifiers tasksets; mini-swe-agent + swebench | verifiers 0.4.1.dev117; mini-swe-agent 2.4.6, swebench 5.0.2 |

`setup_envs.sh` also applies two fixes the old stack needs on a recent system: it clears the executable-stack flag on torch 1.12's `libtorch_cpu.so` (glibc ≥ 2.41 refuses to load it otherwise), and pins setuptools 69 so apex builds.

## Benchmarks

### TRACED / CodeXGLUE (encoders)

```bash
benchmarks/traced/run.sh <poj104|devign|reveal|d2a> <traced|unixcoder|codebert|graphcodebert|<HF id or path>>
SMOKE=1 benchmarks/traced/run.sh d2a traced     # a few hundred rows, to check the pipeline
```

Runs TRACED's `run_finetune_clone.py` / `run_finetune_vul_detect.py` unmodified with the hyperparameters from its README (POJ-104: lr 2e-5, 2 epochs, block 512, fp16 via apex; vulnerability: lr 8e-6, 5 epochs, eval every 100 steps, best checkpoint by accuracy, F1 for ReVeal). Then `score.py` scores the outputs with CodeXGLUE's official evaluators (vendored in `benchmarks/traced/codexglue/`). Results land in `runs/traced/<task>/<model>-seed<seed>/score.json`.

Paper numbers (TRACED, Tables 4–5) and our reproductions (seed 42, one run each, RTX 2000 Ada):

| Task | Metric | UniXcoder paper | UniXcoder ours | TRACED paper | TRACED ours |
|---|---|---|---|---|---|
| POJ-104 clone retrieval | MAP@R | 89.5 | — | 91.2 | — |
| CodeXGLUE Devign | Acc | 65.3 | 65.8 | 65.9 | 64.6 |
| ReVeal | F1 | 47.4 | 44.1 | 50.4 | 45.1 |
| D2A | Acc | 61.2 | 60.4 | 62.1 | 60.7 |

ReVeal trains on a smaller train split than the paper (see the validation split below), which may explain part of its gap. D2A's test split has 618 functions, so one accuracy point is about 6 functions and seed-to-seed variation is of that order. POJ-104 at batch size 8 needs more than 8 GB of GPU memory, so run it on the cluster.

Deviations and gaps:
- **ReVeal validation split.** TRACED released only train and test. `prepare_data.py` carves a stratified 2,268-row validation set (the paper's size) from train with seed 42, so we train on 13,599 rows instead of 15,867.
- **ReVeal full-train diagnostic run.** The opt-in `REVEAL_SPLIT=full` path trains on all 15,867 released train rows for five epochs and keeps the final checkpoint with no checkpoint selection. It predicts on the test split after training. The paper selected on an unreleased 2,268-row validation split (TRACED Table 2), so this run does not reproduce TRACED. It shows the effect of the 2,268 rows our carved split removes from training; its numbers are never used as results (`used_in_results: false`). The default carved run is unchanged.
- **Execution estimation.** The CodeNet execution-estimation data (path and value prediction) and its fine-tuning script are not in TRACED's release. That task has to be regenerated with TRACED's tracer (`third_party/TRACED_ICSE_24/tracer`, marked work-in-progress by the authors).
- **Encoder families.** TRACED's scripts load RoBERTa-family encoders only (TRACED, UniXcoder, CodeBERT, GraphCodeBERT). Its CodeT5 and PLBART rows came from other code.

### PrimeVul (encoders)

`benchmarks/primevul/run.sh <model> [output_dir]` uses the official chronological
train/validation/test release. It follows the authors' open-source encoder baseline recipe: 10 epochs
(README, Standard Binary Classification: `num_train_epochs`), block size 512 (README: `block_size`),
train batch 64 and eval batch 128 (README: `per_gpu_train_batch_size` and
`per_gpu_eval_batch_size`), learning rate 2e-5 (README: `learning_rate`), 1,000 warmup steps
(README: `warmup_steps`), max gradient norm 1.0 (README: `max_grad_norm`), and AdamW epsilon 1e-8
(README: `adam_epsilon`). The default seed is 123456 (README: `seed`). Validation F1 selects the checkpoint.
The implementation uses the same AdamW epsilon, zero weight decay, bias/LayerNorm no-decay groups,
and linear warmup/decay scheduler as `os_expr/run_ft.py`; warmup is capped at total steps for short
runs. As in the authors' roberta setup (`config.num_labels = 1`, `model.py`), the head is one logit with a sigmoid,
trained with their binary cross-entropy (eps 1e-10); a function is predicted vulnerable when its probability
exceeds 0.5. The checkpoint with the best validation F1 is kept, evaluated every 1,000 global steps and at each
epoch end (`--evaluate_during_training`, `logging_steps` 1000). Deviations: a compact Transformers loop instead
of the authors' trainer, and the first evaluation is saved even when its F1 is 0 (the authors then fall back to
another checkpoint). Not tested end to end here: this machine has no torch; the K4 smoke run on the cluster is
the first execution.
The runner predicts both `primevul_test.jsonl` and `primevul_test_paired.jsonl`. The paired test is
sliced with `PAIRS=N` in file order and records `selected_pairs.json`.
`scripts/fetch_data.sh primevul` downloads the four JSONL files the runner needs from the original release
(458 MB; sizes and SHA-256 pinned) and writes the `SMOKE=1` subset to `data/primevul/smoke`.
Checked on the downloaded release (2026-12-19): 184,427 / 25,430 / 25,911 train / valid / test rows, and the
paired test is 564 consecutive (vulnerable, patched) pairs, each sharing a commit_id, as the runner assumes.

### Verified locally

With Qwen2.5-Coder-1.5B-Instruct on an 8 GB laptop GPU:

| Check | Result | Reference |
|---|---|---|
| Official CRUXEval-O (800 problems, n=10, T=0.2, raw prompts) | pass@1 33.7, pass@5 38.9 | — |
| EvalPlus HumanEval / HumanEval+ (greedy) | 73.2 / 66.5 | leaderboard: 70.7 / 66.5 |
| LiveCodeBench code generation, 182 problems from 2025-01-01 on (n=1, T=0.2, Qwen2.5-Coder-7B-Instruct's prompt style) | pass@1 10.4 | — |
| SWE-bench harness, gold patch on `psf__requests-1142` | resolved | — |
| mini-swe-agent + vLLM tool calls (Qwen3-1.7B, hermes parser), 6 steps | real `bash` tool calls in the instance container | — |
| `approach/` CRUXEval-O taskset through verifiers (20 problems) | pass@1 0.30 | — |

vLLM runs with `VLLM_USE_FLASHINFER_SAMPLER=0` by default in these wrappers. FlashInfer's sampler compiles CUDA kernels on first use and needs `nvcc`, which this machine (and possibly some cluster nodes) lacks.

### LLM benchmarks (official harnesses)

```bash
benchmarks/llm/cruxeval.sh <model>                       # CRUXEval-O and -I: raw prompts, n=10, T=0.2, pass@1/@5
COT=1 benchmarks/llm/cruxeval.sh <model>                 # chain-of-thought prompts
benchmarks/llm/cruxeval_x.sh <model> [name]              # CRUXEval-X input/output: 3-shot, greedy, default LANGS=cpp
LANGS=all benchmarks/llm/cruxeval_x.sh <model> [name]    # all 19 languages
benchmarks/llm/evalplus.sh <model>                       # HumanEval+ and MBPP+, greedy
benchmarks/llm/livecodebench.sh <registered model> codegeneration       # or codeexecution, testoutputprediction
LOCAL=/path/to/ckpt NAME=ours benchmarks/llm/livecodebench.sh Qwen/Qwen2.5-Coder-7B-Instruct codegeneration
benchmarks/llm/reval.sh <HF id or local path> [name]     # REval: coverage, state, path, output, IC (5 repeats, T=0.8)
```

- CRUXEval runs upstream `inference/main.py` (offline vLLM, no chat template, as in its run scripts) and `evaluation/evaluate_generations.py`.
- EvalPlus runs `evalplus.evaluate` with the vLLM backend.
- LiveCodeBench runs `lcb_runner.runner.main`. A fine-tuned model reuses its base model's registry entry, and so its prompt style, through `--local_model_path`. Upstream's `codeexecution` and `testoutputprediction` prompts have no branch for `CodeQwenInstruct` (the style of every registered Qwen instruct model) or `GenericBase` and crash on stale enum checks (`AttributeError: MagiCoder`; the pinned commit is upstream HEAD). `scripts/setup_envs.sh` patches `codeexecution` (see below); only `testoutputprediction` remains unpatched. `codegeneration` works. Code generation loads its data through a Hugging Face dataset script, hence `datasets==3.6.0` in `requirements.txt`.

#### SemCoder harness deviations

`scripts/setup_envs.sh` applies [`patches/livecodebench-semcoder.patch`](patches/livecodebench-semcoder.patch) to the pinned LiveCodeBench submodule (upstream commit `28fef95e`). The patch follows the SemCoder authors' fork at `Robin-Y-Ding/LiveCodeBench@95141a6cc51cd734dae69c15fc1a0c3bb5614e8a`: it removes six stale enum branches in execution prompting, adds raw prompt dispatch for `GenericBase` and `SemCoder`, registers both SemCoder checkpoints, and adds the authors' monologue prompt verbatim. `CodeQwenInstruct` uses the exact ChatML framing derived from upstream's `code_generation.py` CodeQwen branch: `f"{PromptConstants.SYSTEM_MESSAGE_CODEQWEN}\n\n{prompt}<|im_end|>\n<|im_start|>assistant\n"`, which expands to `<|im_start|>system\nYou are a helpful assistant.<|im_end|>\n<|im_start|>user\n\n{prompt}<|im_end|>\n<|im_start|>assistant\n`. Existing working styles retain their prompts.

CRUXEval's upstream submodule is unchanged. `MONOLOGUE=1` opts into the author prompts, quote normalization and `process_cruxeval.py` extraction (run on `shard_0_raw.json`) in `benchmarks/llm/cruxeval_semcoder.py`, defaulting `MAX_LEN` to `4096`; the default prompt path is unchanged. `PRECISION`, `MAX_LEN`, `N_SAMPLES`, and `BATCH_SIZE` override the wrapper's existing defaults (`bf16`, `1024`/`2048`/`4096` for direct/CoT/monologue, `10`, `10`).

SemCoder reproduction commands (run each checkpoint for each task):

```bash
for model in semcoder/semcoder_1030 semcoder/semcoder_s_1030; do
  MONOLOGUE=1 PRECISION=fp16 MAX_LEN=4096 TASKS=input_prediction benchmarks/llm/cruxeval.sh "$model"
  MONOLOGUE=1 PRECISION=fp16 MAX_LEN=4096 TASKS=output_prediction benchmarks/llm/cruxeval.sh "$model"
  benchmarks/llm/livecodebench.sh "$model" codeexecution --cot_code_execution --n 1 --stop "[/ANSWER]" --dtype float16
done
```

#### CRUXEval-X

```bash
benchmarks/llm/cruxeval_x.sh <HF id or local path> [name]         # default LANGS=cpp
LANGS=all benchmarks/llm/cruxeval_x.sh <HF id or local path> [name]
```

Runs the authors' offline vLLM script (`third_party/cruxeval-x/inference/infer_vllm.py`, commit `5c005eb7`, matching `script/infer_vllm.bash`) in the `codebench` conda environment, then summarizes `<lang>_{input,output}.json` into `runs/llm/cruxeval-x/<name>/score.json` with `benchmarks/llm/cruxeval_x_score.py`.

Settings (all from `third_party/cruxeval-x`, commit `5c005eb7`):
- **Languages:** `LANGS` selects one or more of the 19 languages (`script/infer_vllm.bash`); default `cpp` (733 problems), `LANGS=all` selects all 19.
- **Few-shot prompts:** 3-shot raw completion prompts from `datasets/examples/<lang>.json` and `datasets/examples_preprocessed/<lang>.jsonl` via `inference/prompt.py` (`crux_input_prompt` / `crux_output_prompt`). No chat template is applied (`inference/infer_vllm.py:121` passes `"no"` to `gen_result`).
- **Decoding:** greedy (`temperature=0`, `n=1`, `max_tokens=512`, `stop=["[/ANSWER]"]`; `inference/infer_vllm.py:18,28-36`).
- **vLLM engine:** `pipeline_parallel_size=1`, `tensor_parallel_size=1`, `max_num_seqs=10`, `max_num_batched_tokens=2048`, `max_model_len=2048`, `gpu_memory_utilization=0.85`, `trust_remote_code=True` (`inference/infer_vllm.py:64-73`), with `VLLM_USE_FLASHINFER_SAMPLER=0` by default as in the other wrappers.
- **Dataset size:** `--tot_data_num 800` (`script/infer_vllm.bash`, `inference/infer_vllm.py:42`). Every problem present in `datasets/cruxeval-x/<lang>.json` is evaluated (733 for C++, 629–799 across the 19 languages).
- **Execution scoring and toolchains:** `infer_vllm.py` executes each filled program through `MutiPL-E/evaluation/src/containerized_eval.py`. For C++, `eval_cpp.py` compiles with `g++ <path> -o <basename> -std=c++17` and runs with a 15 s timeout (`safe_subprocess.run`), matching `docker/Dockerfile` (`build-essential`). Before loading the model, `cruxeval_x_score.py --check-toolchains` verifies every required binary/artifact from `docker/Dockerfile` for the selected `LANGS` (e.g. `g++` for `cpp`; `javac`, `java`, and `/usr/multiple/javatuples-1.2.jar` for `java`) and exits with a clear message if any is missing.

Deviations and patches:
- `scripts/setup_envs.sh` idempotently applies [`patches/cruxeval-x.patch`](patches/cruxeval-x.patch) to the pinned submodule without altering prompts, decoding, or evaluation logic: (1) passes `stop=["[/ANSWER]"]` as a list to `SamplingParams` for current vLLM; (2) adds an optional `--model_path` flag to `inference/infer_vllm.py` so HF IDs and local checkpoints work independently of the run `<name>`; (3) defers unused `openai` and `simhash` imports inside `inference/untils.py` (`simhash` is not installed in `codebench`); (4) adds `"py"` to `input_map` and `lang_map` in `inference/untils.py` (omitted upstream despite `py` being in `script/infer_vllm.bash` and `containerized_eval.py`).
- `score.json` reports pass@1 per language and task twice. `aligned_scores` and `aligned_average` are primary: they cover the 501 problems present in all 19 languages of `datasets/cruxeval_preprocessed`, the paper's aligned benchmark (Section 2.3.3). The published numbers use this set: the authors' released phi-1 Java outputs give exactly the leaderboard's 2.8 (input) and 4.6 (output) on it, against 2.9 and 3.6 over all 698 Java problems (tested). `scores` and `average` cover every problem available in each language (733 for C++), as `infer_vllm.py` evaluates them, and are diagnostic only.
- Not yet executed on a GPU; verified locally with stubbed inference and real `g++` C++ scoring (`tests/test_cruxeval_x_harness.py`).
#### REval

```bash
benchmarks/llm/reval.sh <HF id or local path> [name]
# Phase 1 reproduction target (fits a 24 GB GPU; also evaluated in CRUXEval-X):
benchmarks/llm/reval.sh codellama/CodeLlama-7b-Instruct-hf
```

Runs all four REval tasks (`coverage`, `state`, `path`, `output`) followed by `consistency` (Incremental Consistency, IC) using the authors' `evaluation.py`, prompts, dataset (`data/DREval_{data,tasks}.jsonl`), and scoring in `third_party/REval` (pinned at commit `2f148b91`), served through a local vLLM OpenAI-compatible server in the `codebench` conda env. Results land under `runs/llm/reval/<name>/run_<1..R>/` with aggregated metrics in `runs/llm/reval/<name>/score.json` (task accuracies on the 0–100 scale, Coverage F1, Avg accuracy, IC score, per-repeat results, and standard deviations). The server is stopped automatically on exit via a shell `trap`.

Settings and sources (Chen et al., ICSE 2025, arXiv:2403.16437):

| Setting | Default | Source |
|---|---|---|
| Prompt type (`PROMPT_TYPE`) | `direct` (few-shot; `cot` also supported) | Paper Section IV-C & Table III (main results) |
| Temperature (`TEMP`) | `0.8` | Paper Section IV-D ("set the temperature to 0.8"); `evaluation.py` / `inference.py` default `0.8` |
| Repetitions (`REPEATS`) | `5` | Paper Section IV-D ("repeated five times", mean and std); `batch_run.py` `num_repeats = 5` |
| Max generated tokens | `256` (`direct`) / `1024` (`cot`) | Paper Section IV-D; `inference.py` (`Model.__init__`) |
| Stop sequence | `['[/ANSWER]']` | `inference.py` (`VllmClientModel.infer`) |
| Other decoding params | vLLM defaults | Paper Section IV-D ("default settings in vLLM") |
| Server dtype / TP (`DTYPE`, `TP`) | `auto`, `1` | `third_party/REval/start_server.sh` (`--dtype auto`, `--tensor-parallel-size`) |
| Server GPU util / sampler | `GPU_UTIL=0.9`, `VLLM_USE_FLASHINFER_SAMPLER=0` | `benchmarks/llm/serve.sh` |

Prerequisites and deviations:
- **`jq` (system package):** Listed by upstream `third_party/REval/README.md` because `start_server.sh` parses config JSON with `jq`. `reval.sh` writes JSON configs with Python and starts `vllm serve` directly, so `jq` is only needed if invoking upstream `start_server.sh` manually.
- **Python requirements:** Only REval runtime dependencies missing from `codebench` were added to `benchmarks/llm/requirements.txt`, pinned (`backoff==2.2.1`, `python-dotenv==1.0.1`, `pytz==2023.3.post1`, `beautifulsoup4==4.11.2`, `lxml==5.1.0`, and `gensim==4.4.0`, bumped from `~=4.2.0` because `<4.4` requires `numpy<2` and conflicts with `pandas==3.1.0` / `vllm==0.32.0`). `staticfg` (`taskgen.py` only), `nltk` (unused by the 154 `DREval_data.jsonl` programs), and `bullet` (interactive `config` CLI only) are omitted.
- **Upstream compatibility patch (`patches/reval-vllm.patch`):** Applied idempotently by `scripts/setup_envs.sh` without modifying the submodule commit. (1) `inference.py`: checks `'port' in kwargs` before `'gpt' in kwargs['model_id']` in `Model.new` so local served models containing `gpt` are not routed to OpenAI, and skips streaming chunks with empty `choices` in `VllmClientModel.infer` / `OpenAIModel.infer` for current vLLM/OpenAI clients. (2) `evaluation.py`: defers `from bullet import Bullet, Input` into interactive `Cli.get_input()`, and restores NumPy 1.x `np.mat` and 1-element `np.matrix.__float__` on NumPy 2.x (preserving exact `np.matrix` types) so ClassEval `KappaCalculator` (`idx=122`) runs without altering `data/DREval_data.jsonl`.
- **Server & workspace isolation:** `reval.sh` invokes `vllm serve` directly (omitting `--disable-log-requests`, deprecated in vLLM 0.32, and omitting `--max-model-len` unless `MAX_LEN` is set so 7B models with smaller native context windows such as CodeLlama-7B at 16,384 do not fail on `serve.sh`'s 32,768 default). Each repeat runs in `runs/llm/reval/<name>/run_<r>/` with symlinks to `third_party/REval/{data,prompts}` so the submodule stays clean and `Consistency` always pairs the four task outputs from the same repeat.
- **No GPU execution yet:** Verified offline with stubbed `vllm`/`python` executables and synthetic upstream outputs; not yet executed on a GPU.

### SWE-bench Verified

```bash
NAME=ours benchmarks/llm/serve.sh /path/to/ckpt --enable-auto-tool-choice --tool-call-parser hermes
benchmarks/swebench/run_agent.sh ours                                  # -> runs/swebench/ours/preds.json
benchmarks/swebench/evaluate.sh runs/swebench/ours/preds.json ours     # official harness, Docker
benchmarks/swebench/evaluate.sh gold harness-check -i psf__requests-1142   # check the harness itself
```

To compare a model before and after our approach, and against state-of-the-art LLMs, every model must use the same agent scaffold. We use mini-swe-agent 2.4.6 with its stock `swebench.yaml`, the scaffold behind the SWE-bench *bash-only* leaderboard, so leaderboard entries for that scaffold are comparable reference points. Hosted models can be rerun through the same scaffold with `HOSTED=1`.

`swebench.yaml` drives the model through tool calls, so serve local models with vLLM's tool parser. `CONFIG=swebench_backticks.yaml` is the text-format alternative for models without tool-call support.

## Approach (verifiers)

```bash
cd approach
uv run vf-validate cruxeval --runtime.type subprocess -n 5                   # gold answers score 1.0
LOCAL_API_KEY=EMPTY uv run vf-eval @ configs/cruxeval-local.toml -n 20 --no-push   # against benchmarks/llm/serve.sh
```

Tasksets follow prime-envs' layout (`environments/<group>/<name>`, one package each, listed in `approach/pyproject.toml`). `cruxeval` ports CRUXEval's prompts and scorer as a probe during training. Prime's HumanEval and LiveCodeBench tasksets are installed from prime-envs too. Their tasks declare network policies, so run them with `--env.agent.runtime.type docker`.

verifiers streams model calls and needs a server that ends streams with `[DONE]`. vLLM does; `transformers serve` does not.

## Running on the cluster

Same commands. Create the environments with `scripts/setup_envs.sh`, fetch the data with `scripts/fetch_data.sh`, then run `benchmarks/...` jobs. For SWE-bench, `evaluate.sh` needs Docker; where only Singularity is available, mini-swe-agent supports `--environment-class singularity`, and the harness can run on Modal (`--modal true`).
